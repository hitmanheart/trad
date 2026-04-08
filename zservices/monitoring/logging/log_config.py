"""
文件路径：zservices/monitoring/logging/log_config.py
文件名：log_config.py
文件职责：历史兼容 shim，统一转发到 `zinfra.logging.log_config`。
"""

from zinfra.logging.log_config import (
    APP_LOG_PATH,
    AUDIT_LOG_PATH,
    CleanupSpec,
    LogConfig,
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
    "APP_LOG_PATH",
    "AUDIT_LOG_PATH",
    "CleanupSpec",
    "LogConfig",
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
