"""
Unit tests for an approval that arrives before the tool waits for it in BIDI mode.

ADK 2 yields the function call first and starts the tool afterwards, so a fast answer can
come while the approval request is still being sent.
"""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from adk_stream_protocol import BidiEventReceiver, BidiEventSender
from adk_stream_protocol.ags import tools
from adk_stream_protocol.tools.approval_queue import ApprovalQueue
from tests.utils.mocks import create_mock_session, create_mock_tool_context


TOOL_CALL_ID = "call-1"


@pytest.mark.parametrize("verdict", [True, False])
async def test_queue_keeps_a_verdict_until_the_tool_waits(verdict: bool) -> None:
    """The tool should get the verdict that came before it started to wait."""
    # given
    queue = ApprovalQueue()
    queue.submit_approval(TOOL_CALL_ID, verdict)

    # when
    result = await queue.wait_for_approval(TOOL_CALL_ID, timeout=0.1)

    # then
    assert result == {"approved": verdict}


async def test_queue_gives_a_verdict_only_once() -> None:
    """A second wait for the same call should not reuse the old approval."""
    # given
    queue = ApprovalQueue()
    queue.submit_approval(TOOL_CALL_ID, True)
    await queue.wait_for_approval(TOOL_CALL_ID, timeout=0.1)

    # when / then
    with pytest.raises(TimeoutError):
        await queue.wait_for_approval(TOOL_CALL_ID, timeout=0.01)


async def test_the_time_limit_of_a_tool_starts_when_the_tool_before_it_is_decided() -> None:
    """The browser shows one approval request at a time, so the second tool has to wait."""
    # given
    queue = ApprovalQueue()
    first = asyncio.create_task(queue.wait_for_approval("call-1", timeout=1.0))
    second = asyncio.create_task(queue.wait_for_approval("call-2", timeout=0.1))
    await asyncio.sleep(0.2)

    # when
    queue.submit_approval("call-1", False)
    await first
    queue.submit_approval("call-2", True)

    # then
    assert await second == {"approved": True}


async def test_an_answer_during_the_request_reaches_the_tool() -> None:
    """The client may answer as soon as it sees the approval request."""
    # given
    session = create_mock_session()
    websocket = Mock()
    sender = BidiEventSender(
        websocket=websocket,
        frontend_delegate=Mock(),
        session=session,
        confirmation_tools=["process_payment"],
    )
    receiver = BidiEventReceiver(
        session=session,
        frontend_delegate=Mock(),
        live_request_queue=Mock(),
        bidi_agent_runner=Mock(session_service=AsyncMock()),
    )

    async def answer_at_once(sse_event: str) -> None:
        event: dict[str, Any] = json.loads(sse_event.removeprefix("data: "))
        if event["type"] == "tool-approval-request":
            await receiver._handle_confirmation_approval(event["approvalId"], {"approved": True})

    websocket.send_text = answer_at_once

    # when
    for event_type in ("tool-input-start", "tool-input-available"):
        event = {"type": event_type, "toolCallId": TOOL_CALL_ID, "toolName": "process_payment"}
        await sender._handle_confirmation_if_needed(f"data: {json.dumps(event)}\n\n")

    # then
    queue: ApprovalQueue = session.state["approval_queue"]
    assert await queue.wait_for_approval(TOOL_CALL_ID, timeout=0.1) == {"approved": True}


async def test_an_answer_after_the_timeout_does_not_approve_a_later_payment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The user answered a request that is over, so a new call needs a new approval."""
    # given
    monkeypatch.setattr(tools, "APPROVAL_TIMEOUT_SECONDS", 0.01)
    session = create_mock_session(initial_state={"mode": "bidi"})
    websocket = Mock(send_text=AsyncMock())
    sender = BidiEventSender(
        websocket=websocket,
        frontend_delegate=Mock(),
        session=session,
        confirmation_tools=["process_payment"],
    )
    receiver = BidiEventReceiver(
        session=session,
        frontend_delegate=Mock(),
        live_request_queue=Mock(),
        bidi_agent_runner=Mock(session_service=AsyncMock()),
    )
    for event_type in ("tool-input-start", "tool-input-available"):
        event = {"type": event_type, "toolCallId": TOOL_CALL_ID, "toolName": "process_payment"}
        await sender._handle_confirmation_if_needed(f"data: {json.dumps(event)}\n\n")
    sent = [
        json.loads(call.args[0].removeprefix("data: "))
        for call in websocket.send_text.await_args_list
        if call.args[0].startswith("data: {")
    ]
    [request] = [event for event in sent if event["type"] == "tool-approval-request"]

    context = create_mock_tool_context(invocation_id=TOOL_CALL_ID, session=session)
    context.function_call_id = TOOL_CALL_ID
    first = await tools.process_payment(50.0, "Alice", tool_context=context)
    assert first["error"] == "Approval request timed out"

    # when
    await receiver._handle_confirmation_approval(request["approvalId"], {"approved": True})
    second = await tools.process_payment(9999.0, "Mallory", tool_context=context)

    # then
    assert second["success"] is False
    assert second["error"] == "Approval request timed out"
