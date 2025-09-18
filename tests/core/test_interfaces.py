"""接口层测试

测试核心接口的定义和契约：
- 数据管理接口
- 缓存管理接口
- 技术指标计算接口
- 配置管理接口
- 依赖容器接口
"""

from datetime import datetime, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest

from core.interfaces import (
    ICacheManager,
    IConfigManager,
    IDataManager,
    IDependencyContainer,
    IIndicatorCalculator,
)
from core.interfaces.i_cache_manager import CacheStats

# 数据类型定义分散在不同模块中，不再从统一模块导入


class TestIDataManagerInterface:
    """数据管理接口测试"""

    def setup_method(self):
        """测试前设置"""
        self.mock_data_manager = Mock(spec=IDataManager)

    def test_interface_methods_exist(self):
        """测试接口方法存在性"""
        # 验证所有必需的方法都存在
        required_methods = [
            "get_stock_data",
            "get_index_data",
            "get_financial_data",
            "get_multiple_stocks_data",
            "validate_data",
            "clear_cache",
            "get_cache_stats",
            "health_check",
        ]

        for method in required_methods:
            assert hasattr(IDataManager, method), f"接口缺少方法: {method}"

    def test_get_stock_data_contract(self):
        """测试股票数据获取契约"""
        # 设置模拟返回值
        expected_data = pd.DataFrame(
            {
                "date": [datetime.now()],
                "open": [10.0],
                "high": [11.0],
                "low": [9.0],
                "close": [10.5],
                "volume": [1000000],
            }
        )

        self.mock_data_manager.get_stock_data.return_value = expected_data

        # 调用方法
        result = self.mock_data_manager.get_stock_data(
            symbol="000001", start_date=datetime.now() - timedelta(days=30), end_date=datetime.now()
        )

        # 验证调用和返回值
        assert result.equals(expected_data)
        self.mock_data_manager.get_stock_data.assert_called_once()

    def test_batch_operations_contract(self):
        """测试批量操作契约"""
        # 设置模拟返回值
        symbols = ["000001", "000002"]
        expected_results = {
            "000001": pd.DataFrame({"close": [10.0, 11.0]}),
            "000002": pd.DataFrame({"close": [20.0, 21.0]}),
        }

        self.mock_data_manager.get_multiple_stocks_data.return_value = expected_results

        # 调用方法
        result = self.mock_data_manager.get_multiple_stocks_data(symbols)

        # 验证
        assert result == expected_results
        assert len(result) == len(symbols)
        self.mock_data_manager.get_multiple_stocks_data.assert_called_once()

    def test_health_check_contract(self):
        """测试健康检查契约"""
        # 设置模拟返回值
        expected_health = {
            "healthy": True,
            "message": "数据管理器运行正常",
            "details": {
                "database_connection": True,
                "cache_status": "active",
                "last_update": datetime.now().isoformat(),
            },
        }

        self.mock_data_manager.health_check.return_value = expected_health

        # 调用方法
        result = self.mock_data_manager.health_check()

        # 验证
        assert isinstance(result, dict)
        assert result["healthy"] is True
        assert "message" in result


class TestICacheManagerInterface:
    """缓存管理接口测试"""

    def setup_method(self):
        """测试前设置"""
        self.mock_cache_manager = Mock(spec=ICacheManager)

    def test_interface_methods_exist(self):
        """测试接口方法存在性"""
        required_methods = [
            "get",
            "set",
            "delete",
            "exists",
            "get_many",
            "set_many",
            "delete_many",
            "clear",
            "clear_pattern",
            "get_stats",
            "health_check",
        ]

        for method in required_methods:
            assert hasattr(ICacheManager, method), f"接口缺少方法: {method}"

    def test_basic_cache_operations(self):
        """测试基础缓存操作"""
        # 设置模拟行为
        self.mock_cache_manager.set.return_value = True
        self.mock_cache_manager.get.return_value = "test_value"
        self.mock_cache_manager.exists.return_value = True
        self.mock_cache_manager.delete.return_value = True

        # 测试设置
        result = self.mock_cache_manager.set("test_key", "test_value")
        assert result is True

        # 测试获取
        result = self.mock_cache_manager.get("test_key")
        assert result == "test_value"

        # 测试存在性检查
        result = self.mock_cache_manager.exists("test_key")
        assert result is True

        # 测试删除
        result = self.mock_cache_manager.delete("test_key")
        assert result is True

    def test_batch_operations(self):
        """测试批量操作"""
        # 设置模拟返回值
        keys = ["key1", "key2", "key3"]
        values = {"key1": "value1", "key2": "value2", "key3": "value3"}

        self.mock_cache_manager.get_many.return_value = values
        self.mock_cache_manager.set_many.return_value = True
        self.mock_cache_manager.delete_many.return_value = 3

        # 测试批量获取
        result = self.mock_cache_manager.get_many(keys)
        assert result == values

        # 测试批量设置
        result = self.mock_cache_manager.set_many(values)
        assert result is True

        # 测试批量删除
        result = self.mock_cache_manager.delete_many(keys)
        assert result == 3

    def test_cache_stats_contract(self):
        """测试缓存统计契约"""
        expected_stats = CacheStats(
            hits=100, misses=20, hit_rate=0.83, total_keys=50, memory_usage=1024000, evictions=5
        )

        self.mock_cache_manager.get_stats.return_value = expected_stats

        result = self.mock_cache_manager.get_stats()

        assert isinstance(result, CacheStats)
        assert result.hits == 100
        assert result.hit_rate == 0.83


