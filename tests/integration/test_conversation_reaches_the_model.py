"""The model knows the conversation that the page shows, and nothing else."""

import asyncio
import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.adk.events import Event
from google.genai import types

import server
from adk_stream_protocol import StreamProtocolConverter
from adk_stream_protocol.protocol.earlier_conversation import NEW_MESSAGE_MARK
from fake import gemini
from fake.gemini import FakeGemini
from tests.utils import parse_sse_event
from tests.utils.page import LivePage, Message, answered_in_the_page, post, tool_results, user


PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
PHOTO = {
    "type": "file",
    "filename": "cat.png",
    "mediaType": "image/png",
    "url": f"data:image/png;base64,{PIXEL}",
}


def assistant(text: str) -> Message:
    return {"id": "2", "role": "assistant", "parts": [{"type": "text", "text": text}]}


EARLIER = [user("My name is Hanako"), assistant("Hello Hanako")]


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> list[types.Part]:
    """Everything that the model read for its last answer."""
    parts: list[types.Part] = []
    answer = FakeGemini.generate_content_async

    async def recorded_answer(self: FakeGemini, llm_request: Any, stream: bool = False) -> Any:
        parts[:] = [part for content in llm_request.contents for part in content.parts]
        async for response in answer(self, llm_request, stream):
            yield response

    monkeypatch.setattr(FakeGemini, "generate_content_async", recorded_answer)
    return parts


def text_of(parts: list[types.Part]) -> str:
    return "\n".join(part.text for part in parts if part.text)


@pytest.fixture
def client() -> TestClient:
    return TestClient(server.app)


@pytest.fixture
def chat() -> str:
    """The ID that the page gives to a chat when it opens it."""
    return str(uuid.uuid4())


def test_sse_mode_tells_what_another_mode_put_on_the_page(
    client: TestClient, chat: str, read: list[types.Part]
) -> None:
    # when
    post(client, *EARLIER, user("What is my name?"), chat=chat)

    # then
    text = text_of(read)
    assert text.count("My name is Hanako") == 1
    assert text.count("Hello Hanako") == 1
    assert text.endswith(f"{NEW_MESSAGE_MARK}\nWhat is my name?")


def test_sse_mode_tells_it_only_once(client: TestClient, chat: str, read: list[types.Part]) -> None:
    # given
    conversation = [*EARLIER, user("What is my name?")]
    post(client, *conversation, chat=chat)

    # when
    post(client, *conversation, assistant("Hanako"), user("Thank you"), chat=chat)

    # then
    text = text_of(read)
    assert text.count("My name is Hanako") == 1
    assert text.count("What is my name?") == 1
    assert text.endswith("Thank you")


def test_sse_mode_shows_the_earlier_files(
    client: TestClient, chat: str, read: list[types.Part]
) -> None:
    # given
    shown = {"id": "1", "role": "user", "parts": [PHOTO]}

    # when
    post(client, shown, assistant("A cat"), user("What colour is it?"), chat=chat)

    # then
    assert [part.inline_data.mime_type for part in read if part.inline_data] == ["image/png"]
    assert '"file": "cat.png"' in text_of(read)


@pytest.mark.parametrize(
    ("outcome", "told"),
    [
        ({"state": "output-available", "output": {"celsius": 20}}, {"output": {"celsius": 20}}),
        ({"state": "output-available", "output": "20 degrees"}, {"output": "20 degrees"}),
        ({"state": "output-error", "errorText": "No service"}, {"error": "No service"}),
    ],
)
def test_sse_mode_tells_what_a_tool_did_and_does_not_run_it_again(
    client: TestClient,
    chat: str,
    read: list[types.Part],
    outcome: dict[str, Any],
    told: dict[str, Any],
) -> None:
    # given
    call = {"type": "tool-get_weather", "toolCallId": "call-1", "input": {"location": "Tokyo"}}
    conversation = [
        user("東京の天気は?"),
        {"id": "2", "role": "assistant", "parts": [call | outcome]},
    ]

    # when
    events = post(client, *conversation, user("ありがとう"), chat=chat)

    # then
    use = {"from": "assistant", "tool": "get_weather", "input": {"location": "Tokyo"}}
    assert json.dumps(use | told) in text_of(read).splitlines()
    assert tool_results(events) == []


