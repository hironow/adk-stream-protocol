"""Unit tests for the rule that tells a failed tool from one that worked."""

import pytest

from adk_stream_protocol.core.tool_result import tool_error


@pytest.mark.parametrize(
    ("output", "error"),
    [
        ({"success": False, "error": "no funds"}, "no funds"),
        ({"success": False, "error": "no funds", "result": 1}, "no funds"),
        ({"success": False}, "Unknown tool error"),
        ({"error": "not found"}, "not found"),
        ({"error": "not found", "result": None}, "not found"),
        ({"error": {"code": 404}}, "{'code': 404}"),
        ({"isError": True, "content": [{"type": "text", "text": "disk full"}]}, "disk full"),
        (
            {
                "isError": True,
                "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}],
            },
            "a\nb",
        ),
        ({"isError": True, "content": [{"type": "image", "data": ""}]}, "Unknown tool error"),
        ({"isError": True, "content": []}, "Unknown tool error"),
    ],
)
def test_a_failed_tool_has_an_error(output: object, error: str) -> None:
    assert tool_error(output) == error


@pytest.mark.parametrize(
    "output",
    [
        {"success": True},
        {"success": True, "result": "sunny"},
        {"result": "sunny"},
        {"result": "sunny", "error": "stale cache"},
        {"isError": False, "content": [{"type": "text", "text": "saved"}]},
        {"isError": False, "content": [], "success": False, "error": "a field of the server"},
        {},
        None,
        "error",
        ["error"],
    ],
)
def test_a_tool_that_worked_has_no_error(output: object) -> None:
    assert tool_error(output) is None
