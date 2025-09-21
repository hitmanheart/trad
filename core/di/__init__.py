"""依赖注入实现包

提供轻量级的依赖注入容器实现, 支持:
- 简单易用的API
- 生命周期管理
- 循环依赖检测
- 配置注入

使用示例:
```python
from core.di import Container, get_container
from core.interfaces import IDataManager

# 注册组件
container = get_container()
container.register(IDataManager, EnhancedDataManager)

# 解析组件
data_manager = container.resolve(IDataManager)
```
"""

from .container import Container, LifecycleScope
from .service_container import ServiceContainer
from .service_locator import (
    ServiceLocator,
    get_service,
    get_service_locator,
    reset_service_locator,
    try_get_service,
)

# 全局容器实例
_global_container: Container = None


def get_container() -> Container:
    """获取全局依赖注入容器

    Returns:
        全局容器实例
    """
    global _global_container
    if _global_container is None:
        # 导入放在函数内部避免循环导入
        from core.app_config import get_app_config

        app_config = get_app_config()
        if not app_config.is_initialized():
            app_config.initialize()
        _global_container = app_config.get_container()
    return _global_container


def reset_container() -> None:
    """重置全局容器（主要用于测试）"""
    global _global_container
    if _global_container is not None:
        _global_container.clear()
    _global_container = None

    # 同时重置全局应用配置, 确保下次获取容器时创建新实例
    from core.app_config import _reset_app_config_only

    _reset_app_config_only()


__all__ = [
    "Container",
    "ServiceContainer",
    "ServiceLocator",
    "LifecycleScope",
    "get_container",
    "reset_container",
    "get_service_locator",
    "reset_service_locator",
    "get_service",
    "try_get_service",
]
