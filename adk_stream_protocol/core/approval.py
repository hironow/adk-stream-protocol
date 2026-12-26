"""Rules for tools that run only after the user approves them."""

from enum import Enum, auto
from typing import Any


class ApprovalStep(Enum):
    """What the sender does with one event of the stream."""

    SEND = auto()
    ANNOUNCE = auto()  # remember the call, then send the event
    ASK = auto()  # send the event, then ask the user for approval
    WITHHOLD = auto()  # the tool has no result until the user decides


def is_approved(verdict: object) -> bool:
    """The verdict is unchecked JSON from the client, where "denied" and 1 are truthy."""
    return verdict is True


def holds_approval_and_result(*, tool_name: str | None, state: str | None, verdict: object) -> bool:
    """Whether the page ran the approved tool itself, and sends its result with the approval.

    The AI SDK keeps one state per call, so the result takes the place of "approval-responded".
    """
    return tool_name == "get_location" and state == "output-available" and is_approved(verdict)


def approval_step(  # noqa: PLR0913 - every value the rule reads
    *,
    event_type: str | None,
    tool_call_id: str | None,
    tool_name: str | None,
    approval_tools: frozenset[str],
    remote_tool_prefix: str,
    announced_calls: frozenset[str],
    undecided_calls: frozenset[str],
) -> ApprovalStep:
    """Decide what one event means for the approval of its tool call."""
    if not tool_call_id:
        return ApprovalStep.SEND
    is_remote = (tool_name or "").startswith(remote_tool_prefix)
    if event_type == "tool-input-start" and (tool_name in approval_tools or is_remote):
        return ApprovalStep.ANNOUNCE
    if event_type == "tool-input-available" and tool_call_id in announced_calls:
        return ApprovalStep.ASK
    if event_type == "tool-output-available" and tool_call_id in undecided_calls:
        return ApprovalStep.WITHHOLD
    return ApprovalStep.SEND


def rejection_result(tool_name: str) -> dict[str, Any]:
    """Return what the model gets when the user denies the tool."""
    if tool_name == "process_payment":
        return {"success": False, "error": "Payment rejected by user", "transaction_id": None}
    if tool_name == "get_location":
        return {"success": False, "error": "Location access rejected by user"}
    return {"success": False, "error": f"{tool_name} rejected by user"}
