"""UI工具模块

提供UI相关的工具函数和管理器：
- 路由管理器
- 统一刷新管理器（带容错处理）
"""
# ruff: noqa: E402

# 条件导入处理，确保系统稳定性
from types import ModuleType

_refresh_module: ModuleType | None = None
try:
    # 尽量使用真实的统一刷新管理器（契约优先）
    from zinfra.web_performance.smart_refresh_engine import (
        unified_refresh_manager as _imported_refresh_module,  # type: ignore[import-not-found]
    )
except ImportError:
    _imported_refresh_module = None

_refresh_module = _imported_refresh_module


if _refresh_module and hasattr(_refresh_module, "get_unified_refresh_manager"):
    get_refresh_manager = _refresh_module.get_unified_refresh_manager  # type: ignore[assignment]
elif _refresh_module and hasattr(_refresh_module, "get_refresh_manager"):
    get_refresh_manager = _refresh_module.get_refresh_manager  # type: ignore[assignment]
else:
    def get_refresh_manager():
        raise RuntimeError(
            "Unified refresh manager is unavailable; install/enable "
            "zinfra.web_performance.smart_refresh_engine or remove the caller."
        )


# 路由管理器
from .router import get_router

__all__ = [
    "get_refresh_manager",
    "get_router",
]
