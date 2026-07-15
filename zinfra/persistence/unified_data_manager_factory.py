"""统一数据管理器工厂类

本模块提供统一的数据管理器创建和管理功能，遵循项目标准工厂模式。
统一管理全局实例，确保架构一致性和线程安全。
实现Share层IDataManagerFactory接口，解决循环依赖问题。
"""

import logging
from collections.abc import Callable, Mapping
from threading import RLock
from typing import cast

from share.interfaces.i_data_manager_factory import IDataManagerFactory
from share.interfaces.i_unified_data_manager import IUnifiedDataManager


def _as_optional_str(value: object, field_name: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise TypeError(f"{field_name} must be str | None")


FactoryConfig = dict[str, object]


def _as_optional_config(value: object) -> FactoryConfig | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError("config must be dict[str, object] | None")
    return dict(value)


_IGNORED_LEGACY_KWARGS = {"source"}


class UnifiedDataManagerFactory(IDataManagerFactory):
    """UnifiedDataManager工厂类

    支持：
    - 单例模式：默认返回单例实例
    - 多实例管理：通过instance_key参数管理命名实例
    - 强制新建：通过force_new参数强制创建新实例
    - 递归防护：防止循环创建导致的无限递归
    - Share层接口：实现IDataManagerFactory接口
    """

    # 类级别的多实例管理
    _managers: dict[str, IUnifiedDataManager] = {}
    _managers_lock = RLock()
    _default_instance: IUnifiedDataManager | None = None

    # 递归防护机制
    _creating = False
    _creation_lock = RLock()

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
        indicator_calculator: object | None = None,
    ) -> None:
        """初始化工厂

        Args:
            config: 配置字典
            logger: 日志记录器（可选）

        """
        self._name = self.__class__.__name__
        self._config: FactoryConfig = dict(config or {})
        self._indicator_calculator = indicator_calculator
        self.logger = self._logger
        self.logger.info("初始化%s", self.__class__.__name__)

    @property
    def config(self) -> FactoryConfig:
        """获取工厂配置副本。"""
        return self._config.copy()

    @property
    def _logger(self) -> logging.Logger:
        return logging.getLogger(self._name)

    def _create_instance(
        self,
        *,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader: object = None,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: object | None = None,
        **kwargs: object,
    ) -> IUnifiedDataManager:
        """创建UnifiedDataManager实例

        Args:
            **kwargs: 传递给UnifiedDataManager的参数

        Returns:
            UnifiedDataManager实例

        Raises:
            RuntimeError: 检测到递归创建时抛出

        """
        # 递归防护检查
        with self._creation_lock:
            if self._creating:
                error_msg = "检测到UnifiedDataManager递归创建，可能存在循环依赖。请检查初始化逻辑。"
                self.logger.error(error_msg)
                raise RuntimeError(error_msg)

            self._creating = True

        try:
            # 延迟导入避免循环依赖
            from zinfra.persistence.unified_data_manager import UnifiedDataManager

            # 获取配置 - 如果是类方法调用，使用默认配置
            unexpected = sorted(set(kwargs) - _IGNORED_LEGACY_KWARGS)
            if unexpected:
                raise TypeError(f"unsupported UnifiedDataManager kwargs: {unexpected}")

            merged_config = {**self.config, **(config or {})}

            self.logger.info("创建UnifiedDataManager实例，配置: %s", merged_config)
            return UnifiedDataManager(
                base_path=base_path,
                cache_dir=cache_dir,
                data_loader=data_loader,
                config=merged_config,
                config_manager=config_manager,
                logger=logger,
                indicator_calculator=self._indicator_calculator,
            )
        except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("创建UnifiedDataManager实例失败: %s", e)
            raise
        finally:
            # 确保在任何情况下都重置创建标志
            with self._creation_lock:
                self._creating = False

    @staticmethod
    def get_instance(
        instance_key: str = "default",
        force_new: bool = False,
        **kwargs: object,
    ) -> IUnifiedDataManager:
        """获取UnifiedDataManager实例（契约：支持单例 + 多实例 + force_new）。

        注意：该方法同时作为类方法/实例方法入口使用（测试与旧调用方均依赖）。
        """
        factory = resolve_unified_data_manager_factory()
        if not isinstance(factory, UnifiedDataManagerFactory):
            raise TypeError("get_unified_data_manager_factory returned unexpected factory type")
        base_path = _as_optional_str(kwargs.pop("base_path", None), "base_path")
        cache_dir = _as_optional_str(kwargs.pop("cache_dir", None), "cache_dir")
        data_loader = kwargs.pop("data_loader", None)
        config = _as_optional_config(kwargs.pop("config", None))
        config_manager = kwargs.pop("config_manager", None)
        logger = kwargs.pop("logger", None)

        with UnifiedDataManagerFactory._managers_lock:
            if instance_key == "default":
                if UnifiedDataManagerFactory._default_instance is not None and not force_new:
                    return UnifiedDataManagerFactory._default_instance

                UnifiedDataManagerFactory._default_instance = factory.create_instance(
                    base_path=base_path,
                    cache_dir=cache_dir,
                    data_loader=data_loader,
                    config=config,
                    config_manager=config_manager,
                    logger=logger,
                    **kwargs,
                )
                return UnifiedDataManagerFactory._default_instance

            if instance_key in UnifiedDataManagerFactory._managers and not force_new:
                return UnifiedDataManagerFactory._managers[instance_key]

            manager = factory.create_instance(
                base_path=base_path,
                cache_dir=cache_dir,
                data_loader=data_loader,
                config=config,
                config_manager=config_manager,
                logger=logger,
                **kwargs,
            )
            UnifiedDataManagerFactory._managers[instance_key] = manager
            return manager

    def create_instance(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader: object = None,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: object | None = None,
        **kwargs: object,
    ) -> IUnifiedDataManager:
        """创建数据管理器实例（Share层接口实现）

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例
            config: 配置字典
            **kwargs: 其他参数

        Returns:
            新的数据管理器实例
        """
        return self._create_instance(
            base_path=base_path,
            cache_dir=cache_dir,
            data_loader=data_loader,
            config=dict(config or {}),
            config_manager=config_manager,
            logger=logger,
            **kwargs,
        )

    def reset_factory(self) -> None:
        """重置工厂状态（Share层接口实现）"""
        self.clear_instances()

    def get_all_instances(self) -> dict[str, IUnifiedDataManager]:
        """获取所有管理的实例（Share层接口实现）

        Returns:
            实例字典，键为instance_key，值为实例
        """
        with self._managers_lock:
            result = dict(self._managers)
            if self._default_instance is not None:
                result["default"] = self._default_instance
            return result

    def remove_instance(self, instance_key: str = "default") -> bool:
        """移除指定实例（Share层接口实现）

        Args:
            instance_key: 实例标识键

        Returns:
            是否成功移除
        """
        if instance_key == "default":
            if self._default_instance is not None:
                self._default_instance = None
                return True
            return False

        with self._managers_lock:
            if instance_key in self._managers:
                del self._managers[instance_key]
                return True
            return False

    @classmethod
    def clear_instances(cls) -> None:
        """清除所有实例（主要用于测试）"""
        with cls._managers_lock:
            cls._managers.clear()
            cls._default_instance = None
            # 重置递归防护标志
            with cls._creation_lock:
                cls._creating = False
            logging.getLogger(cls.__name__).info("清除所有UnifiedDataManager实例")

    @classmethod
    def get_instance_count(cls) -> int:
        """获取当前实例数量"""
        count = len(cls._managers)
        if cls._default_instance is not None:
            count += 1
        return count

    @classmethod
    def get_instance_keys(cls) -> list[str]:
        """获取所有实例键名"""
        return list(cls._managers.keys())


