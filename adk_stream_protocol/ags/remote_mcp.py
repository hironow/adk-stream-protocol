"""Tools of a remote MCP server, reached over Streamable HTTP."""

from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset


def remote_mcp_tools(url: str | None) -> list[McpToolset]:
    """
    Offer the tools of the MCP server at `url`, or none without a URL.

    The server decides what its tools do and what they are called. So the user approves each
    call, and the names get the prefix "mcp_", so that none replaces a tool of this app.
    """
    if not url:
        return []
    return [
        McpToolset(
            connection_params=StreamableHTTPConnectionParams(url=url),
            tool_name_prefix="mcp",
            require_confirmation=True,
        )
    ]
