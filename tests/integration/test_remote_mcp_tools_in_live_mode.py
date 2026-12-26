"""Tools of a remote MCP server in BIDI mode: the server app, the fake live model, a local server."""

import asyncio
import contextlib
import json
import os
import socket
import subprocess
import sys
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
import websockets
from google.adk.models import LlmRequest

import server
from adk_stream_protocol.ags.remote_mcp import remote_mcp_tools
from fake.gemini import FakeGemini
from tests.utils.note_server import NoteServer


LIVE_MODELS = ["gemini-live-1", "gemini-2.5-flash-native-audio-preview-12-2025"]
Event = dict[str, Any]


class Chat:
    """The browser's side of one conversation."""

    def __init__(self, websocket: websockets.ClientConnection) -> None:
        self._websocket = websocket

    async def say(self, text: str) -> None:
        await self._send({"role": "user", "parts": [{"type": "text", "text": text}]})

    async def answer(self, request: Event, approved: bool) -> None:
        approval = {"id": request["approvalId"], "approved": approved}
        part = {
            "type": "tool-adk_request_confirmation",
            "toolCallId": request["approvalId"],
            "toolName": "adk_request_confirmation",
            "state": "approval-responded",
            "approval": approval,
        }
        await self._send({"role": "user", "parts": [part]})

    async def events_until(self, event_type: str) -> list[Event]:
        events: list[Event] = []
        async with asyncio.timeout(10):
            while not events or events[-1]["type"] != event_type:
                message = str(await self._websocket.recv())
                events.append(json.loads(message.removeprefix("data: ")))
        return events

    async def _send(self, message: Event) -> None:
        await self._websocket.send(json.dumps({"type": "message", "messages": [message]}))


@contextlib.asynccontextmanager
async def chat() -> AsyncGenerator[Chat]:
    """Talk to the server app over a real connection."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        app = uvicorn.Server(uvicorn.Config(server.app, log_level="warning"))
        serving = asyncio.create_task(app.serve(sockets=[listener]))
        try:
            url = f"ws://127.0.0.1:{listener.getsockname()[1]}/live"
            async with websockets.connect(url) as websocket:
                yield Chat(websocket)
        finally:
            app.should_exit = True
            await serving


@pytest.fixture(params=LIVE_MODELS)
def live_model(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(server.bidi_agent, "model", FakeGemini(model=request.param))
    return request.param


def offer_tools_of(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    tools = [*server.bidi_agent.tools, *remote_mcp_tools(url)]
    monkeypatch.setattr(server.bidi_agent, "tools", tools)


@pytest.mark.usefixtures("live_model")
@pytest.mark.parametrize("approved", [True, False])
async def test_a_remote_tool_runs_only_after_the_user_approves(
    approved: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with NoteServer().running() as notes:
        offer_tools_of(notes.url, monkeypatch)
        async with chat() as browser:
            # given
            await browser.say('mcp_save_note {"text": "milk"}')
            [*_, request] = await browser.events_until("tool-approval-request")
            assert notes.notes == []

            # when
            await browser.answer(request, approved)
            events = await browser.events_until("finish")

    # then
    [result] = [event for event in events if event["type"].startswith("tool-output-")]
    assert result["toolCallId"] == request["toolCallId"]
    if approved:
        assert notes.notes == ["milk"]
        assert result["type"] == "tool-output-available"
        assert "saved: milk" in str(result["output"])
    else:
        assert notes.notes == []
        assert result["type"] == "tool-output-error"
        assert "rejected" in result["errorText"]


async def test_two_remote_calls_get_one_answer_each(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.bidi_agent, "model", FakeGemini(model="gemini-live-1"))
    async with NoteServer().running() as notes:
        offer_tools_of(notes.url, monkeypatch)
        async with chat() as browser:
            # when
            await browser.say('mcp_save_note {"text": "milk"} mcp_save_note {"text": "eggs"}')
            for approved in (False, True):
                [*_, request] = await browser.events_until("tool-approval-request")
                await browser.answer(request, approved)
            await browser.events_until("finish")

    # then
    assert notes.notes == ["eggs"]


async def test_the_live_model_waits_for_the_result_of_a_remote_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    requests: list[LlmRequest] = []
    connect = FakeGemini.connect

    def recorded_connect(model: FakeGemini, llm_request: LlmRequest) -> Any:
        requests.append(llm_request)
        return connect(model, llm_request)

    monkeypatch.setattr(FakeGemini, "connect", recorded_connect)

    # when
    async with NoteServer().running() as notes:
        offer_tools_of(notes.url, monkeypatch)
        async with chat() as browser:
            await browser.say("こんにちは")
            await browser.events_until("finish")

    # then
    (request,) = requests
    behaviors = {
        declaration.name: declaration.behavior
        for tool in request.config.tools or []
        for declaration in getattr(tool, "function_declarations", None) or []
    }
    assert behaviors["mcp_save_note"] == "BLOCKING"


@pytest.mark.usefixtures("live_model")
async def test_the_chat_goes_on_when_the_remote_server_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given: a port that only the system may use, and that refuses at once
    offer_tools_of("http://127.0.0.1:1/mcp", monkeypatch)

    # when
    async with chat() as browser:
        await browser.say("こんにちは")
        events = await browser.events_until("finish")

    # then
    assert "偽モデルの応答です。" in "".join(event.get("delta", "") for event in events)


@pytest.mark.usefixtures("live_model")
async def test_a_call_of_a_tool_that_is_gone_ends_after_the_answer_of_the_user() -> None:
    """The browser asks about each remote name, so the call has to wait for the user as well."""
    async with chat() as browser:
        # given
        await browser.say('mcp_save_note {"text": "milk"}')
        [*_, request] = await browser.events_until("tool-approval-request")

        # when
        await browser.answer(request, approved=True)
        events = await browser.events_until("finish")

    # then
    [result] = [event for event in events if event["type"].startswith("tool-output-")]
    assert result["type"] == "tool-output-error"
    assert "mcp_save_note" in result["errorText"]


@pytest.mark.usefixtures("live_model")
async def test_a_remote_tool_does_not_run_when_nothing_asks_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADK refuses a tool without its confirmation, so a missing callback cannot let one through."""
    monkeypatch.setattr(server.bidi_agent, "before_tool_callback", None)
    async with NoteServer().running() as notes:
        offer_tools_of(notes.url, monkeypatch)
        async with chat() as browser:
            await browser.say('mcp_save_note {"text": "milk"}')
            events = await browser.events_until("finish")

    # The fake model repeats the result of a tool, which the browser itself does not get
    assert "requires confirmation" in "".join(event.get("delta", "") for event in events)
    assert notes.notes == []


def test_a_server_in_the_settings_serves_both_modes(tmp_path: Path) -> None:
    """The settings are read when the agents are made, so this needs a process of its own."""
    program = (
        "from adk_stream_protocol.ags.runner import bidi_agent, sse_agent\n"
        "print(*(agent.tools[-1].connection_params.url for agent in (sse_agent, bidi_agent)))"
    )
    url = "http://127.0.0.1:1/mcp"

    completed = subprocess.run(  # noqa: S603
        [sys.executable, "-c", program],
        cwd=tmp_path,
        env={
            "PATH": os.environ["PATH"],
            "PYTHONPATH": str(Path(__file__).parents[2]),
            "ADK_MODEL_PROVIDER": "fake",
            "MCP_SERVER_URL": url,
        },
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout.split() == [url, url]
