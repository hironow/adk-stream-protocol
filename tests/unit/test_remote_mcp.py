"""Unit tests for the headers that a remote MCP server gets."""

import pytest

from adk_stream_protocol.ags.remote_mcp import bearer_headers


@pytest.mark.parametrize("token", [None, "", " \n"])
def test_no_token_means_no_headers(token: str | None) -> None:
    assert bearer_headers("http://mcp.example.com/mcp", token) is None


@pytest.mark.parametrize(
    "url",
    [
        "https://mcp.example.com/mcp",
        "HTTPS://mcp.example.com/mcp",
        "http://localhost:3001/mcp",
        "http://127.0.0.1:3001/mcp",
        "http://[::1]:3001/mcp",
    ],
)
def test_the_token_goes_over_https_or_stays_on_this_machine(url: str) -> None:
    assert bearer_headers(url, "secret\n") == {"Authorization": "Bearer secret"}


@pytest.mark.parametrize(
    "url", ["http://mcp.example.com/mcp", "http://localhost.example.com/mcp", "localhost:3001/mcp"]
)
def test_the_token_never_crosses_the_network_in_the_clear(url: str) -> None:
    with pytest.raises(ValueError, match="https"):
        bearer_headers(url, "secret")


@pytest.mark.parametrize("token", ["sec\nret", "sec ret", "sécret", "sec\x7fret"])
def test_a_token_that_no_header_can_carry_is_refused_without_showing_it(token: str) -> None:
    with pytest.raises(ValueError, match="character") as error:
        bearer_headers("https://mcp.example.com/mcp", token)
    assert token not in str(error.value)
