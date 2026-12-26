"""Unit tests for the rule that says how long a log file stays."""

import pytest

from adk_stream_protocol.core.log_retention import is_outdated


DAY = 24 * 60 * 60


@pytest.mark.parametrize(
    ("age", "outdated"),
    [(0, False), (7 * DAY - 1, False), (7 * DAY, True), (30 * DAY, True)],
)
def test_log_is_outdated_7_days_after_its_last_line(age: float, outdated: bool) -> None:
    assert is_outdated(written_at=1000.0, now=1000.0 + age) is outdated
