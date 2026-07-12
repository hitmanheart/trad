"""组件注册表模块

提供UI组件的注册、管理和查找功能：
- 组件注册和注销
- 组件实例管理
- 组件依赖解析
- 组件生命周期管理
"""

from typing import Protocol

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

COMPONENT_REGISTRY_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


JsonDict = dict[str, object]


class _ComponentFactory(Protocol):
    __name__: str
    __module__: str

    def __call__(self, **kwargs: object) -> object: ...


class ComponentRegistry(UnifiedBaseManager):
    """组件注册表

    管理所有UI组件的注册、实例化和生命周期
    """

    def _initialize(self, **kwargs: object) -> None:
        """初始化组件注册表

        Args:
            **kwargs: 初始化参数

        """
        self._components: dict[str, _ComponentFactory] = {}
        self._instances: dict[str, object] = {}
        self._component_dependencies: dict[str, list[str]] = {}

    def register_component(
        self,
        name: str,
        component_class: _ComponentFactory,
        dependencies: list[str] | None = None,
    ) -> None:
        """注册组件

        Args:
            name: 组件名称
            component_class: 组件类
            dependencies: 依赖的组件名称列表

        """
        if name in self._components:
            self.logger.warning("组件 %s 已存在，将被覆盖", name)

        self._components[name] = component_class
        self._component_dependencies[name] = dependencies or []

        self.logger.info("组件已注册: %s", name)

    def unregister_component(self, name: str) -> None:
        """注销组件

        Args:
            name: 组件名称

        """
        if name in self._components:
            # 清理实例
            if name in self._instances:
                del self._instances[name]

            # 清理注册信息
            del self._components[name]
            if name in self._component_dependencies:
                del self._component_dependencies[name]

            self.logger.info("组件已注销: %s", name)
        else:
            self.logger.warning("尝试注销不存在的组件: %s", name)

    def get_component(self, name: str, **kwargs: object) -> object | None:
        """获取组件实例

        Args:
            name: 组件名称
            **kwargs: 组件初始化参数

        Returns:
            组件实例，如果不存在则返回None

        """
        if name not in self._components:
            self.logger.error("组件不存在: %s", name)
            return None

        # 如果已有实例，直接返回
        if name in self._instances:
            return self._instances[name]

        try:
            # 解析依赖
            dependencies = self._resolve_dependencies(name)

            # 创建实例
            component_class = self._components[name]
            instance = component_class(**kwargs)

            # 注入依赖
            for dep_name, dep_instance in dependencies.items():
                if hasattr(instance, dep_name):
                    setattr(instance, dep_name, dep_instance)

            # 缓存实例
            self._instances[name] = instance

            self.logger.info("组件实例已创建: %s", name)
            return instance

        except COMPONENT_REGISTRY_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("创建组件实例失败 %s: %s", name, e)
            return None

    def _resolve_dependencies(self, name: str) -> JsonDict:
        """解析组件依赖

        Args:
            name: 组件名称

        Returns:
            依赖实例字典

        """
        dependencies: JsonDict = {}
        dep_names = self._component_dependencies.get(name, [])

        for dep_name in dep_names:
            dep_instance = self.get_component(dep_name)
            if dep_instance is not None:
                dependencies[dep_name] = dep_instance
            else:
                self.logger.warning("无法解析依赖 %s for 组件 %s", dep_name, name)

        return dependencies

    def list_components(self) -> list[str]:
        """获取所有已注册的组件名称

        Returns:
            组件名称列表

        """
        return list(self._components.keys())

    def has_component(self, name: str) -> bool:
        """检查组件是否已注册

        Args:
            name: 组件名称

        Returns:
            bool: 组件是否存在

        """
        return name in self._components

    def clear_instances(self) -> None:
        """清理所有组件实例"""
        self._instances.clear()
        self.logger.info("所有组件实例已清理")

    def clear_all(self) -> None:
        """清理所有注册信息和实例"""
        self._components.clear()
        self._instances.clear()
        self._component_dependencies.clear()
        self.logger.info("组件注册表已清空")

    def get_component_info(self, name: str) -> JsonDict | None:
        """获取组件信息

        Args:
            name: 组件名称

        Returns:
            组件信息字典

        """
        if name not in self._components:
            return None

        return {
            "name": name,
            "class": self._components[name].__name__,
            "module": self._components[name].__module__,
            "dependencies": self._component_dependencies.get(name, []),
            "has_instance": name in self._instances,
        }

    def get_registry_status(self) -> JsonDict:
        """获取注册表状态信息

        Returns:
            dict: 注册表状态信息

        """
        return {
            "total_components": len(self._components),
            "active_instances": len(self._instances),
            "components": [self.get_component_info(name) for name in self._components.keys()],
        }

    def _get_default_config(self) -> JsonDict:
        """获取组件注册表的默认配置

        Returns:
            dict: 默认配置

        """
        return {
            "component_registry": {
                "auto_resolve_dependencies": True,
                "lazy_loading": True,
                "cache_instances": True,
                "max_instances": 100,
                "dependency_timeout": 30,
                "enable_circular_dependency_check": True,
            },
        }


# 全局组件注册表实例
_component_registry: ComponentRegistry | None = None


def get_component_registry() -> ComponentRegistry:
    """获取全局组件注册表实例

    Returns:
        ComponentRegistry: 组件注册表实例

    """
    global _component_registry
    if _component_registry is None:
        _component_registry = ComponentRegistry()
    return _component_registry


def register_component(
    name: str,
    component_class: _ComponentFactory,
    dependencies: list[str] | None = None,
) -> None:
    """注册组件的便捷函数

    Args:
        name: 组件名称
        component_class: 组件类
        dependencies: 依赖的组件名称列表

    """
    registry = get_component_registry()
    registry.register_component(name, component_class, dependencies)


def get_component(name: str, **kwargs: object) -> object | None:
    """获取组件实例的便捷函数

    Args:
        name: 组件名称
        **kwargs: 组件初始化参数

    Returns:
        组件实例

    """
    registry = get_component_registry()
    return registry.get_component(name, **kwargs)
