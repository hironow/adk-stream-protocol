"""Which tracks the music tool can play."""

import pytest

from adk_stream_protocol.core.bgm import track_error


@pytest.mark.parametrize("track", [1, 2])
def test_the_page_has_two_tracks(track: int) -> None:
    assert track_error(track) is None


@pytest.mark.parametrize("track", [0, 3, -1])
def test_another_track_is_an_error_that_names_the_tracks(track: int) -> None:
    assert track_error(track) == f"There is no track {track}, only 1 and 2"
