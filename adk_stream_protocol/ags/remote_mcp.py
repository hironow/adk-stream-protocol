"""Tools of a remote MCP server, reached over Streamable HTTP."""

from urllib.parse import urlsplit

from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.genai import types

from adk_stream_protocol.core.bearer_auth import bearer_error


# No tool of this app has a name that starts like this
REMOTE_TOOL_PREFIX = "mcp_"


def bearer_headers(url: str, token: str | None) -> dict[str, str] | None:
    """
    Return the headers that carry the token to `url`, or None without a token.

    Raises:
        ValueError: If the token must not go to this server.
    """
    token = (token or "").strip()
    if not token:
        return None
    target = urlsplit(url)
    if error := bearer_error(token, target.scheme, target.hostname):
        raise ValueError(error)
    return {"Authorization": f"Bearer {token}"}


class _BlockingMcpToolset(McpToolset):
    """Remote tools whose results a live model waits for, as for the tools of this app."""

    async def get_tools(self, readonly_context: ReadonlyContext | None = None) -> list[BaseTool]:
        tools = await super().get_tools(readonly_context)
        for tool in tools:
            tool.behavior = types.Behavior.BLOCKING
        return tools


def remote_mcp_tools(url: str | None, token: str | None = None) -> list[McpToolset]:
    """
    Offer the tools of the MCP server at `url`, or none without a URL.

    A server that needs authentication gets `token` as a bearer token.

    The server decides what its tools do and what they are called. So the user approves each
    call, and the names get the prefix "mcp_", so that none replaces a tool of this app.
    """
    if not url:
        return []
    return [
        _BlockingMcpToolset(
            connection_params=StreamableHTTPConnectionParams(
                url=url, headers=bearer_headers(url, token)
            ),
            tool_name_prefix=REMOTE_TOOL_PREFIX.removesuffix("_"),  # ADK adds the "_"
            require_confirmation=True,
        )
    ]
