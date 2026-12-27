"""Unit tests for the rule that says which server may get a bearer token."""

import pytest

from adk_stream_protocol.core.bearer_auth import bearer_error


@pytest.mark.parametrize(
    ("scheme", "host"),
    [
        ("https", "mcp.example.com"),
        ("https", "localhost"),
        ("http", "localhost"),
        ("http", "127.0.0.1"),
        ("http", "::1"),
    ],
)
def test_the_token_goes_over_https_or_stays_on_this_machine(scheme: str, host: str) -> None:
    assert bearer_error("secret", scheme, host) is None


@pytest.mark.parametrize(
    ("scheme", "host"),
    [("http", "mcp.example.com"), ("http", "localhost.example.com"), ("", None), ("http", None)],
)
def test_the_token_never_crosses_the_network_in_the_clear(scheme: str, host: str | None) -> None:
    assert bearer_error("secret", scheme, host) == (
        "A bearer token needs an https URL, or a server on this machine"
    )


def test_a_header_carries_every_visible_ascii_character() -> None:
    assert bearer_error("!Az09~", "https", "mcp.example.com") is None


@pytest.mark.parametrize("token", ["sec\nret", "sec ret", "sécret", "sec\x7fret"])
def test_a_token_that_no_header_can_carry_is_refused_without_showing_it(token: str) -> None:
    assert bearer_error(token, "https", "mcp.example.com") == (
        "The bearer token has a character that a header cannot carry"
    )
