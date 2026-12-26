"""Rules for what a tool returned."""


def tool_error(output: object) -> str | None:
    """Return why the tool failed, or None when it worked."""
    if not isinstance(output, dict):
        return None
    if "isError" in output:  # an MCP result, which explains a failure in its content
        if not output["isError"]:
            return None
        texts = [part["text"] for part in output["content"] if part["type"] == "text"]
        return "\n".join(texts) or "Unknown tool error"
    failed = output.get("success") is False
    only_error = "error" in output and output.get("result") is None
    if failed or only_error:
        return str(output.get("error", "Unknown tool error"))
    return None