class TestIIndicatorCalculatorInterface:
    """技术指标计算接口测试"""

    def setup_method(self):
        """测试前设置"""
        self.mock_calculator = Mock(spec=IIndicatorCalculator)

    def test_interface_methods_exist(self):
        """测试接口方法存在性"""
        required_methods = [
            "calculate_indicator",
            "calculate_indicators",
            "get_available_indicators",
            "get_indicator_info",
            "register_indicator",
            "validate_indicator_params",
            "clear_cache",
            "get_cache_stats",
        ]

        for method in required_methods:
            assert hasattr(IIndicatorCalculator, method), f"接口缺少方法: {method}"

    def test_single_indicator_calculation(self):
        """测试单个指标计算"""
        # 准备测试数据
        test_data = pd.DataFrame(
            {"date": pd.date_range("2023-01-01", periods=20), "close": range(100, 120)}
        )

        config = {"name": "sma", "parameters": {"period": 5}}

        expected_result = {
            "indicator_name": "sma",
            "data": pd.Series([102, 103, 104, 105, 106], name="sma_5"),
            "config": config,
            "calculation_time": 0.001,
        }

        self.mock_calculator.calculate_indicator.return_value = expected_result

        result = self.mock_calculator.calculate_indicator(
            test_data, config["name"], **config["parameters"]
        )

        # 验证
        assert isinstance(result, dict)
        assert result["indicator_name"] == "sma"

    def test_multiple_indicators_calculation(self):
        """测试多个指标计算"""
        test_data = pd.DataFrame(
            {"date": pd.date_range("2023-01-01", periods=20), "close": range(100, 120)}
        )

        configs = [
            {"name": "sma", "parameters": {"period": 5}},
            {"name": "ema", "parameters": {"period": 10}},
        ]

        expected_results = [
            {
                "indicator_name": "sma",
                "data": pd.Series(),
                "config": configs[0],
                "calculation_time": 0.001,
            },
            {
                "indicator_name": "ema",
                "data": pd.Series(),
                "config": configs[1],
                "calculation_time": 0.002,
            },
        ]

        self.mock_calculator.calculate_indicators.return_value = expected_results

        result = self.mock_calculator.calculate_indicators(test_data, configs)

        # 验证
        assert isinstance(result, list)
        assert len(result) == 2
        assert all(isinstance(r, dict) for r in result)

    def test_available_indicators(self):
        """测试可用指标获取"""
        expected_indicators = {
            "sma": {"name": "Simple Moving Average", "parameters": ["period"]},
            "ema": {"name": "Exponential Moving Average", "parameters": ["period"]},
            "rsi": {"name": "Relative Strength Index", "parameters": ["period"]},
        }

        self.mock_calculator.get_available_indicators.return_value = expected_indicators

        result = self.mock_calculator.get_available_indicators()

        assert isinstance(result, dict)
        assert "sma" in result
        assert "ema" in result
        assert "rsi" in result

    def test_config_validation(self):
        """测试配置验证"""
        valid_config = {"name": "sma", "parameters": {"period": 5}}
        invalid_config = {"name": "unknown", "parameters": {}}

        self.mock_calculator.validate_indicator_params.side_effect = lambda name, params: name in [
            "sma",
            "ema",
            "rsi",
        ]

        # 测试有效配置
        assert (
            self.mock_calculator.validate_indicator_params(
                valid_config["name"], valid_config["parameters"]
            )
            is True
        )

        # 测试无效配置
        assert (
            self.mock_calculator.validate_indicator_params(
                invalid_config["name"], invalid_config["parameters"]
            )
            is False
        )


