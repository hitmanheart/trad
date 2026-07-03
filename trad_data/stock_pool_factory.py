"""股票池管理器工厂类

提供统一的StockPoolManager实例创建和管理机制，
确保DataLoader正确注入，避免重复创建和配置问题。
支持从统一配置中读取数据源设置，避免硬编码。
"""

import logging
from threading import Lock
from typing import Any, Optional

from config.unified_config_v2 import get_data_source_config
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory

STOCK_POOL_FACTORY_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _require_data_loader(value: object) -> DataLoader:
    if isinstance(value, DataLoader):
        return value
    raise TypeError(f"Expected DataLoader, got {type(value).__name__}")


class StockPoolManagerFactory:
    """股票池管理器工厂类

    采用单例模式管理StockPoolManager实例，
    确保DataLoader正确注入和配置统一。
    """

    _instance: Optional["StockPoolManagerFactory"] = None
    _lock = Lock()
    _stock_pool_manager: StockPoolManager | None = None
    _data_loader: DataLoader | None = None

    def __new__(cls) -> "StockPoolManagerFactory":
        """单例模式实现"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        """初始化工厂"""
        if not hasattr(self, "_initialized"):
            self.logger = logging.getLogger(self.__class__.__name__)
            self._initialized = True
            self.logger.info("StockPoolManagerFactory 初始化完成")

    def create(
        self, config_manager: object | None = None, force_recreate: bool = False
    ) -> StockPoolManager:
        """Legacy alias: create a configured StockPoolManager instance."""
        return self.get_stock_pool_manager(
            config_manager=config_manager, force_recreate=force_recreate
        )

    def get_stock_pool_manager(
        self,
        config_manager: object | None = None,
        force_recreate: bool = False,
    ) -> StockPoolManager:
        """获取StockPoolManager实例

        Args:
            config_manager: 配置管理器实例
            force_recreate: 是否强制重新创建实例

        Returns:
            配置好DataLoader的StockPoolManager实例

        """
        with self._lock:
            # NOTE: 禁止使用 print() 作为日志输出；统一走 logger（避免污染 UI/脚本输出）。
            self.logger.debug(
                "[FACTORY] get_stock_pool_manager called: spm_is_none=%s force_recreate=%s",
                self._stock_pool_manager is None,
                force_recreate,
            )
            if self._stock_pool_manager is None or force_recreate:
                self.logger.debug("[FACTORY] creating StockPoolManager")
                self._create_stock_pool_manager(config_manager)
            else:
                self.logger.debug(
                    "[FACTORY] reuse existing StockPoolManager: data_loader=%s",
                    getattr(self._stock_pool_manager, "data_loader", None),
                )

            self.logger.debug(
                "[FACTORY] returning StockPoolManager: data_loader=%s",
                getattr(self._stock_pool_manager, "data_loader", None)
                if self._stock_pool_manager
                else None,
            )
            spm = self._stock_pool_manager
            if spm is None:
                raise RuntimeError("StockPoolManagerFactory failed to create StockPoolManager")
            return spm

    def _create_stock_pool_manager(self, config_manager: object | None = None) -> None:
        """创建StockPoolManager实例

        Args:
            config_manager: 配置管理器实例

        """
        try:
            self.logger.debug(
                "[FACTORY] creating StockPoolManager: config_manager=%s",
                config_manager,
            )
            # 创建StockPoolManager实例
            if config_manager:
                self._stock_pool_manager = StockPoolManager(config_manager)
            else:
                self._stock_pool_manager = StockPoolManager()
            self.logger.debug(
                "[FACTORY] StockPoolManager created: %s",
                self._stock_pool_manager,
            )

            # 获取或创建DataLoader实例
            if self._data_loader is None:
                self._data_loader = self._create_data_loader()
                self.logger.debug("[FACTORY] DataLoader created: %s", self._data_loader)
            else:
                self.logger.debug("[FACTORY] reuse existing DataLoader: %s", self._data_loader)

            # 注入DataLoader到StockPoolManager
            data_loader = self._data_loader
            if data_loader is None:
                raise RuntimeError("StockPoolManagerFactory DataLoader is not initialized")
            self._stock_pool_manager.set_data_loader(data_loader)
            self.logger.debug(
                "[FACTORY] DataLoader injected: spm.data_loader=%s",
                getattr(self._stock_pool_manager, "data_loader", None),
            )

            self.logger.info("StockPoolManager实例创建完成，DataLoader已注入")

        except STOCK_POOL_FACTORY_RECOVERABLE_EXCEPTIONS as e:
            self.logger.exception("创建StockPoolManager实例失败: %s", e)
            raise

    def _create_data_loader(self) -> DataLoader:
        """创建DataLoader实例，从配置中获取数据源设置

        Returns:
            DataLoader实例

        """
        try:
            # 从统一配置中获取数据源设置
            data_source_config = get_data_source_config()
            source_priority = data_source_config.source_priority

            # 获取股票基础信息的数据源优先级
            stock_basic_sources = source_priority.get(
                "stock_basic",
                ["tushare", "akshare", "baostock"],
            )

            # 使用优先级最高的数据源
            preferred_source = stock_basic_sources[0] if stock_basic_sources else "tushare"

            self.logger.info("使用数据源: %s，优先级: %s", preferred_source, stock_basic_sources)

            # 创建DataLoader实例
            loader = (
                get_unified_data_manager_factory()
                .get_instance(source=preferred_source)
                .get_loader()
            )
            return _require_data_loader(loader)

        except STOCK_POOL_FACTORY_RECOVERABLE_EXCEPTIONS as e:
            self.logger.warning("从配置获取数据源失败，使用默认tushare: %s", e)
            # 降级到默认的tushare数据源
            loader = get_unified_data_manager_factory().get_instance(source="tushare").get_loader()
            return _require_data_loader(loader)

    def get_data_loader(self) -> DataLoader | None:
        """获取DataLoader实例

        Returns:
            DataLoader实例

        """
        if self._data_loader is None:
            try:
                self._data_loader = self._create_data_loader()
                self.logger.info("DataLoader实例创建完成")
            except STOCK_POOL_FACTORY_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("创建DataLoader实例失败: %s", e)
                return None

        return self._data_loader

    def reset(self) -> None:
        """重置工厂状态（主要用于测试）

        清除所有缓存的实例，下次调用时会重新创建。
        """
        with self._lock:
            self._stock_pool_manager = None
            self._data_loader = None
            self.logger.info("StockPoolManagerFactory 状态已重置")

    def get_status(self) -> dict[str, Any]:
        """获取工厂状态信息

        Returns:
            包含工厂状态的字典

        """
        return {
            "stock_pool_manager_created": self._stock_pool_manager is not None,
            "data_loader_created": self._data_loader is not None,
            "factory_initialized": hasattr(self, "_initialized"),
        }

    @classmethod
    def get_instance(cls) -> "StockPoolManagerFactory":
        """获取工厂单例实例（类方法）

        Returns:
            StockPoolManagerFactory实例

        """
        return get_stock_pool_manager_factory()


# 全局工厂实例
_factory_instance: StockPoolManagerFactory | None = None
_factory_lock = Lock()


def get_stock_pool_manager_factory() -> StockPoolManagerFactory:
    """获取全局StockPoolManagerFactory实例

    Returns:
        StockPoolManagerFactory实例

    """
    global _factory_instance
    if _factory_instance is None:
        with _factory_lock:
            if _factory_instance is None:
                _factory_instance = StockPoolManagerFactory()
    return _factory_instance


def get_configured_stock_pool_manager(config_manager: object | None = None) -> StockPoolManager:
    """获取配置好的StockPoolManager实例（便捷函数）

    Args:
        config_manager: 配置管理器实例

    Returns:
        配置好DataLoader的StockPoolManager实例

    """
    factory = get_stock_pool_manager_factory()
    return factory.get_stock_pool_manager(config_manager)


def reset_factory() -> None:
    """重置工厂状态（主要用于测试）"""
    global _factory_instance
    if _factory_instance:
        _factory_instance.reset()
