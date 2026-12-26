"""Pytest configuration for integration tests.

This module provides fixtures specific to integration tests,
including session cache cleanup to prevent test interference.
"""

from pathlib import Path

import pytest

from adk_stream_protocol.adk.session import _session_store
from adk_stream_protocol.ags import tools


@pytest.fixture(autouse=True)
def separate_weather_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the made-up weather of a test out of the cache of a local run."""
    monkeypatch.setattr(tools, "CACHE_DIR", tmp_path)


@pytest.fixture(autouse=True)
def clear_session_cache():
    """Clear module-level session caches before and after each test.

    This prevents test interference caused by shared session state
    across test runs. The fixture is applied automatically to all
    integration tests.
    """
    # Clear before test
    _session_store.clear_all()

    yield

    # Clear after test
    _session_store.clear_all()
