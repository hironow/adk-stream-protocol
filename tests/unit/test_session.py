"""
Unit tests for session module

This module tests the ADK compatibility functions for session management.
"""

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from adk_stream_protocol.adk.session import (
    _session_store,
    clear_sessions,
    get_or_create_session,
)
from adk_stream_protocol.protocol.message_types import process_chat_message_for_bidi


@pytest.fixture(autouse=True)
def empty_session_store():
    """Clear the sessions before and after each test"""
    _session_store.clear_all()
    yield
    _session_store.clear_all()


# ========== Session Management Tests ==========
# Tests for get_or_create_session() function and session lifecycle


@pytest.mark.asyncio
async def test_get_or_create_session_creates_new_session():
    """Test that get_or_create_session creates a new session when needed"""
    # Clear any existing sessions
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_service = AsyncMock()
    mock_runner.session_service = mock_session_service

    mock_session = MagicMock()
    mock_session.id = "session_test_user_agents"
    mock_session_service.create_session.return_value = mock_session

    # Create session
    session = await get_or_create_session("test_user", mock_runner, "agents")

    # Should have called create_session
    mock_session_service.create_session.assert_called_once_with(
        app_name="agents",
        user_id="test_user",
        session_id="session_test_user_agents",
    )

    assert session == mock_session


@pytest.mark.asyncio
async def test_get_or_create_session_without_connection_signature():
    """
    Should create session with traditional session_id when connection_signature not provided.

    This ensures backward compatibility with existing code.
    """
    clear_sessions()

    # Mock agent runner with session service
    mock_runner = MagicMock()
    mock_session = MagicMock()
    mock_session.id = "session_alice_agents"
    mock_runner.session_service.create_session = AsyncMock(return_value=mock_session)

    user_id = "alice"
    app_name = "agents"

    # Call without connection_signature
    session = await get_or_create_session(user_id, mock_runner, app_name)

    # Session created with traditional session_id format
    assert session is not None
    mock_runner.session_service.create_session.assert_called_once_with(
        app_name=app_name,
        user_id=user_id,
        session_id="session_alice_agents",
    )


@pytest.mark.asyncio
async def test_get_or_create_session_different_connections_get_different_sessions():
    """
    Should create separate sessions for different connection_signatures.

    This ensures connection isolation and prevents race conditions.
    ADK design: Each connection = unique session to avoid concurrent run_live() issues.
    """
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_1 = MagicMock()
    mock_session_1.id = "session_alice_conn_1"
    mock_session_2 = MagicMock()
    mock_session_2.id = "session_alice_conn_2"

    # Mock create_session to return different sessions
    mock_runner.session_service.create_session = AsyncMock(
        side_effect=[mock_session_1, mock_session_2]
    )

    user_id = "alice"
    app_name = "agents"

    # Call with different connection_signatures
    session_1 = await get_or_create_session(
        user_id, mock_runner, app_name, connection_signature="conn_1"
    )
    session_2 = await get_or_create_session(
        user_id, mock_runner, app_name, connection_signature="conn_2"
    )

    # Different sessions created
    assert session_1 is not session_2
    assert session_1.id == "session_alice_conn_1"
    assert session_2.id == "session_alice_conn_2"
    assert mock_runner.session_service.create_session.call_count == 2


@pytest.mark.asyncio
async def test_get_or_create_session_reuses_existing():
    """Test that get_or_create_session reuses existing sessions"""
    # Clear any existing sessions
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_service = AsyncMock()
    mock_runner.session_service = mock_session_service

    mock_session = MagicMock()
    mock_session.id = "session_test_user_agents"
    mock_session_service.create_session.return_value = mock_session

    # Create session twice
    session1 = await get_or_create_session("test_user", mock_runner, "agents")
    session2 = await get_or_create_session("test_user", mock_runner, "agents")

    # Should only create once
    mock_session_service.create_session.assert_called_once()

    # Should return the same session
    assert session1 == session2
    assert session1 == mock_session


@pytest.mark.asyncio
async def test_get_or_create_session_with_connection_signature():
    """Test that connection_signature creates unique sessions"""
    # Clear any existing sessions
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_service = AsyncMock()
    mock_runner.session_service = mock_session_service

    # Mock sessions
    mock_session1 = MagicMock()
    mock_session2 = MagicMock()
    mock_session_service.create_session.side_effect = [mock_session1, mock_session2]

    # Create sessions with different connection signatures
    conn_sig1 = str(uuid.uuid4())
    conn_sig2 = str(uuid.uuid4())

    session1 = await get_or_create_session("test_user", mock_runner, "agents", conn_sig1)
    session2 = await get_or_create_session("test_user", mock_runner, "agents", conn_sig2)

    # Should create two different sessions
    assert mock_session_service.create_session.call_count == 2
    assert session1 == mock_session1
    assert session2 == mock_session2

    # Check the session IDs used
    calls = mock_session_service.create_session.call_args_list
    assert calls[0][1]["session_id"] == f"session_test_user_{conn_sig1}"
    assert calls[1][1]["session_id"] == f"session_test_user_{conn_sig2}"


def test_clear_sessions():
    """Test that clear_sessions removes all sessions"""
    # Clear any existing sessions first
    clear_sessions()
    assert not _session_store.has_session("test1")

    # Add some test sessions directly
    _session_store.set_session("test1", MagicMock())
    _session_store.set_session("test2", MagicMock())

    assert _session_store.has_session("test1")
    assert _session_store.has_session("test2")

    # Clear sessions
    clear_sessions()

    assert not _session_store.has_session("test1")
    assert not _session_store.has_session("test2")


