"""Unit tests for the rule that tells the last turn of a live answer from the ones before it."""

import pytest
from google.genai import types

from adk_stream_protocol.core.live_turn import is_answer_complete


Status = types.InteractionStatus


@pytest.mark.parametrize(
    ("turn_complete", "interaction_status", "complete"),
    [
        (True, None, True),
        (True, Status.INTERACTION_STATUS_UNSPECIFIED, True),
        (True, Status.IDLE, True),
        (True, Status.IN_PROGRESS, False),
        (False, None, False),
        (False, Status.IDLE, False),
        (None, None, False),
    ],
)
def test_answer_is_complete_after_the_turn_in_which_the_model_has_nothing_left_to_do(
    turn_complete: bool | None, interaction_status: str | None, complete: bool
) -> None:
    assert (
        is_answer_complete(turn_complete=turn_complete, interaction_status=interaction_status)
        is complete
    )
