"""端到端架构测试

测试完整的数据流和组件协作：
- 从数据获取到技术指标计算的完整流程
- 多个组件之间的协调工作
- 真实场景下的性能和稳定性
"""

from typing import Any
from unittest.mock import Mock

import pandas as pd
import pytest

from core.di import Container, reset_container
from core.interfaces.i_cache_manager import ICacheManager
from core.interfaces.i_config_manager import IConfigManager
from core.interfaces.i_data_manager import IDataManager
from core.interfaces.i_indicator_calculator import IIndicatorCalculator


class TestEndToEndArchitecture:
    """端到端架构测试类"""

    def setup_method(self):
        """测试前设置"""
        reset_container()
        self.container = Container()
        self.setup_mock_data()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    def setup_mock_data(self):
        """设置模拟数据"""
        # 创建模拟股票数据
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")
        self.mock_stock_data = pd.DataFrame(
            {
                "date": dates,
                "open": 100 + (dates.dayofyear * 0.1),
                "high": 105 + (dates.dayofyear * 0.1),
                "low": 95 + (dates.dayofyear * 0.1),
                "close": 102 + (dates.dayofyear * 0.1),
                "volume": 1000000 + (dates.dayofyear * 1000),
            }
        )
        self.mock_stock_data.set_index("date", inplace=True)

    def test_complete_data_flow(self):
        """测试完整的数据流：数据获取 -> 缓存 -> 技术指标计算"""
        # 设置模拟组件
        mock_cache = Mock()
        mock_cache.get.return_value = None  # 缓存未命中
        mock_cache.set.return_value = True

        mock_config = Mock()
        mock_config.get.return_value = {"cache_enabled": True, "cache_ttl": 3600}

        mock_data_manager = Mock()
        mock_data_manager.get_stock_data.return_value = self.mock_stock_data

        # 注册组件
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IConfigManager, lambda: mock_config)
        self.container.register(IDataManager, lambda: mock_data_manager)

        # 模拟技术指标管理器
        class MockTechnicalIndicators:
            def __init__(self, data_manager: IDataManager, cache_manager: ICacheManager):
                self.data_manager = data_manager
                self.cache_manager = cache_manager

            def calculate_sma(self, symbol: str, period: int = 20) -> pd.Series:
                """计算简单移动平均"""
                data = self.data_manager.get_stock_data(symbol)
                return data["close"].rolling(window=period).mean()

            def calculate_rsi(self, symbol: str, period: int = 14) -> pd.Series:
                """计算RSI"""
                data = self.data_manager.get_stock_data(symbol)
                delta = data["close"].diff()
                gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
                loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
                rs = gain / loss
                return 100 - (100 / (1 + rs))

        self.container.register(IIndicatorCalculator, MockTechnicalIndicators)

        # 验证服务注册
        indicators = self.container.resolve(IIndicatorCalculator)

        # 测试SMA计算
        sma = indicators.calculate_sma("000001", 20)
        assert isinstance(sma, pd.Series)
        assert len(sma) == len(self.mock_stock_data)

        # 测试RSI计算
        rsi = indicators.calculate_rsi("000001", 14)
        assert isinstance(rsi, pd.Series)
        assert len(rsi) == len(self.mock_stock_data)

        # 验证数据管理器被调用
        assert mock_data_manager.get_stock_data.call_count == 2
        mock_data_manager.get_stock_data.assert_called_with("000001")

    def test_caching_integration(self):
        """测试缓存集成"""
        # 设置缓存管理器
        cache_data = {}

        class MockCacheManager:
            def get(self, key: str) -> Any:
                return cache_data.get(key)

            def set(self, key: str, value: Any, ttl: int = None) -> bool:
                cache_data[key] = value
                return True

            def delete(self, key: str) -> bool:
                return cache_data.pop(key, None) is not None

            def exists(self, key: str) -> bool:
                return key in cache_data

        # 设置数据管理器（支持缓存）
        class CachedDataManager:
            def __init__(self, cache_manager: ICacheManager):
                self.cache_manager = cache_manager
                # 创建模拟数据
                self.mock_stock_data = pd.DataFrame(
                    {
                        "date": pd.date_range(start="2023-01-01", periods=100, freq="D"),
                        "open": [100 + i * 0.1 for i in range(100)],
                        "high": [105 + i * 0.1 for i in range(100)],
                        "low": [95 + i * 0.1 for i in range(100)],
                        "close": [102 + i * 0.1 for i in range(100)],
                        "volume": [1000000 + i * 1000 for i in range(100)],
                    }
                )

            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                cache_key = f"stock_data:{symbol}:{start_date}:{end_date}"

                # 尝试从缓存获取
                cached_data = self.cache_manager.get(cache_key)
                if cached_data is not None:
                    return cached_data

                # 模拟数据获取
                data = self.mock_stock_data.copy()

                # 存入缓存
                self.cache_manager.set(cache_key, data, ttl=3600)

                return data

        # 注册组件
        self.container.register(ICacheManager, MockCacheManager)
        self.container.register(IDataManager, CachedDataManager)

        # 解析数据管理器
        data_manager = self.container.resolve(IDataManager)
        cache_manager = self.container.resolve(ICacheManager)

        # 第一次获取数据（缓存未命中）
        data1 = data_manager.get_stock_data("000001")
        assert isinstance(data1, pd.DataFrame)

        # 验证数据已缓存
        cache_key = "stock_data:000001:None:None"
        assert cache_manager.exists(cache_key)

        # 第二次获取数据（缓存命中）
        data2 = data_manager.get_stock_data("000001")
        assert isinstance(data2, pd.DataFrame)

        # 验证返回相同数据
        pd.testing.assert_frame_equal(data1, data2)

    def test_error_propagation(self):
        """测试错误在组件间的传播"""

        # 创建会抛出异常的数据管理器
        class FailingDataManager:
            def __init__(self, cache_manager: ICacheManager):
                self.cache_manager = cache_manager

            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                raise ValueError(f"无法获取股票 {symbol} 的数据")

        # 创建处理错误的技术指标管理器
        class RobustTechnicalIndicators:
            def __init__(self, data_manager: IDataManager):
                self.data_manager = data_manager

            def calculate_sma(self, symbol: str, period: int = 20) -> pd.Series:
                try:
                    data = self.data_manager.get_stock_data(symbol)
                    return data["close"].rolling(window=period).mean()
                except Exception:
                    # 返回空序列或默认值
                    return pd.Series(dtype=float)

        # 注册组件
        mock_cache = Mock()
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IDataManager, FailingDataManager)
        self.container.register(IIndicatorCalculator, RobustTechnicalIndicators)

        # 验证服务注册
        indicators = self.container.resolve(IIndicatorCalculator)
        sma = indicators.calculate_sma("INVALID_SYMBOL")

        # 验证返回空序列
        assert isinstance(sma, pd.Series)
        assert len(sma) == 0

    def test_configuration_driven_behavior(self):
        """测试配置驱动的行为"""
        # 设置不同的配置
        configs = {
            "development": {
                "cache_enabled": False,
                "data_source": "mock",
                "indicators": {"sma_period": 10, "rsi_period": 7},
            },
            "production": {
                "cache_enabled": True,
                "data_source": "real",
                "indicators": {"sma_period": 20, "rsi_period": 14},
            },
        }

        for _env, config in configs.items():
            # 重置容器
            reset_container()
            container = Container()

            # 设置配置管理器
            mock_config = Mock()
            # 使用默认参数绑定循环变量，避免B023错误
            mock_config.get.side_effect = lambda key, default=None, cfg=config: cfg.get(
                key, default
            )

            # 设置适应配置的数据管理器
            class ConfigurableDataManager:
                def __init__(self, config_manager: IConfigManager, cache_manager: ICacheManager):
                    self.config_manager = config_manager
                    self.cache_manager = cache_manager
                    # 使用默认值而不是从配置管理器获取
                    self.cache_enabled = False
                    # 创建模拟数据
                    self.mock_stock_data = pd.DataFrame(
                        {
                            "date": pd.date_range(start="2023-01-01", periods=100, freq="D"),
                            "open": [100 + i * 0.1 for i in range(100)],
                            "high": [105 + i * 0.1 for i in range(100)],
                            "low": [95 + i * 0.1 for i in range(100)],
                            "close": [102 + i * 0.1 for i in range(100)],
                            "volume": [1000000 + i * 1000 for i in range(100)],
                        }
                    )

                def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                    if self.cache_enabled:
                        # 使用缓存逻辑
                        cache_key = f"stock_data:{symbol}"
                        cached = self.cache_manager.get(cache_key)
                        if cached is not None:
                            return cached

                    # 返回模拟数据
                    data = self.mock_stock_data.copy()

                    if self.cache_enabled:
                        self.cache_manager.set(cache_key, data)

                    return data

            # 注册组件
            mock_cache = Mock()
            mock_cache.get.return_value = None
            mock_cache.set.return_value = True

            # 使用默认参数绑定循环变量，避免B023错误
            container.register(IConfigManager, lambda cfg=mock_config: cfg)
            container.register(ICacheManager, lambda cache=mock_cache: cache)
            container.register(IDataManager, ConfigurableDataManager)

            # 解析并测试
            data_manager = container.resolve(IDataManager)
            data = data_manager.get_stock_data("000001")

            assert isinstance(data, pd.DataFrame)

            # 验证缓存行为
            if config["cache_enabled"]:
                mock_cache.set.assert_called()
            else:
                mock_cache.set.assert_not_called()

    def test_performance_under_load(self):
        """测试负载下的性能"""
        import time

        # 设置高性能组件
        class HighPerformanceDataManager:
            def __init__(self, cache_manager: ICacheManager):
                self.cache_manager = cache_manager
                self.call_count = 0
                # 创建模拟数据
                self.mock_stock_data = pd.DataFrame(
                    {
                        "date": pd.date_range(start="2023-01-01", periods=100, freq="D"),
                        "open": [100 + i * 0.1 for i in range(100)],
                        "high": [105 + i * 0.1 for i in range(100)],
                        "low": [95 + i * 0.1 for i in range(100)],
                        "close": [102 + i * 0.1 for i in range(100)],
                        "volume": [1000000 + i * 1000 for i in range(100)],
                    }
                )

            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                self.call_count += 1
                # 模拟快速数据返回
                return self.mock_stock_data.copy()

        # 注册组件
        mock_cache = Mock()
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IDataManager, HighPerformanceDataManager)

        # 解析数据管理器
        data_manager = self.container.resolve(IDataManager)

        # 性能测试
        start_time = time.time()

        # 模拟高频调用
        symbols = ["000001", "000002", "000003", "000004", "000005"]
        for _ in range(20):  # 每个股票调用20次
            for symbol in symbols:
                data = data_manager.get_stock_data(symbol)
                assert isinstance(data, pd.DataFrame)

        end_time = time.time()
        execution_time = end_time - start_time

        # 验证性能（100次调用应在合理时间内完成）
        assert execution_time < 5.0, f"执行时间过长: {execution_time}秒"
        assert data_manager.call_count == 100

    def test_memory_management(self):
        """测试内存管理"""
        import gc

        # 创建大数据集
        large_data = pd.DataFrame(
            {
                "date": pd.date_range(start="2020-01-01", end="2023-12-31", freq="D"),
                "close": range(1461),  # 4年的数据
            }
        )

        class MemoryAwareDataManager:
            def __init__(self, cache_manager: ICacheManager):
                self.cache_manager = cache_manager
                self.data_cache = {}

            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                # 返回大数据集的副本
                return large_data.copy()

            def clear_cache(self):
                self.data_cache.clear()
                gc.collect()

        # 注册组件
        mock_cache = Mock()
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IDataManager, MemoryAwareDataManager)

        # 解析数据管理器
        data_manager = self.container.resolve(IDataManager)

        # 记录初始内存使用
        initial_objects = len(gc.get_objects())

        # 创建多个数据副本
        data_copies = []
        for i in range(10):
            data = data_manager.get_stock_data(f"00000{i}")
            data_copies.append(data)

        # 验证数据正确性
        assert len(data_copies) == 10
        for data in data_copies:
            assert isinstance(data, pd.DataFrame)
            assert len(data) == len(large_data)

        # 清理引用
        del data_copies
        data_manager.clear_cache()

        # 强制垃圾回收
        gc.collect()

        # 验证内存清理（对象数量应该接近初始值）
        final_objects = len(gc.get_objects())
        object_increase = final_objects - initial_objects

        # 允许一定的对象增长，但不应该过多
        assert object_increase < 1000, f"内存泄漏可能：对象增加了 {object_increase} 个"

    @pytest.mark.slow
    def test_long_running_stability(self):
        """测试长时间运行的稳定性"""
        import random
        import time

        # 设置稳定的组件
        class StableDataManager:
            def __init__(self, cache_manager: ICacheManager):
                self.cache_manager = cache_manager
                self.request_count = 0
                self.error_count = 0
                # 创建模拟数据
                self.mock_stock_data = pd.DataFrame(
                    {
                        "date": pd.date_range(start="2023-01-01", periods=100, freq="D"),
                        "open": [100 + i * 0.1 for i in range(100)],
                        "high": [105 + i * 0.1 for i in range(100)],
                        "low": [95 + i * 0.1 for i in range(100)],
                        "close": [102 + i * 0.1 for i in range(100)],
                        "volume": [1000000 + i * 1000 for i in range(100)],
                    }
                )

            def get_stock_data(self, symbol: str, start_date: str = None, end_date: str = None):
                self.request_count += 1

                # 模拟偶发错误（1%概率）
                if random.random() < 0.01:
                    self.error_count += 1
                    raise ValueError(f"模拟网络错误: {symbol}")

                return self.mock_stock_data.copy()

        # 注册组件
        mock_cache = Mock()
        self.container.register(ICacheManager, lambda: mock_cache)
        self.container.register(IDataManager, StableDataManager)

        # 解析数据管理器
        data_manager = self.container.resolve(IDataManager)

        # 长时间运行测试（模拟）
        start_time = time.time()
        successful_requests = 0
        failed_requests = 0

        # 运行1000次请求
        for i in range(1000):
            try:
                symbol = f"00000{i % 10}"
                data = data_manager.get_stock_data(symbol)
                assert isinstance(data, pd.DataFrame)
                successful_requests += 1
            except ValueError:
                failed_requests += 1

            # 模拟请求间隔
            if i % 100 == 0:
                time.sleep(0.01)  # 短暂休息

        end_time = time.time()

        # 验证稳定性指标
        total_requests = successful_requests + failed_requests
        success_rate = successful_requests / total_requests

        assert total_requests == 1000
        assert success_rate > 0.95, f"成功率过低: {success_rate:.2%}"
        assert data_manager.request_count == 1000
        assert data_manager.error_count == failed_requests

        # 验证性能稳定
        avg_time_per_request = (end_time - start_time) / 1000
        assert avg_time_per_request < 0.01, f"平均请求时间过长: {avg_time_per_request:.4f}秒"
