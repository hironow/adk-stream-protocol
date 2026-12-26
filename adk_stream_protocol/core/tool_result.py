"""Rules for what a tool returned."""


def tool_error(output: object) -> str | None:
    """Return why the tool failed, or None when it worked."""
    if not isinstance(output, dict):
        return None
    failed = output.get("success") is False
    only_error = "error" in output and output.get("result") is None
    if failed or only_error:
        return str(output.get("error", "Unknown tool error"))
    return None
