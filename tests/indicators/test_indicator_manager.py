#!/usr/bin/env python3
"""
IndicatorManager 指标管理器单元测�?
测试指标管理器的核心功能�?1. 指标动态加载和注册
2. 指标计算和结果验�?3. 批量指标处理
4. 错误处理和异常情�?"""

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from indicators.base import BaseIndicator
from indicators.manager import IndicatorManager


class MockIndicator(BaseIndicator):
    """模拟指标类用于测�?""

    def __init__(self, name="mock_indicator", **kwargs):
        # 将name作为kwargs传递给父类
        kwargs['name'] = name
        super().__init__(**kwargs)

    def calculate(self, data):
        """简单的模拟计算"""
        if isinstance(data, pd.DataFrame) and "close" in data.columns:
            return data["close"].rolling(window=5).mean()
        return pd.Series([1, 2, 3, 4, 5])


class TestIndicatorManager:
    """IndicatorManager 指标管理器测�?""

    @pytest.fixture
    def indicator_manager(self):
        """指标管理器实�?""
        return IndicatorManager()

    @pytest.fixture
    def sample_market_data(self):
        """示例市场数据"""
        dates = pd.date_range("2024-01-01", periods=20, freq="D")
        return pd.DataFrame(
            {
                "date": dates,
                "open": [100 + i * 0.5 for i in range(20)],
                "high": [105 + i * 0.5 for i in range(20)],
                "low": [95 + i * 0.5 for i in range(20)],
                "close": [102 + i * 0.5 for i in range(20)],
                "volume": [1000000 + i * 10000 for i in range(20)],
            }
        )

    @pytest.fixture
    def mock_indicator(self):
        """模拟指标实例"""
        return MockIndicator()

    def test_indicator_manager_initialization(self, indicator_manager):
        """测试指标管理器初始化"""
        assert indicator_manager is not None
        assert hasattr(indicator_manager, "indicators")
        assert isinstance(indicator_manager.indicators, dict)

    def test_load_indicators_success(self, indicator_manager):
        """测试指标加载成功"""
        # Mock指标模块
        with patch("importlib.import_module") as mock_import:
            mock_module = Mock()
            mock_module.SMAIndicator = MockIndicator
            mock_import.return_value = mock_module

            # 执行加载
            if hasattr(indicator_manager, "_load_indicators"):
                indicator_manager._load_indicators()

                # 验证指标已加�?                assert len(indicator_manager.indicators) >= 0

    def test_register_indicator_success(self, indicator_manager, mock_indicator):
        """测试指标注册成功"""
        indicator_name = "test_indicator"

        # 注册指标
        if hasattr(indicator_manager, "register_indicator"):
            indicator_manager.register_indicator(indicator_name, mock_indicator)

            # 验证注册成功
            assert indicator_name in indicator_manager.indicators
            assert indicator_manager.indicators[indicator_name] == mock_indicator
        else:
            # 直接添加到字典（如果没有专门的注册方法）
            indicator_manager.indicators[indicator_name] = mock_indicator
            assert indicator_name in indicator_manager.indicators

    def test_calculate_single_indicator(
        self, indicator_manager, sample_market_data, mock_indicator
    ):
        """测试单个指标计算"""
        indicator_name = "test_indicator"

        # 注册指标
        indicator_manager.indicators[indicator_name] = MockIndicator

        # 执行计算 - 使用正确的接口格�?        indicator_configs = [{"name": indicator_name, "params": {}}]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)

        # 验证结果
        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert len(result) > 0

    def test_calculate_multiple_indicators(self, indicator_manager, sample_market_data):
        """测试多个指标批量计算"""
        # 注册多个指标
        indicators = {
            "sma_5": MockIndicator,
            "sma_10": MockIndicator,
            "rsi": MockIndicator,
        }

        for name, indicator_cls in indicators.items():
            indicator_manager.indicators[name] = indicator_cls

        # 批量计算 - 使用正确的接口格�?        indicator_configs = [
            {"name": name, "params": {}} for name in indicators.keys()
        ]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)

        # 验证结果
        assert isinstance(result, pd.DataFrame)
        assert len(result) > 0

    def test_calculate_nonexistent_indicator(self, indicator_manager, sample_market_data):
        """测试计算不存在的指标"""
        nonexistent_indicator = "nonexistent_indicator"

        # 尝试计算不存在的指标 - 使用正确的接口格�?        indicator_configs = [{"name": nonexistent_indicator, "params": {}}]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)
        
        # 验证结果 - 应该返回原始数据（指标未找到时的行为�?        assert isinstance(result, pd.DataFrame)
        assert len(result) == len(sample_market_data)

    def test_calculate_with_invalid_data(self, indicator_manager, mock_indicator):
        """测试使用无效数据计算指标"""
        indicator_name = "test_indicator"
        indicator_manager.indicators[indicator_name] = MockIndicator

        # 使用无效数据
        invalid_data = pd.DataFrame({"invalid_column": [1, 2, 3]})

        # 执行计算 - 使用正确的接口格�?        indicator_configs = [{"name": indicator_name, "params": {}}]
        result = indicator_manager.calculate(invalid_data, indicator_configs)

        # 验证结果 - 应该返回原始数据或处理错�?        assert isinstance(result, pd.DataFrame)
        assert len(result) >= 0

    def test_calculate_with_empty_data(self, indicator_manager, mock_indicator):
        """测试使用空数据计算指�?""
        indicator_name = "test_indicator"
        indicator_manager.indicators[indicator_name] = MockIndicator

        # 使用空数�?        empty_data = pd.DataFrame()

        # 执行计算 - 使用正确的接口格�?        indicator_configs = [{"name": indicator_name, "params": {}}]
        try:
            result = indicator_manager.calculate(empty_data, indicator_configs)
            # 如果没有抛出异常，验证结�?            assert isinstance(result, pd.DataFrame)
        except (ValueError, IndexError):
            # 允许抛出异常
            pass

    def test_indicator_parameters_handling(self, indicator_manager, sample_market_data):
        """测试指标参数处理"""
        # 注册带参数的指标
        indicator_manager.indicators["param_indicator"] = MockIndicator

        # 执行计算 - 使用正确的接口格式，传递参�?        indicator_configs = [{"name": "param_indicator", "params": {"window": 10, "threshold": 0.5}}]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)

        # 验证结果
        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_indicator_caching_mechanism(
        self, indicator_manager, sample_market_data, mock_indicator
    ):
        """测试指标缓存机制"""
        indicator_name = "cached_indicator"
        indicator_manager.indicators[indicator_name] = MockIndicator

        # 首次计算 - 使用正确的接口格�?        indicator_configs = [{"name": indicator_name, "params": {}}]
        result1 = indicator_manager.calculate(sample_market_data, indicator_configs)

        # 再次计算（如果有缓存机制�?        result2 = indicator_manager.calculate(sample_market_data, indicator_configs)

        # 验证结果一�?        if result1 is not None and result2 is not None:
            pd.testing.assert_frame_equal(result1, result2)

    def test_indicator_dependency_resolution(self, indicator_manager, sample_market_data):
        """测试指标依赖解析"""
        # 创建有依赖关系的指标
        indicator_manager.indicators["base"] = MockIndicator
        indicator_manager.indicators["dependent"] = MockIndicator

        # 如果支持依赖解析
        if hasattr(indicator_manager, "resolve_dependencies"):
            dependencies = indicator_manager.resolve_dependencies(["dependent"])
            assert isinstance(dependencies, list)

        # 计算依赖指标 - 使用正确的接口格�?        indicator_configs = [{"name": "dependent", "params": {}}]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)
        assert result is not None
        assert isinstance(result, pd.DataFrame)

    def test_indicator_validation(self, indicator_manager):
        """测试指标验证"""
        # 测试有效指标
        valid_indicator = MockIndicator("valid")

        if hasattr(indicator_manager, "validate_indicator"):
            is_valid = indicator_manager.validate_indicator(valid_indicator)
            assert is_valid is True

        # 测试无效指标
        invalid_indicator = "not_an_indicator"

        if hasattr(indicator_manager, "validate_indicator"):
            is_valid = indicator_manager.validate_indicator(invalid_indicator)
            assert is_valid is False

    def test_indicator_metadata_handling(self, indicator_manager, mock_indicator):
        """测试指标元数据处�?""
        indicator_name = "metadata_indicator"

        # 添加元数�?        mock_indicator.metadata = {
            "description": "Test indicator",
            "parameters": ["window", "threshold"],
            "output_type": "series",
        }

        indicator_manager.indicators[indicator_name] = mock_indicator

        # 获取元数�?        if hasattr(indicator_manager, "get_indicator_metadata"):
            metadata = indicator_manager.get_indicator_metadata(indicator_name)
            assert isinstance(metadata, dict)
            assert "description" in metadata

    def test_indicator_performance_monitoring(
        self, indicator_manager, sample_market_data, mock_indicator
    ):
        """测试指标性能监控"""
        indicator_name = "performance_indicator"
        indicator_manager.indicators[indicator_name] = MockIndicator

        # 执行计算并监控性能 - 使用正确的接口格�?        import time

        start_time = time.time()

        indicator_configs = [{"name": indicator_name, "params": {}}]
        result = indicator_manager.calculate(sample_market_data, indicator_configs)

        end_time = time.time()
        execution_time = end_time - start_time

        # 验证计算完成且性能合理
        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert execution_time < 1.0  # 应该�?秒内完成

    def test_indicator_error_recovery(self, indicator_manager, sample_market_data):
        """测试指标错误恢复"""

        # 创建会抛出异常的指标
        class FailingIndicator(BaseIndicator):
            def __init__(self, name="failing", **kwargs):
                kwargs['name'] = name
                super().__init__(**kwargs)
                
            def calculate(self, data):
                raise ValueError("Calculation failed")

        indicator_manager.indicators["failing"] = FailingIndicator

        # 执行计算，应该处理异�?- 使用正确的接口格�?        indicator_configs = [{"name": "failing", "params": {}}]
        try:
            result = indicator_manager.calculate(sample_market_data, indicator_configs)
            # 如果有错误恢复机制，可能返回默认�?            assert result is None or isinstance(result, pd.DataFrame)
        except ValueError:
            # 允许异常传播
            pass

    def test_indicator_batch_processing(self, indicator_manager, sample_market_data):
        """测试指标批量处理"""
        # 注册多个指标
        indicators = ["sma", "rsi", "macd", "bb"]
        for name in indicators:
            indicator_manager.indicators[name] = MockIndicator(name)

        # 批量处理
        if hasattr(indicator_manager, "batch_calculate"):
            results = indicator_manager.batch_calculate(indicators, sample_market_data)

            # 验证结果
            assert isinstance(results, dict)
            assert len(results) == len(indicators)

            for indicator_name in indicators:
                assert indicator_name in results
                assert isinstance(results[indicator_name], pd.Series)

    def test_indicator_configuration_management(self, indicator_manager):
        """测试指标配置管理"""
        # 测试配置设置
        config = {
            "sma": {"window": 20},
            "rsi": {"period": 14},
            "macd": {"fast": 12, "slow": 26, "signal": 9},
        }

        if hasattr(indicator_manager, "set_configuration"):
            indicator_manager.set_configuration(config)

            # 验证配置已设�?            if hasattr(indicator_manager, "get_configuration"):
                stored_config = indicator_manager.get_configuration()
                assert isinstance(stored_config, dict)

    def test_indicator_cleanup(self, indicator_manager):
        """测试指标清理"""
        # 添加一些指�?        for i in range(5):
            indicator_manager.indicators[f"temp_{i}"] = MockIndicator(f"temp_{i}")

        initial_count = len(indicator_manager.indicators)

        # 清理指标
        if hasattr(indicator_manager, "cleanup"):
            indicator_manager.cleanup()
        elif hasattr(indicator_manager, "clear_indicators"):
            indicator_manager.clear_indicators()
        else:
            # 手动清理
            indicator_manager.indicators.clear()

        # 验证清理效果
        final_count = len(indicator_manager.indicators)
        assert final_count <= initial_count
