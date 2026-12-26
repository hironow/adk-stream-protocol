"""The setting LOG_CONVERSATION_CONTENT decides whether the log repeats a conversation."""

import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from loguru import logger

from adk_stream_protocol.logging_config import (
    add_log_file,
    configure_logging,
    content_for_log,
    error_for_log,
)


@pytest.fixture
def log_file(tmp_path: Path) -> Iterator[Path]:
    """The log file of a server that has just started."""
    configure_logging()
    path = add_log_file(tmp_path, "test")
    yield path
    configure_logging()


def pay(recipient: str) -> None:
    raise ValueError(f"no such person: {recipient}")


@pytest.mark.parametrize("setting", [None, "", "false", "1"])
def test_content_stays_out_of_the_log(setting: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)
    if setting is not None:
        monkeypatch.setenv("LOG_CONVERSATION_CONTENT", setting)

    # when / then
    assert content_for_log("Alice") == "<str, 5>"
    assert error_for_log(ValueError("Alice")) == "ValueError"


@pytest.mark.parametrize("setting", ["true", "True"])
def test_content_is_in_the_log_when_the_setting_asks_for_it(
    setting: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.setenv("LOG_CONVERSATION_CONTENT", setting)

    # when / then
    assert content_for_log({"to": "Alice"}) == "{'to': 'Alice'}"
    assert error_for_log(ValueError("Alice")) == "ValueError: Alice\n"


def report_as_a_library() -> None:
    library = logging.getLogger("some.library")
    try:
        pay("Alice")
    except ValueError as error:
        library.exception("Payment failed: %s", error)


def test_values_of_a_library_stay_out_of_the_log(
    log_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)

    # when
    report_as_a_library()

    # then
    text = log_file.read_text(encoding="utf-8")
    assert "ERROR" in text
    assert re.search(
        r"\[some\.library test_logged_content\.py:\d+\] Payment failed: %s\nValueError\n", text
    )
    assert "Alice" not in text


def test_values_of_a_library_are_in_the_log_when_the_setting_asks_for_them(
    log_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.setenv("LOG_CONVERSATION_CONTENT", "true")

    # when
    report_as_a_library()

    # then
    text = log_file.read_text(encoding="utf-8")
    assert "] Payment failed: no such person: Alice\nTraceback" in text


def test_text_that_a_library_put_together_itself_stays_out_of_the_log(
    log_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # given
    monkeypatch.delenv("LOG_CONVERSATION_CONTENT", raising=False)

    # when
    logging.getLogger("some.library").warning("Payment to Alice failed")

    # then
    assert log_file.read_text(encoding="utf-8").endswith("] <str, 23>\n")


def test_library_can_log_on_a_level_of_its_own(log_file: Path) -> None:
    # when
    logging.getLogger("some.library").log(35, "Slow")

    # then
    assert "] <str, 4>\n" in log_file.read_text(encoding="utf-8")


def test_library_is_logged_once_however_often_logging_is_configured(log_file: Path) -> None:
    # given
    configure_logging()
    add_log_file(log_file.parent, "test")

    # when
    logging.getLogger("some.library").warning("Slow")

    # then
    assert log_file.read_text(encoding="utf-8").count("[some.library ") == 1


def test_traceback_does_not_show_the_values_of_variables(
    log_file: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    # given
    configure_logging()
    add_log_file(log_file.parent, "test")
    recipient = "Alice"

    # when
    try:
        len(recipient) / 0  # type: ignore[operator]
    except ZeroDivisionError:
        logger.exception("Division failed")

    # then
    for text in (log_file.read_text(encoding="utf-8"), capfd.readouterr().err):
        assert "ZeroDivisionError" in text
        assert "'Alice'" not in text
