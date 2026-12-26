"""
Logging Configuration Module

Provides centralized logging configuration via LOG_LEVEL environment variable.

Usage:
    from adk_stream_protocol.logging_config import configure_logging
    configure_logging()  # Call once at startup

Environment Variables:
    LOG_LEVEL: Controls console log verbosity (default: INFO)
        - DEBUG: All logs (development, verbose)
        - INFO: Normal logs (default)
        - WARNING: Warnings and errors only
        - ERROR: Errors only (quiet mode for production)
    LOG_CONVERSATION_CONTENT: "true" writes what people say and what tools get and
        return into the log (default: false, only types and lengths)

Note:
    - Console (stderr) respects LOG_LEVEL
    - File logs always use DEBUG level for full diagnostics
"""

import logging
import os
import sys
import traceback
from pathlib import Path

from loguru import logger

from adk_stream_protocol.core.log_content import describe_content, describe_error


# Valid log levels (loguru-compatible)
VALID_LOG_LEVELS: set[str] = {"DEBUG", "INFO", "WARNING", "ERROR"}

# Default log level when not specified
DEFAULT_LOG_LEVEL = "INFO"


def get_log_level() -> str:
    """
    Get the configured log level from environment variable.

    Returns:
        str: Log level (DEBUG, INFO, WARNING, or ERROR).
             Falls back to INFO if invalid or not set.
    """
    level = os.getenv("LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()

    if level not in VALID_LOG_LEVELS:
        # Invalid level - fall back to default
        return DEFAULT_LOG_LEVEL

    return level


def _logs_content() -> bool:
    return os.getenv("LOG_CONVERSATION_CONTENT", "false").lower() == "true"


def content_for_log(content: object) -> str:
    """Return what the log may tell about a part of a conversation."""
    return repr(content) if _logs_content() else describe_content(content)


def error_for_log(error: BaseException) -> str:
    """Return what the log may tell about an error, whose text can repeat the conversation."""
    if _logs_content():
        return "".join(traceback.format_exception(error))
    return describe_error(error)


class _LibraryLog(logging.Handler):
    """Writes what the libraries log into the log of this app."""

    def emit(self, record: logging.LogRecord) -> None:
        """Write where the record comes from, and its values only when the setting allows it."""
        if _logs_content():
            text = record.getMessage()
        elif record.args:
            text = str(record.msg)
        else:  # the library can have put the values into the text itself
            text = describe_content(record.msg)
        if record.exc_info and record.exc_info[1]:
            text = f"{text}\n{error_for_log(record.exc_info[1])}"
        level: str | int = record.levelname
        try:  # nosemgrep: forbid-try-except - loguru has no other way to ask for a level
            logger.level(record.levelname)
        except ValueError:
            level = record.levelno
        logger.log(level, f"[{record.name} {record.filename}:{record.lineno}] {text}")


_library_log = _LibraryLog()


def configure_logging() -> None:
    """
    Configure loguru with LOG_LEVEL from environment variable.

    This function should be called once at application startup.
    It configures:
    - Console (stderr) output with LOG_LEVEL control
    - Compact format for console output
    - The log of the libraries, which use the standard logging module
    """
    level = get_log_level()

    # Remove default stderr handler
    logger.remove()

    # Add new stderr handler with configured level
    logger.add(
        sys.stderr,
        level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - {message}",
        colorize=True,
        diagnose=False,  # it would write the values of variables
    )
    logging.getLogger().addHandler(_library_log)

    logger.debug(f"Logging configured: console level={level}")


def add_log_file(path: Path) -> None:
    """Write everything from DEBUG on into the file at `path` too, and keep it for 7 days."""
    logger.add(
        path,
        rotation="100 MB",
        retention="7 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
        diagnose=False,  # it would write the values of variables
    )
