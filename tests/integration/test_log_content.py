"""What people say, and what tools do for them, stays out of the log unless a setting asks for it."""

import base64
import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.adk.models import LlmRequest
from loguru import logger

import server
from fake.gemini import FakeGemini
from tests.utils.page import LivePage, answered_in_the_page, post, user


LOCATION = {"latitude": 35.125, "longitude": 139.25}
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
PHOTO = {
    "type": "file",
    "filename": "diary.png",
    "mediaType": "image/png",
    "url": f"data:image/png;base64,{PIXEL}",
}

SPEECH = base64.b64encode(b"spoken by the user").decode()
SILENCE = "A" * 40  # what the fake model says, as sound
MEDIA = {PIXEL[:20], SILENCE, SPEECH}  # the setting does not promise pictures and sound

Talk = Callable[[], list[Any]]


@pytest.fixture
def log() -> Iterator[list[str]]:
    """Every line that the server writes, on every level."""
    lines: list[str] = []
    sink = logger.add(lines.append, level=0, format="{message}\n{exception}")
    yield lines
    logger.remove(sink)


def found(words: set[str], texts: list[str]) -> set[str]:
    """The words in the texts. A number counts only as a whole, because IDs have digits too."""
    patterns = {
        word: rf"(?<![\d.]){word}(?![\d.])" if word.isdigit() else re.escape(word) for word in words
    }
    return {word for word in words if any(re.search(patterns[word], text) for text in texts)}


def pay_and_locate() -> dict[str, Any]:
    question = user("私の現在地を教えて。Aliceに739ドル送金して")
    question["parts"].append(PHOTO)
    return question


def talk_in_sse_mode() -> list[Any]:
    client = TestClient(server.app)
    question = pay_and_locate()
    asked = post(client, question)
    answer = answered_in_the_page(asked, {"get_location": LOCATION})
    return [question, asked, answer, post(client, question, answer)]


def talk_in_live_mode() -> list[Any]:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        spoken = {"type": "audio_chunk", "chunk": SPEECH}
        websocket.send_json(spoken)
        question = pay_and_locate()
        exchanged: list[Any] = [spoken, question]
        page.send(question)
        for _ in range(2):  # the live model asks for one approval after the other
            asked = page.receive_until("tool-approval-request")
            answer = answered_in_the_page(asked, {"get_location": LOCATION})
            page.send(question, answer)
            exchanged += [asked, answer]
        return [*exchanged, page.receive_until("[DONE]")]


def ask_for_the_weather() -> list[Any]:
    return post(TestClient(server.app), user("東京の天気を教えて"))


def change_the_music() -> list[Any]:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        page.send(user("BGMをトラック1に変えて"))
        asked = page.receive_until("tool-input-available")
        result = {"success": True, "title": "Moon River"}
        websocket.send_json(
            {"type": "tool_result", "toolCallId": asked[-1]["toolCallId"], "result": result}
        )
        return [*asked, *page.receive_until("[DONE]")]


def pay_too_much() -> list[Any]:
    client = TestClient(server.app)
    question = user("Aliceに5000ドル送金して")
    asked = post(client, question)
    return [asked, post(client, question, answered_in_the_page(asked, {}))]


def answer_an_approval_with_a_text() -> list[Any]:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        question = user("Aliceに50ドル送金して")
        page.send(question)
        asked = page.receive_until("tool-approval-request")
        part = {
            "type": "tool-adk_request_confirmation",
            "toolCallId": asked[-1]["approvalId"],
            "state": "output-available",
            "output": {"confirmed": "not for Bob"},
        }
        answer = {"id": "2", "role": "assistant", "parts": [part]}
        page.send(question, answer)
        return [question, asked, answer, page.receive_until("[DONE]")]


