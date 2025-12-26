"""测试混入类模块
提供测试中常用的混入类，包括实例重置、测试数据准备、环境清理等功能
"""

import tempfile
from typing import Any
from unittest.mock import Mock

import pandas as pd


class SingletonResetMixin:
    """单例重置混入类
    提供统一的单例实例重置功能，确保测试之间的隔离性
    """

    # 需要重置的单例类列表
    SINGLETON_CLASSES = [
        "zservices.registry.service_registry_manager.ServiceRegistryManager",
        "zservices.system.background_service_manager.BackgroundServiceManager",
        "strategies.strategy_registry.StrategyRegistry",
        "zinfra.di.service_locator.ServiceLocator",
        "zinfra.di.container.Container",
        "zinfra.mapping.unified_mapper.UnifiedMapper",
        "zservices.data.gap_analysis_service.GapAnalysisService",
        "services.validation.validation_service_factory.ValidationServiceFactory",
        "config.time_window_config.TimeWindowConfig",
        "config.path_config.PathConfig",
        "services.error_status_handler.ErrorStatusHandler",
        "trad_data.loader.data_loader.DataLoader",
        "zinfra.persistence.data_loader_factory.DataLoaderFactory",
        "config.environment_config.EnvironmentConfig",
    ]

    def reset_singletons(self) -> None:
        """重置已存在的单例实例"""
        for class_path in self.SINGLETON_CLASSES:
            try:
                module_path, class_name = class_path.rsplit(".", 1)
                module = __import__(module_path, fromlist=[class_name])
                cls = getattr(module, class_name)

                # 重置单例实例
                if hasattr(cls, "_instance"):
                    cls._instance = None

                # 处理特殊的单例模块
                # 注：部分模块的“单例”是模块级变量（不在 class 上），需调用对应 reset_* 函数。
                if hasattr(module, "reset_path_manager") and callable(getattr(module, "reset_path_manager")):
                    module.reset_path_manager()
                if hasattr(module, "reset_path_config") and callable(getattr(module, "reset_path_config")):
                    module.reset_path_config()

                if hasattr(cls, "_unified_mapper_instance"):
                    cls._unified_mapper_instance = None
                if hasattr(cls, "_gap_analysis_service_instance"):
                    cls._gap_analysis_service_instance = None
                if hasattr(cls, "_path_service_instance"):
                    cls._path_service_instance = None
                if hasattr(cls, "_path_config_instance"):
                    cls._path_config_instance = None
                if hasattr(cls, "_error_status_handler_instance"):
                    cls._error_status_handler_instance = None
                if hasattr(cls, "_environment_config_instance"):
                    cls._environment_config_instance = None
                if hasattr(cls, "_factory_instance"):
                    cls._factory_instance = None

            except (ImportError, AttributeError):
                # 忽略导入错误或属性不存在的情况
                pass


class TestDataMixin:
    """测试数据混入类
    提供准备和管理测试数据的功能
    """

    def create_sample_stock_data(
        self,
        symbols: list[str] | None = None,
        start_date: str = "20240101",
        end_date: str = "20240131",
    ) -> pd.DataFrame:
        """创建样本股票数据"""
        if symbols is None:
            symbols = ["000001", "000002", "600000"]

        data = []
        for symbol in symbols:
            data.append(
                {
                    "ts_code": f"{symbol}.SZ" if symbol.startswith("00") else f"{symbol}.SH",
                    "symbol": symbol,
                    "name": f"股票{symbol}",
                    "trade_date": start_date,
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.5,
                    "close": 10.5,
                    "volume": 1000000,
                    "amount": 10500000.0,
                },
            )

        return pd.DataFrame(data)

    def create_sample_index_data(self, symbols: list[str] | None = None) -> pd.DataFrame:
        """创建样本指数数据"""
        if symbols is None:
            symbols = ["000001", "399001", "000300"]

        data = []
        for symbol in symbols:
            data.append(
                {
                    "ts_code": f"{symbol}.SH" if symbol in ["000001", "000300"] else f"{symbol}.SZ",
                    "symbol": symbol,
                    "name": f"指数{symbol}",
                    "trade_date": "20240101",
                    "open": 3000.0,
                    "high": 3100.0,
                    "low": 2950.0,
                    "close": 3050.0,
                    "volume": 5000000,
                    "amount": 15250000000.0,
                },
            )

        return pd.DataFrame(data)

    def create_mock_config(self, **kwargs) -> dict[str, Any]:
        """创建模拟配置"""
        default_config = {
            "cache_enabled": True,
            "cache_ttl_hours": 24,
            "max_retries": 3,
            "retry_delay": 0.1,
            "timeout": 30,
        }
        default_config.update(kwargs)
        return default_config


class TestSetupMixin(SingletonResetMixin, TestDataMixin):
    """测试设置混入类
    组合单例重置和测试数据功能，提供完整的测试环境设置
    """

    def setup_test_environment(self) -> None:
        """设置测试环境"""
        # 初始化属性
        if not hasattr(self, "temp_dirs"):
            self.temp_dirs: list[str] = []
        if not hasattr(self, "mock_objects"):
            self.mock_objects: dict[str, Mock] = {}

    def create_temp_directory(self) -> str:
        """创建临时目录"""
        temp_dir = tempfile.mkdtemp()
        self.temp_dirs.append(temp_dir)
        return temp_dir

    def create_mock_object(self, name: str, spec: type | None = None) -> Mock:
        """创建并注册模拟对象"""
        mock_obj = Mock(spec=spec)
        self.mock_objects[name] = mock_obj
        return mock_obj

    def cleanup_test_environment(self) -> None:
        """清理测试环境"""
        # 清理临时目录
        import shutil

        for temp_dir in self.temp_dirs:
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass
        self.temp_dirs.clear()

        # 重置模拟对象
        for mock_obj in self.mock_objects.values():
            mock_obj.reset_mock()
        self.mock_objects.clear()

        # 重置单例
        self.reset_singletons()


class FactoryResetMixin:
    """工厂重置混入类
    提供工厂类实例重置功能
    """

    FACTORY_CLASSES = [
        "zinfra.persistence.data_loader_factory.DataLoaderFactory",
        "trad_data.stock_pool_factory.StockPoolFactory",
        "services.validation.validation_service_factory.ValidationServiceFactory",
    ]

    def reset_factories(self) -> None:
        """重置工厂实例"""
        for class_path in self.FACTORY_CLASSES:
            try:
                module_path, class_name = class_path.rsplit(".", 1)
                module = __import__(module_path, fromlist=[class_name])
                cls = getattr(module, class_name)

                # 重置工厂实例
                if hasattr(cls, "_instance"):
                    cls._instance = None
                if hasattr(cls, "_factory_instance"):
                    cls._factory_instance = None

            except (ImportError, AttributeError):
                # 忽略导入错误或属性不存在的情况
                pass


class ConfigResetMixin:
    """配置重置混入类

    提供配置管理器的重置功能
    """

    def reset_config_managers(self) -> None:
        """重置配置管理器"""
        try:
            from config.config_manager import ConfigManager

            if hasattr(ConfigManager, "_instance"):
                ConfigManager._instance = None
        except ImportError:
            pass

        try:
            from config.app_config import AppConfig

            if hasattr(AppConfig, "_instance"):
                AppConfig._instance = None
        except ImportError:
            pass
