"""Tools of a remote MCP server, reached over Streamable HTTP."""

import re
from urllib.parse import urlsplit

from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset


# No tool of this app has a name that starts like this
REMOTE_TOOL_PREFIX = "mcp_"

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def bearer_headers(url: str, token: str | None) -> dict[str, str] | None:
    """
    Return the headers that carry the token to `url`, or None without a token.

    Raises:
        ValueError: If others could read the token on its way, or if no header can carry it.
            The HTTP library would show such a token in its error, so this one does not.
    """
    token = (token or "").strip()
    if not token:
        return None
    if not re.fullmatch(r"[!-~]+", token):
        raise ValueError("The bearer token has a character that a header cannot carry")
    target = urlsplit(url)
    if target.scheme != "https" and target.hostname not in _LOOPBACK_HOSTS:
        raise ValueError("A bearer token needs an https URL, or a server on this machine")
    return {"Authorization": f"Bearer {token}"}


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
        McpToolset(
            connection_params=StreamableHTTPConnectionParams(
                url=url, headers=bearer_headers(url, token)
            ),
            tool_name_prefix=REMOTE_TOOL_PREFIX.removesuffix("_"),  # ADK adds the "_"
            require_confirmation=True,
        )
    ]
