"""Logger Adapter Implementation

This module provides a concrete implementation of the ILogger interface
using the standard Python logging module.
"""

import logging
from typing import Any

from share.interfaces.i_logger import ILogger


class LoggerAdapter(ILogger):
    """Logger adapter that implements ILogger interface using Python's logging module."""

    def __init__(self, name: str = "default", level: str = "INFO"):
        """Initialize the logger adapter.

        Args:
            name: Logger name
            level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        """
        self._logger = logging.getLogger(name)
        self._logger.setLevel(getattr(logging, level.upper(), logging.INFO))
        self._context: dict[str, Any] = {}

        # Add console handler if no handlers exist
        if not self._logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            self._logger.addHandler(handler)

    def debug(self, message: str, **kwargs: Any) -> None:
        """Log debug message."""
        extra = {**self._context, **kwargs}
        self._logger.debug(message, extra=extra)

    def info(self, message: str, **kwargs: Any) -> None:
        """Log info message."""
        extra = {**self._context, **kwargs}
        self._logger.info(message, extra=extra)

    def warning(self, message: str, **kwargs: Any) -> None:
        """Log warning message."""
        extra = {**self._context, **kwargs}
        self._logger.warning(message, extra=extra)

    def error(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        """Log error message."""
        extra = {**self._context, **kwargs}
        if exception:
            extra['exception'] = str(exception)
            extra['exception_type'] = type(exception).__name__
        self._logger.error(message, extra=extra, exc_info=exception)

    def critical(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        """Log critical message."""
        extra = {**self._context, **kwargs}
        if exception:
            extra['exception'] = str(exception)
            extra['exception_type'] = type(exception).__name__
        self._logger.critical(message, extra=extra, exc_info=exception)

    def log(self, level: str, message: str, **kwargs: Any) -> None:
        """Log message at specified level."""
        log_level = getattr(logging, level.upper(), logging.INFO)
        extra = {**self._context, **kwargs}
        self._logger.log(log_level, message, extra=extra)

    def set_context(self, **kwargs: Any) -> None:
        """Set logging context."""
        self._context.update(kwargs)

    def clear_context(self) -> None:
        """Clear logging context."""
        self._context.clear()

    def set_level(self, level: str) -> None:
        """Set logging level."""
        self._logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    def get_level(self) -> str:
        """Get current logging level."""
        return logging.getLevelName(self._logger.level)
