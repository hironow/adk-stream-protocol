"""Rules for the background music."""


def track_error(track: int) -> str | None:
    """Say why the page cannot play the track, or None when it can."""
    return None if track in (1, 2) else f"There is no track {track}, only 1 and 2"
