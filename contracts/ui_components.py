"""
UI组件契约定义
定义子页面组件的标准接口和数据结构
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ComponentStatus(Enum):
    """组件状态枚举"""
    ACTIVE = "active"
    INACTIVE = "inactive" 
    ERROR = "error"


@dataclass
class ComponentMetadata:
    """组件元数据"""
    name: str
    display_name: str
    description: str
    version: str = "1.0.0"
    dependencies: list[str] = None
    
    def __post_init__(self):
        if self.dependencies is None:
            self.dependencies = []


@dataclass
class RenderContext:
    """渲染上下文"""
    page_name: str
    tab_name: str | None = None
    user_permissions: list[str] = None
    session_data: dict[str, Any] = None
    
    def __post_init__(self):
        if self.user_permissions is None:
            self.user_permissions = []
        if self.session_data is None:
            self.session_data = {}


class SubPageComponent(ABC):
    """
    子页面组件基类
    定义所有子组件必须实现的标准接口
    """
    
    def __init__(self, metadata: ComponentMetadata):
        self.metadata = metadata
        self.status = ComponentStatus.INACTIVE
        self._services: dict[str, Any] = {}
    
    @abstractmethod
    def render(self, context: RenderContext) -> None:
        """
        渲染组件内容
        
        Args:
            context: 渲染上下文，包含页面信息和用户数据
        """
        pass
    
    @abstractmethod
    def validate_dependencies(self) -> bool:
        """
        验证组件依赖是否满足
        
        Returns:
            bool: 依赖验证结果
        """
        pass
    
    def inject_service(self, service_name: str, service_instance: Any) -> None:
        """
        注入服务依赖
        
        Args:
            service_name: 服务名称
            service_instance: 服务实例
        """
        self._services[service_name] = service_instance
    
    def get_service(self, service_name: str) -> Any:
        """
        获取注入的服务
        
        Args:
            service_name: 服务名称
            
        Returns:
            Any: 服务实例
            
        Raises:
            KeyError: 服务未注册时抛出
        """
        if service_name not in self._services:
            raise KeyError(f"Service '{service_name}' not registered")
        return self._services[service_name]
    
    def activate(self) -> bool:
        """
        激活组件
        
        Returns:
            bool: 激活是否成功
        """
        try:
            if self.validate_dependencies():
                self.status = ComponentStatus.ACTIVE
                return True
            else:
                self.status = ComponentStatus.ERROR
                return False
        except Exception:
            self.status = ComponentStatus.ERROR
            return False
    
    def deactivate(self) -> None:
        """停用组件"""
        self.status = ComponentStatus.INACTIVE


class ExtendedPageFactory:
    """
    扩展的页面工厂接口定义
    支持子组件注册和管理
    """
    
    def register_sub_component(
        self, 
        parent_page: str, 
        component: SubPageComponent
    ) -> bool:
        """
        注册子组件到指定页面
        
        Args:
            parent_page: 父页面名称
            component: 子组件实例
            
        Returns:
            bool: 注册是否成功
        """
        pass
    
    def get_sub_components(self, page_name: str) -> list[SubPageComponent]:
        """
        获取指定页面的所有子组件
        
        Args:
            page_name: 页面名称
            
        Returns:
            List[SubPageComponent]: 子组件列表
        """
        pass
    
    def render_with_sub_components(
        self, 
        page_name: str, 
        context: RenderContext
    ) -> None:
        """
        渲染页面及其子组件
        
        Args:
            page_name: 页面名称
            context: 渲染上下文
        """
        pass


# I/O 对齐矩阵类型定义
ComponentRegistry = dict[str, list[SubPageComponent]]
ServiceRegistry = dict[str, Any]
RenderFunction = Callable[[RenderContext], None]