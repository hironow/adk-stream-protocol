"""What the page of a user sends to the server, and what it reads from the answer."""

import json
from typing import Any

from fastapi.testclient import TestClient

import server


Event = dict[str, Any]
Message = dict[str, Any]


def user(text: str) -> Message:
    return {"id": "1", "role": "user", "parts": [{"type": "text", "text": text}]}


def answered_in_the_page(events: list[Event], outputs: dict[str, Any]) -> Message:
    """The message of the page after the user approved every call of `events`."""
    approvals = {
        event["toolCallId"]: event["approvalId"]
        for event in events
        if event["type"] == "tool-approval-request"
    }
    parts = []
    for event in events:
        if event["type"] != "tool-input-available" or event["toolCallId"] not in approvals:
            continue
        name = event["toolName"]
        part = {
            "type": f"tool-{name}",
            "toolCallId": event["toolCallId"],
            "state": "approval-responded",
            "input": event["input"],
            "approval": {"id": approvals[event["toolCallId"]], "approved": True},
        }
        if name in outputs:
            part |= {"state": "output-available", "output": outputs[name]}
        parts.append(part)
    return {"id": "2", "role": "assistant", "parts": parts}


def tool_results(events: list[Event]) -> list[Any]:
    return [
        event.get("output", event.get("errorText"))
        for event in events
        if event["type"] in {"tool-output-available", "tool-output-error"}
    ]


def spoken(events: list[Event]) -> str:
    return "".join(event["delta"] for event in events if event["type"] == "text-delta")


def post(client: TestClient, *messages: Message, chat: str | None = None) -> list[Event]:
    response = client.post(
        "/stream", json={"id": chat, "messages": messages}, headers={"X-API-Key": server.API_KEY}
    )
    lines = [line.removeprefix("data: ") for line in response.text.splitlines() if line]
    return [json.loads(line) for line in lines if line != "[DONE]"]


class LivePage:
    """One conversation in BIDI mode."""

    def __init__(self, websocket: Any) -> None:
        self._websocket = websocket

    def send(self, *messages: Message) -> None:
        self._websocket.send_json({"type": "message", "messages": messages})

    def receive_until(self, event_type: str) -> list[Event]:
        events: list[Event] = []
        while not events or events[-1]["type"] != event_type:
            data = self._websocket.receive_text().removeprefix("data: ").strip()
            events.append({"type": data} if data == "[DONE]" else json.loads(data))
        return events
