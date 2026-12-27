import pytest

from adk_stream_protocol.core.earlier_conversation import (
    Said,
    Shown,
    ToolUse,
    facts_for_the_model,
)


def test_the_model_learns_who_said_what_in_the_order_of_the_page() -> None:
    earlier: list[Said | Shown | ToolUse] = [
        Said("user", "I am Hanako"),
        Said("assistant", "Hello"),
        Shown("user", "cat.png"),
    ]

    assert facts_for_the_model(earlier) == [
        {"from": "user", "text": "I am Hanako"},
        {"from": "assistant", "text": "Hello"},
        {"from": "user", "file": "cat.png"},
    ]


@pytest.mark.parametrize("text", ["", " \n"])
def test_blank_text_is_no_fact(text: str) -> None:
    assert facts_for_the_model([Said("user", text)]) == []


@pytest.mark.parametrize(
    ("state", "output", "error", "outcome"),
    [
        ("output-available", {"celsius": 20}, None, {"output": {"celsius": 20}}),
        ("output-available", None, None, {"output": None}),
        ("output-error", None, "No service", {"error": "No service"}),
        ("approval-requested", None, None, {"error": "No result of this tool reached the page."}),
    ],
)
def test_the_model_learns_how_a_tool_call_ended(
    state: str, output: object, error: str | None, outcome: dict[str, object]
) -> None:
    use = ToolUse("get_weather", state, {"location": "Tokyo"}, output, error)

    assert facts_for_the_model([use]) == [
        {"from": "assistant", "tool": "get_weather", "input": {"location": "Tokyo"}, **outcome}
    ]