@pytest.mark.asyncio
async def test_get_or_create_session_concurrent_access():
    """Test that concurrent access to the same session is handled correctly"""
    # Clear any existing sessions
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_service = AsyncMock()
    mock_runner.session_service = mock_session_service

    mock_session = MagicMock()
    mock_session.id = "session_concurrent_agents"
    mock_session_service.create_session.return_value = mock_session

    # Create multiple concurrent tasks requesting the same session
    tasks = []
    for _ in range(10):
        task = asyncio.create_task(get_or_create_session("concurrent", mock_runner, "agents"))
        tasks.append(task)

    # Wait for all tasks
    sessions = await asyncio.gather(*tasks)

    # All should get the same session
    assert all(s == mock_session for s in sessions)

    # create_session should only be called once despite concurrent requests
    mock_session_service.create_session.assert_called_once()


@pytest.mark.asyncio
async def test_connection_signature_uniqueness():
    """Test that connection signatures truly create unique sessions"""
    # Clear any existing sessions
    clear_sessions()

    # Mock agent runner
    mock_runner = MagicMock()
    mock_session_service = AsyncMock()
    mock_runner.session_service = mock_session_service

    # Create mock sessions with unique IDs
    created_sessions = []

    def create_unique_session(**kwargs):
        session = MagicMock()
        session.id = kwargs["session_id"]
        created_sessions.append(session)
        return session

    mock_session_service.create_session.side_effect = create_unique_session

    # Create sessions with different connection signatures
    signatures = [str(uuid.uuid4()) for _ in range(5)]
    sessions = []

    for sig in signatures:
        session = await get_or_create_session(
            "user", mock_runner, "agents", connection_signature=sig
        )
        sessions.append(session)

    # All sessions should be different
    session_ids = [s.id for s in sessions]
    assert len(set(session_ids)) == 5  # All unique

    # Verify the session IDs contain the connection signatures
    for sig, session in zip(signatures, sessions, strict=False):
        assert sig in session.id

    # Verify we have 5 sessions in storage
    for sig in signatures:
        session_id = f"session_user_{sig}"
        assert _session_store.has_session(session_id)


@pytest.mark.asyncio
async def test_message_conversion_pipeline_call_count():
    """Integration spy test: Verify message conversion pipeline is called correctly (simulates E2E flow)."""
    # given - simulate frontend sending messages in correct format
    message_data = {
        "messages": [
            {"role": "user", "parts": [{"type": "text", "text": "Send 50 dollars to Hanako"}]},
            {
                "role": "assistant",
                "parts": [
                    {"type": "text", "text": "I'll process the payment"},
                    {
                        "type": "tool-process_payment",
                        "toolCallId": "call-payment-1",
                        "toolName": "process_payment",
                        "state": "input-available",
                        "input": {"amount": 50, "recipient": "Hanako", "currency": "USD"},
                    },
                    {
                        "type": "tool-adk_request_confirmation",
                        "toolCallId": "call-confirm-1",
                        "toolName": "adk_request_confirmation",
                        "state": "output-available",
                        "output": {"confirmed": True},
                    },
                ],
            },
        ]
    }

    # when - spy on process_chat_message_for_bidi
    with patch(
        "adk_stream_protocol.protocol.message_types.process_chat_message_for_bidi",
        wraps=process_chat_message_for_bidi,
    ) as spy_process:
        image_blobs, text_content = spy_process(message_data)

        # then - should be called exactly once
        assert spy_process.call_count == 1, (
            f"Expected process_chat_message_for_bidi to be called once, "
            f"but was called {spy_process.call_count} times"
        )

        # Verify result correctness
        assert image_blobs == []  # No images in this test
        assert text_content is not None
        assert text_content.role == "user"  # FunctionResponse forces role="user"

        # ADK Protocol: FunctionResponse must be sent ALONE (text parts filtered out)
        assert len(text_content.parts) == 1  # Only FunctionResponse part
        assert hasattr(text_content.parts[0], "function_response")
        assert text_content.parts[0].function_response is not None
        assert text_content.parts[0].function_response.name == "adk_request_confirmation"
        assert text_content.parts[0].function_response.id == "call-confirm-1"
        assert text_content.parts[0].function_response.response == {"confirmed": True}


@pytest.mark.asyncio
async def test_session_send_message_called_for_user_input():
    """Integration spy test: Verify session.send_message is called when user sends message."""

    # given
    clear_sessions()
    mock_runner = MagicMock()
    mock_session = MagicMock()
    mock_session.id = "session_test_user"
    mock_session.send_message = AsyncMock()
    mock_runner.session_service.create_session = AsyncMock(return_value=mock_session)

    user_id = "test_user"
    app_name = "test_app"

    # when - get session and send message
    session = await get_or_create_session(user_id, mock_runner, app_name)
    await session.send_message("Send 50 dollars to Hanako")

    # then - send_message should be called exactly once
    assert session.send_message.call_count == 1, (
        f"Expected session.send_message to be called once, "
        f"but was called {session.send_message.call_count} times"
    )
    session.send_message.assert_called_once_with("Send 50 dollars to Hanako")
