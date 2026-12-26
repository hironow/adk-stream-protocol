"""Rules for the turns in which a live model answers."""


def is_answer_complete(*, turn_complete: bool | None, interaction_status: str | None) -> bool:
    """A model that answers in several turns says IN_PROGRESS after each one but the last."""
    return turn_complete is True and interaction_status != "IN_PROGRESS"
