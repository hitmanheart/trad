# Backward-compatible logging shim for backtest module
# This module delegates to the canonical logging implementation in utils.
import logging

from utils.log_config import get_logger as _get_logger
from utils.logger import Logger as _BaseLogger

# Re-export a compatible Logger class (wrapper around standard logging)
Logger = _BaseLogger


def get_logger(name: str) -> logging.Logger:
    """Return a configured standard logging.Logger using the global log config.
    This keeps imports like `from backtest.utils.logger import get_logger` working.
    """
    return _get_logger(name)


def get_default_logger(name: str = "quant_system", log_level: int = logging.INFO) -> logging.Logger:
    """Return a default logger using the canonical utils.log_config configuration.
    Historically this returned a custom Logger wrapper with file rotation. We now
    unify on utils.log_config to avoid duplicate implementations while preserving
    the expected interface (info/warning/error/critical methods).
    """
    logger = _get_logger(name)
    if log_level is not None and logger.level != log_level:
        logger.setLevel(log_level)
    return logger
