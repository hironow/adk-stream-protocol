"""
BIDI Event Receiver Service (Upstream: WebSocket → ADK)

This module receives and processes WebSocket events from the frontend,
converting them to ADK format for the Live API.

Responsibilities:
- Receive incoming WebSocket events (message, interrupt, audio_control, audio_chunk, tool_result)
- Convert message format (AI SDK v6 → ADK)
- Tell the model the conversation that the page showed before this connection
- Coordinate tool confirmation flow with FrontendToolDelegate
- Process audio streaming (PCM audio chunks)

Counterpart: BidiEventSender handles downstream (ADK → WebSocket) direction.
"""

import base64
from typing import Any

from google.adk.agents import LiveRequestQueue
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import Session
from google.genai import types
from loguru import logger

from adk_stream_protocol.core.approval import is_approved
from adk_stream_protocol.logging_config import content_for_log
from adk_stream_protocol.protocol.earlier_conversation import earlier_files, message_after_earlier
from adk_stream_protocol.protocol.message_types import ChatMessage, process_chat_message_for_bidi
from adk_stream_protocol.tools.approval_queue import ApprovalQueue
from adk_stream_protocol.tools.frontend_tool_service import FrontendToolDelegate
from adk_stream_protocol.transport._utils import ensure_session_state_key, log_implementation_gap


