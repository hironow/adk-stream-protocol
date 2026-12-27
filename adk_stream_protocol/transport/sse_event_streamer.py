"""
SSE Event Streamer Service (HTTP SSE Mode: ADK → SSE)

This module sends ADK events to the frontend via HTTP Server-Sent Events (SSE),
converting them to AI SDK v6 Data Stream Protocol format.

Responsibilities:
- Receive ADK events from run_live()
- Convert to AI SDK v6 Data Stream Protocol (SSE format)
- Yield events for FastAPI StreamingResponse

Counterpart: BidiEventSender handles WebSocket (BIDI) mode.
"""

from collections.abc import AsyncIterable
from typing import Any

from loguru import logger

from adk_stream_protocol.protocol.stream_protocol import stream_adk_to_ai_sdk
from adk_stream_protocol.tools.frontend_tool_service import FrontendToolDelegate
from adk_stream_protocol.transport._utils import register_call


class SseEventStreamer:
    """
    Streams ADK events as SSE (HTTP Server-Sent Events).

    Handles the SSE mode of communication:
    - ADK generates events via run_live()
    - This class converts them to SSE format
    - Yields to FastAPI StreamingResponse

    Counterpart: BidiEventSender handles WebSocket (BIDI) mode.
    """

    def __init__(
        self,
        frontend_delegate: FrontendToolDelegate,
        message_id: str | None = None,
    ) -> None:
        """
        Initialize SSE event streamer.

        Args:
            frontend_delegate: Frontend tool delegate for ID mapping
            message_id: ID of the message that the reply continues; None makes a new one
        """
        self._delegate = frontend_delegate
        self._message_id = message_id

    async def stream_events(self, live_events: AsyncIterable[Any]) -> AsyncIterable[str]:
        """
        Stream ADK events as SSE-formatted messages.

        Args:
            live_events: AsyncIterable of ADK events from run_live()

        Yields:
            SSE-formatted strings like 'data: {"type":"text-delta","text":"..."}\\n\\n'
        """
        event_count = 0
        logger.info("[SSE] Starting to stream ADK events via SSE")

        # Initialize invocation_id capture
        self._current_invocation_id = None

        # Capture invocation_id and pass events through to ADK's native flow
        async def events_with_invocation_capture():
            async for event in live_events:
                # Capture invocation_id from first event
                if self._current_invocation_id is None and hasattr(event, "invocation_id"):
                    self._current_invocation_id = event.invocation_id
                    logger.info(f"[SSE] Captured invocation_id: {self._current_invocation_id}")

                yield event

        async for sse_event in stream_adk_to_ai_sdk(
            events_with_invocation_capture(),
            message_id=self._message_id,
            mode="adk-sse",  # Chunk logger: distinguish from adk-bidi mode
        ):
            event_count += 1

            register_call(self._delegate, sse_event)
            yield sse_event

        logger.info(f"[SSE] Streamed {event_count} events to client")
        # no except any other exceptions. Let them propagate to caller for handling.
