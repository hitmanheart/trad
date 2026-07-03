"""UI工具模块

提供UI相关的工具函数和管理器：
- 路由管理器
- 统一刷新管理器（带容错处理）
"""
# ruff: noqa: E402

# 条件导入处理，确保系统稳定性
from collections.abc import Callable
from types import ModuleType
from typing import Any


def _resolve_refresh_manager_getter(
    refresh_module: ModuleType | None,
) -> Callable[..., Any]:
    if refresh_module and hasattr(refresh_module, "get_unified_refresh_manager"):
        return refresh_module.get_unified_refresh_manager
    if refresh_module and hasattr(refresh_module, "get_refresh_manager"):
        return refresh_module.get_refresh_manager

    def _unavailable_refresh_manager():
        raise RuntimeError(
            "Unified refresh manager is unavailable; install/enable "
            "zinfra.web_performance.smart_refresh_engine or remove the caller."
        )

    return _unavailable_refresh_manager


try:
    # 尽量使用真实的统一刷新管理器（契约优先）
    from zinfra.web_performance.smart_refresh_engine import (
        unified_refresh_manager as _runtime_refresh_module,
    )
except ImportError:
    _imported_refresh_module: ModuleType | None = None
else:
    _imported_refresh_module = _runtime_refresh_module

get_refresh_manager = _resolve_refresh_manager_getter(_imported_refresh_module)


# 路由管理器
from .router import get_router

__all__ = [
    "get_refresh_manager",
    "get_router",
]
