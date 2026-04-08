"""
文件路径：zservices/monitoring/logging/__init__.py
文件名：__init__.py
文件职责：历史兼容 shim，统一导出正式日志入口。
"""

from zinfra.logging import (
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
