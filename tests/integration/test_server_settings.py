"""The settings of the shell win over .env.local when the server starts."""

import os
import subprocess
import sys
from pathlib import Path


def test_env_local_does_not_bring_back_a_key_that_the_shell_has_emptied(tmp_path: Path) -> None:
    # given
    (tmp_path / ".env.local").write_text("GOOGLE_API_KEY=paid\nLOG_LEVEL=WARNING\n")
    shell = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(Path(__file__).parents[2]),
        "ADK_MODEL_PROVIDER": "fake",
        "GOOGLE_API_KEY": "",
    }

    # when
    command = "import os, server; print([os.environ[n] for n in ('GOOGLE_API_KEY', 'LOG_LEVEL')])"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", command],
        cwd=tmp_path,
        env=shell,
        capture_output=True,
        text=True,
        check=True,
    )

    # then
    assert result.stdout.splitlines()[-1] == "['', 'WARNING']"
