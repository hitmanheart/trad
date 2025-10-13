"""统一UI组件接口定义

根据 qianyi-2.md 文档的架构统一设计要求，定义统一的UI组件接口。
这是实现"零适配器原则"和"向后兼容保证"的核心接口。
"""

from abc import ABC, abstractmethod
from typing import Any

from share.types.ui_types import ComponentMetadata, ComponentStatus, RenderContext


class IUIComponent(ABC):
    """统一UI组件接口
    
    所有UI组件必须实现此接口，确保架构一致性和可测试性。
    支持依赖注入、状态管理和统一渲染。
    """

    @abstractmethod
    def __init__(self, metadata: ComponentMetadata | None = None) -> None:
        """初始化组件
        
        Args:
            metadata: 组件元数据，包含名称、依赖等信息

        """

    @abstractmethod
    def render(self, context: RenderContext | None = None) -> Any:
        """统一渲染接口
        
        Args:
            context: 渲染上下文，包含页面信息、用户权限等
            
        Returns:
            渲染结果（具体类型由实现决定）

        """

    @abstractmethod
    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足
        
        Returns:
            True: 所有依赖已满足
            False: 存在未满足的依赖

        """

    @abstractmethod
    def inject_service(self, service_name: str, service_instance: Any) -> None:
        """注入服务依赖
        
        Args:
            service_name: 服务名称
            service_instance: 服务实例

        """

    @abstractmethod
    def get_service(self, service_name: str) -> Any:
        """获取已注入的服务
        
        Args:
            service_name: 服务名称
            
        Returns:
            服务实例
            
        Raises:
            KeyError: 服务未注册

        """

    @property
    @abstractmethod
    def metadata(self) -> ComponentMetadata | None:
        """组件元数据"""

    @property
    @abstractmethod
    def status(self) -> ComponentStatus:
        """组件状态"""

    def activate(self) -> bool:
        """激活组件
        
        Returns:
            True: 激活成功
            False: 激活失败

        """
        return True

    @abstractmethod
    def deactivate(self) -> None:
        """去激活组件"""
