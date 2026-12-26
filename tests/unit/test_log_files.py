"""The log of a server goes away after 7 days, whatever the name of its file."""

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from loguru import logger

from adk_stream_protocol.logging_config import add_log_file, configure_logging


DAY = 24 * 60 * 60


@pytest.fixture(autouse=True)
def _own_sinks() -> Iterator[None]:
    configure_logging()
    yield
    configure_logging()


def written(path: Path, days_ago: float) -> Path:
    """A file with one line, written so many days ago."""
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"{days_ago} days old\n", encoding="utf-8")
    return aged(path, days_ago)


def aged(path: Path, days_ago: float) -> Path:
    moment = time.time() - days_ago * DAY
    os.utime(path, (moment, moment))
    return path


def names(folder: Path) -> set[str]:
    return {path.name for path in folder.iterdir()}


def test_start_deletes_the_outdated_logs_of_other_runs(tmp_path: Path) -> None:
    # given
    written(tmp_path / "server_20260101_000000.log", days_ago=30)
    written(tmp_path / "server_test.2026-01-01_00-00-00_000000.log", days_ago=8)

    # when
    path = add_log_file(tmp_path, "new")
    logger.info("started")

    # then
    assert path == tmp_path / "server_new.log"
    assert names(tmp_path) == {"server_new.log"}
    assert "started" in path.read_text(encoding="utf-8")


def test_start_keeps_every_other_file(tmp_path: Path) -> None:
    # given
    kept = {
        written(tmp_path / "server_recent.log", days_ago=6),
        written(tmp_path / "notes.log", days_ago=30),
        written(tmp_path / "server_notes.txt", days_ago=30),
        written(tmp_path / "server_folder.log" / "server_inside.log", days_ago=30),
    }
    aged(tmp_path / "server_folder.log", days_ago=30)

    # when
    add_log_file(tmp_path, "new")

    # then
    assert all(path.exists() for path in kept)


def test_start_keeps_a_link_to_an_old_file(tmp_path: Path) -> None:
    # given
    link = tmp_path / "server_latest.log"
    link.symlink_to(written(tmp_path / "notes.log", days_ago=30))

    # when
    add_log_file(tmp_path, "new")

    # then
    assert link.is_symlink()


def test_first_start_creates_the_folder(tmp_path: Path) -> None:
    assert add_log_file(tmp_path / "logs", "new").exists()


def test_log_with_the_same_name_is_cut_every_day(tmp_path: Path) -> None:
    # given
    path = written(tmp_path / "server_test.log", days_ago=2)

    # when
    add_log_file(tmp_path, "test")
    logger.info("started")

    # then
    assert "2 days old" not in path.read_text(encoding="utf-8")
    (old,) = names(tmp_path) - {"server_test.log"}
    assert (tmp_path / old).read_text(encoding="utf-8") == "2 days old\n"

    # when: the server starts again after a week
    aged(tmp_path / old, days_ago=7)
    add_log_file(tmp_path, "test")

    # then
    assert names(tmp_path) == {"server_test.log"}


def test_running_server_deletes_the_outdated_logs_when_it_cuts_its_own(tmp_path: Path) -> None:
    # given: a server that has been running since yesterday
    written(tmp_path / "server_test.log", days_ago=2)
    add_log_file(tmp_path, "test")
    written(tmp_path / "server_other.log", days_ago=8)

    # when
    logger.info("still running")

    # then
    assert "server_other.log" not in names(tmp_path)
