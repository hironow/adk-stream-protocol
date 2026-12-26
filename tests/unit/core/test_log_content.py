"""Unit tests for the rules that keep content out of the log."""

import pytest

from adk_stream_protocol.core.log_content import describe_content, describe_error


@pytest.mark.parametrize(
    ("content", "description"),
    [
        ("現在地はどこ？", "<str, 7>"),
        ("", "<str, 0>"),
        (b"\x89PNG", "<bytes, 4>"),
        ({"latitude": 35.0, "longitude": 139.0}, "<dict, 2>"),
        ([1, 2, 3], "<list, 3>"),
        (35.125, "<float>"),
        (None, "None"),
        (True, "True"),
        (False, "False"),
    ],
)
def test_content_becomes_its_type_and_length(content: object, description: str) -> None:
    assert describe_content(content) == description


class ApiError(Exception):
    """An error as the Google client raises it."""

    def __init__(self, code: object, status: object) -> None:
        super().__init__("Alice")
        self.code = code
        self.status = status


@pytest.mark.parametrize(
    ("error", "description"),
    [
        (ValueError("Alice"), "ValueError"),
        (ApiError(429, "RESOURCE_EXHAUSTED"), "ApiError code=429 status=RESOURCE_EXHAUSTED"),
        (ApiError(None, 503), "ApiError status=503"),
        (ApiError("Alice", "NOT FOR ALICE"), "ApiError"),
    ],
)
def test_error_becomes_its_type_and_its_codes(error: Exception, description: str) -> None:
    assert describe_error(error) == description


def pay() -> None:
    raise ValueError("Alice")


def test_error_tells_every_line_that_it_passed() -> None:
    # given
    with pytest.raises(ValueError) as caught:
        pay()

    # when
    first, *lines = describe_error(caught.value).splitlines()

    # then
    assert first == "ValueError"
    assert [line.split()[-1] for line in lines] == [
        "test_error_tells_every_line_that_it_passed",
        "pay",
    ]
    assert lines[-1].startswith(f"  {__file__}:{pay.__code__.co_firstlineno + 1} ")


def test_error_names_its_causes() -> None:
    # given
    error = RuntimeError("Alice")
    error.__cause__ = TimeoutError("Alice")

    # when / then
    assert describe_error(error) == "RuntimeError\ncaused by TimeoutError"


def test_error_that_is_its_own_cause_is_named_once() -> None:
    # given
    error = RuntimeError("Alice")
    error.__cause__ = error

    # when / then
    assert describe_error(error) == "RuntimeError"
