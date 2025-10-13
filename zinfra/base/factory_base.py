"""Factory Base Classes - 工厂基类模块
提供标准化的工厂基类、混入和接口，确保所有工厂类实现的一致性。包括单例模式、线程安全、配置注入和测试支持
"""
from abc import ABC, abstractmethod
from threading import RLock
from typing import Any, Generic, Protocol, TypeVar, runtime_checkable

T = TypeVar("T")


class FactoryError(Exception):
    """工厂相关异常基类"""



class InstanceCreationError(FactoryError):
    """实例创建失败异常"""



@runtime_checkable
class IFactory(Protocol[T]):
    """工厂接口协议"""

    def get_instance(self, **kwargs) -> T:
        """获取实例

        Args:
            **kwargs: 获取参数

        Returns:
            实例对象

        Raises:
            InstanceCreationError: 实例获取失败

        """
        ...


class SingletonFactory(Generic[T]):
    """单例工厂基类"""

    _instance: Any | None = None
    _lock: RLock = RLock()

    def __init__(self, config: dict | None = None):
        self._config = config or {}

    def update_config(self, config: dict):
        """更新配置"""
        if self._config is None:
            self._config = {}
        self._config.update(config)

    @classmethod
    def get_instance(cls, **kwargs) -> T:
        """获取单例实例

        Args:
            **kwargs: 传递给_create_instance的参数

        Returns:
            单例实例

        Raises:
            InstanceCreationError: 实例创建失败

        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    try:
                        # 创建工厂实例并调用_create_instance
                        factory = cls()
                        cls._instance = factory._create_instance(**kwargs)
                    except Exception as e:
                        raise InstanceCreationError(f"创建实例失败: {e}") from e
        return cls._instance

    @abstractmethod
    def _create_instance(self, **kwargs) -> T:
        """创建实例的抽象方法

        Args:
            **kwargs: 创建参数

        Returns:
            创建的实例

        """


class BaseFactory(ABC, Generic[T]):
    """基础工厂类"""

    def __init__(self):
        self._instances: dict[str, T] = {}
        self._lock = RLock()

    def get_instance(self, instance_key: str | None = None, **kwargs) -> T:
        """获取实例（支持缓存）"""
        with self._lock:
            if instance_key and instance_key in self._instances:
                return self._instances[instance_key]
            instance = self.create(**kwargs)
            if instance_key:
                self._instances[instance_key] = instance
            return instance

    @abstractmethod
    def create(self, **kwargs) -> T:
        """创建实例的抽象方法"""


class ThreadSafeFactory(BaseFactory[T]):
    """线程安全工厂类"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._instance_locks: dict[str, RLock] = {}
        self._locks_lock = RLock()


class FactoryRegistry:
    """工厂注册器"""

    _factories: dict[str, type] = {}

    @classmethod
    def register(cls, name: str, factory_class: type):
        """注册工厂

        Args:
            name: 工厂名称
            factory_class: 工厂类

        """
        cls._factories[name] = factory_class

    @classmethod
    def get_factory_names(cls) -> list[str]:
        """获取所有注册的工厂名称"""
        return list(cls._factories.keys())
