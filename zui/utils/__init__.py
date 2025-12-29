"""UI工具模块

提供UI相关的工具函数和管理器：
- 路由管理器
- 统一刷新管理器（带容错处理）
"""

# 条件导入处理，确保系统稳定性
from types import ModuleType

_refresh_module: ModuleType | None
try:
    # 尽量使用真实的统一刷新管理器（契约优先）
    from zinfra.web_performance.smart_refresh_engine import (
        unified_refresh_manager as _refresh_module,  # type: ignore[import-not-found]
    )
except ImportError:
    _refresh_module = None


class MockUnifiedRefreshManager:
    """Mock统一刷新管理器，保持接口一致性"""

    def __init__(self):
        self.status = "mock_active"
        self.refresh_count = 0

    def refresh(self):
        """模拟刷新操作"""
        self.refresh_count += 1
        return {"status": "refreshed", "count": self.refresh_count}

    def get_status(self):
        """获取刷新状态"""
        return self.status

    def set_refresh_interval(self, interval: int):
        """设置刷新间隔"""
        # 兼容真实实现的接口
        return None


if _refresh_module and hasattr(_refresh_module, "get_unified_refresh_manager"):
    get_refresh_manager = _refresh_module.get_unified_refresh_manager  # type: ignore[assignment]
elif _refresh_module and hasattr(_refresh_module, "get_refresh_manager"):
    get_refresh_manager = _refresh_module.get_refresh_manager  # type: ignore[assignment]
else:
    def get_refresh_manager():
        """获取Mock刷新管理器实例"""
        return MockUnifiedRefreshManager()


# 路由管理器
from .router import get_router

__all__ = [
    "get_refresh_manager",
    "get_router",
]
