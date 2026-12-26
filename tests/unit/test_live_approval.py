"""A remote tool gets its confirmation from the user in live mode, where ADK cannot ask."""

import asyncio
from typing import Any
from unittest.mock import Mock

import pytest
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_confirmation import ToolConfirmation

from adk_stream_protocol.ags import tools
from adk_stream_protocol.ags.tools import ask_about_remote_tool
from adk_stream_protocol.tools.approval_queue import ApprovalQueue


REMOTE_TOOL = BaseTool(name="mcp_save_note", description="")


def call_with(state: dict[str, Any]) -> Mock:
    """The context of one tool call."""
    return Mock(function_call_id="call-1", tool_confirmation=None, session=Mock(state=state))


async def ask(tool: BaseTool, context: Mock) -> dict[str, Any] | None:
    return await ask_about_remote_tool(tool, {"text": "milk"}, context)


@pytest.mark.parametrize("approved", [True, False])
async def test_the_verdict_of_the_user_becomes_the_confirmation(approved: bool) -> None:
    # given
    queue = ApprovalQueue()
    context = call_with({"approval_queue": queue})

    # when
    asking = asyncio.create_task(ask(REMOTE_TOOL, context))
    await asyncio.sleep(0)
    pending = queue.get_pending_requests()
    queue.submit_approval("call-1", approved)

    # then
    assert await asking is None
    assert context.tool_confirmation == ToolConfirmation(confirmed=approved)
    assert pending["call-1"]["tool_name"] == "mcp_save_note"


async def test_a_call_that_nobody_answers_fails_and_cannot_be_approved_later(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    monkeypatch.setattr(tools, "APPROVAL_TIMEOUT_SECONDS", 0.01)
    requests = {"confirm-1": "call-1", "confirm-2": "call-2"}
    context = call_with({"approval_queue": ApprovalQueue(), "confirmation_id_mapping": requests})

    # when
    result = await ask(REMOTE_TOOL, context)

    # then
    assert result == {"error": "Approval request timed out"}
    assert context.tool_confirmation is None
    assert requests == {"confirm-2": "call-2"}


async def test_a_tool_of_this_app_does_not_ask_here() -> None:
    context = call_with({"approval_queue": ApprovalQueue()})
    tool = BaseTool(name="get_weather", description="")

    assert await asyncio.wait_for(ask(tool, context), timeout=1) is None
    assert context.tool_confirmation is None


async def test_a_call_that_cannot_ask_the_user_stays_unconfirmed() -> None:
    """ADK does not run a tool without its confirmation, as in `adk web`, which has no queue."""
    context = call_with({})

    assert await ask(REMOTE_TOOL, context) is None
    assert context.tool_confirmation is None
