"""Rule for the servers that may get a bearer token."""


def bearer_error(token: str, scheme: str, host: str | None) -> str | None:
    """Return why the token must not go to the server, or None when it may.

    The HTTP library would show a token that no header can carry in its error. This text does not.
    """
    if not all("!" <= character <= "~" for character in token):
        return "The bearer token has a character that a header cannot carry"
    if scheme != "https" and host not in {"localhost", "127.0.0.1", "::1"}:
        return "A bearer token needs an https URL, or a server on this machine"
    return None
