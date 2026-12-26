"""
Unit tests for adk_ag_runner module.

Tests agent configuration, tool setup, and confirmation tool extraction.
"""


import pytest
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.long_running_tool import LongRunningFunctionTool

from adk_stream_protocol.ags import runner as adk_ag_runner
from adk_stream_protocol.ags.ollama_llm import OllamaLlm
from adk_stream_protocol.ags.runner import BIDI_MODEL, SSE_MODEL, choose_models
from fake.gemini import FakeGemini


# ============================================================
# Agent Configuration Tests
# ============================================================


def test_agents_of_a_test_run_use_the_fake_model() -> None:
    models = (adk_ag_runner.sse_agent.model, adk_ag_runner.bidi_agent.model)

    assert models == (FakeGemini(model=SSE_MODEL), FakeGemini(model=BIDI_MODEL))


def test_fake_model_stands_in_for_the_gemini_models() -> None:
    models = choose_models({"ADK_MODEL_PROVIDER": "fake"})

    assert models == (FakeGemini(model=SSE_MODEL), FakeGemini(model=BIDI_MODEL))


@pytest.mark.parametrize(
    "credentials",
    [
        {"GOOGLE_API_KEY": "test"},
        {"GOOGLE_GENAI_USE_VERTEXAI": "1"},
        {"GOOGLE_GENAI_USE_VERTEXAI": "true"},
    ],
)
def test_gemini_is_used_when_it_is_named(credentials: dict[str, str]) -> None:
    models = choose_models({"ADK_MODEL_PROVIDER": "gemini", **credentials})

    assert models == (SSE_MODEL, BIDI_MODEL)


def test_gemini_needs_credentials() -> None:
    environment = {
        "ADK_MODEL_PROVIDER": "gemini",
        "GOOGLE_API_KEY": "",
        "GOOGLE_GENAI_USE_VERTEXAI": "0",
    }

    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        choose_models(environment)


@pytest.mark.parametrize("provider", [{}, {"ADK_MODEL_PROVIDER": ""}, {"ADK_MODEL_PROVIDER": "x"}])
def test_a_key_or_an_ollama_model_alone_chooses_no_model(provider: dict[str, str]) -> None:
    environment = {"GOOGLE_API_KEY": "test", "OLLAMA_MODEL": "gemma4:12b", **provider}

    with pytest.raises(ValueError, match="ADK_MODEL_PROVIDER"):
        choose_models(environment)


@pytest.mark.parametrize(
    "settings,expected",
    [
        ({}, OllamaLlm(model="gemma4:12b", api_base="http://localhost:11434")),
        (
            {"OLLAMA_MODEL": "", "OLLAMA_API_BASE": ""},
            OllamaLlm(model="gemma4:12b", api_base="http://localhost:11434"),
        ),
        (
            {"OLLAMA_MODEL": "qwen3:8b", "OLLAMA_API_BASE": "http://gpu:11434"},
            OllamaLlm(model="qwen3:8b", api_base="http://gpu:11434"),
        ),
    ],
)
def test_ollama_serves_sse_mode_and_the_fake_serves_live_mode(
    settings: dict[str, str], expected: OllamaLlm
) -> None:
    models = choose_models({"ADK_MODEL_PROVIDER": "ollama", **settings})

    assert models == (expected, FakeGemini(model=BIDI_MODEL))


def test_ollama_model_is_logged_without_its_address_which_can_hold_a_password() -> None:
    environment = {
        "ADK_MODEL_PROVIDER": "ollama",
        "OLLAMA_API_BASE": "https://user:secret@gpu:11434",
    }

    assert (
        repr(choose_models(environment)[0]) == "OllamaLlm(model='gemma4:12b', timeout_seconds=300)"
    )


def test_live_model_can_be_named() -> None:
    environment = {"ADK_MODEL_PROVIDER": "fake", "ADK_BIDI_MODEL": "gemini-live-test"}

    assert choose_models(environment)[1] == FakeGemini(model="gemini-live-test")


def test_agent_runners_initialized() -> None:
    """Both agent runners should be initialized with their respective agents."""
    # when/then
    assert adk_ag_runner.sse_agent_runner is not None
    assert adk_ag_runner.sse_agent_runner.agent == adk_ag_runner.sse_agent
    assert adk_ag_runner.bidi_agent_runner is not None
    assert adk_ag_runner.bidi_agent_runner.agent == adk_ag_runner.bidi_agent


def test_agents_have_same_description_and_instruction() -> None:
    """Both agents should have same description and instruction set."""
    # when/then
    assert adk_ag_runner.sse_agent.description
    assert adk_ag_runner.bidi_agent.description
    assert adk_ag_runner.sse_agent.instruction
    assert adk_ag_runner.bidi_agent.instruction
    # Should have same values
    assert adk_ag_runner.sse_agent.description == adk_ag_runner.bidi_agent.description
    assert adk_ag_runner.sse_agent.instruction == adk_ag_runner.bidi_agent.instruction


# ============================================================
# Tool Configuration Tests
# ============================================================


def test_both_agents_have_same_tools() -> None:
    """Both agents should have the same number of tools (4 tools each)."""
    # when/then
    assert len(adk_ag_runner.sse_agent.tools) == len(adk_ag_runner.bidi_agent.tools)
    assert (
        len(adk_ag_runner.sse_agent.tools) == 4
    )  # get_weather, process_payment, change_bgm, get_location


def test_sse_tools_includes_expected_tools() -> None:
    """SSE agent tools should include all expected tool functions."""
    # given
    tool_names = []

    # when - Extract tool names from SSE agent
    for tool in adk_ag_runner.sse_agent.tools:
        if isinstance(tool, FunctionTool):
            if hasattr(tool, "func") and hasattr(tool.func, "__name__"):
                tool_names.append(tool.func.__name__)
        elif isinstance(tool, LongRunningFunctionTool):
            if hasattr(tool, "_func") and hasattr(tool._func, "__name__"):
                tool_names.append(tool._func.__name__)
        elif callable(tool) and hasattr(tool, "__name__"):
            tool_names.append(tool.__name__)

    # then - Verify the 4 production tools (no approval_test_tool)
    assert "get_weather" in tool_names
    assert "process_payment" in tool_names
    assert "change_bgm" in tool_names
    assert "get_location" in tool_names
    assert len(tool_names) == 4  # Exactly 4 tools


def test_both_agents_have_same_confirmation_tools() -> None:
    """Both SSE and BIDI agents should have same confirmation tools (use COMMON_TOOLS)."""
    # when/then
    assert isinstance(adk_ag_runner.SSE_CONFIRMATION_TOOLS, list)
    assert isinstance(adk_ag_runner.BIDI_CONFIRMATION_TOOLS, list)
    assert set(adk_ag_runner.SSE_CONFIRMATION_TOOLS) == set(adk_ag_runner.BIDI_CONFIRMATION_TOOLS)
    # Should include process_payment and get_location
    assert "process_payment" in adk_ag_runner.SSE_CONFIRMATION_TOOLS
    assert "get_location" in adk_ag_runner.SSE_CONFIRMATION_TOOLS