def test_sse_mode_tells_who_spoke_a_text_in_the_answer_of_the_live_model(
    client: TestClient, chat: str, read: list[types.Part]
) -> None:
    # given
    converter = StreamProtocolConverter()
    question = Event(
        author="user", input_transcription=types.Transcription(text="My name is Hanako")
    )
    (start,) = [
        event
        for event in map(parse_sse_event, converter._process_input_transcription(question))
        if event["type"] == "text-start"
    ]
    metadata = {"providerMetadata": start["providerMetadata"]}
    spoken = {"type": "text", "text": "My name is Hanako", "state": "done"} | metadata
    answer = {"type": "text", "text": "Hello Hanako", "state": "done"}

    # when
    live_answer = {"id": "2", "role": "assistant", "parts": [spoken, answer]}
    post(client, live_answer, user("What is my name?"), chat=chat)

    # then
    lines = text_of(read).splitlines()
    assert json.dumps({"from": "user", "text": "My name is Hanako"}) in lines
    assert json.dumps({"from": "assistant", "text": "Hello Hanako"}) in lines


def test_sse_mode_forgets_the_conversation_that_the_page_cleared(
    client: TestClient, chat: str, read: list[types.Part]
) -> None:
    # given
    post(client, user("My name is Hanako"), chat=chat)

    # when
    post(client, user("What is my name?"), chat=str(uuid.uuid4()))

    # then
    assert text_of(read) == "What is my name?"


def test_sse_mode_takes_an_approval_in_a_chat_with_an_earlier_part(
    client: TestClient, chat: str
) -> None:
    # given
    conversation = [*EARLIER, user("Aliceに50ドル送金して")]
    asked = post(client, *conversation, chat=chat)

    # when
    events = post(client, *conversation, answered_in_the_page(asked, {}), chat=chat)

    # then
    assert [result["success"] for result in tool_results(events)] == [True]


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[types.Content | types.Blob]:
    """Everything that the live model heard, in the order in which it came."""
    received: list[types.Content | types.Blob] = []
    connection = gemini.FakeLiveConnection
    send_content, send_realtime = connection.send_content, connection.send_realtime

    async def recorded_content(self: Any, content: types.Content) -> None:
        received.append(content)
        await send_content(self, content)

    async def recorded_realtime(self: Any, blob: types.Blob) -> None:
        received.append(blob)
        await send_realtime(self, blob)

    monkeypatch.setattr(connection, "send_content", recorded_content)
    monkeypatch.setattr(connection, "send_realtime", recorded_realtime)
    return received


def test_bidi_mode_tells_what_another_mode_put_on_the_page(
    client: TestClient, heard: list[types.Content | types.Blob]
) -> None:
    # given
    conversation = [*EARLIER, {"id": "1", "role": "user", "parts": [PHOTO]}]

    # when
    with client.websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        page.send(*conversation, user("What is my name?"))
        page.receive_until("[DONE]")

    # then
    photo, message = heard
    assert isinstance(photo, types.Blob)
    assert isinstance(message, types.Content)
    assert message.role == "user"
    (part,) = message.parts or []
    text = part.text or ""
    assert text.count("My name is Hanako") == 1
    assert text.count("Hello Hanako") == 1
    assert '"file": "cat.png"' in text
    assert text.endswith(f"{NEW_MESSAGE_MARK}\nWhat is my name?")


def test_bidi_mode_tells_it_only_once(
    client: TestClient, heard: list[types.Content | types.Blob]
) -> None:
    with client.websocket_connect("/live") as websocket:
        # given
        page = LivePage(websocket)
        conversation = [*EARLIER, user("What is my name?")]
        page.send(*conversation)
        page.receive_until("[DONE]")

        # when
        page.send(*conversation, assistant("Hanako"), user("Thank you"))
        page.receive_until("[DONE]")

    # then
    _, second = heard
    assert second == types.Content(role="user", parts=[types.Part(text="Thank you")])


def test_bidi_mode_keeps_each_message_once(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    sessions = []
    open_session = server.get_or_create_session

    async def recorded_session(*arguments: Any, **named: Any) -> Any:
        sessions.append(await open_session(*arguments, **named))
        return sessions[-1]

    monkeypatch.setattr(server, "get_or_create_session", recorded_session)

    # when
    with client.websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        page.send(user("What is my name?"))
        page.receive_until("[DONE]")
        page.send(user("What is my name?"), assistant("Hanako"), user("Thank you"))
        page.receive_until("[DONE]")
        # The server forgets the session when the connection closes
        (session,) = sessions
        stored = asyncio.run(
            server.bidi_agent_runner.session_service.get_session(
                app_name=session.app_name, user_id=session.user_id, session_id=session.id
            )
        )

    # then
    assert stored
    contents = [event.content for event in stored.events if event.content]
    text = text_of([part for content in contents for part in content.parts or []])
    assert text.count("What is my name?") == 1
    assert text.count("Thank you") == 1
