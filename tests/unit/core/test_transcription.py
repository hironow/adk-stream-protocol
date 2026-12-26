"""Unit tests for the text of speech that the live model sends in pieces and then as a whole."""

import pytest

from adk_stream_protocol.core.transcription import repeats_the_pieces


@pytest.mark.parametrize(
    ("text", "finished", "pieces", "repeats"),
    [
        pytest.param("東京の天気は", True, "東京の天気は", True, id="whole-text-at-the-end"),
        pytest.param("はい", False, "はい", False, id="same-word-said-twice"),
        pytest.param("？", True, "東京の天気は", False, id="last-piece"),
        pytest.param("東京の天気は", True, "", False, id="whole-text-without-pieces"),
    ],
)
def test_only_the_whole_text_at_the_end_repeats_the_pieces(
    text: str, finished: bool, pieces: str, repeats: bool
) -> None:
    assert repeats_the_pieces(text, finished=finished, pieces=pieces) is repeats
