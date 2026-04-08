"""
文件路径：zinfra/logging/__init__.py
文件名：__init__.py
文件职责：对外暴露项目正式统一日志入口，避免调用方绕回历史 helper。
"""

from .log_config import (
    add_console_handler,
    add_file_handler,
    configure_logging,
    ensure_logging_configured,
    get_app_log_path,
    get_audit_log_path,
    get_audit_logger,
    get_logger,
    get_logging_config,
    log_exception,
    purge_log_artifacts,
    set_log_level,
)

__all__ = [
    "add_console_handler",
    "add_file_handler",
    "configure_logging",
    "ensure_logging_configured",
    "get_app_log_path",
    "get_audit_log_path",
    "get_audit_logger",
    "get_logger",
    "get_logging_config",
    "log_exception",
    "purge_log_artifacts",
    "set_log_level",
]
