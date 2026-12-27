"""
Transport layer utility functions.

Shared utilities for BidiEventReceiver, BidiEventSender and SseEventStreamer.
"""

from typing import Any

from google.adk.sessions import Session
from loguru import logger

from adk_stream_protocol.ags import Ok
from adk_stream_protocol.tools.frontend_tool_service import FrontendToolDelegate
from adk_stream_protocol.utils import _parse_sse_event_data


def log_implementation_gap(context: str, **details: Any) -> None:
    """
    Log implementation gap detection with standard format.

    Use this when an unexpected code path is reached, indicating
    a gap between expected and actual behavior.

    Args:
        context: Brief description of what went wrong
        **details: Additional key-value pairs to log
    """
    logger.error("[BIDI] ========== IMPLEMENTATION GAP DETECTED ==========")
    logger.error(f"[BIDI] {context}")
    for key, value in details.items():
        logger.error(f"[BIDI] {key}: {value}")


def ensure_session_state_key(session: Session, key: str, default: Any) -> None:
    """
    Ensure a key exists in session.state, initializing with default if absent.

    This is a common pattern for initializing session state dicts that are
    shared between BidiEventReceiver and BidiEventSender.

    Args:
        session: ADK Session object
        key: Key to ensure exists in session.state
        default: Default value to set if key doesn't exist
    """
    if key not in session.state:
        session.state[key] = default


def register_call(delegate: FrontendToolDelegate, sse_event: str) -> None:
    """Tell the delegate the ID of a complete tool call that goes to the page."""
    match _parse_sse_event_data(sse_event):
        case Ok(
            {"type": "tool-input-available", "toolName": str(tool), "toolCallId": str(call_id)}
        ):
            delegate.set_function_call_id(tool, call_id)
            logger.debug(f"Registered mapping: {tool} → {call_id}")
