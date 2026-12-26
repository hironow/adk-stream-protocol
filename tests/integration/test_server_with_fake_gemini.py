"""The server talks to the fake Gemini in live mode as it does to the real one."""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.adk.models import LlmRequest

import server
from adk_stream_protocol.ags import BIDI_MODEL
from fake.gemini import FakeGemini


def test_health_names_the_model_provider() -> None:
    assert TestClient(server.app).get("/health").json()["model_provider"] == "fake"


def ask_live(text: str) -> list[dict[str, Any]]:
    """The events of one answer, up to the marker that ends the stream of the browser."""
    message = {"id": "1", "role": "user", "parts": [{"type": "text", "text": text}]}
    events = []
    with TestClient(server.app).websocket_connect("/live") as websocket:
        websocket.send_json({"type": "message", "messages": [message]})
        while (event := websocket.receive_text().removeprefix("data: ").strip()) != "[DONE]":
            events.append(json.loads(event))
    return events


def spoken(events: list[dict[str, Any]]) -> str:
    return "".join(event["delta"] for event in events if event["type"] == "text-delta")


@pytest.mark.parametrize("model", [BIDI_MODEL, "gemini-2.5-flash-native-audio-preview-12-2025"])
def test_live_mode_asks_every_model_for_audio_with_its_text(
    monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    # given
    run_configs = []
    run_live = server.bidi_agent_runner.run_live

    def recorded_run_live(**arguments: Any) -> Any:
        run_configs.append(arguments["run_config"])
        return run_live(**arguments)

    monkeypatch.setattr(server.bidi_agent_runner, "run_live", recorded_run_live)
    monkeypatch.setattr(server.bidi_agent, "model", FakeGemini(model=model))

    # when
    events = ask_live("こんにちは")

    # then
    assert spoken(events) == "偽モデルの応答です。"
    assert events[-1]["messageMetadata"]["modelVersion"] == model
    (config,) = run_configs
    assert config.response_modalities == ["AUDIO"]
    assert config.input_audio_transcription is not None
    assert config.output_audio_transcription is not None


def test_answer_in_several_turns_reaches_the_browser_as_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # given
    monkeypatch.delenv("OPENWEATHERMAP_API_KEY", raising=False)
    monkeypatch.setattr(server.bidi_agent, "model", FakeGemini(model="gemini-live-1"))

    # when
    events = ask_live("東京の天気を教えて")

    # then
    assert re.fullmatch(r"偽モデルの応答です。get_weather: \{.*\}", spoken(events))
    assert [event["type"] for event in events].count("finish") == 1


def test_live_model_waits_for_the_result_of_every_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    # given
    requests: list[Any] = []
    connect = FakeGemini.connect

    def recorded_connect(model: FakeGemini, llm_request: LlmRequest) -> Any:
        requests.append(llm_request)
        return connect(model, llm_request)

    monkeypatch.setattr(FakeGemini, "connect", recorded_connect)

    # when
    ask_live("こんにちは")

    # then
    (request,) = requests
    behaviors = {
        declaration.name: declaration.behavior
        for tool in request.config.tools
        for declaration in tool.function_declarations
    }
    assert behaviors == dict.fromkeys(
        ("get_weather", "process_payment", "change_bgm", "get_location"), "BLOCKING"
    )
