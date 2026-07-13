"""工厂基类模块

提供工厂模式的基类实现，支持对象创建、注册和管理。
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Generic, TypeVar

from share.exceptions.core_exceptions import FactoryError

T = TypeVar("T")
JsonDict = dict[str, object]


@dataclass(frozen=True)
class FactoryRegistration(Generic[T]):
    """工厂注册项。"""

    cls: type[T]
    args: tuple[object, ...]
    kwargs: JsonDict


class BaseFactory(ABC, Generic[T]):
    """基础工厂类

    提供对象创建的基本功能，支持类型注册和实例管理。
    """

    def __init__(
        self,
        name: str,
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """初始化基础工厂

        Args:
            name: 工厂名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        self._name = name
        self._config: JsonDict = dict(config) if config is not None else {}
        self._logger = logger or logging.getLogger(name)
        self._registry: dict[str, FactoryRegistration[T]] = {}
        self._instances: dict[str, T] = {}

    @property
    def name(self) -> str:
        """获取工厂名称

        Returns:
            str: 工厂名称
        """
        return self._name

    @property
    def config(self) -> JsonDict:
        """获取配置

        Returns:
            dict[str, object]: 配置字典
        """
        return self._config.copy()

    def register(self, key: str, cls: type[T], *args: object, **kwargs: object) -> None:
        """注册类型

        Args:
            key: 类型标识符
            cls: 类型类
            *args: 构造参数
            **kwargs: 构造关键字参数

        Raises:
            FactoryError: 如果注册失败
        """
        if key in self._registry:
            self._logger.warning("类型 %s 已存在，将被覆盖", key)

        try:
            self._registry[key] = FactoryRegistration(cls=cls, args=args, kwargs=dict(kwargs))
            self._logger.info("注册类型 %s: %s", key, cls.__name__)
        except AttributeError as e:
            raise FactoryError(f"注册类型失败: {e}") from e

    def unregister(self, key: str) -> None:
        """注销类型

        Args:
            key: 类型标识符

        Raises:
            FactoryError: 如果注销失败
        """
        if key not in self._registry:
            self._logger.warning("类型 %s 不存在", key)
            return

        try:
            cls_name = self._registry[key].cls.__name__
            del self._registry[key]

            # 同时移除对应的实例
            if key in self._instances:
                del self._instances[key]

            self._logger.info("注销类型 %s: %s", key, cls_name)

        except (KeyError, AttributeError) as e:
            raise FactoryError(f"注销类型失败: {e}") from e

    def create(self, key: str, *args: object, **kwargs: object) -> T:
        """创建对象实例

        Args:
            key: 类型标识符
            *args: 额外的构造参数
            **kwargs: 额外的构造关键字参数

        Returns:
            T: 创建的对象实例

        Raises:
            FactoryError: 如果创建失败
        """
        try:
            if key not in self._registry:
                raise FactoryError(f"未注册的类型: {key}")

            registry_info = self._registry[key]
            cls = registry_info.cls

            # 合并参数
            merged_args = registry_info.args + args
            merged_kwargs = {**registry_info.kwargs, **kwargs}

            # 创建实例
            instance = cls(*merged_args, **merged_kwargs)
            self._logger.info("创建实例 %s: %s", key, cls.__name__)

            return instance

        except (FactoryError, RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            raise FactoryError(f"创建实例失败: {e}") from e

    def get_instance(
        self, key: str, create_if_not_exists: bool = True, *args: object, **kwargs: object
    ) -> T | None:
        """获取对象实例（单例模式）

        Args:
            key: 类型标识符
            create_if_not_exists: 如果不存在是否创建，默认为True
            *args: 构造参数
            **kwargs: 构造关键字参数

        Returns:
            Optional[T]: 对象实例，如果不存在且不创建则返回None

        Raises:
            FactoryError: 如果获取失败
        """
        try:
            if key in self._instances:
                return self._instances[key]

            if create_if_not_exists:
                instance = self.create(key, *args, **kwargs)
                self._instances[key] = instance
                return instance

            return None

        except (FactoryError, RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            raise FactoryError(f"获取实例失败: {e}") from e

    def destroy_instance(self, key: str) -> None:
        """销毁对象实例

        Args:
            key: 类型标识符

        Raises:
            FactoryError: 如果销毁失败
        """
        try:
            if key not in self._instances:
                self._logger.warning("实例 %s 不存在", key)
                return

            # 调用实例的销毁方法（如果存在）
            instance = self._instances[key]
            if hasattr(instance, "destroy") and callable(instance.destroy):
                instance.destroy()

            del self._instances[key]
            self._logger.info("销毁实例 %s", key)

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            raise FactoryError(f"销毁实例失败: {e}") from e

    def clear_instances(self) -> None:
        """清除所有对象实例

        销毁所有已创建的实例。
        """
        keys = list(self._instances.keys())
        for key in keys:
            self.destroy_instance(key)

        self._logger.info("清除所有实例")

    def list_registered_types(self) -> dict[str, str]:
        """列出所有已注册的类型

        Returns:
            Dict[str, str]: 类型标识符到类名的映射
        """
        return {key: info.cls.__name__ for key, info in self._registry.items()}

    def list_instances(self) -> dict[str, str]:
        """列出所有已创建的实例

        Returns:
            Dict[str, str]: 实例标识符到类名的映射
        """
        return {key: type(instance).__name__ for key, instance in self._instances.items()}

    def has_type(self, key: str) -> bool:
        """检查是否已注册类型

        Args:
            key: 类型标识符

        Returns:
            bool: 是否已注册
        """
        return key in self._registry

    def has_instance(self, key: str) -> bool:
        """检查是否已创建实例

        Args:
            key: 类型标识符

        Returns:
            bool: 是否已创建
        """
        return key in self._instances

    def update_config(self, config: Mapping[str, object]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        self._config.update(dict(config))
        self._logger.info("更新工厂 %s 的配置", self._name)

    @abstractmethod
    def _validate_type(self, cls: type[T]) -> None:
        """验证类型

        子类应该重写此方法来实现特定的类型验证逻辑。

        Args:
            cls: 要验证的类型类

        Raises:
            FactoryError: 如果类型无效
        """
        pass

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 工厂的字符串表示
        """
        registered_count = len(self._registry)
        instance_count = len(self._instances)
        return f"{self._name} (注册类型: {registered_count}, 实例: {instance_count})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 工厂的表示形式
        """
        return (
            f"<{self.__class__.__name__} name={self._name} "
            f"registered_types={len(self._registry)} "
            f"instances={len(self._instances)}>"
        )


class FactoryRegistry:
    """工厂注册表

    提供全局的工厂注册和管理功能。
    """

    def __init__(self) -> None:
        self._factories: dict[str, BaseFactory[object]] = {}

    def register_factory(self, name: str, factory: BaseFactory[object]) -> None:
        """注册工厂

        Args:
            name: 工厂名称
            factory: 工厂实例

        Raises:
            FactoryError: 如果注册失败
        """
        if name in self._factories:
            raise FactoryError(f"工厂 {name} 已存在")

        self._factories[name] = factory

    def get_factory(self, name: str) -> BaseFactory[object]:
        """获取工厂

        Args:
            name: 工厂名称

        Returns:
            BaseFactory: 工厂实例

        Raises:
            FactoryError: 如果工厂不存在
        """
        if name not in self._factories:
            raise FactoryError(f"工厂 {name} 不存在")

        return self._factories[name]

    def list_factories(self) -> dict[str, str]:
        """列出所有工厂

        Returns:
            Dict[str, str]: 工厂名称到类型的映射
        """
        return {name: type(factory).__name__ for name, factory in self._factories.items()}

    def has_factory(self, name: str) -> bool:
        """检查是否存在工厂

        Args:
            name: 工厂名称

        Returns:
            bool: 是否存在
        """
        return name in self._factories


class SingletonFactory(BaseFactory[T]):
    """单例工厂类

    提供单例模式的工厂实现，确保每个类型只有一个实例。
    """

    def __init__(
        self,
        name: str,
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """初始化单例工厂

        Args:
            name: 工厂名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        super().__init__(name, config, logger)

    def create(self, key: str, *args: object, **kwargs: object) -> T:
        instance = self._instances.get(key)
        if instance is not None:
            return instance

        instance = super().create(key, *args, **kwargs)
        self._instances[key] = instance
        return instance

    def _validate_type(self, cls: type[T]) -> None:
        """验证类型

        Args:
            cls: 要验证的类型类

        Raises:
            FactoryError: 如果类型无效
        """
        # 单例工厂不需要特殊验证
        pass
