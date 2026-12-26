"""Rule for how long the log of a server stays."""

_SECONDS_TO_KEEP = 7 * 24 * 60 * 60


def is_outdated(*, written_at: float, now: float) -> bool:
    """Whether the last line of a log is 7 days old, so that nobody needs the log any more."""
    return now - written_at >= _SECONDS_TO_KEEP
