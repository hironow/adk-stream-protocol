"""The model knows the conversation that the page shows, and nothing else."""

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import types

import server
from adk_stream_protocol.protocol.earlier_conversation import NEW_MESSAGE_MARK
from fake.gemini import FakeGemini
from tests.utils.page import Message, answered_in_the_page, post, tool_results, user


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
