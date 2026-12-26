"""Gives these tests a server: their own one with the fake Gemini, or the one that is running."""

import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(scope="session", autouse=True)
def backend(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Start a server with the fake Gemini on a free port, unless E2E_SERVER=running.

    It runs in an empty folder and with no other settings, so .env.local cannot give it a paid key.
    """
    if os.environ.get("E2E_SERVER") == "running":
        yield
        return
    folder = tmp_path_factory.mktemp("server")
    log = folder / "server.log"
    repository = str(Path(__file__).parents[3])
    command = [sys.executable, "-m", "uvicorn", "server:app", "--app-dir", repository]
    with (
        log.open("w") as output,
        subprocess.Popen(  # noqa: S603
            [*command, "--port", "0"],
            cwd=folder,
            env={"PATH": os.environ["PATH"], "ADK_MODEL_PROVIDER": "fake"},
            stdout=output,
            stderr=subprocess.STDOUT,
        ) as server,
        pytest.MonkeyPatch.context() as monkeypatch,
    ):
        try:
            monkeypatch.setenv("BACKEND_PORT", _wait_for_port(server, log))
            yield
        finally:
            server.terminate()


def _wait_for_port(server: subprocess.Popen[bytes], log: Path) -> str:
    deadline = time.monotonic() + 60
    while server.poll() is None and time.monotonic() < deadline:
        if started := re.search(r"Uvicorn running on http://127\.0\.0\.1:(\d+)", log.read_text()):
            return started[1]
        time.sleep(0.1)
    pytest.fail(f"The server did not start:\n{log.read_text()}")
