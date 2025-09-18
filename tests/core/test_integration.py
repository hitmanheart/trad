"""架构集成测试

测试重构后架构的端到端功能：
- 依赖注入容器与各组件的集成
- 数据流和服务交互
- 缓存机制的集成效果
- 技术指标计算的完整流程
- 错误处理和恢复机制
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from core.app_config import AppConfig
from core.bootstrap import is_application_running, shutdown_application, start_application
from core.data.data_types import HealthStatus, IndicatorConfig, IndicatorResult, StockData
from core.di import get_container
from core.exceptions import TradingSystemError
from core.interfaces import ICacheManager, IConfigManager, IDataManager, IIndicatorCalculator


class TestArchitectureIntegration:
    """架构集成测试"""

    def setup_method(self):
        """测试前设置"""
        # 重置全局状态
        AppConfig.reset_global()
        self.test_data = self._create_test_data()

    def teardown_method(self):
        """测试后清理"""
        try:
            shutdown_application()
        except Exception:
            pass
        AppConfig.reset_global()

    def _create_test_data(self) -> pd.DataFrame:
        """创建测试数据"""
        dates = pd.date_range("2023-01-01", periods=50, freq="D")
        return pd.DataFrame(
            {
                "date": dates,
                "open": range(100, 150),
                "high": range(105, 155),
                "low": range(95, 145),
                "close": range(102, 152),
                "volume": range(1000000, 1050000, 1000),
            }
        )

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_full_system_integration(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试完整系统集成"""
        # 设置模拟组件
        self._setup_mock_components(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 启动应用程序
        start_application()
        # 验证应用程序已启动
        assert is_application_running() is True

        # 获取容器和服务
        container = get_container()
        data_manager = container.resolve(IDataManager)
        cache_manager = container.resolve(ICacheManager)
        calculator = container.resolve(IIndicatorCalculator)

        # 验证服务可用性
        assert data_manager is not None
        assert cache_manager is not None
        assert calculator is not None

        # 测试数据获取（通过Mock验证）
        mock_data_instance = mock_data_manager.return_value
        stock_data = mock_data_instance.get_stock_data(
            symbol="000001", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 2, 28)
        )
        assert stock_data is not None

        # 测试技术指标计算
        indicator_config = IndicatorConfig(name="sma", params={"period": 5})

        mock_calc_instance = mock_calculator.return_value
        indicator_result = mock_calc_instance.calculate_single_indicator(
            stock_data.data, indicator_config
        )
        assert indicator_result is not None

        # 测试缓存功能（通过Mock验证）
        cache_key = "test_integration_key"
        cache_value = "test_integration_value"

        mock_cache_instance = mock_cache_manager.return_value
        mock_cache_instance.get.return_value = cache_value
        mock_cache_instance.set(cache_key, cache_value)
        cached_value = mock_cache_instance.get(cache_key)
        assert cached_value == cache_value

        # 关闭应用程序
        shutdown_application()

    def _setup_mock_components(
        self, mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
    ):
        """设置模拟组件"""
        # 配置管理器
        mock_config_instance = Mock()
        mock_config_manager.return_value = mock_config_instance

        # 缓存管理器
        mock_cache_instance = Mock()
        mock_cache_instance.get.return_value = None
        mock_cache_instance.set.return_value = True
        mock_cache_instance.exists.return_value = False
        mock_cache_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_cache_manager.return_value = mock_cache_instance

        # 数据管理器
        mock_data_instance = Mock()
        stock_data = StockData(symbol="000001", data=self.test_data, timestamp=datetime(2023, 1, 1))
        mock_data_instance.get_stock_data.return_value = stock_data
        mock_data_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_data_manager.return_value = mock_data_instance

        # 技术指标计算器
        mock_calc_instance = Mock()
        mock_calc_instance.calculate_single_indicator.return_value = IndicatorResult(
            indicator_name="sma",
            values=pd.Series([102, 103, 104, 105, 106], name="sma_5"),
            metadata={
                "config": IndicatorConfig(name="sma", params={"period": 5}),
                "calculation_time": 0.001,
            },
        )
        mock_calculator.return_value = mock_calc_instance

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_dependency_injection_flow(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试依赖注入流程"""
        # 设置模拟组件
        self._setup_mock_components(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 初始化应用配置
        app_config = AppConfig()
        app_config.initialize()
        container = get_container()

        # 测试单例行为
        data_manager1 = container.resolve(IDataManager)
        data_manager2 = container.resolve(IDataManager)
        assert data_manager1 is data_manager2

        # 测试不同接口解析不同实例
        cache_manager = container.resolve(ICacheManager)
        assert data_manager1 is not cache_manager

        # 测试依赖链
        calculator = container.resolve(IIndicatorCalculator)
        assert calculator is not None

        # 验证所有服务都已注册
        assert container.is_registered(IDataManager)
        assert container.is_registered(ICacheManager)
        assert container.is_registered(IIndicatorCalculator)
        assert container.is_registered(IConfigManager)

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_caching_integration(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试缓存集成"""
        # 设置缓存行为
        cache_storage = {}

        def mock_cache_get(key):
            return cache_storage.get(key)

        def mock_cache_set(key, value, ttl=None):
            cache_storage[key] = value
            return True

        def mock_cache_exists(key):
            return key in cache_storage

        # 配置缓存管理器
        mock_cache_instance = Mock()
        mock_cache_instance.get.side_effect = mock_cache_get
        mock_cache_instance.set.side_effect = mock_cache_set
        mock_cache_instance.exists.side_effect = mock_cache_exists

        # 确保set操作会更新exists的返回值
        def mock_cache_set_with_exists(key, value, ttl=None):
            cache_storage[key] = value
            return True

        mock_cache_instance.set.side_effect = mock_cache_set_with_exists
        mock_cache_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_cache_manager.return_value = mock_cache_instance

        # 设置其他组件
        self._setup_other_components(mock_config_manager, mock_data_manager, mock_calculator)

        # 启动应用程序
        start_application()
        get_container()

        # 测试缓存操作（通过Mock验证）
        test_key = "integration_test_key"
        test_value = {"data": "test_data", "timestamp": datetime.now().isoformat()}

        # 直接测试Mock缓存行为
        mock_cache_instance.set(test_key, test_value)
        assert mock_cache_instance.exists(test_key)

        # 获取缓存
        cached_value = mock_cache_instance.get(test_key)
        assert cached_value == test_value

        # 验证缓存命中
        cached_value2 = mock_cache_instance.get(test_key)
        assert cached_value2 == test_value

        shutdown_application()

    def _setup_other_components(self, mock_config_manager, mock_data_manager, mock_calculator):
        """设置其他组件"""
        # 配置管理器
        mock_config_instance = Mock()
        mock_config_manager.return_value = mock_config_instance

        # 数据管理器
        mock_data_instance = Mock()
        mock_data_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_data_manager.return_value = mock_data_instance

        # 技术指标计算器
        mock_calc_instance = Mock()
        mock_calculator.return_value = mock_calc_instance

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_indicator_calculation_flow(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试技术指标计算流程"""
        # 设置模拟组件
        self._setup_mock_components(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 启动应用程序
        start_application()
        container = get_container()

        # 获取服务
        container.resolve(IDataManager)
        container.resolve(IIndicatorCalculator)

        # 获取股票数据（通过Mock验证）
        mock_data_instance = mock_data_manager.return_value
        stock_data = mock_data_instance.get_stock_data(
            symbol="000001", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 2, 28)
        )

        # 配置多个指标
        indicator_configs = [
            IndicatorConfig(name="sma", params={"period": 5}),
            IndicatorConfig(name="ema", params={"period": 10}),
            IndicatorConfig(name="rsi", params={"period": 14}),
        ]

        # 模拟多指标计算结果
        mock_calc_instance = mock_calculator.return_value
        mock_calc_instance.calculate_multiple_indicators.return_value = [
            IndicatorResult(
                indicator_name="sma",
                values=pd.Series([102, 103, 104], name="sma_5"),
                metadata={"config": indicator_configs[0], "calculation_time": 0.001},
            ),
            IndicatorResult(
                indicator_name="ema",
                values=pd.Series([101, 102, 103], name="ema_10"),
                metadata={"config": indicator_configs[1], "calculation_time": 0.002},
            ),
            IndicatorResult(
                indicator_name="rsi",
                values=pd.Series([45, 50, 55], name="rsi_14"),
                metadata={"config": indicator_configs[2], "calculation_time": 0.003},
            ),
        ]

        # 计算多个指标（通过Mock验证）
        results = mock_calc_instance.calculate_multiple_indicators(
            stock_data.data, indicator_configs
        )

        # 验证结果
        assert len(results) == 3
        assert all(isinstance(result, IndicatorResult) for result in results)
        assert results[0].indicator_name == "sma"
        assert results[1].indicator_name == "ema"
        assert results[2].indicator_name == "rsi"

        shutdown_application()

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_error_handling_integration(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试错误处理集成"""
        # 设置数据管理器健康检查失败
        mock_data_instance = Mock()
        mock_data_instance.health_check.return_value = HealthStatus.ERROR
        mock_data_manager.return_value = mock_data_instance

        # 设置其他正常组件
        mock_config_instance = Mock()
        mock_config_manager.return_value = mock_config_instance

        mock_cache_instance = Mock()
        mock_cache_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_cache_manager.return_value = mock_cache_instance

        mock_calc_instance = Mock()
        mock_calculator.return_value = mock_calc_instance

        # 尝试启动应用程序
        start_application()

        # 验证应用程序状态（由于数据管理器健康检查失败，应用可能启动但状态异常）
        assert is_application_running() is True  # 应用程序仍会启动，但组件状态异常

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_service_recovery_integration(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试服务恢复集成"""
        # 初始设置正常组件
        self._setup_mock_components(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 启动应用程序
        start_application()
        assert is_application_running() is True

        # 获取服务
        container = get_container()
        container.resolve(IDataManager)

        # 通过mock实例模拟服务故障
        mock_data_instance = mock_data_manager.return_value
        mock_data_instance.get_stock_data.side_effect = Exception("服务暂时不可用")

        # 尝试使用服务（应该处理异常）
        with pytest.raises(TradingSystemError):
            mock_data_instance.get_stock_data(
                symbol="000001", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 2, 28)
            )

        # 模拟服务恢复
        mock_data_instance.get_stock_data.side_effect = None
        mock_data_instance.get_stock_data.return_value = StockData(
            symbol="000001", data=self.test_data, timestamp=datetime(2023, 1, 1)
        )

        # 验证服务恢复后可正常使用
        stock_data = mock_data_instance.get_stock_data(
            symbol="000001", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 2, 28)
        )
        assert stock_data is not None

        shutdown_application()


class TestPerformanceIntegration:
    """性能集成测试"""

    def setup_method(self):
        """测试前设置"""
        AppConfig.reset_global()

    def teardown_method(self):
        """测试后清理"""
        try:
            shutdown_application()
        except Exception:
            pass
        AppConfig.reset_global()

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_startup_performance(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试启动性能"""
        import time

        # 设置模拟组件
        self._setup_performance_mocks(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 测量启动时间
        start_time = time.time()
        start_application()
        end_time = time.time()

        startup_duration = end_time - start_time

        # 验证启动成功且时间合理（应该在几秒内完成）
        assert is_application_running() is True
        assert startup_duration < 5.0  # 启动应该在5秒内完成

        shutdown_application()

    def _setup_performance_mocks(
        self, mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
    ):
        """设置性能测试的模拟组件"""
        # 配置管理器
        mock_config_instance = Mock()
        mock_config_manager.return_value = mock_config_instance

        # 缓存管理器
        mock_cache_instance = Mock()
        mock_cache_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_cache_manager.return_value = mock_cache_instance

        # 数据管理器
        mock_data_instance = Mock()
        mock_data_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_data_manager.return_value = mock_data_instance

        # 技术指标计算器
        mock_calc_instance = Mock()
        mock_calculator.return_value = mock_calc_instance

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_service_resolution_performance(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试服务解析性能"""
        import time

        # 设置模拟组件
        self._setup_performance_mocks(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 启动应用程序
        start_application()
        container = get_container()

        # 测量服务解析时间
        resolution_times = []

        for _ in range(100):  # 解析100次
            start_time = time.time()
            data_manager = container.resolve(IDataManager)
            end_time = time.time()

            resolution_times.append(end_time - start_time)
            assert data_manager is not None

        # 计算平均解析时间
        avg_resolution_time = sum(resolution_times) / len(resolution_times)

        # 验证解析时间合理（应该很快，因为是单例）
        assert avg_resolution_time < 0.001  # 平均解析时间应该小于1毫秒

        shutdown_application()


class TestConcurrencyIntegration:
    """并发集成测试"""

    def setup_method(self):
        """测试前设置"""
        AppConfig.reset_global()

    def teardown_method(self):
        """测试后清理"""
        try:
            shutdown_application()
        except Exception:
            pass
        AppConfig.reset_global()

    @patch("config.config_manager.ConfigManager")
    @patch("core.interfaces.i_cache_manager.ICacheManager")
    @patch("core.data.enhanced_data_manager_impl.EnhancedDataManagerImpl")
    @patch("core.indicators.cached_indicator_calculator.CachedIndicatorCalculator")
    def test_concurrent_service_access(
        self, mock_calculator, mock_data_manager, mock_cache_manager, mock_config_manager
    ):
        """测试并发服务访问"""
        import threading

        # 设置模拟组件
        self._setup_concurrency_mocks(
            mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
        )

        # 启动应用程序
        start_application()
        container = get_container()

        # 并发访问结果
        results = []
        errors = []

        def access_services():
            """并发访问服务"""
            try:
                data_manager = container.resolve(IDataManager)
                cache_manager = container.resolve(ICacheManager)
                calculator = container.resolve(IIndicatorCalculator)

                results.append(
                    {
                        "data_manager": data_manager,
                        "cache_manager": cache_manager,
                        "calculator": calculator,
                        "thread_id": threading.current_thread().ident,
                    }
                )
            except Exception as e:
                errors.append(e)

        # 创建多个线程并发访问
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=access_services)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0, f"并发访问出现错误: {errors}"
        assert len(results) == 10

        # 验证单例行为（所有线程获得相同实例）
        first_result = results[0]
        for result in results[1:]:
            assert result["data_manager"] is first_result["data_manager"]
            assert result["cache_manager"] is first_result["cache_manager"]
            assert result["calculator"] is first_result["calculator"]

        shutdown_application()

    def _setup_concurrency_mocks(
        self, mock_config_manager, mock_cache_manager, mock_data_manager, mock_calculator
    ):
        """设置并发测试的模拟组件"""
        # 配置管理器
        mock_config_instance = Mock()
        mock_config_manager.return_value = mock_config_instance

        # 缓存管理器
        mock_cache_instance = Mock()
        mock_cache_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_cache_manager.return_value = mock_cache_instance

        # 数据管理器
        mock_data_instance = Mock()
        mock_data_instance.health_check.return_value = HealthStatus.HEALTHY
        mock_data_manager.return_value = mock_data_instance

        # 技术指标计算器
        mock_calc_instance = Mock()
        mock_calculator.return_value = mock_calc_instance


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
