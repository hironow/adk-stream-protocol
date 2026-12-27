"""ADK keeps the history of a live session itself; the page's messages must not add to it."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

import server
from tests.utils.page import LivePage, answered_in_the_page, user


def test_an_approval_does_not_store_the_other_results_of_its_message_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    stored: list[str | None] = []
    service = server.bidi_agent_runner.session_service
    append_event = service.append_event

    async def recorded(session: Any, event: Any) -> Any:
        stored.extend(response.name for response in event.get_function_responses())
        return await append_event(session=session, event=event)

    monkeypatch.setattr(service, "append_event", recorded)
    question = user("東京の天気は? Aliceに50ドル送金して")

    # when
    with TestClient(server.app).websocket_connect("/live") as websocket:
        page = LivePage(websocket)
        page.send(question)
        events = page.receive_until("tool-approval-request")
        (weather,) = [event for event in events if event["type"] == "tool-output-available"]
        answer = answered_in_the_page(events, {})
        answer["parts"].insert(
            0,
            {
                "type": "tool-get_weather",
                "toolCallId": weather["toolCallId"],
                "state": "output-available",
                "input": {"location": "Tokyo"},
                "output": weather["output"],
            },
        )
        page.send(question, answer)
        page.receive_until("[DONE]")

    # then
    assert stored == ["get_weather", "process_payment"]
