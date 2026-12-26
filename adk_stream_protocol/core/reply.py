"""Rules for the message that a reply of the backend belongs to."""


def continued_message_id(role: str, message_id: str | None) -> str | None:
    """Return the ID of the message that the reply continues, or None for a message of its own.

    `role` and `message_id` belong to the last message of the request. The AI SDK sends the
    answer to an approval inside the message of the model, and expects its ID back
    (`getResponseUIMessageId` in the package `ai`).
    """
    return message_id if role == "assistant" else None
