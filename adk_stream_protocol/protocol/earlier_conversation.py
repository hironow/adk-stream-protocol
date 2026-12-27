"""Carries the conversation that the page shows to a model that has not seen it."""

import json
from collections.abc import Iterator

from google.genai import types

from adk_stream_protocol.core.earlier_conversation import (
    Said,
    Shown,
    ToolUse,
    facts_for_the_model,
)

from .message_types import (
    ChatMessage,
    FilePart,
    TextPart,
    ToolUsePart,
    _extract_image_blobs_from_parts,
)


NEW_MESSAGE_MARK = "The new message of the user:"

_INTRODUCTION = (
    "The user already had this conversation with the assistant, that is, with you. Each line is "
    "one JSON object. Use it as context, and answer only the new message below it. Do not repeat "
    "a tool call of the conversation, unless the new message asks for it."
)


def first_message_of_chat(message: types.Content, earlier: list[ChatMessage]) -> types.Content:
    """Return the message of the user, after the files and the conversation above it."""
    files = [types.Part(inline_data=file) for file in earlier_files(earlier)]
    message = message_after_earlier(message, earlier)
    return types.Content(role=message.role, parts=[*files, *(message.parts or [])])


def earlier_files(earlier: list[ChatMessage]) -> list[types.Blob]:
    """Return the files that the page shows, in their order."""
    return [
        file for message in earlier for file in _extract_image_blobs_from_parts(message.parts or [])
    ]


def message_after_earlier(message: types.Content, earlier: list[ChatMessage]) -> types.Content:
    """Return the message of the user, with the conversation above it in the same text part.

    Each fact is a line of JSON: so no text of the conversation can pass for the new message.
    """
    facts = facts_for_the_model(list(_entries(earlier)))
    if not facts:
        return message
    lines = [json.dumps(fact, ensure_ascii=False) for fact in facts]
    parts = message.parts or []
    text = "".join(part.text for part in parts if part.text)
    prompt = "\n".join([_INTRODUCTION, *lines, NEW_MESSAGE_MARK, text])
    return types.Content(
        role="user", parts=[*(part for part in parts if not part.text), types.Part(text=prompt)]
    )


def _entries(messages: list[ChatMessage]) -> Iterator[Said | Shown | ToolUse]:
    for message in messages:
        content = message.content or []
        parts = [TextPart(text=content)] if isinstance(content, str) else content
        for part in [*parts, *(message.parts or [])]:
            if isinstance(part, TextPart):
                yield Said(part.speaker(message.role), part.text)
            elif isinstance(part, FilePart):
                yield Shown(message.role, part.filename)
            elif isinstance(part, ToolUsePart):
                yield ToolUse(part.tool_name, part.state, part.args, part.output, part.error_text)
