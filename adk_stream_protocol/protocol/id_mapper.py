"""
ADK <-> Vercel AI SDK v6 ID Mapper

This module provides a decoupled abstraction layer for ID conversion between:
- ADK's event system (uses invocation_id for event tracking)
- Vercel AI SDK v6's UI Stream Protocol (uses function_call.id for frontend interaction)

Design:
- Single source of truth for tool_name → function_call.id mappings
- Supports bidirectional lookup (forward and reverse)

Usage:
    mapper = IDMapper()

    # Register mapping when function_call arrives
    mapper.register("process_payment", "function-call-123")

    # Normal tool execution
    function_call_id = mapper.get_function_call_id("process_payment")

    # Reverse lookup when frontend sends tool_result
    tool_name = mapper.resolve_tool_result("function-call-123")
"""

from loguru import logger


# Far more calls than can wait for a result at the same time
MAX_REMEMBERED_CALLS = 1000


class IDMapper:
    """
    Manages bidirectional ID mapping between ADK and Vercel AI SDK v6.

    Provides a clean separation of concerns between the two systems' ID schemes,
    enabling tools to work without direct knowledge of ID conversion logic.
    """

    def __init__(self) -> None:
        """Initialize empty ID mapping tables."""
        # Forward lookup: tool_name → function_call.id
        self._tool_name_to_id: dict[str, str] = {}

        # Reverse lookup: function_call.id → tool_name, oldest call first
        self._id_to_tool_name: dict[str, str] = {}

    def register(self, tool_name: str, function_call_id: str) -> None:
        """
        Register a mapping between tool_name and function_call.id.

        This should be called when StreamProtocolConverter processes a function_call
        event from ADK, making the mapping available for later tool execution.

        Args:
            tool_name: ADK tool name (e.g., "process_payment")
            function_call_id: Vercel AI SDK function_call.id (e.g., "function-call-123")

        Note:
            If tool_name is already registered, the forward lookup returns the new ID.
            The reverse lookup keeps the old ID, because its result can still arrive.
        """
        self._tool_name_to_id[tool_name] = function_call_id
        self._id_to_tool_name[function_call_id] = tool_name
        if len(self._id_to_tool_name) > MAX_REMEMBERED_CALLS:
            del self._id_to_tool_name[next(iter(self._id_to_tool_name))]

        logger.debug(f"[IDMapper] Registered: {tool_name} → {function_call_id}")

    def get_function_call_id(self, tool_name: str) -> str | None:
        """Return the ID of the tool's newest call, or None when it has none."""
        return self._tool_name_to_id.get(tool_name)

    def resolve_tool_result(self, function_call_id: str) -> str | None:
        """Return the tool that the page answers with this ID, or None for an unknown call."""
        return self._id_to_tool_name.get(function_call_id)

    def _clear(self) -> None:
        """
        Clear all registered mappings.

        Useful for cleanup or testing purposes.
        """
        self._tool_name_to_id.clear()
        self._id_to_tool_name.clear()
        logger.debug("[IDMapper] Cleared all mappings")
