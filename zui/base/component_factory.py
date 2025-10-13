"""UI组件工厂

根据 qianyi-2.md 文档的架构统一设计要求，实现统一的组件工厂。
负责创建和管理UI组件实例，支持依赖注入和配置管理。
"""

from typing import TypeVar

from share.interfaces.i_ui_component import IUIComponent
from share.types.ui_types import ComponentMetadata
from zinfra.base.factory_base import SingletonFactory

T = TypeVar("T", bound=IUIComponent)


class ComponentFactory(SingletonFactory[IUIComponent]):
    """UI组件工厂
    
    负责创建和管理UI组件实例，确保组件的正确初始化和依赖注入。
    """

    def __init__(self):
        super().__init__()
        self._component_registry: dict[str, type[IUIComponent]] = {}
        self._default_metadata: dict[str, ComponentMetadata] = {}

    def register_component(
        self,
        component_name: str,
        component_class: type[T],
        metadata: ComponentMetadata | None = None,
    ) -> None:
        """注册组件类型
        
        Args:
            component_name: 组件名称
            component_class: 组件类
            metadata: 默认元数据

        """
        self._component_registry[component_name] = component_class
        if metadata:
            self._default_metadata[component_name] = metadata

    def create_component(
        self,
        component_name: str,
        metadata: ComponentMetadata | None = None,
        **kwargs,
    ) -> IUIComponent:
        """创建组件实例
        
        Args:
            component_name: 组件名称
            metadata: 组件元数据（可选）
            **kwargs: 额外参数
            
        Returns:
            组件实例
            
        Raises:
            ValueError: 组件未注册

        """
        if component_name not in self._component_registry:
            raise ValueError(f"组件 '{component_name}' 未注册")

        component_class = self._component_registry[component_name]

        # 使用提供的元数据或默认元数据
        effective_metadata = metadata or self._default_metadata.get(component_name)

        # 创建组件实例
        try:
            component = component_class(metadata=effective_metadata, **kwargs)
        except TypeError:
            # 兼容旧版本组件（不支持metadata参数）
            component = component_class(**kwargs)

        return component

    def _create_instance(self, **kwargs) -> IUIComponent:
        """工厂基类要求的实例创建方法
        
        这里不直接创建实例，而是要求使用 create_component 方法
        """
        raise NotImplementedError(
            "请使用 create_component 方法创建组件实例",
        )

    def get_registered_components(self) -> dict[str, type[IUIComponent]]:
        """获取所有已注册的组件"""
        return self._component_registry.copy()

    def is_component_registered(self, component_name: str) -> bool:
        """检查组件是否已注册"""
        return component_name in self._component_registry

    def unregister_component(self, component_name: str) -> None:
        """取消注册组件"""
        self._component_registry.pop(component_name, None)
        self._default_metadata.pop(component_name, None)
