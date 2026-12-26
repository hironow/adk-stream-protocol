"""The tests that call the real Gemini cost money, so they run only when a command asks for them."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[2]


def run_python(arguments: list[str], folder: Path, **settings: str) -> list[str]:
    """Return what Python prints in a folder whose .env.local holds a key and asks for paid tests."""
    (folder / ".env.local").write_text("GOOGLE_API_KEY=not-a-real-key\nRUN_PAID_TESTS=1\n")
    switches = {"GOOGLE_API_KEY", "RUN_PAID_TESTS", "PYTEST_ADDOPTS"}
    environment = {name: value for name, value in os.environ.items() if name not in switches}
    # S603 audited: the arguments are fixed in this file
    run = subprocess.run(  # noqa: S603
        [sys.executable, *arguments],
        cwd=folder,
        env=environment | {"PYTHONPATH": str(ROOT)} | settings,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout.splitlines()


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({}, "costs money: set RUN_PAID_TESTS=1"),
        ({"RUN_PAID_TESTS": "1", "GOOGLE_API_KEY": ""}, "GOOGLE_API_KEY is not set"),
    ],
)
def test_paid_tests_say_why_they_do_not_run(
    settings: dict[str, str], reason: str, tmp_path: Path
) -> None:
    # given
    options = ["-c", str(ROOT / "pyproject.toml"), "-p", "no:cacheprovider", "-q", "-rs"]
    paid_tests = ["-m", "requires_api", str(ROOT / "tests" / "integration")]

    # when
    lines = run_python(["-m", "pytest", *options, *paid_tests], tmp_path, **settings)

    # then
    assert "skipped" in lines[-1]
    assert "passed" not in lines[-1]
    assert reason in "\n".join(lines)


@pytest.mark.parametrize(
    ("settings", "key"), [({}, ""), ({"RUN_PAID_TESTS": "1"}, "not-a-real-key")]
)
def test_a_test_gets_the_key_only_on_request(
    settings: dict[str, str], key: str, tmp_path: Path
) -> None:
    # given
    program = "import os, tests.conftest; print('key:' + os.environ['GOOGLE_API_KEY'])"

    # when
    lines = run_python(["-c", program], tmp_path, **settings)

    # then
    assert lines[-1] == f"key:{key}"
