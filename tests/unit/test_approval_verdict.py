"""
Unit tests for the approval verdict of tools that need the user's approval in BIDI mode.

Only the boolean True approves. The verdict comes from the client as JSON, so any other
value (a string such as "denied", a number, an object) must deny the tool call.
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from google.genai import types

from adk_stream_protocol import BidiEventReceiver
from adk_stream_protocol.protocol.message_types import process_chat_message_for_bidi
from adk_stream_protocol.tools.approval_queue import ApprovalQueue
from tests.utils.mocks import create_mock_session


TOOL_CALL_ID = "call-1"
CONFIRMATION_ID = "confirmation-1"

VERDICTS = [
    pytest.param(True, True, id="true"),
    pytest.param(False, False, id="false"),
    pytest.param(None, False, id="none"),
    pytest.param("denied", False, id="string-denied"),
    pytest.param("true", False, id="string-true"),
    pytest.param({"approved": False}, False, id="non-empty-dict"),
    pytest.param(1, False, id="one"),
]


def create_receiver() -> BidiEventReceiver:
    session = create_mock_session()
    receiver = BidiEventReceiver(
        session=session,
        frontend_delegate=Mock(),
        live_request_queue=Mock(),
        bidi_agent_runner=Mock(session_service=AsyncMock()),
    )
    session.state["confirmation_id_mapping"][CONFIRMATION_ID] = TOOL_CALL_ID
    session.state["pending_long_running_calls"][TOOL_CALL_ID] = {
        "name": "process_payment",
        "args": {"amount": 50.0, "recipient": "Hanako", "currency": "USD", "description": "Lunch"},
    }
    return receiver


def create_confirmation(response: dict[str, Any]) -> types.Content:
    return types.Content(
        role="user",
        parts=[
            types.Part(
                function_response=types.FunctionResponse(
                    id=CONFIRMATION_ID, name="adk_request_confirmation", response=response
                )
            )
        ],
    )


@pytest.mark.parametrize(("verdict", "approved"), VERDICTS)
async def test_approval_queue_approves_only_true(verdict: Any, approved: bool) -> None:
    """The waiting tool should see an approval only for the boolean True."""
    # given
    queue = ApprovalQueue()
    waiting_tool = asyncio.create_task(queue.wait_for_approval(TOOL_CALL_ID, timeout=1.0))
    await asyncio.sleep(0)

    # when
    queue.submit_approval(TOOL_CALL_ID, verdict)

    # then
    assert await waiting_tool == {"approved": approved}


@pytest.mark.parametrize("field", ["approved", "confirmed"])
@pytest.mark.parametrize(("verdict", "approved"), VERDICTS)
async def test_blocking_mode_approves_only_true(field: str, verdict: Any, approved: bool) -> None:
    """A confirmation message should approve a blocking tool only with the boolean True."""
    # given
    receiver = create_receiver()

    # when
    await receiver._handle_function_response(create_confirmation({field: verdict}))

    # then
    queue = receiver._session.state["approval_queue"]
    assert queue._approval_results[TOOL_CALL_ID] == {"approved": approved}


@pytest.mark.parametrize(("verdict", "approved"), VERDICTS)
async def test_legacy_mode_pays_only_for_true(verdict: Any, approved: bool) -> None:
    """Without an approval queue, the payment should run only for the boolean True."""
    # given
    receiver = create_receiver()
    del receiver._session.state["approval_queue"]

    # when
    await receiver._handle_function_response(create_confirmation({"confirmed": verdict}))

    # then
    sent: types.Content = receiver._live_request_queue.send_content.call_args.args[0]  # type: ignore[attr-defined]
    assert sent.parts is not None
    function_response = sent.parts[0].function_response
    assert function_response is not None
    assert function_response.response is not None
    assert function_response.response["success"] is approved


@pytest.mark.parametrize(("verdict", "approved"), VERDICTS)
async def test_approval_responded_message_approves_only_true(verdict: Any, approved: bool) -> None:
    """Parsing the client's message should not turn another value into an approval."""
    # given
    receiver = create_receiver()
    message = {
        "messages": [
            {
                "role": "user",
                "parts": [
                    {
                        "type": "tool-process_payment",
                        "toolCallId": TOOL_CALL_ID,
                        "state": "approval-responded",
                        "approval": {"id": CONFIRMATION_ID, "approved": verdict},
                    }
                ],
            }
        ]
    }

    # when
    _, content = process_chat_message_for_bidi(message)
    assert content is not None
    await receiver._handle_function_response(content)

    # then
    queue = receiver._session.state["approval_queue"]
    assert queue._approval_results[TOOL_CALL_ID] == {"approved": approved}
