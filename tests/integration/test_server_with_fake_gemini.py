"""The server talks to the fake Gemini in live mode as it does to the real one."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

import server
from adk_stream_protocol.ags import BIDI_MODEL


def test_health_names_the_model_provider() -> None:
    assert TestClient(server.app).get("/health").json()["model_provider"] == "fake"


def test_live_mode_asks_for_audio_and_sends_the_answer_of_the_fake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    run_configs = []
    run_live = server.bidi_agent_runner.run_live

    def recorded_run_live(**arguments: Any) -> Any:
        run_configs.append(arguments["run_config"])
        return run_live(**arguments)

    monkeypatch.setattr(server.bidi_agent_runner, "run_live", recorded_run_live)
    message = {"id": "1", "role": "user", "parts": [{"type": "text", "text": "こんにちは"}]}

    # when
    events = []
    with TestClient(server.app).websocket_connect("/live") as websocket:
        websocket.send_json({"type": "message", "messages": [message]})
        while (event := websocket.receive_text().removeprefix("data: ").strip()) != "[DONE]":
            events.append(json.loads(event))

    # then
    assert "".join(event.get("delta", "") for event in events) == "偽モデルの応答です。"
    assert events[-1]["messageMetadata"]["modelVersion"] == BIDI_MODEL
    assert [config.response_modalities for config in run_configs] == [["AUDIO"]]
