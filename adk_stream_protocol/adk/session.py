"""
ADK (Agent Development Kit) Compatibility Functions

This module contains ADK-specific functions for managing sessions.
These functions are used by both ADK SSE and ADK BIDI modes.
"""

from typing import Any

from google.adk.sessions.base_session_service import GetSessionConfig
from loguru import logger

from adk_stream_protocol.logging_config import error_for_log


class SessionStore:
    """
    Central store for ADK session management.

    Encapsulates session storage that was previously a module-level global.
    This improves testability and makes state management more explicit.

    Thread-safety: This implementation is NOT thread-safe. It assumes
    single-threaded async operation within one event loop.
    """

    def __init__(self) -> None:
        """Initialize empty session store."""
        # Session storage (shared across all ADK modes)
        self._sessions: dict[str, Any] = {}

    def get_session(self, session_id: str) -> Any | None:
        """Get session by ID, or None if not found."""
        return self._sessions.get(session_id)

    def set_session(self, session_id: str, session: Any) -> None:
        """Store session by ID."""
        self._sessions[session_id] = session

    def has_session(self, session_id: str) -> bool:
        """Check if session exists."""
        return session_id in self._sessions

    def remove_session(self, session_id: str) -> None:
        """Remove session by ID, if it exists."""
        self._sessions.pop(session_id, None)

    def clear_all(self) -> None:
        """Clear all sessions."""
        self._sessions.clear()
        logger.info("Cleared all ADK sessions")


# Module-level singleton instance for backward compatibility
_session_store = SessionStore()


def _build_session_id(user_id: str, app_name: str, connection_signature: str | None) -> str:
    """Build session ID based on connection signature presence."""
    if connection_signature:
        return f"session_{user_id}_{connection_signature}"
    return f"session_{user_id}_{app_name}"


async def _create_adk_session(
    agent_runner: Any,
    app_name: str,
    user_id: str,
    session_id: str,
) -> Any:
    """Create or retrieve ADK session with fallback.

    First attempts to create a new session. If it already exists in ADK
    (e.g., after clear_sessions() which only clears our cache), falls back
    to retrieving the existing session.
    """
    try:  # nosemgrep: forbid-try-except - ADK session service retry logic
        return await agent_runner.session_service.create_session(
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
        )
    except Exception as e:
        logger.warning(
            f"Session {session_id} already exists in ADK, retrieving. Error: {type(e).__name__}"
        )
        try:  # nosemgrep: forbid-try-except - fallback to get_session
            return await agent_runner.session_service.get_session(
                app_name=app_name,
                user_id=user_id,
                session_id=session_id,
            )
        except Exception as get_error:
            logger.error(f"Failed to retrieve session {session_id}: {error_for_log(get_error)}")
            raise


async def get_or_create_session(
    user_id: str,
    agent_runner: Any,  # InMemoryRunner type
    app_name: str = "agents",
    connection_signature: str | None = None,
) -> Any:
    """
    Get or create a session for a user with specific agent runner.

    ADK Design Note: Session = Connection
    In ADK's architecture, each WebSocket connection should have its own session
    to avoid race conditions when run_live() is called concurrently. While ADK
    treats 'session' and 'connection' as equivalent concepts, we use the term
    'connection_signature' to emphasize this is not an operational ID but rather
    a unique identifier to distinguish sessions for the same user.

    Reference: https://github.com/google/adk-python/discussions/2784

    Args:
        user_id: User identifier
        agent_runner: ADK agent runner instance
        app_name: Application name (default: "agents")
        connection_signature: Optional signature to create unique session per connection.
                            BIDI mode: a UUID v4 of the server, one per WebSocket.
                            SSE mode: the ID of the chat, which the page makes when it opens one.

    Returns:
        Session object

    Usage:
        # Traditional session (backward compatible, for SSE mode)
        session = await get_or_create_session(user_id, runner, app_name)

        # Connection-specific session (for WebSocket BIDI mode)
        connection_signature = str(uuid.uuid4())
        session = await get_or_create_session(user_id, runner, app_name, connection_signature)
    """
    session_id = _build_session_id(user_id, app_name, connection_signature)

    # Early return if session already exists in cache
    if _session_store.has_session(session_id):
        return _session_store.get_session(session_id)

    # Create new session
    logger.info(
        f"Creating new session for user: {user_id} with app: {app_name}"
        + (f", connection: {connection_signature}" if connection_signature else "")
    )
    session = await _create_adk_session(agent_runner, app_name, user_id, session_id)
    _session_store.set_session(session_id, session)
    return session


async def has_conversation(session: Any, agent_runner: Any) -> bool:
    """Whether the model of the session already took part in a conversation.

    The stored session tells it: ADK does not add its events to the object that it gave us.
    """
    stored = await agent_runner.session_service.get_session(
        app_name=session.app_name,
        user_id=session.user_id,
        session_id=session.id,
        config=GetSessionConfig(num_recent_events=1),
    )
    return bool(stored and stored.events)


async def forget_session(session: Any, agent_runner: Any) -> None:
    """Remove a session that no later request can reach, here and in ADK."""
    _session_store.remove_session(session.id)
    await agent_runner.session_service.delete_session(
        app_name=session.app_name, user_id=session.user_id, session_id=session.id
    )


def clear_sessions() -> None:
    """
    Clear all sessions. Useful for testing or cleanup.
    """
    _session_store.clear_all()
