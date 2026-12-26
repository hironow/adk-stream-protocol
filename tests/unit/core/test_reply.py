import pytest

from adk_stream_protocol.core.reply import continued_message_id


@pytest.mark.parametrize(
    ("role", "message_id", "expected"),
    [
        ("assistant", "m1", "m1"),  # the page sent an approval in the message of the model
        ("assistant", None, None),
        ("user", "m1", None),
        ("tool", "m1", None),
    ],
)
def test_a_reply_continues_only_a_message_of_the_model(
    role: str, message_id: str | None, expected: str | None
) -> None:
    assert continued_message_id(role, message_id) == expected
