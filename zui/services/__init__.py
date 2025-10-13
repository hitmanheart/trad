"""服务模块

提供应用程序的各种服务组件：
- 数据服务
- 业务逻辑服务
- 外部接口服务
- 缓存服务
"""

# 服务基类
# from .base_service import BaseService

# 具体服务实现
# from .data_service import DataService
# from .cache_service import CacheService
# from .api_service import ApiService

# Dashboard服务
from .dashboard_data_adapter import get_dashboard_data_adapter

# 状态查询服务
from .unified_status_query_service import get_status_query_service

__all__ = [
    # 基础类
    # "BaseService",

    # 服务实现
    # "DataService",
    # "CacheService",
    # "ApiService",

    # Dashboard服务
    "get_dashboard_data_adapter",

    # 状态查询服务
    "get_status_query_service",
]