_factory_lock = RLock()
_default_factory_provider: Callable[[], IDataManagerFactory] | None = None


def _resolve_default_unified_data_manager_factory() -> IDataManagerFactory:
    """Return the factory configured by the composition root."""
    with _factory_lock:
        provider = _default_factory_provider
    if provider is None:
        raise RuntimeError(
            "UnifiedDataManagerFactory 尚未由组合根配置；请先调用 "
            "bootstrap_app_services.register_di_lifecycle_services()"
        )
    return provider()


def configure_unified_data_manager_factory(
    provider: Callable[[], IDataManagerFactory],
) -> None:
    """Configure the default factory from the sole composition root."""
    global _default_factory_provider
    with _factory_lock:
        _default_factory_provider = provider


def clear_configured_unified_data_manager_factory() -> None:
    """Clear the composition-root provider when its owning container is reset."""
    global _default_factory_provider
    with _factory_lock:
        _default_factory_provider = None


def clear_configured_unified_data_manager_factory_for_tests() -> None:
    """Clear the composition-root provider for test isolation only."""
    clear_configured_unified_data_manager_factory()


def get_unified_data_manager_factory() -> IDataManagerFactory:
    """获取默认统一数据管理器工厂的兼容入口。"""
    return _resolve_default_unified_data_manager_factory()


def resolve_unified_data_manager_factory(
    data_manager_factory: IDataManagerFactory | None = None,
    *,
    owner: object | None = None,
) -> IDataManagerFactory:
    """Resolve the data-manager factory at one boundary: injected, owner, then default."""
    if data_manager_factory is not None:
        return data_manager_factory

    if owner is not None:
        injected = getattr(owner, "data_manager_factory", None)
        if injected is not None:
            return cast(IDataManagerFactory, injected)
        injected_private = getattr(owner, "_data_manager_factory", None)
        if injected_private is not None:
            return cast(IDataManagerFactory, injected_private)

    return _resolve_default_unified_data_manager_factory()


def reset_unified_data_manager_factory() -> None:
    """Reset cached instances without registering or replacing the default factory."""
    with _factory_lock:
        UnifiedDataManagerFactory.clear_instances()
