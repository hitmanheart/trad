"""依赖注入实现
提供轻量级的依赖注入容器实现，支持：
- 简单易用的API
- 生命周期管理
- 循环依赖检查
- 配置注入

使用示例:
```python
from zinfra.di import Container, get_container
from share.interfaces import IUnifiedDataManager

# 注册组件
container = get_container()
container.register(IUnifiedDataManager, create_unified_data_manager)

# 解析组件
data_manager = container.resolve(IUnifiedDataManager)
```
"""

# 依赖注入模块初始化
# 按字母顺序排列
# 移除对service_factory的导入，避免循环依赖
# from .service_factory import ServiceFactory
from .bootstrap import get_container
from .container import Container
from .service_bootstrap import ServiceBootstrap

__all__ = [
    "Container",
    "ServiceBootstrap",
    # "ServiceFactory",  # 移除导出，避免循环依赖
    "get_container",
]
