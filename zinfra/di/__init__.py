"""依赖注入实现
提供轻量级的依赖注入容器实现，支持：
- 简单易用的API
- 生命周期管理
- 循环依赖检查
- 配置注入

使用示例:
```python
from zinfra.di import Container, get_container
from zinfra.interfaces import IDataManager

# 注册组件
container = get_container()
container.register(IDataManager, EnhancedDataManager)

# 解析组件
data_manager = container.resolve(IDataManager)
```
"""

# 依赖注入模块初始化
# 按字母顺序排列
from .audit_container import AuditServiceContainer
from .container import Container
from .dependency_injection_container import get_container
from .service_bootstrap import ServiceBootstrap

# 移除对service_factory的导入，避免循环依赖
# from .service_factory import ServiceFactory

# 使用zinfra.interfaces避免对zcore的依赖违规
try:
    from zinfra.interfaces import IDataManager
except ImportError:
    # 创建占位符类以保持兼容性
    class IDataManager:
        pass

    IDataManager = IDataManager

__all__ = [
    "AuditServiceContainer",
    "Container",
    "IDataManager",
    "ServiceBootstrap",
    # "ServiceFactory",  # 移除导出，避免循环依赖
    "get_container",
]
