"""
Unit tests for two calls of the same frontend tool that wait at the same time in BIDI mode.

ADK runs live tool calls concurrently, so each call must get the result with its own ID.
"""

import asyncio
from typing import Any

import pytest

from adk_stream_protocol.ags._internal import _REGISTRY, register_delegate
from adk_stream_protocol.ags.tools import change_bgm, get_location
from adk_stream_protocol.protocol.id_mapper import IDMapper
from adk_stream_protocol.protocol.message_types import process_chat_message_for_bidi
from adk_stream_protocol.tools.approval_queue import ApprovalQueue
from adk_stream_protocol.tools.frontend_tool_service import FrontendToolDelegate
from tests.utils.mocks import create_mock_session, create_mock_tool_context


SESSION_ID = "parallel-frontend-calls"


@pytest.fixture
def delegate() -> Any:
    frontend_delegate = FrontendToolDelegate()
    register_delegate(SESSION_ID, frontend_delegate)
    yield frontend_delegate
    _REGISTRY.pop(SESSION_ID, None)


def create_tool_context(session: Any, function_call_id: str) -> Any:
    return create_mock_tool_context(invocation_id=function_call_id, session=session)


async def let_tools_run() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_get_location_calls_get_their_own_results(delegate: FrontendToolDelegate) -> None:
    """Approving the first call should not make it wait for the result of the second."""
    # given
    queue = ApprovalQueue()
    session = create_mock_session(SESSION_ID, {"mode": "bidi", "approval_queue": queue})
    delegate.set_function_call_id("get_location", "call-a")
    delegate.set_function_call_id("get_location", "call-b")
    calls = [
        asyncio.create_task(get_location(create_tool_context(session, call_id)))
        for call_id in ("call-a", "call-b")
    ]
    await let_tools_run()

    # when
    queue.submit_approval("call-a", True)
    queue.submit_approval("call-b", True)
    await let_tools_run()
    delegate.resolve_tool_result("call-b", {"location": "B"})
    delegate.resolve_tool_result("call-a", {"location": "A"})

    # then
    async with asyncio.timeout(1):
        assert await asyncio.gather(*calls) == [{"location": "A"}, {"location": "B"}]


async def test_change_bgm_calls_get_their_own_results(delegate: FrontendToolDelegate) -> None:
    """Two track changes at the same time should each get their own result."""
    # given
    session = create_mock_session(SESSION_ID, {"mode": "bidi", "confirmation_delegate": object()})
    delegate.set_function_call_id("change_bgm", "call-a")
    delegate.set_function_call_id("change_bgm", "call-b")
    calls = [
        asyncio.create_task(change_bgm(track, create_tool_context(session, call_id)))
        for track, call_id in ((1, "call-a"), (2, "call-b"))
    ]
    await let_tools_run()

    # when
    delegate.resolve_tool_result("call-b", {"track": 2})
    delegate.resolve_tool_result("call-a", {"track": 1})

    # then
    async with asyncio.timeout(1):
        assert await asyncio.gather(*calls) == [{"track": 1}, {"track": 2}]


async def test_result_message_of_the_earlier_call_is_not_dropped() -> None:
    """A result should reach ADK after the same tool was called again."""
    # given
    mapper = IDMapper()
    mapper.register("get_location", "call-a")
    mapper.register("get_location", "call-b")
    part = {"type": "tool-result", "toolCallId": "call-a", "result": {"location": "A"}}

    # when
    _, content = process_chat_message_for_bidi(
        {"messages": [{"role": "user", "parts": [part]}]}, id_mapper=mapper
    )

    # then
    assert content is not None
    assert content.parts is not None
    function_response = content.parts[0].function_response
    assert function_response is not None
    assert (function_response.id, function_response.name) == ("call-a", "get_location")
