"""
ADK Agent and Runner Configuration

This module contains:
- Agent configurations (SSE and BIDI modes)
- InMemoryRunner initialization
- Tool imports from tools module
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import BaseLlm
from google.adk.runners import InMemoryRunner, Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.adk.tools.function_tool import FunctionTool
from google.genai import types
from loguru import logger


# Import tools with dual-mode compatibility
# (package mode vs standalone mode for adk web)
try:
    from fake.gemini import FakeGemini

    from .ollama_llm import OllamaLlm
    from .remote_mcp import remote_mcp_tools
    from .tools import change_bgm, get_location, get_weather, process_payment
except ImportError:
    # adk web finds only the files in ags/; fake/ is at the root of the repository
    sys.path.append(str(Path(__file__).parents[2]))
    from ollama_llm import OllamaLlm  # type: ignore[no-redef,import-not-found]
    from remote_mcp import remote_mcp_tools  # type: ignore[import-not-found,no-redef]

    from fake.gemini import FakeGemini
    from tools import (  # type: ignore[no-redef,attr-defined]
        change_bgm,
        get_location,
        get_weather,
        process_payment,
    )


# ========== Constants for Agent Configuration ==========
# Fixed values for reproducible behavior

# Model names for different modes
# Reference: https://ai.google.dev/gemini-api/docs/models
SSE_MODEL = "gemini-3-flash-preview"  # For generateContent API (SSE streaming)
BIDI_MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"  # For Live API (native audio)

# Note: ADK Agent doesn't support seed and temperature parameters
# These would be used for deterministic responses if supported:
# ADK_SEED = 42
# ADK_TEMPERATURE = 0.7

# Common agent description
AGENT_DESCRIPTION = "An intelligent assistant that can check weather, process payments, control BGM, and access location"

# Common agent instruction
AGENT_INSTRUCTION = (
    "You are a helpful AI assistant with access to the following tools:\n"
    "- get_weather: Check weather for any city (server execution, no approval required)\n"
    "- process_payment: Process payment transactions (server execution, requires user approval)\n"
    "- change_bgm: Change background music track to 1 or 2 (client execution, no approval required)\n"
    "- get_location: Get user's location (client execution via browser Geolocation API, requires user approval)\n"
    "\n"
    "IMPORTANT: You MUST use these tools to perform the requested actions. "
    "When a user asks you to check weather, send money, change BGM, get location, or test approval, "
    "you must call the corresponding tool function - do not just describe what you would do.\n\n"
    "For example:\n"
    "- User: '東京の天気は?' → Call get_weather(location='Tokyo')\n"
    "- User: '100ドルをAliceに送金して' → Call process_payment(amount=100, recipient='Alice', currency='USD')\n"
    "- User: 'トラック1に変更して' → Call change_bgm(track=1)\n"
    "- User: '私の位置を教えて' → Call get_location()\n"
    "\n"
)

# ========== ADK Agent Setup ==========
# Based on official ADK quickstart examples
# https://google.github.io/adk-docs/get-started/quickstart/

# ========= SSE Tools Definition ==========
# SSE mode uses ADK native confirmation (require_confirmation=True)

SSE_TOOLS = [
    get_weather,  # Weather information retrieval (server, no approval)
    FunctionTool(
        process_payment, require_confirmation=True
    ),  # Payment processing with ADK native confirmation
    change_bgm,  # Background music control (client execution, no approval)
    FunctionTool(
        get_location, require_confirmation=True
    ),  # User location retrieval with ADK native confirmation
    # Not in BIDI_TOOLS: ADK cannot ask for the approval of these calls in live mode
    *remote_mcp_tools(os.getenv("MCP_SERVER_URL"), os.getenv("MCP_SERVER_TOKEN")),
]

# ========= BIDI Tools Definition ==========
# BIDI mode uses BLOCKING behavior mode (BIDI Blocking Mode)
# Tools use types.Behavior.BLOCKING to await approval inside function without blocking event loop
#
# IMPORTANT: Cannot use FunctionTool(..., require_confirmation=True) in BIDI mode
# because Live API doesn't support automatic tool response handling.
# Use BLOCKING behavior to await approval_queue inside tool function.


# Sync wrappers for FunctionDeclaration creation (from_callable_with_api_option cannot handle ToolContext)
def process_payment_sync(
    amount: float, recipient: str, currency: str = "USD", description: str = ""
) -> dict:
    """Sync wrapper for process_payment declaration (used for BIDI mode)."""
    return {"status": "pending"}


def get_location_sync() -> dict:
    """Sync wrapper for get_location declaration (used for BIDI mode)."""
    return {"status": "pending"}


# Create FunctionDeclarations with BLOCKING behavior
process_payment_declaration = types.FunctionDeclaration.from_callable_with_api_option(
    callable=process_payment_sync,
    api_option="GEMINI_API",
    behavior=types.Behavior.BLOCKING,
)

get_location_declaration = types.FunctionDeclaration.from_callable_with_api_option(
    callable=get_location_sync,
    api_option="GEMINI_API",
    behavior=types.Behavior.BLOCKING,
)

# Create FunctionTools from actual implementations with BLOCKING declarations
PROCESS_PAYMENT_BLOCKING = FunctionTool(process_payment)
PROCESS_PAYMENT_BLOCKING._declaration = process_payment_declaration  # type: ignore[attr-defined]

GET_LOCATION_BLOCKING = FunctionTool(get_location)
GET_LOCATION_BLOCKING._declaration = get_location_declaration  # type: ignore[attr-defined]

BIDI_TOOLS = [
    get_weather,  # Weather information retrieval (server, no approval)
    # BIDI Blocking Mode: BLOCKING behavior for approval-required tools
    PROCESS_PAYMENT_BLOCKING,  # Payment processing with BLOCKING await for approval
    change_bgm,  # Background music control (client execution, no approval)
    GET_LOCATION_BLOCKING,  # User location retrieval with BLOCKING await for approval
]

# ========= Define Agents ==========
# https://ai.google.dev/gemini-api/docs/models


def choose_models(environment: Mapping[str, str]) -> tuple[str | BaseLlm, str | BaseLlm]:
    """The models for SSE mode and for BIDI mode, as ADK_MODEL_PROVIDER names them.

    There is no default: nothing calls the paid API, or talks to the fake, by accident.
    """
    bidi_model = environment.get("ADK_BIDI_MODEL", BIDI_MODEL)
    match environment.get("ADK_MODEL_PROVIDER"):
        case "fake":
            return FakeGemini(model=SSE_MODEL), FakeGemini(model=bidi_model)
        case "gemini":
            # ADK reads GOOGLE_API_KEY (not GOOGLE_GENERATIVE_AI_API_KEY like the AI SDK)
            uses_vertexai = environment.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in {
                "1",
                "true",
            }
            if not (uses_vertexai or environment.get("GOOGLE_API_KEY")):
                raise ValueError("ADK_MODEL_PROVIDER=gemini needs GOOGLE_API_KEY in .env.local")
            return SSE_MODEL, bidi_model
        case "ollama":
            ollama = OllamaLlm(
                model=environment.get("OLLAMA_MODEL") or "gemma4:12b",
                api_base=environment.get("OLLAMA_API_BASE") or "http://localhost:11434",
            )
            return ollama, FakeGemini(model=bidi_model)  # Ollama has no Live API
        case _:
            raise ValueError(
                "Set ADK_MODEL_PROVIDER in .env.local: fake (in memory, no cost), "
                "gemini (calls the paid API), or ollama (SSE mode only)"
            )


sse_model, bidi_model = choose_models(os.environ)
logger.info(f"SSE mode uses {sse_model!r}, BIDI mode uses {bidi_model!r}")

# SSE Agent: Uses stable model for generateContent API (SSE streaming)
sse_agent = Agent(
    name="adk_assistant_agent_sse",
    model=sse_model,
    description=AGENT_DESCRIPTION,
    instruction=AGENT_INSTRUCTION,
    tools=SSE_TOOLS,  # type: ignore[arg-type]
    generate_content_config=types.GenerateContentConfig(
        http_options=types.HttpOptions(
            timeout=300_000,  # 5 minutes (300 seconds) - maximum allowed by Google API
        ),
    ),
)

# BIDI Agent: Uses Live API model for bidirectional streaming
# Model can be configured via ADK_BIDI_MODEL env var, defaults to native-audio model for audio support
bidi_agent = Agent(
    name="adk_assistant_agent_bidi",
    model=bidi_model,
    description=AGENT_DESCRIPTION,
    instruction=AGENT_INSTRUCTION,
    tools=BIDI_TOOLS,  # type: ignore[arg-type]
    generate_content_config=types.GenerateContentConfig(
        http_options=types.HttpOptions(
            timeout=300_000,  # 5 minutes (300 seconds) - maximum allowed by Google API
        ),
    ),
)

# Initialize Apps with ResumabilityConfig for tool confirmation support
# ResumabilityConfig(is_resumable=True) enables invocation_id-based pause/resume
# This is required for SSE multi-turn tool confirmation flow

sse_app = App(
    name="adk_assistant_app_sse",
    root_agent=sse_agent,
    resumability_config=ResumabilityConfig(
        is_resumable=True,
    ),
)

bidi_app = App(
    name="adk_assistant_app_bidi",
    root_agent=bidi_agent,
    resumability_config=ResumabilityConfig(
        is_resumable=True,
    ),
)

# ========== Session Service Configuration ==========
# SSE mode: SqliteSessionService for persistence
# BIDI mode: InMemoryRunner (ADK run_live() constraint - DatabaseSessionService not supported)
#
# Reference: ADK docs state that run_live() only supports InMemorySessionService
# See: experiments/2025-12-18_primary_source_research_live_api_longrunning.md

SSE_SESSION_DB_PATH = os.getenv("ADK_SESSION_DB_PATH", "./sessions.db")
sse_session_service = SqliteSessionService(db_path=SSE_SESSION_DB_PATH)
logger.info(f"SSE Session Service: SqliteSessionService (db_path={SSE_SESSION_DB_PATH})")

# Initialize Runners with appropriate session services
# SSE: Runner with SqliteSessionService for persistent sessions
sse_agent_runner = Runner(
    app=sse_app,
    session_service=sse_session_service,
)
# BIDI: InMemoryRunner (no custom session service possible, ADK constraint)
bidi_agent_runner = InMemoryRunner(app=bidi_app)


# ========== Tool Confirmation Configuration ==========
# Extract tools requiring confirmation from agent definitions
# This ensures Single Source of Truth: agent tool configuration is authoritative
# SSE: Auto-detect from FunctionTool(require_confirmation=True)
SSE_CONFIRMATION_TOOLS = ["process_payment", "get_location"]
# BIDI: Manually specify since tools are plain functions (not FunctionTool wrappers)
BIDI_CONFIRMATION_TOOLS = ["process_payment", "get_location"]

logger.info(f"SSE Agent confirmation tools: {SSE_CONFIRMATION_TOOLS}")
logger.info(f"BIDI Agent confirmation tools: {BIDI_CONFIRMATION_TOOLS}")
logger.info("ADK agents and runners initialized successfully")
