"""
Unit tests for IDMapper class.

Tests the ID mapping layer between ADK (invocation_id) and Vercel AI SDK v6 (function_call.id):
- register(): Register tool_name → function_call.id mapping
- get_function_call_id(): Resolve function_call.id from tool_name
- resolve_tool_result(): Reverse lookup function_call.id → tool_name
- clear(): Clear all mappings

This mapper provides a decoupled abstraction layer for ID conversion between
ADK's event system and Vercel AI SDK's UI stream protocol.
"""

from adk_stream_protocol.protocol.id_mapper import MAX_REMEMBERED_CALLS, IDMapper


# ============================================================
# IDMapper Tests
# ============================================================


def test_register_and_get_function_call_id() -> None:
    """register() should store mapping and get_function_call_id() should retrieve it."""
    # given
    mapper = IDMapper()

    # when
    mapper.register("change_bgm", "function-call-123")

    # then
    assert mapper.get_function_call_id("change_bgm") == "function-call-123"


def test_get_function_call_id_returns_none_for_unknown_tool() -> None:
    """get_function_call_id() should return None for unknown tool_name."""
    # given
    mapper = IDMapper()

    # when
    result = mapper.get_function_call_id("unknown_tool")

    # then
    assert result is None


def test_resolve_tool_result_reverse_lookup() -> None:
    """resolve_tool_result() should find tool_name from function_call.id."""
    # given
    mapper = IDMapper()
    mapper.register("change_bgm", "function-call-123")
    mapper.register("get_weather", "function-call-456")

    # when
    tool_name = mapper.resolve_tool_result("function-call-456")

    # then
    assert tool_name == "get_weather"


def test_resolve_tool_result_returns_none_for_unknown_id() -> None:
    """resolve_tool_result() should return None for unknown function_call.id."""
    # given
    mapper = IDMapper()

    # when
    tool_name = mapper.resolve_tool_result("unknown-id")

    # then
    assert tool_name is None


def test_clear_removes_all_mappings() -> None:
    """clear() should remove all registered mappings."""
    # given
    mapper = IDMapper()
    mapper.register("change_bgm", "function-call-123")
    mapper.register("get_location", "function-call-456")

    # when
    mapper._clear()

    # then
    assert mapper.get_function_call_id("change_bgm") is None
    assert mapper.get_function_call_id("get_location") is None
    assert mapper.resolve_tool_result("function-call-123") is None


def test_multiple_registrations_same_tool_overwrites() -> None:
    """Registering same tool_name multiple times should point to the newest call and keep old results."""
    # given
    mapper = IDMapper()
    mapper.register("change_bgm", "function-call-old")

    # when
    mapper.register("change_bgm", "function-call-new")

    # then
    assert mapper.get_function_call_id("change_bgm") == "function-call-new"
    assert mapper.resolve_tool_result("function-call-old") == "change_bgm"
    assert mapper.resolve_tool_result("function-call-new") == "change_bgm"


def test_old_calls_are_forgotten() -> None:
    """The mapper lives as long as the server, so it should not keep every call."""
    # given
    mapper = IDMapper()

    # when
    for number in range(MAX_REMEMBERED_CALLS + 1):
        mapper.register("change_bgm", f"call-{number}")

    # then
    assert mapper.resolve_tool_result("call-0") is None
    assert mapper.resolve_tool_result("call-1") == "change_bgm"
    assert mapper.resolve_tool_result(f"call-{MAX_REMEMBERED_CALLS}") == "change_bgm"
