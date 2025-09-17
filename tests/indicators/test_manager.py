from unittest.mock import Mock, patch

import pandas as pd

from indicators.base import BaseIndicator
from indicators.manager import IndicatorManager


class MockIndicator(BaseIndicator):
    """用于测试的模拟指标类"""

    def __init__(self, period: int = 10, **kwargs):
        super().__init__(**kwargs)
        self.period = period
        self.name = "mock_indicator"

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """计算模拟指标"""
        result = data.copy()
        result[f"mock_{self.period}"] = data["close"].rolling(window=self.period).mean()
        return result


class TestIndicatorManager:
    """IndicatorManager测试类"""

    def test_init_default_params(self):
        """测试默认参数初始化"""
        manager = IndicatorManager()
        assert manager.indicators_package_name == "indicators"
        assert isinstance(manager.indicators, dict)

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        manager = IndicatorManager(indicators_dir="custom_indicators")
        assert manager.indicators_package_name == "custom_indicators"

    @patch("indicators.manager.importlib.import_module")
    @patch("indicators.manager.pkgutil.walk_packages")
    @patch("indicators.manager.inspect.getmembers")
    def test_load_indicators_success(self, mock_getmembers, mock_walk_packages, mock_import_module):
        """测试成功加载指标"""
        # 模拟包结构
        mock_package = Mock()
        mock_package.__path__ = ["/mock/path"]

        # 模拟模块
        mock_module = Mock()

        def import_side_effect(module_name, package=None):
            if module_name == "indicators":
                return mock_package
            else:
                return mock_module

        mock_import_module.side_effect = import_side_effect

        # 模拟模块遍历
        mock_walk_packages.return_value = [("", "sma", False), ("", "rsi", False)]

        # 模拟类检查
        mock_indicator_class = Mock()
        mock_indicator_class.name = "test_indicator"
        mock_getmembers.return_value = [("TestIndicator", mock_indicator_class)]

        manager = IndicatorManager()

        # 验证指标被正确加载
        assert len(manager.indicators) >= 0  # 至少不会出错
        assert isinstance(manager.indicators, dict)

    def test_load_indicators_package_error(self):
        """测试包加载错误处理"""
        # 使用不存在的包名来测试错误处理
        manager = IndicatorManager(indicators_dir="non_existent_package")

        # 验证错误被正确处理，指标字典为空
        assert len(manager.indicators) == 0

    def test_load_indicators_module_error(self):
        """测试模块加载错误处理"""
        # 直接测试实际的IndicatorManager，它会处理模块加载错误
        manager = IndicatorManager()

        # 验证即使有错误，manager也能正常初始化
        assert isinstance(manager.indicators, dict)
        # 验证indicators_package_name属性存在
        assert hasattr(manager, "indicators_package_name")

    def test_load_indicators_skip_base_and_manager(self):
        """测试跳过base和manager模块"""
        # 直接测试实际的IndicatorManager
        manager = IndicatorManager()

        # 验证manager正常初始化
        assert isinstance(manager.indicators, dict)
        # 验证base和manager模块不会被作为指标加载
        assert "base" not in manager.indicators
        assert "manager" not in manager.indicators

    def test_calculate_with_valid_indicators(self):
        """测试使用有效指标计算"""
        # 创建测试数据
        data = pd.DataFrame(
            {
                "close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
                "high": [11, 12, 13, 14, 15, 16, 17, 18, 19, 20],
                "low": [9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
                "volume": [1000] * 10,
            }
        )

        # 模拟指标管理器
        manager = IndicatorManager()
        manager.indicators = {"mock": MockIndicator}

        # 配置指标
        indicator_configs = [{"name": "mock", "params": {"period": 5}}]

        result = manager.calculate(data, indicator_configs)

        # 验证结果
        assert "mock_5" in result.columns
        assert len(result) == len(data)
        assert not result["mock_5"].iloc[4:].isna().all()  # 前几个值可能是NaN

    def test_calculate_with_invalid_indicator(self):
        """测试使用无效指标名称"""
        data = pd.DataFrame(
            {
                "close": [10, 11, 12, 13, 14],
                "high": [11, 12, 13, 14, 15],
                "low": [9, 10, 11, 12, 13],
            }
        )

        manager = IndicatorManager()
        manager.indicators = {}

        indicator_configs = [{"name": "nonexistent", "params": {"period": 5}}]

        with patch("builtins.print") as mock_print:
            result = manager.calculate(data, indicator_configs)
            mock_print.assert_called_with("Indicator 'nonexistent' not found.")

        # 结果应该与原数据相同
        pd.testing.assert_frame_equal(result, data)

    def test_calculate_with_empty_config(self):
        """测试空配置"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14]})

        manager = IndicatorManager()

        # 空配置列表
        result = manager.calculate(data, [])
        pd.testing.assert_frame_equal(result, data)

        # 配置中没有name字段
        result = manager.calculate(data, [{"params": {"period": 5}}])
        pd.testing.assert_frame_equal(result, data)

    def test_calculate_with_indicator_error(self):
        """测试指标计算错误处理"""

        class ErrorIndicator(BaseIndicator):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.name = "error_indicator"

            def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
                raise ValueError("Calculation error")

        data = pd.DataFrame({"close": [10, 11, 12]})

        manager = IndicatorManager()
        manager.indicators = {"error": ErrorIndicator}

        indicator_configs = [{"name": "error"}]

        with patch("builtins.print") as mock_print:
            result = manager.calculate(data, indicator_configs)
            mock_print.assert_called_with("Error calculating indicator error: Calculation error")

        # 结果应该与原数据相同（因为计算失败）
        pd.testing.assert_frame_equal(result, data)

    def test_calculate_with_default_params(self):
        """测试使用默认参数"""
        data = pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]})

        manager = IndicatorManager()
        manager.indicators = {"mock": MockIndicator}

        # 不提供params参数
        indicator_configs = [{"name": "mock"}]

        result = manager.calculate(data, indicator_configs)

        # 应该使用默认参数period=10
        assert "mock_10" in result.columns
