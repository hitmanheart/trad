"""路径: zui/base/component_factory.py
文件: component_factory.py
功能: UI 组件工厂 (注册/创建/元数据读取) + 孤例入口
"""

from __future__ import annotations

import threading
from typing import Any, TypeVar

from share.interfaces.i_ui_component import IUIComponent
from share.types.ui_types import ComponentMetadata
from zinfra.base.factory_base import SingletonFactory

T = TypeVar("T", bound=IUIComponent)


class ComponentFactory(SingletonFactory[IUIComponent]):
    """UI component factory.

    Registers component classes and creates instances. Provides a no-arg singleton entrypoint
    for legacy contracts/tests.
    """

    _singleton_instance: ComponentFactory | None = None
    _singleton_lock = threading.RLock()

    def __init__(self) -> None:
        super().__init__(name=self.__class__.__name__)
        self._component_registry: dict[str, type[IUIComponent]] = {}
        self._default_metadata: dict[str, ComponentMetadata] = {}

    @classmethod
    def get_instance(cls) -> ComponentFactory:  # type: ignore[override]
        """Global singleton (contract: no args)."""
        if cls._singleton_instance is not None:
            return cls._singleton_instance
        with cls._singleton_lock:
            if cls._singleton_instance is None:
                cls._singleton_instance = cls()
        return cls._singleton_instance

    def register_component(
        self,
        component_name: str,
        component_class: type[T],
        metadata: ComponentMetadata | None = None,
    ) -> None:
        """Register a component class."""
        self._component_registry[component_name] = component_class
        if metadata is not None:
            self._default_metadata[component_name] = metadata

    def create_component(
        self,
        component_name: str,
        metadata: ComponentMetadata | None = None,
        **kwargs: Any,
    ) -> IUIComponent:
        """Create a component instance by name."""
        if component_name not in self._component_registry:
            raise ValueError(f"Component not registered: {component_name}")

        component_class = self._component_registry[component_name]
        effective_metadata = metadata or self._default_metadata.get(component_name)

        try:
            return component_class(metadata=effective_metadata, **kwargs)
        except TypeError:
            return component_class(**kwargs)

    def get_component_metadata(self, component_name: str) -> ComponentMetadata:
        """Return component metadata; prefer component-defined metadata."""
        if component_name not in self._component_registry:
            raise ValueError(f"Component not registered: {component_name}")

        component_class = self._component_registry[component_name]
        try:
            component = component_class()
        except TypeError:
            component = self.create_component(component_name)

        metadata = getattr(component, "metadata", None)
        if not isinstance(metadata, ComponentMetadata):
            raise ValueError(f"Component has no valid metadata: {component_name}")
        return metadata

    def _create_instance(self, **kwargs) -> IUIComponent:
        raise NotImplementedError("Use create_component() instead")

    def get_registered_components(self) -> dict[str, type[IUIComponent]]:
        return self._component_registry.copy()

    def is_component_registered(self, component_name: str) -> bool:
        return component_name in self._component_registry

    def unregister_component(self, component_name: str) -> None:
        self._component_registry.pop(component_name, None)
        self._default_metadata.pop(component_name, None)
