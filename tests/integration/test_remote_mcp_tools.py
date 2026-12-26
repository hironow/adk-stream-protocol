"""
Tools of a remote MCP server, with a scripted model, the real ADK runner and a local server.

The server speaks Streamable HTTP on a free port of this machine, so nothing leaves it.
"""

import asyncio
import socket
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import pytest
import uvicorn
from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from mcp.server.fastmcp import FastMCP
from sse_starlette.sse import AppStatus
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from adk_stream_protocol.ags.remote_mcp import remote_mcp_tools


class NoteServer:
    """An MCP server with one tool, which keeps the notes that it gets."""

    def __init__(self, token: str | None = None) -> None:
        self.notes: list[str] = []
        self.url = ""
        self._token = token

    def _guarded(self, app: ASGIApp) -> ASGIApp:
        """Refuse every request without the token, if the server has one."""

        async def guard(scope: Scope, receive: Receive, send: Send) -> None:
            expected = f"Bearer {self._token}"
            if (
                self._token
                and scope["type"] == "http"
                and Headers(scope=scope).get("authorization") != expected
            ):
                await Response(status_code=401)(scope, receive, send)
            else:
                await app(scope, receive, send)

        return guard

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[NoteServer]:
        mcp = FastMCP("notes")

        @mcp.tool()
        def save_note(text: str) -> str:
            self.notes.append(text)
            return f"saved: {text}"

        # Set for the whole process when an earlier server stops, and ends every new stream
        AppStatus.should_exit = False
        with socket.create_server(("127.0.0.1", 0)) as listener:
            self.url = f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
            server = uvicorn.Server(
                uvicorn.Config(
                    self._guarded(mcp.streamable_http_app()), log_level="warning", ws="none"
                )
            )
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                yield self
            finally:
                server.should_exit = True
                await serving


class NoteTakingLlm(BaseLlm):
    """Saves one note if it has the tool for it, and answers with text after that."""

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse]:
        answered = any(
            part.function_response
            for content in llm_request.contents
            for part in content.parts or []
        )
        if "mcp_save_note" in llm_request.tools_dict and not answered:
            call = types.FunctionCall(id="call-1", name="mcp_save_note", args={"text": "milk"})
            part = types.Part(function_call=call)
        else:
            part = types.Part(text="done")
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


@asynccontextmanager
async def agent_with(url: str, token: str | None = None) -> AsyncGenerator[InMemoryRunner]:
    agent = Agent(
        name="scripted",
        model=NoteTakingLlm(model="scripted"),
        tools=[*remote_mcp_tools(url, token)],
    )
    app = App(
        name="scripted", root_agent=agent, resumability_config=ResumabilityConfig(is_resumable=True)
    )
    runner = InMemoryRunner(app=app)
    await runner.session_service.create_session(
        app_name="scripted", user_id="user", session_id="session"
    )
    try:
        yield runner
    finally:
        await runner.close()


async def send(runner: InMemoryRunner, part: types.Part) -> list[Any]:
    message = types.Content(role="user", parts=[part])
    return [
        event
        async for event in runner.run_async(
            user_id="user", session_id="session", new_message=message
        )
    ]


def texts(events: list[Any]) -> list[str | None]:
    """The text of every part, and None for a part that is something else."""
    return [part.text for event in events if event.content for part in event.content.parts]


@pytest.mark.parametrize("url", [None, ""])
def test_no_server_is_used_without_a_url(url: str | None) -> None:
    """A server is an explicit choice."""
    assert remote_mcp_tools(url) == []


@pytest.mark.parametrize("token", [None, "secret"])
@pytest.mark.parametrize("approved", [True, False])
async def test_a_remote_tool_runs_only_after_the_user_approves(
    approved: bool, token: str | None
) -> None:
    """The server decides what its tools do, so the user decides about each call."""
    async with NoteServer(token).running() as server, agent_with(server.url, token) as runner:
        # given
        events = await send(runner, types.Part(text="Remember the milk"))
        [confirmation] = [
            call
            for event in events
            for call in event.get_function_calls()
            if call.name == "adk_request_confirmation"
        ]
        assert server.notes == []

        # when
        answer = types.FunctionResponse(
            id=confirmation.id, name=confirmation.name, response={"confirmed": approved}
        )
        events = await send(runner, types.Part(function_response=answer))

        # then
        assert server.notes == (["milk"] if approved else [])
        responses = [str(r.response) for event in events for r in event.get_function_responses()]
        assert any("saved: milk" in response for response in responses) is approved


@pytest.mark.parametrize("token", ["wrong", None])
async def test_the_agent_answers_when_the_server_refuses_it(token: str | None) -> None:
    """Without the right token the agent has no remote tools."""
    async with NoteServer("secret").running() as server, agent_with(server.url, token) as runner:
        events = await send(runner, types.Part(text="Remember the milk"))

    assert texts(events) == ["done"]
    assert server.notes == []


async def test_the_agent_answers_when_the_server_is_down() -> None:
    """A remote server that is down should not take the chat with it."""
    # given: a port that only the system may use, and that refuses at once
    url = "http://127.0.0.1:1/mcp"

    # when
    async with agent_with(url) as runner:
        events = await send(runner, types.Part(text="Remember the milk"))

    # then
    assert texts(events) == ["done"]
