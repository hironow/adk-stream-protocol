"""Unit tests for the approval rules: which calls wait, which verdict approves, what a denial returns."""

from typing import Any

import pytest

from adk_stream_protocol.core.approval import (
    ApprovalStep,
    approval_step,
    holds_approval_and_result,
    is_approved,
    rejection_result,
)


PAYMENT_CALL = "call-payment"
OTHER_CALL = "call-other"


def step(
    event_type: str | None,
    tool_call_id: str | None = PAYMENT_CALL,
    tool_name: str | None = "process_payment",
    announced_calls: frozenset[str] = frozenset(),
    undecided_calls: frozenset[str] = frozenset(),
) -> ApprovalStep:
    return approval_step(
        event_type=event_type,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        approval_tools=frozenset({"process_payment"}),
        remote_tool_prefix="mcp_",
        announced_calls=announced_calls,
        undecided_calls=undecided_calls,
    )


@pytest.mark.parametrize(
    ("verdict", "approved"),
    [
        (True, True),
        (False, False),
        (None, False),
        ("true", False),
        (1, False),
        ({"approved": True}, False),
    ],
)
def test_only_the_boolean_true_approves(verdict: Any, approved: bool) -> None:
    assert is_approved(verdict) is approved


def test_start_of_an_approval_tool_is_announced() -> None:
    assert step("tool-input-start") is ApprovalStep.ANNOUNCE


def test_start_of_a_remote_tool_is_announced() -> None:
    """The server decides what its tools do, so the user approves each of them."""
    assert step("tool-input-start", tool_name="mcp_save_note") is ApprovalStep.ANNOUNCE


@pytest.mark.parametrize("tool_name", ["get_weather", "get_mcp_status", None])
def test_start_of_another_tool_is_only_sent(tool_name: str | None) -> None:
    assert step("tool-input-start", tool_name=tool_name) is ApprovalStep.SEND


@pytest.mark.parametrize("tool_call_id", [None, ""])
def test_start_without_a_call_id_is_only_sent(tool_call_id: str | None) -> None:
    assert step("tool-input-start", tool_call_id=tool_call_id) is ApprovalStep.SEND


def test_input_of_an_announced_call_asks_for_approval() -> None:
    result = step("tool-input-available", announced_calls=frozenset({PAYMENT_CALL}))
    assert result is ApprovalStep.ASK


def test_input_of_a_call_that_was_not_announced_is_only_sent() -> None:
    result = step("tool-input-available", announced_calls=frozenset({OTHER_CALL}))
    assert result is ApprovalStep.SEND


def test_output_of_an_undecided_call_is_withheld() -> None:
    result = step("tool-output-available", undecided_calls=frozenset({PAYMENT_CALL}))
    assert result is ApprovalStep.WITHHOLD


def test_output_of_a_decided_call_is_sent() -> None:
    result = step("tool-output-available", undecided_calls=frozenset({OTHER_CALL}))
    assert result is ApprovalStep.SEND


@pytest.mark.parametrize("event_type", ["text-delta", "finish", None])
def test_other_events_are_sent_even_for_a_waiting_call(event_type: str | None) -> None:
    waiting = frozenset({PAYMENT_CALL})
    result = step(event_type, announced_calls=waiting, undecided_calls=waiting)
    assert result is ApprovalStep.SEND


@pytest.mark.parametrize(
    ("tool_name", "expected"),
    [
        (
            "process_payment",
            {"success": False, "error": "Payment rejected by user", "transaction_id": None},
        ),
        ("get_location", {"success": False, "error": "Location access rejected by user"}),
        ("change_bgm", {"success": False, "error": "change_bgm rejected by user"}),
    ],
)
def test_denied_tool_returns_a_failure(tool_name: str, expected: dict[str, Any]) -> None:
    assert rejection_result(tool_name) == expected


@pytest.mark.parametrize(
    ("tool_name", "state", "verdict", "expected"),
    [
        ("get_location", "output-available", True, True),
        ("get_location", "output-available", None, False),
        ("get_location", "approval-responded", True, False),
        ("process_payment", "output-available", True, False),
        (None, "output-available", True, False),
    ],
)
def test_only_an_approved_browser_tool_brings_its_result_with_the_approval(
    tool_name: str | None, state: str, verdict: Any, expected: bool
) -> None:
    assert holds_approval_and_result(tool_name=tool_name, state=state, verdict=verdict) is expected
