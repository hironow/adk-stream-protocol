"""
Two get_location calls that ADK confirms in one SSE turn, with a scripted model.

The real ADK runner resumes the confirmed tools, so this also checks that ADK gives each
resumed tool the function_call.id that the frontend saw.
"""

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.runners import InMemoryRunner
from google.adk.tools import FunctionTool
from google.genai import types

from adk_stream_protocol import FrontendToolDelegate
from adk_stream_protocol.ags._internal import _REGISTRY, register_delegate
from adk_stream_protocol.ags.tools import get_location


CALL_IDS = ("call-a", "call-b")


class ScriptedLlm(BaseLlm):
    """Asks for the location twice, and answers with text once it has both results."""

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse]:
        parts = [part for content in llm_request.contents for part in content.parts or []]
        if any(part.function_response for part in parts):
            reply = [types.Part(text="done")]
        else:
            reply = [
                types.Part(
                    function_call=types.FunctionCall(id=call_id, name="get_location", args={})
                )
                for call_id in CALL_IDS
            ]
        yield LlmResponse(content=types.Content(role="model", parts=reply))


async def run(runner: InMemoryRunner, session_id: str, parts: list[types.Part]) -> list[Any]:
    message = types.Content(role="user", parts=parts)
    return [
        event
        async for event in runner.run_async(
            user_id="user", session_id=session_id, new_message=message
        )
    ]


@pytest.mark.parametrize("result_order", [CALL_IDS, CALL_IDS[::-1]])
async def test_each_confirmed_call_gets_its_own_result(result_order: tuple[str, ...]) -> None:
    """The results arrive with the approvals, before ADK runs the tools (Pattern A)."""
    # given
    agent = Agent(
        name="scripted",
        model=ScriptedLlm(model="scripted"),
        tools=[FunctionTool(get_location, require_confirmation=True)],
    )
    app = App(
        name="scripted", root_agent=agent, resumability_config=ResumabilityConfig(is_resumable=True)
    )
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(app_name="scripted", user_id="user")
    delegate = FrontendToolDelegate()
    register_delegate(session.id, delegate)
    events = await run(runner, session.id, [types.Part(text="Where am I?")])
    confirmations = [
        call
        for event in events
        for call in event.get_function_calls()
        if call.name == "adk_request_confirmation"
    ]
    for call_id in CALL_IDS:
        delegate.set_function_call_id("get_location", call_id)
    for call_id in result_order:
        delegate.resolve_tool_result(call_id, {"location": call_id})

    # when
    approvals = [
        types.Part(
            function_response=types.FunctionResponse(
                id=confirmation.id, name=confirmation.name, response={"confirmed": True}
            )
        )
        for confirmation in confirmations
    ]
    events = await run(runner, session.id, approvals)
    _REGISTRY.pop(session.id, None)

    # then
    assert len(confirmations) == len(CALL_IDS)
    results = {
        response.id: response.response
        for event in events
        for response in event.get_function_responses()
        if response.name == "get_location"
    }
    assert results == {call_id: {"location": call_id} for call_id in CALL_IDS}
