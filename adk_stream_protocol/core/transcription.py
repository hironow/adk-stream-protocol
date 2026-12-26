"""Rules for the text of speech."""


def repeats_the_pieces(text: str, *, finished: bool, pieces: str) -> bool:
    """A live model sends speech in pieces, and at the end the whole text once more."""
    return finished and text == pieces
