"""
文件路径: zinfra/config/application_config.py
文件名: application_config.py
主要功能/职责: 迁移期兼容 import surface（thin facade / re-export）。

说明（重要）：
- canonical 入口为 `zinfra.app_config`。
- 本模块仅做 re-export，避免重复实现导致脑裂/漂移。
- 若未来需要清零删除，应先清空仓内引用点（目前仅少量契约测试引用）。
"""

from __future__ import annotations

from zinfra.app_config import (
    AppConfig,
    get_app_config,
    get_service,
    initialize_app,
    reset_app,
)

# Backward-compatible alias expected by zinfra.config.__init__.
ApplicationConfig = AppConfig

__all__ = [
    "AppConfig",
    "ApplicationConfig",
    "get_app_config",
    "initialize_app",
    "get_service",
    "reset_app",
]