class BidiEventReceiver:
    """
    Receives and processes BIDI mode WebSocket events (Upstream: WebSocket → ADK).

    Handles the upstream direction of BIDI communication:
    - Frontend sends WebSocket events
    - This class processes them and sends to ADK via LiveRequestQueue

    Each event type has a dedicated handler method for testability.
    Counterpart: BidiEventSender handles downstream (ADK → WebSocket).
    """

    def __init__(
        self,
        session: Session,
        frontend_delegate: FrontendToolDelegate,
        live_request_queue: LiveRequestQueue,
        bidi_agent_runner: Runner,
    ) -> None:
        """
        Initialize BIDI event handler.

        Args:
            session: ADK Session object (also provides access to shared state)
            frontend_delegate: Frontend tool delegate for tool execution
            live_request_queue: ADK LiveRequestQueue for sending data to Live API
            bidi_agent_runner: ADK Runner with session_service

        Note:
            Tool execution deferral state is accessed via session.state["pending_confirmations"]
            Approval queue for BLOCKING tools is stored in session.state["approval_queue"]
        """
        self._session = session
        self._delegate = frontend_delegate
        self._live_request_queue = live_request_queue
        self._ag_runner = bidi_agent_runner
        # What the page showed before its first message; empty as soon as the model knows it
        self._untold_messages: list[ChatMessage] | None = None

        # Setup approval queue for BLOCKING tools (BIDI Blocking Mode)
        approval_queue = ApprovalQueue()
        session.state["approval_queue"] = approval_queue
        logger.info("[BidiEventReceiver] ✓ ApprovalQueue initialized and stored in session.state")

        # Initialize session state dicts upfront (B2: consistency improvement)
        # These are used by both BidiEventSender and BidiEventReceiver
        ensure_session_state_key(session, "pending_long_running_calls", {})
        ensure_session_state_key(session, "confirmation_id_mapping", {})
        logger.info("[BidiEventReceiver] ✓ Session state dicts initialized")

        # Set mode to "bidi" for tool functions to detect mode
        session.state["mode"] = "bidi"
        logger.info("[BidiEventReceiver] ✓ Session mode set to 'bidi'")

    async def handle_event(self, event: dict[str, Any]) -> None:
        """
        Route event to appropriate handler based on event type.

        Args:
            event: WebSocket event dict with 'type' and optional 'data'
        """
        event_type = event.get("type")
        event_version = event.get("version", "unknown")

        # Ignore ping events in logs (too noisy)
        if event_type != "ping":
            logger.info(f"[BIDI] Received event: {event_type} (v{event_version})")

        # Route to specific handler
        if event_type == "message":
            await self._handle_message_event(event)
        elif event_type == "interrupt":
            await self._handle_interrupt_event(event)
        elif event_type == "audio_control":
            await self._handle_audio_control_event(event)
        elif event_type == "audio_chunk":
            await self._handle_audio_chunk_event(event)
        elif event_type == "tool_result":
            await self._handle_tool_result_event(event)
        elif event_type == "ping":
            # Ping events are handled at WebSocket layer, no action needed
            pass
        else:
            logger.warning(f"[BIDI] Unknown event type: {event_type}")

    async def _handle_message_event(self, event: dict[str, Any]) -> None:
        """
        Handle 'message' event: chat messages with text/images/tool responses.

        Steps:
        1. Process AI SDK v6 message format → ADK format
        2. Separate image blobs from text parts
        3. Send images via send_realtime(), the earlier ones of the page first
        4. Handle FunctionResponse specially (append to session history)
        5. Send regular text via send_content(), the first after the conversation above it
        """
        # Flat structure: payload fields at same level as metadata
        # Create message_data dict for process_chat_message_for_bidi compatibility
        message_data = {
            "messages": event.get("messages", []),
            "id": event.get("id"),
            "trigger": event.get("trigger"),
            "messageId": event.get("messageId"),
        }

        # Track whether any queue operation was performed
        queue_operation_performed = False

        # Process AI SDK v6 message format → ADK format
        # Separates image blobs from text parts (Live API requirement)
        # Tool confirmations handled in ChatMessage.to_adk_content()
        # Pass ID mapper for tool-result part resolution
        image_blobs, text_content = process_chat_message_for_bidi(
            message_data, id_mapper=self._delegate._id_mapper
        )

        if self._untold_messages is None:
            self._untold_messages = [ChatMessage(**msg) for msg in message_data["messages"][:-1]]
            image_blobs = [*earlier_files(self._untold_messages), *image_blobs]

        # Send images/videos to ADK LiveRequestQueue
        for blob in image_blobs:
            self._live_request_queue.send_realtime(blob)
            queue_operation_performed = True

        # Handle text content
        if text_content:
            logger.info(
                f"[BIDI] Processing text_content with {len(text_content.parts or [])} parts"
            )

            # Check if this is a FunctionResponse (tool confirmation)
            has_function_response = any(
                hasattr(part, "function_response") and part.function_response
                for part in (text_content.parts or [])
            )

            logger.info(f"[BIDI] has_function_response={has_function_response}")

            if has_function_response:
                await self._handle_function_response(text_content)
                queue_operation_performed = True
            else:
                # Regular text messages go through LiveRequestQueue
                # In the turn of the user: gemini-live-1 rejects turns with the role "model"
                logger.info("[BIDI] Sending regular text via send_content()")
                message = message_after_earlier(text_content, self._untold_messages)
                self._untold_messages = []
                self._live_request_queue.send_content(message)
                queue_operation_performed = True

        # Detect implementation gaps: event received but no queue operation performed
        if not queue_operation_performed:
            log_implementation_gap(
                "Message event received but NO queue operation was performed!",
                event_data=content_for_log(message_data),
                image_blobs_count=len(image_blobs),
                has_text_content=text_content is not None,
            )
            logger.error("[BIDI] Possible causes:")
            logger.error(
                "[BIDI]   1. New message format not handled in process_chat_message_for_bidi()"
            )
            logger.error("[BIDI]   2. Empty message_data with no content")
            logger.error("[BIDI]   3. Logic bug in event processing path")

    async def _handle_function_response(self, text_content: types.Content) -> None:
        """
        Handle FunctionResponse parts in message event.

        Simplified confirmation flow (user suggestion 2025-12-26):
        - adk_request_confirmation: Don't send to ADK, handle approval/rejection only
        - Other tools: Add to session history via append_event() OR send via send_content()

        The key insight: We don't need to tell ADK about the confirmation flow.
        We only send the FINAL tool result to ADK after user approval.
        """
        logger.info("[BIDI] Processing FunctionResponse")

        # Process each FunctionResponse part
        for part in text_content.parts or []:
            if hasattr(part, "function_response") and part.function_response:
                func_resp = part.function_response
                tool_call_id = func_resp.id
                response_data = func_resp.response

                # Handle confirmation approval: execute deferred tool
                # Don't add adk_request_confirmation to ADK session - ADK doesn't know about it
                if func_resp.name == "adk_request_confirmation":
                    logger.info("[BIDI] Handling adk_request_confirmation (not sending to ADK)")
                    if func_resp.id and response_data is not None:
                        await self._handle_confirmation_approval(func_resp.id, response_data)
                    else:
                        logger.error(
                            f"[BIDI] Invalid confirmation approval: id={func_resp.id}, "
                            f"response_data={content_for_log(response_data)}"
                        )
                    continue

                # For non-confirmation tools, add to session history
                logger.info(f"[BIDI] Adding {func_resp.name} FunctionResponse to session history")
                event = Event(author="user", content=text_content)
                await self._ag_runner.session_service.append_event(self._session, event)
                logger.info(f"[BIDI] ✓ Added {func_resp.name} FunctionResponse to session history")

                # Resolve frontend tool request (skip if id or response is None)
                if tool_call_id and response_data is not None:
                    self._delegate.resolve_tool_result(tool_call_id, response_data)
                    logger.info(f"[BIDI] Resolved tool result for {tool_call_id}")
                    continue

                log_implementation_gap(
                    "Cannot resolve frontend request, missing id or response",
                    tool_call_id=tool_call_id,
                    response_data=content_for_log(response_data),
                )

            continue

    async def _handle_confirmation_approval(
        self, confirmation_id: str, response_data: dict[str, Any]
    ) -> None:
        """
        Hand the user's verdict to the tool that waits for it.

        BIDI Blocking Mode (BLOCKING mode):
        - Tool is BLOCKING and awaiting approval via approval_queue
        - Submit approval decision to approval_queue
        - Tool function will resume and return final result

        Args:
            confirmation_id: The ID of the confirmation FunctionResponse (lookup key)
            response_data: ADK's ToolConfirmation as a dict; only confirmed=True approves
        """
        logger.info(
            f"[BIDI-APPROVAL] confirmation_id={confirmation_id}, "
            f"response_data={content_for_log(response_data)}"
        )

        # Look up original tool_call_id using confirmation_id
        confirmation_id_mapping = self._session.state.get("confirmation_id_mapping", {})
        original_tool_call_id = confirmation_id_mapping.get(confirmation_id)

        if not original_tool_call_id:
            logger.error(
                f"[BIDI-APPROVAL] BIDI Blocking Mode: confirmation_id {confirmation_id} not found in mapping"
            )
            return

        approved = is_approved(response_data.get("confirmed"))

        logger.info(
            f"[BIDI-APPROVAL] BIDI Blocking Mode: Submitting to approval_queue: "
            f"tool_call_id={original_tool_call_id}, approved={approved}"
        )

        # Submit to approval_queue (this unblocks the BLOCKING tool function)
        approval_queue: ApprovalQueue = self._session.state["approval_queue"]
        approval_queue.submit_approval(
            original_tool_call_id, approved, response_data.get("payload")
        )

        # Clean up pending_long_running_calls to allow final tool-output-available to be sent
        # IMPORTANT: Without this, BidiEventSender will skip the final result event
        pending_calls = self._session.state.get("pending_long_running_calls", {})
        if original_tool_call_id in pending_calls:
            del pending_calls[original_tool_call_id]
            logger.info(
                f"[BIDI-APPROVAL] BIDI Blocking Mode: Removed {original_tool_call_id} from pending_long_running_calls"
            )

        # Clean up confirmation mapping
        del confirmation_id_mapping[confirmation_id]
        logger.info(
            f"[BIDI-APPROVAL] BIDI Blocking Mode: Cleaned up confirmation mapping for {confirmation_id}"
        )

        logger.info(
            "[BIDI-APPROVAL] BIDI Blocking Mode: ✓ Approval decision submitted to ApprovalQueue"
        )
        logger.info("[BIDI-APPROVAL] BIDI Blocking Mode: Tool will resume and return final result")

    async def _handle_interrupt_event(self, event: dict[str, Any]) -> None:
        """
        Handle 'interrupt' event: user interruption during streaming.

        Per ADK documentation: Interrupt is a conversation state change, not connection termination.
        - Frontend should stop rendering current partial response
        - LiveRequestQueue remains open for continued interaction
        - Queue.close() should only be called in finally block (session end)

        Reference: https://google.github.io/adk-docs/streaming/dev-guide/part3/
        """
        reason = event.get("reason", "user_abort")
        logger.info(f"[BIDI] User interrupted (reason: {content_for_log(reason)})")
        logger.info("[BIDI] Note: LiveRequestQueue remains open, interrupt is a state change only")

    async def _handle_audio_control_event(self, event: dict[str, Any]) -> None:
        """
        Handle 'audio_control' event: audio input start/stop.

        Tracks audio recording state (CMD key press/release).
        Actual audio chunks are streamed separately via audio_chunk events.
        """
        action = event.get("action")
        if action == "start":
            logger.info("[BIDI] Audio input started (CMD key pressed)")
        elif action == "stop":
            logger.info("[BIDI] Audio input stopped (CMD key released, auto-send)")
        # Note: Audio chunks are streamed separately via audio_chunk events
        # ADK processes the audio in real-time through LiveRequestQueue

    async def _handle_audio_chunk_event(self, event: dict[str, Any]) -> None:
        """
        Handle 'audio_chunk' event: streaming audio data.

        Frontend sends raw PCM audio via AudioWorklet:
        - Format: 16-bit signed integer, 16kHz, mono
        - Encoded: base64
        - Sent to ADK via LiveRequestQueue
        """
        # Flat structure: payload fields at same level as metadata
        chunk_base64 = event.get("chunk")

        if chunk_base64:
            # Decode base64 PCM audio data
            audio_bytes = base64.b64decode(chunk_base64)

            # Frontend now sends raw PCM audio via AudioWorklet
            # Format: 16-bit signed integer, 16kHz, mono
            # This matches ADK Live API requirements

            # Create audio blob for ADK
            # Using audio/pcm mime type (raw PCM from AudioWorklet)
            audio_blob = types.Blob(mime_type="audio/pcm", data=audio_bytes)

            # Send to ADK via LiveRequestQueue
            self._live_request_queue.send_realtime(audio_blob)

    async def _handle_tool_result_event(self, event: dict[str, Any]) -> None:
        """
        Handle 'tool_result' event: frontend tool execution result.

        Resolves pending FrontendToolDelegate.execute_on_frontend() calls.
        This event is sent by frontend after executing tools like get_location, change_bgm.
        """
        # Flat structure: payload fields at same level as metadata
        tool_call_id = event.get("toolCallId")
        result = event.get("result")

        if tool_call_id and result:
            self._delegate.resolve_tool_result(tool_call_id, result)
            logger.info(f"[BIDI] Resolved tool result for {tool_call_id}")
            return

        log_implementation_gap(
            "Invalid tool_result event. should have toolCallId and result",
            event=content_for_log(event),
        )