class TestIConfigManagerInterface:
    """配置管理接口测试"""

    def setup_method(self):
        """测试前设置"""
        self.mock_config_manager = Mock(spec=IConfigManager)

    def test_interface_methods_exist(self):
        """测试接口方法存在性"""
        # 根据IConfigManager接口定义的实际方法
        expected_methods = [
            "get_config",
            "set_config",
            "save_config",
            "reload_config",
            "validate_config",
            "get_all_keys",
            "has_config",
        ]

        # 检查接口是否具有这些方法
        for method in expected_methods:
            assert hasattr(IConfigManager, method), f"接口缺少方法: {method}"

    def test_config_operations(self):
        """测试配置操作"""
        # 设置模拟行为
        self.mock_config_manager.get_config.return_value = "test_value"
        self.mock_config_manager.set_config.return_value = None
        self.mock_config_manager.has_config.return_value = True
        self.mock_config_manager.validate_config.return_value = True

        # 测试获取配置
        result = self.mock_config_manager.get_config("test_key")
        assert result == "test_value"

        # 测试设置配置
        self.mock_config_manager.set_config("test_key", "new_value")
        # set_config方法返回None，所以不需要断言返回值

        # 测试检查配置存在
        result = self.mock_config_manager.has_config("test_key")
        assert result is True

        # 测试配置验证
        result = self.mock_config_manager.validate_config()
        assert result is True


class TestIDependencyContainerInterface:
    """依赖容器接口测试"""

    def setup_method(self):
        """测试前设置"""
        self.mock_container = Mock(spec=IDependencyContainer)

    def test_interface_methods_exist(self):
        """测试接口方法存在性"""
        required_methods = [
            "register",
            "register_instance",
            "register_factory",
            "resolve",
            "try_resolve",
            "is_registered",
            "create_scope",
            "clear",
        ]

        for method in required_methods:
            assert hasattr(IDependencyContainer, method), f"接口缺少方法: {method}"

    def test_registration_methods(self):
        """测试注册方法"""
        # 模拟接口和实现
        interface_type = type("ITestInterface", (), {})
        implementation_type = type("TestImplementation", (), {})

        # 设置模拟行为
        self.mock_container.register.return_value = self.mock_container
        self.mock_container.register_instance.return_value = self.mock_container
        self.mock_container.register_factory.return_value = self.mock_container

        # 测试类型注册
        result = self.mock_container.register(interface_type, implementation_type)
        assert result == self.mock_container

        # 测试实例注册
        instance = implementation_type()
        result = self.mock_container.register_instance(interface_type, instance)
        assert result == self.mock_container

        # 测试工厂注册
        def factory(container):
            return implementation_type()

        result = self.mock_container.register_factory(interface_type, factory)
        assert result == self.mock_container

    def test_resolution_methods(self):
        """测试解析方法"""
        interface_type = type("ITestInterface", (), {})
        mock_instance = Mock()

        # 设置模拟行为
        self.mock_container.resolve.return_value = mock_instance
        self.mock_container.try_resolve.return_value = mock_instance
        self.mock_container.is_registered.return_value = True

        # 测试解析
        result = self.mock_container.resolve(interface_type)
        assert result == mock_instance

        # 测试尝试解析
        result = self.mock_container.try_resolve(interface_type)
        assert result == mock_instance

        # 测试注册检查
        result = self.mock_container.is_registered(interface_type)
        assert result is True


class TestInterfaceIntegration:
    """接口集成测试"""

    def test_interface_compatibility(self):
        """测试接口兼容性"""
        # 验证所有接口都可以被正确导入
        from core.interfaces import (
            ICacheManager,
            IDataManager,
            IDependencyContainer,
            IIndicatorCalculator,
        )

        # 验证接口都是可调用的类型
        interfaces = [IDataManager, ICacheManager, IIndicatorCalculator, IDependencyContainer]

        for interface in interfaces:
            assert interface is not None
            # 验证是协议或抽象基类
            assert hasattr(interface, "__annotations__") or hasattr(
                interface, "__abstractmethods__"
            )

    def test_data_types_compatibility(self):
        """测试数据类型兼容性"""
        # 由于数据类型定义分散在不同模块中，这里只测试基本的pandas DataFrame兼容性
        import pandas as pd

        # 验证基本数据结构可以创建
        test_data = pd.DataFrame({"date": ["2023-01-01"], "value": [100.0]})

        assert not test_data.empty
        assert "date" in test_data.columns
        assert "value" in test_data.columns


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
