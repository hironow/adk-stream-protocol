"""Rules for what the log tells about a conversation without repeating it."""


def describe_content(content: object) -> str:
    """Return the type and the length of something that a person said or a tool returned."""
    if content is None or isinstance(content, bool):
        return str(content)
    kind = type(content).__name__
    if isinstance(content, str | bytes | dict | list):
        return f"<{kind}, {len(content)}>"
    return f"<{kind}>"


def describe_error(error: BaseException) -> str:
    """Return what failed and where. The text of an error can repeat the content, so it is left out."""
    seen: list[BaseException] = []
    cause: BaseException | None = error
    while cause is not None and not any(cause is known for known in seen):
        seen.append(cause)
        cause = cause.__cause__
    return "\ncaused by ".join(_describe_one(known) for known in seen)


def _describe_one(error: BaseException) -> str:
    codes = {name: getattr(error, name, None) for name in ("code", "status")}
    lines = [
        " ".join(
            [
                type(error).__name__,
                *(f"{name}={code}" for name, code in codes.items() if _is_code(code)),
            ]
        )
    ]
    trace = error.__traceback__
    while trace is not None:
        place = trace.tb_frame.f_code
        lines.append(f"  {place.co_filename}:{trace.tb_lineno} {place.co_name}")
        trace = trace.tb_next
    return "\n".join(lines)


def _is_code(value: object) -> bool:
    """A number or a constant such as RESOURCE_EXHAUSTED, and never a text."""
    if isinstance(value, str):
        return value.isidentifier() and value.isupper()
    return isinstance(value, int)
