"""
基础设施层 (Infrastructure Layer)

提供系统的基础设施接口定义, 包括:
- 数据访问接口 (int_data)
- 缓存服务接口 (int_cache)
- 配置管理接口 (int_config)
- 依赖注入接口 (int_di)
- 技术指标接口 (int_indicators)
- 业务服务接口 (int_services)

设计原则:
1. 接口优先: 定义清晰的抽象边界
2. 依赖倒置: 高层模块不依赖低层模块
3. 单一职责: 每个接口模块职责明确
4. 开闭原则: 对扩展开放, 对修改封闭

版本: v1.0.0
迁移自: core.interfaces (2024-01)
"""

# 重新导出所有子模块的接口
# 导出persistence模块以支持向后兼容
from . import persistence
from .int_cache import *  # noqa: F403, F401
from .int_config import *  # noqa: F403, F401
from .int_data import *  # noqa: F403, F401
from .int_di import *  # noqa: F403, F401
from .int_indicators import *  # noqa: F403, F401
from .int_services import *  # noqa: F403, F401

__version__ = "1.0.0"
