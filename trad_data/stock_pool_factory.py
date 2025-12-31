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
        self, config_manager: Any | None = None, force_recreate: bool = False
    ) -> StockPoolManager:
        """Legacy alias: create a configured StockPoolManager instance."""
        return self.get_stock_pool_manager(
            config_manager=config_manager, force_recreate=force_recreate
        )

    def get_stock_pool_manager(
        self,
        config_manager: Any | None = None,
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
            print(
                f"🔍 [FACTORY] 步骤1: get_stock_pool_manager被调用, _stock_pool_manager is None = "
                f"{self._stock_pool_manager is None}, "
                f"force_recreate = {force_recreate}"
            )
            if self._stock_pool_manager is None or force_recreate:
                print(
                    "🔍 [FACTORY] 步骤2: 需要创建StockPoolManager，调用_create_stock_pool_manager"
                )
                self._create_stock_pool_manager(config_manager)
            else:
                print(
                    f"🔍 [FACTORY] 步骤2: 使用已存在的StockPoolManager, data_loader = "
                    f"{self._stock_pool_manager.data_loader}"
                )

            print(
                f"🔍 [FACTORY] 步骤3: 返回StockPoolManager, data_loader = "
                f"{self._stock_pool_manager.data_loader if self._stock_pool_manager else None}"
            )
            spm = self._stock_pool_manager
            if spm is None:
                raise RuntimeError("StockPoolManagerFactory failed to create StockPoolManager")
            return spm

    def _create_stock_pool_manager(self, config_manager: Any | None = None) -> None:
        """创建StockPoolManager实例

        Args:
            config_manager: 配置管理器实例

        """
        try:
            print(
                f"🔍 [FACTORY] 步骤4: 开始创建StockPoolManager, config_manager = {config_manager}"
            )
            # 创建StockPoolManager实例
            if config_manager:
                self._stock_pool_manager = StockPoolManager(config_manager)
            else:
                self._stock_pool_manager = StockPoolManager()
            print(f"🔍 [FACTORY] 步骤5: StockPoolManager创建成功 = {self._stock_pool_manager}")

            # 获取或创建DataLoader实例
            print(f"🔍 [FACTORY] 步骤6: 检查_data_loader是否为None = {self._data_loader is None}")
            if self._data_loader is None:
                print("🔍 [FACTORY] 步骤7: 开始创建DataLoader")
                self._data_loader = self._create_data_loader()
                print(f"🔍 [FACTORY] 步骤8: DataLoader创建完成 = {self._data_loader}")
            else:
                print(f"🔍 [FACTORY] 步骤7: 使用已存在的DataLoader = {self._data_loader}")

            # 注入DataLoader到StockPoolManager
            print("🔍 [FACTORY] 步骤9: 开始注入DataLoader到StockPoolManager")
            data_loader = self._data_loader
            if data_loader is None:
                raise RuntimeError("StockPoolManagerFactory DataLoader is not initialized")
            self._stock_pool_manager.set_data_loader(data_loader)
            print(
                f"🔍 [FACTORY] 步骤10: DataLoader注入完成, spm.data_loader = "
                f"{self._stock_pool_manager.data_loader}"
            )

            self.logger.info("StockPoolManager实例创建完成，DataLoader已注入")
            print("🔍 [FACTORY] ✅ StockPoolManager实例创建完成，DataLoader已注入")

        except Exception as e:
            print(f"🔍 [FACTORY] ❌ 创建StockPoolManager实例失败: {e}")
            self.logger.error(f"创建StockPoolManager实例失败: {e}")
            import traceback

            print(f"🔍 [FACTORY] 异常堆栈:\n{traceback.format_exc()}")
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

            self.logger.info(f"使用数据源: {preferred_source}，优先级: {stock_basic_sources}")

            # 创建DataLoader实例
            return (
                get_unified_data_manager_factory()
                .get_instance(
                    source=preferred_source,
                )
                .get_loader()
            )

        except Exception as e:
            self.logger.warning(f"从配置获取数据源失败，使用默认tushare: {e}")
            # 降级到默认的tushare数据源
            return get_unified_data_manager_factory().get_instance(source="tushare").get_loader()

    def get_data_loader(self) -> DataLoader | None:
        """获取DataLoader实例

        Returns:
            DataLoader实例

        """
        if self._data_loader is None:
            try:
                self._data_loader = self._create_data_loader()
                self.logger.info("DataLoader实例创建完成")
            except Exception as e:
                self.logger.error(f"创建DataLoader实例失败: {e}")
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


def get_configured_stock_pool_manager(config_manager: Any | None = None) -> StockPoolManager:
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