TALKS = [
    pytest.param(
        talk_in_sse_mode,
        {"現在地", "Alice", "35.125", "139.25", "偽モデル", "739", "261.0", "diary"} | {PIXEL[:20]},
        id="sse",
    ),
    pytest.param(
        talk_in_live_mode,
        {"現在地", "Alice", "35.125", "139.25", "偽モデル", "739", "261.0", "diary", "Calling get_"}
        | {PIXEL[:20], SILENCE, SPEECH},
        id="live",
    ),
    pytest.param(ask_for_the_weather, {"Tokyo", "humidity"}, id="weather"),
    pytest.param(change_the_music, {"Moon River"}, id="music"),
    pytest.param(answer_an_approval_with_a_text, {"Alice", "not for Bob"}, id="odd-approval"),
    pytest.param(pay_too_much, {"Alice", "1000.0 USD"}, id="payment-refused"),
]


@pytest.mark.parametrize(("talk", "content"), TALKS)
def test_log_holds_no_content_of_a_conversation(
    talk: Talk,
    content: set[str],
    log: list[str],
    capfd: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)

    # when
    exchanged = talk()

    # then
    assert found(content, [json.dumps(exchanged, ensure_ascii=False)]) == content
    assert found(content, [*log, *capfd.readouterr()]) == set()


@pytest.mark.parametrize(("talk", "content"), TALKS)
def test_log_holds_the_content_when_the_setting_asks_for_it(
    talk: Talk, content: set[str], log: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.setenv("LOG_CONVERSATION_CONTENT", "true")

    # when
    talk()

    # then
    assert found(content - MEDIA, log) == content - MEDIA


class FailingGemini(FakeGemini):
    """Fails with an error that repeats what the user said, as an API does."""

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> Any:
        raise RuntimeError(f"cannot answer: {llm_request.contents}")
        yield

    def connect(self, llm_request: LlmRequest) -> Any:
        raise RuntimeError("cannot answer: 現在地")


def fail_in_sse_mode() -> None:
    post(TestClient(server.app), user("私の現在地を教えて"))


def fail_in_live_mode() -> None:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        LivePage(websocket).send(user("私の現在地を教えて"))
        websocket.receive()


@pytest.mark.parametrize("fail", [fail_in_sse_mode, fail_in_live_mode])
def test_log_tells_where_a_model_failed_but_not_what_it_read(
    fail: Callable[[], None], log: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)
    monkeypatch.setattr(server.sse_agent, "model", FailingGemini(model="failing"))
    monkeypatch.setattr(server.bidi_agent, "model", FailingGemini(model="failing"))

    # when
    fail()

    # then
    assert found({"現在地", "RuntimeError", "test_log_content.py:"}, log) == {
        "RuntimeError",
        "test_log_content.py:",
    }


@pytest.mark.parametrize(
    "event",
    [
        {
            "type": "message",
            "messages": [{"role": "user", "parts": [{"type": "note", "note": "現在地"}]}],
        },
        {"type": "message", "messages": [{"role": "user", "parts": [], "content": None}]},
        {
            "type": "message",
            "messages": [
                {
                    "role": "user",
                    "parts": [{"type": "image", "data": "現在地", "media_type": "現在地"}],
                }
            ],
        },
        {"type": "tool_result", "result": "現在地"},
        {"type": "interrupt", "reason": "現在地"},
        {
            "type": "message",
            "messages": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "type": "tool-adk_request_confirmation",
                            "toolCallId": "call-1",
                            "state": "output-available",
                            "output": {"confirmed": "現在地"},
                        }
                    ],
                }
            ],
        },
    ],
)
def test_log_holds_no_content_of_a_message_that_the_server_cannot_use(
    event: dict[str, Any], log: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)

    # when
    with TestClient(server.app).websocket_connect("/live") as websocket:
        websocket.send_json(event)
        websocket.send_text("現在地")  # not JSON: the server closes the connection
        while websocket.receive()["type"] != "websocket.close":
            pass

    # then
    assert found({"現在地"}, log) == set()
    assert found({"[ERROR]", "JSONDecodeError", "ValidationError"}, log)
