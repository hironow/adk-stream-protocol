"""Rules for a conversation that the page shows, but the model of this chat has not seen."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Said:
    """A text on the page."""

    speaker: str
    text: str


@dataclass(frozen=True)
class Shown:
    """A file on the page."""

    speaker: str
    filename: str


@dataclass(frozen=True)
class ToolUse:
    """A tool call on the page, with the state that the AI SDK gives it."""

    tool: str | None
    state: str
    arguments: object
    output: object = None
    error: str | None = None


def facts_for_the_model(earlier: list[Said | Shown | ToolUse]) -> list[dict[str, object]]:
    """Return what the model has to know about the conversation, in the order of the page."""
    return [_fact(entry) for entry in earlier if not _is_blank(entry)]


def _is_blank(entry: Said | Shown | ToolUse) -> bool:
    return isinstance(entry, Said) and not entry.text.strip()


def _fact(entry: Said | Shown | ToolUse) -> dict[str, object]:
    if isinstance(entry, Said):
        return {"from": entry.speaker, "text": entry.text}
    if isinstance(entry, Shown):
        return {"from": entry.speaker, "file": entry.filename}
    use = {"from": "assistant", "tool": entry.tool, "input": entry.arguments}
    if entry.state == "output-available":
        return {**use, "output": entry.output}
    return {**use, "error": entry.error or "No result of this tool reached the page."}
