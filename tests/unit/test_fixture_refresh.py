"""Only answers of the real Gemini may become fixtures."""

from pathlib import Path

import httpx
import pytest

from tests.e2e.requires_server.helpers import save_frontend_fixture


def save(path: Path) -> None:
    save_frontend_fixture(
        fixture_path=path,
        description="",
        mode="sse",
        input_messages=[],
        raw_events=["data: [DONE]\n\n"],
        expected_done_count=1,
    )


def server_with(monkeypatch: pytest.MonkeyPatch, health: dict[str, str]) -> None:
    monkeypatch.setenv("E2E_REFRESH_FIXTURE", "true")
    monkeypatch.setattr(httpx, "get", lambda _url: httpx.Response(200, json=health))


@pytest.mark.parametrize("health", [{"model_provider": "fake"}, {"model_provider": "ollama"}, {}])
def test_answers_of_another_model_are_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, health: dict[str, str]
) -> None:
    server_with(monkeypatch, health)

    with pytest.raises(RuntimeError, match="real Gemini"):
        save(tmp_path / "fixture.json")

    assert not list(tmp_path.iterdir())


def test_answers_of_the_real_gemini_are_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    server_with(monkeypatch, {"model_provider": "gemini"})

    save(tmp_path / "fixture.json")

    assert (tmp_path / "fixture.json").exists()
