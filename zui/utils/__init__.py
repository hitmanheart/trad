"""UI工具模块

提供UI相关的工具函数和管理器：
- 路由管理器
- Dashboard数据适配器
- 统一刷新管理器（带容错处理）
"""

# 条件导入处理，确保系统稳定性
try:
    # 统一刷新管理器（从统一性能引擎获取）
    from zinfra.web_performance.smart_refresh_engine.unified_refresh_manager import (
        get_unified_refresh_manager as get_refresh_manager,
    )
except ImportError:
    # 提供Mock实现作为备选方案，确保系统完美融合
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
            pass  # Mock实现，保持接口兼容

    def get_refresh_manager():
        """获取Mock刷新管理器实例"""
        return MockUnifiedRefreshManager()

from .dashboard_data_adapter import get_dashboard_data_adapter

# 路由管理器
from .router import get_router

__all__ = [
    "get_dashboard_data_adapter",
    "get_refresh_manager",
    "get_router",
]
