"""A remote MCP server for tests. It uses a free port of this machine, so nothing leaves it."""

import asyncio
import socket
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import uvicorn
from mcp.server.fastmcp import FastMCP
from sse_starlette.sse import AppStatus
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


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
