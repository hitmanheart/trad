"""服务定位器实现
提供简化的服务访问接口, 封装依赖注入容器的复杂性.
"""

from typing import TypeVar

# 导入正确的容器类
from .dependency_injection_container import Container, get_container

T = TypeVar("T")


class ServiceLocator:
    """服务定位器
    提供简化的服务访问接口, 内部使用依赖注入容器.
    支持缓存和延迟初始化.
    """

    def __init__(self, container: Container):
        self._container = container
        self._cache: dict[str, object] = {}

        # 为缓存统一契约测试提供兼容性
        try:
            # 动态导入缓存策略管理器
            import importlib

            from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter

            cache_module = importlib.import_module("zinfra.persistence.cache_strategy_manager")
            get_cache_strategy_manager = cache_module.get_cache_strategy_manager

            cache_strategy_manager = get_cache_strategy_manager()
            cache_manager = cache_strategy_manager.get_cache_manager("service_locator")
            self._cache_manager: CacheCompatibilityAdapter | None = CacheCompatibilityAdapter(cache_manager)
        except (ImportError, ModuleNotFoundError, AttributeError):
            # 如果导入失败，设置为None
            self._cache_manager = None

    def _get_service_key(self, service_type: type, name: str | None = None) -> str:
        """获取服务键"""
        # 处理Union类型和其他特殊类型
        if hasattr(service_type, "__qualname__"):
            return f"{service_type.__module__}.{service_type.__qualname__}:{name or ''}"
        elif hasattr(service_type, "__name__"):
            return (
                f"{getattr(service_type, '__module__', 'unknown')}."
                f"{service_type.__name__}:{name or ''}"
            )
        else:
            # 对于Union类型等特殊类型，使用字符串表示
            return (
                f"{getattr(service_type, '__module__', 'unknown')}.{str(service_type)}:{name or ''}"
            )

    def get(self, service_type: type[T] | str, name: str | None = None) -> T:
        """获取服务实例

        Args:
            service_type: 服务类型或服务名称字符串
            name: 服务名称

        Returns:
            服务实例
        """
        # 如果是字符串类型，需要特殊处理
        if isinstance(service_type, str):
            # 对于字符串类型的服务名称，我们可能需要使用容器的其他方法
            # 这里我们假设容器有相应的方法来处理字符串类型
            # 由于dependency_injection_container.Container不直接支持字符串类型，
            # 我们需要找到一个合适的解决方案
            raise NotImplementedError("字符串类型的服务名称暂不支持")
        else:
            return self._container.resolve(service_type, name)

    def try_get(self, service_type: type[T] | str, name: str | None = None) -> T | None:
        """尝试获取服务实例

        Args:
            service_type: 服务类型或服务名称字符串
            name: 服务名称

        Returns:
            服务实例, 失败返回None
        """
        try:
            return self.get(service_type, name)
        except Exception:
            return None

    def is_registered(self, service_type: type, name: str | None = None) -> bool:
        """检查服务是否已注册

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            是否已注册
        """
        if hasattr(self._container, "is_registered"):
            return self._container.is_registered(service_type, name)  # type: ignore[call-arg,attr-defined]
        return False

    def get_cached(self, service_type: type[T], name: str | None = None) -> T:
        """获取缓存的服务实例
        注意: 只适用于单例服务, 会缓存第一次获取的实例.

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例
        """
        key = self._get_service_key(service_type, name)
        if key not in self._cache:
            self._cache[key] = self.get(service_type, name)
        return self._cache[key]  # type: ignore[return-value]

    def clear_cache(self) -> None:
        """清除缓存"""
        self._cache.clear()

    # 兼容口径：部分调用方会在初始化时注入 AppConfig
    def set_config(self, config: object) -> None:
        """注入配置（兼容旧接口，无副作用）"""
        self._config = config

    @staticmethod
    def get_instance():
        """兼容旧口径，返回全局 ServiceLocator 实例。"""
        return get_service_locator()


# 全局服务定位器实例
_global_locator: ServiceLocator | None = None


def get_service_locator() -> ServiceLocator:
    """获取全局服务定位器
    Returns:
        全局服务定位器实例
    """
    global _global_locator
    if _global_locator is None:
        container = get_container()
        _global_locator = ServiceLocator(container)
    return _global_locator


def reset_service_locator() -> None:
    """重置全局服务定位器（主要用于测试）"""
    global _global_locator
    if _global_locator is not None:
        _global_locator.clear_cache()
    _global_locator = None


# 便捷函数
def get_service(service_type: type[T] | str, name: str | None = None) -> T:
    """获取服务实例的便捷函数
    Args:
        service_type: 服务类型或服务名称字符串
        name: 服务名称

    Returns:
        服务实例
    """
    return get_service_locator().get(service_type, name)


def try_get_service(service_type: type[T] | str, name: str | None = None) -> T | None:
    """尝试获取服务实例的便捷函数
    Args:
        service_type: 服务类型或服务名称字符串
        name: 服务名称

    Returns:
        服务实例, 失败返回None
    """
    return get_service_locator().try_get(service_type, name)
