"""
ADK Integration Layer - ADK session management and compatibility.

This subpackage handles:
- Session storage and lifecycle management
- Conversation history synchronization with ADK sessions
- ADK-specific compatibility functions

Components:
- SessionStore: Central session storage class
- get_or_create_session: Session factory with connection-based isolation
- has_conversation: Whether a session already holds a conversation
- forget_session: End of a session that belongs to one connection
- clear_sessions: Session cleanup for testing
"""

from .session import (
    SessionStore,
    _session_store,
    clear_sessions,
    forget_session,
    get_or_create_session,
    has_conversation,
)


__all__ = [
    # Re-export from google.adk
    # Session Management
    "SessionStore",
    # Internal state (for testing)
    "_session_store",
    "clear_sessions",
    "forget_session",
    "get_or_create_session",
    "has_conversation",
]
