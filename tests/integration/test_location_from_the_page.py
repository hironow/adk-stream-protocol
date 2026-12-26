"""The page finds the location after the approval, and sends both in one part of the message.

The AI SDK keeps one state per call: the output takes the place of "approval-responded".
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient

import server
from adk_stream_protocol.ags import tools
from fake.gemini import FakeGemini
from tests.utils.page import LivePage, answered_in_the_page, post, spoken, tool_results, user


LOCATION = {"latitude": 35.0, "longitude": 139.0}
REFUSED = {"success": False, "error": "User denied Geolocation"}
QUESTION = "私の現在地を教えて"


@pytest.mark.parametrize(
    ("output", "result"), [(LOCATION, LOCATION), (REFUSED, "User denied Geolocation")]
)
def test_sse_mode_gives_the_model_what_the_page_found(output: Any, result: Any) -> None:
    # given
    client = TestClient(server.app)
    asked = post(client, user(QUESTION))

    # when
    events = post(client, user(QUESTION), answered_in_the_page(asked, {"get_location": output}))

    # then
    assert tool_results(events) == [result]
    assert "get_location: " in spoken(events)


def test_sse_mode_continues_the_message_that_holds_the_approval() -> None:
    # given
    client = TestClient(server.app)
    question = user(QUESTION)
    asked = post(client, question)
    approval = answered_in_the_page(asked, {"get_location": LOCATION})

    # when
    reply = post(client, question, approval)
    next_reply = post(client, question, approval, user("こんにちは"))

    # then
    message_ids = [events[0]["messageId"] for events in (asked, reply, next_reply)]
    assert message_ids[1] == approval["id"]
    assert len({question["id"], *message_ids}) == 4


def test_sse_mode_runs_a_payment_next_to_the_location() -> None:
    # given
    client = TestClient(server.app)
    question = user(f"{QUESTION}。Aliceに50ドル送金して")
    asked = post(client, question)

    # when
    events = post(client, question, answered_in_the_page(asked, {"get_location": LOCATION}))

    # then
    results = tool_results(events)
    assert LOCATION in results
    assert [result["success"] for result in results if result != LOCATION] == [True]


@pytest.mark.parametrize(
    ("output", "result"), [(LOCATION, LOCATION), (REFUSED, "User denied Geolocation")]
)
def test_bidi_mode_gives_the_model_what_the_page_found(output: Any, result: Any) -> None:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        # given
        page = LivePage(websocket)
        page.send(user(QUESTION))
        asked = page.receive_until("tool-approval-request")

        # when
        page.send(user(QUESTION), answered_in_the_page(asked, {"get_location": output}))
        events = page.receive_until("[DONE]")

    # then
    assert tool_results(events) == [result]
    assert "get_location: " in spoken(events)


@pytest.fixture
def delegates(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """The delegate of every connection: a place where a result can stay behind."""
    recorded: list[Any] = []
    register = server.register_delegate

    def recorded_register(session_id: str, delegate: Any) -> Any:
        recorded.append(delegate)
        return register(session_id, delegate)

    monkeypatch.setattr(server, "register_delegate", recorded_register)
    return recorded


def test_bidi_mode_keeps_no_location_that_answers_a_payment(delegates: list[Any]) -> None:
    with TestClient(server.app).websocket_connect("/live") as websocket:
        # given
        question = user("Aliceに50ドル送金して")
        page = LivePage(websocket)
        page.send(question)
        asked = page.receive_until("tool-approval-request")

        # when
        answer = answered_in_the_page(asked, {"process_payment": LOCATION})
        answer["parts"][0]["type"] = "tool-get_location"
        page.send(question, answer)
        events = page.receive_until("[DONE]")

    # then
    assert [result["success"] for result in tool_results(events)] == [True]
    assert [delegate._pre_resolved_results for delegate in delegates] == [{}]


def test_bidi_mode_keeps_no_location_that_comes_too_late(
    monkeypatch: pytest.MonkeyPatch, delegates: list[Any]
) -> None:
    # given
    monkeypatch.setattr(tools, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(server.bidi_agent, "model", FakeGemini(model="gemini-live-1"))
    with TestClient(server.app).websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        page.send(user(QUESTION))
        asked = page.receive_until("[DONE]")

        # when
        page.send(user(QUESTION), answered_in_the_page(asked, {"get_location": LOCATION}))
        page.send(user(QUESTION), user("こんにちは"))
        events = page.receive_until("[DONE]")

    # then
    assert tool_results(asked) == ["Approval request timed out"]
    assert spoken(events) == "偽モデルの応答です。"
    assert [delegate._pre_resolved_results for delegate in delegates] == [{}]
