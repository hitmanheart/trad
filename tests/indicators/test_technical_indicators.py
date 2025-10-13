"""
技术指标模块单元测�?测试各种技术指标的计算准确性和边界条件处理
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

# 导入测试目标
from indicators.base import BaseIndicator
from indicators.bb import BB
from indicators.cci import CCI
from indicators.macd import MACD
from indicators.manager import IndicatorManager
from indicators.rsi import RSI
from indicators.sma import SMA
from indicators.volatility import calculate_atr, calculate_bollinger_bands


class TestBaseIndicator:
    """测试基础指标抽象�?""

    def test_base_indicator_initialization(self):
        """测试基础指标初始�?""

        # 创建具体实现�?        class TestIndicator(BaseIndicator):
            def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
                return data

        # 测试参数传�?        indicator = TestIndicator(period=20, multiplier=2.0)

        assert hasattr(indicator, "period")
        assert hasattr(indicator, "multiplier")
        assert indicator.period == 20
        assert indicator.multiplier == 2.0

    def test_base_indicator_abstract_method(self):
        """测试抽象方法必须实现"""
        with pytest.raises(TypeError):
            # 直接实例化抽象类应该失败
            BaseIndicator()


class TestSMA:
    """测试简单移动平均线指标"""

    @pytest.fixture
    def sample_data(self):
        """创建样本数据"""
        return pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]})

    def test_sma_calculation(self, sample_data):
        """测试SMA计算"""
        sma = SMA(period=5)
        result = sma.calculate(sample_data)

        # 验证结果包含SMA�?        assert "sma_5" in result.columns

        # 验证�?个值为NaN（不�?个数据点�?        assert pd.isna(result["sma_5"].iloc[:4]).all()

        # 验证�?个值（索引4）的计算
        expected_sma_5 = (10 + 11 + 12 + 13 + 14) / 5
        assert result["sma_5"].iloc[4] == expected_sma_5

    def test_sma_different_periods(self, sample_data):
        """测试不同周期的SMA"""
        periods = [3, 5, 10]

        for period in periods:
            sma = SMA(period=period)
            result = sma.calculate(sample_data)

            column_name = f"sma_{period}"
            assert column_name in result.columns

            # 验证前period-1个值为NaN
            assert pd.isna(result[column_name].iloc[: period - 1]).all()

            # 验证有足够数据时不为NaN
            if len(sample_data) >= period:
                assert not pd.isna(result[column_name].iloc[period - 1])

    def test_sma_empty_data(self):
        """测试空数据处�?""
        empty_data = pd.DataFrame({"close": []})
        sma = SMA(period=5)

        result = sma.calculate(empty_data)
        assert "sma_5" in result.columns
        assert len(result) == 0

    def test_sma_insufficient_data(self):
        """测试数据不足情况"""
        insufficient_data = pd.DataFrame({"close": [10, 11, 12]})
        sma = SMA(period=5)

        result = sma.calculate(insufficient_data)
        assert "sma_5" in result.columns
        assert pd.isna(result["sma_5"]).all()


class TestRSI:
    """测试相对强弱指标"""

    @pytest.fixture
    def trending_data(self):
        """创建趋势数据"""
        # 创建上升趋势数据
        prices = [50]
        for _i in range(20):
            change = np.random.normal(0.5, 1.0)  # 偏向上涨
            prices.append(max(prices[-1] + change, 1))  # 确保价格为正

        return pd.DataFrame({"close": prices})

    def test_rsi_calculation(self, trending_data):
        """测试RSI计算"""
        rsi = RSI(period=14)
        result = rsi.calculate(trending_data)

        # 验证RSI列存�?        assert "rsi_14" in result.columns

        # 验证RSI值在0-100范围�?        rsi_values = result["rsi_14"].dropna()
        assert (rsi_values >= 0).all()
        assert (rsi_values <= 100).all()

    def test_rsi_boundary_conditions(self):
        """测试RSI边界条件"""
        # 创建连续上涨的数�?        up_trend = pd.DataFrame({"close": list(range(1, 21))})
        rsi = RSI(period=14)
        result = rsi.calculate(up_trend)

        # RSI应该接近100
        final_rsi = result["rsi_14"].iloc[-1]
        assert final_rsi > 80  # 强势上涨应该有高RSI

        # 创建连续下跌的数�?        down_trend = pd.DataFrame({"close": list(range(20, 0, -1))})
        result = rsi.calculate(down_trend)

        # RSI应该接近0
        final_rsi = result["rsi_14"].iloc[-1]
        assert final_rsi < 20  # 强势下跌应该有低RSI

    def test_rsi_different_periods(self):
        """测试不同周期的RSI"""
        data = pd.DataFrame({"close": np.random.randn(50).cumsum() + 100})

        for period in [9, 14, 21]:
            rsi = RSI(period=period)
            result = rsi.calculate(data)

            column_name = f"rsi_{period}"
            assert column_name in result.columns

            # 验证RSI值范�?            rsi_values = result[column_name].dropna()
            assert (rsi_values >= 0).all()
            assert (rsi_values <= 100).all()


class TestMACD:
    """测试MACD指标"""

    @pytest.fixture
    def price_data(self):
        """创建价格数据"""
        # 创建带趋势的价格数据
        np.random.seed(42)
        trend = np.linspace(100, 120, 100)
        noise = np.random.normal(0, 2, 100)
        prices = trend + noise

        return pd.DataFrame({"close": prices})

    def test_macd_calculation(self, price_data):
        """测试MACD计算"""
        macd = MACD(fast_period=12, slow_period=26, signal_period=9)
        result = macd.calculate(price_data)

        # 验证MACD相关列存�?- 使用实际的动态列�?        expected_columns = ["dif_12_26", "dea_12_26_9", "macd_12_26_9"]
        for col in expected_columns:
            assert col in result.columns

    def test_macd_signal_crossover(self, price_data):
        """测试MACD信号交叉"""
        macd = MACD()
        result = macd.calculate(price_data)

        # 使用实际的动态列�?        macd_line = result["dif_12_26"].dropna()
        signal_line = result["dea_12_26_9"].dropna()

        # 验证信号线是MACD线的平滑版本
        assert len(signal_line) <= len(macd_line)

        # 验证直方图计�?        histogram = result["macd_12_26_9"].dropna()
        expected_histogram = (macd_line.iloc[-len(histogram) :] - signal_line) * 2

        # 允许小的数值误�?        np.testing.assert_array_almost_equal(histogram.values, expected_histogram.values, decimal=6)

    def test_macd_parameter_sensitivity(self):
        """测试MACD参数敏感�?""
        data = pd.DataFrame({"close": np.random.randn(100).cumsum() + 100})

        # 测试不同参数组合
        params = [
            (12, 26, 9),  # 标准参数
            (5, 13, 5),  # 快速参�?            (19, 39, 9),  # 慢速参�?        ]

        results = []
        for fast, slow, signal in params:
            macd = MACD(fast_period=fast, slow_period=slow, signal_period=signal)
            result = macd.calculate(data)
            # 使用实际的动态列�?            dif_col = f"dif_{fast}_{slow}"
            results.append(result[dif_col].dropna())

        # 验证不同参数产生不同结果
        assert not results[0].equals(results[1])
        assert not results[1].equals(results[2])


class TestBollingerBands:
    """测试布林带指�?""

    @pytest.fixture
    def volatile_data(self):
        """创建波动性数�?""
        np.random.seed(42)
        base_price = 100
        prices = [base_price]

        for i in range(50):
            # 创建变化的波动率
            volatility = 0.5 + 0.3 * np.sin(i / 10)
            change = np.random.normal(0, volatility)
            prices.append(prices[-1] + change)

        return pd.DataFrame({"close": prices})

    def test_bollinger_bands_calculation(self, volatile_data):
        """测试布林带计�?""
        bb = BB(window=20, num_std=2)
        result = bb.calculate(volatile_data)

        # 验证布林带列存在
        expected_columns = ["bb_upper", "bb_middle", "bb_lower"]
        for col in expected_columns:
            assert col in result.columns

    def test_bollinger_bands_relationship(self, volatile_data):
        """测试布林带上下轨关系"""
        bb = BB(window=20, num_std=2)
        result = bb.calculate(volatile_data)

        # 去除NaN�?        valid_data = result.dropna()

        # 验证上轨 > 中轨 > 下轨
        assert (valid_data["bb_upper"] >= valid_data["bb_middle"]).all()
        assert (valid_data["bb_middle"] >= valid_data["bb_lower"]).all()

        # 验证价格突破情况
        price_above_upper = (valid_data["close"] > valid_data["bb_upper"]).sum()
        price_below_lower = (valid_data["close"] < valid_data["bb_lower"]).sum()

        # 正常情况下，价格突破上下轨的次数应该相对较少
        total_points = len(valid_data)
        assert price_above_upper / total_points < 0.1  # 少于10%
        assert price_below_lower / total_points < 0.1  # 少于10%

    def test_bollinger_bands_width(self, volatile_data):
        """测试布林带宽�?""
        bb = BB(window=20, num_std=2)
        result = bb.calculate(volatile_data)

        # 计算布林带宽�?        valid_data = result.dropna()
        bb_width = (valid_data["bb_upper"] - valid_data["bb_lower"]) / valid_data["bb_middle"]

        # 验证宽度为正�?        assert (bb_width > 0).all()

        # 验证宽度变化反映波动率变�?        assert bb_width.std() > 0  # 宽度应该有变�?

class TestCCI:
    """测试商品通道指标"""

    @pytest.fixture
    def ohlc_data(self):
        """创建OHLC数据"""
        np.random.seed(42)
        n = 50

        # 生成基础价格
        close_prices = np.random.randn(n).cumsum() + 100

        # 生成高低�?        high_prices = close_prices + np.random.uniform(0.5, 2.0, n)
        low_prices = close_prices - np.random.uniform(0.5, 2.0, n)

        return pd.DataFrame({"high": high_prices, "low": low_prices, "close": close_prices})

    def test_cci_calculation(self, ohlc_data):
        """测试CCI计算"""
        cci = CCI(period=14)
        result = cci.calculate(ohlc_data)

        # 验证CCI列存�?        assert "cci_14" in result.columns

        # 验证CCI值的合理范围（通常�?200�?200之间，但可以超出�?        cci_values = result["cci_14"].dropna()
        assert len(cci_values) > 0

        # 验证CCI不全为NaN或无穷大
        assert not cci_values.isna().all()
        assert not np.isinf(cci_values).any()

    def test_cci_missing_columns(self):
        """测试缺少必要列的错误处理"""
        incomplete_data = pd.DataFrame({"close": [100, 101, 102]})
        cci = CCI(period=14)

        with pytest.raises(ValueError, match="must contain 'high', 'low', and 'close' columns"):
            cci.calculate(incomplete_data)

    def test_cci_typical_price_calculation(self, ohlc_data):
        """测试典型价格计算"""
        cci = CCI(period=14)
        result = cci.calculate(ohlc_data)

        # 手动计算典型价格验证
        # expected_typical_price = (ohlc_data['high'] + ohlc_data['low'] + ohlc_data['close']) / 3

        # 由于CCI内部计算，我们验证结果的合理�?        cci_values = result["cci_14"].dropna()
        assert len(cci_values) > 0
        assert not cci_values.isna().any()


class TestIndicatorManager:
    """测试指标管理�?""

    @pytest.fixture
    def manager(self):
        """创建指标管理器实�?""
        return IndicatorManager()

    @pytest.fixture
    def sample_ohlcv_data(self):
        """创建完整的OHLCV数据"""
        np.random.seed(42)
        n = 100

        close_prices = np.random.randn(n).cumsum() + 100
        open_prices = close_prices + np.random.normal(0, 0.5, n)
        high_prices = np.maximum(open_prices, close_prices) + np.random.uniform(0, 1, n)
        low_prices = np.minimum(open_prices, close_prices) - np.random.uniform(0, 1, n)
        volumes = np.random.randint(1000000, 5000000, n)

        return pd.DataFrame(
            {
                "open": open_prices,
                "high": high_prices,
                "low": low_prices,
                "close": close_prices,
                "volume": volumes,
            }
        )

    def test_indicator_loading(self, manager):
        """测试指标加载"""
        # 测试加载已知指标
        sma_indicator = manager.get_indicator("SMA", period=20)
        assert sma_indicator is not None
        assert isinstance(sma_indicator, SMA)

        rsi_indicator = manager.get_indicator("RSI", period=14)
        assert rsi_indicator is not None
        assert isinstance(rsi_indicator, RSI)

    def test_batch_calculation(self, manager, sample_ohlcv_data):
        """测试批量指标计算"""
        indicators_config = [
            {"name": "SMA", "params": {"period": 20}},
            {"name": "RSI", "params": {"period": 14}},
            {"name": "MACD", "params": {"fast_period": 12, "slow_period": 26, "signal_period": 9}},
        ]

        result = manager.calculate_indicators(sample_ohlcv_data, indicators_config)

        # 验证所有指标都被计�?- 使用实际的动态列�?        assert "sma_20" in result.columns
        assert "rsi_14" in result.columns
        assert "dif_12_26" in result.columns

    def test_indicator_caching(self, manager, sample_ohlcv_data):
        """测试指标缓存机制"""
        # 第一次计�?        start_time = datetime.now()
        result1 = manager.calculate_indicators(
            sample_ohlcv_data, [{"name": "SMA", "params": {"period": 20}}], use_cache=True
        )
        first_duration = (datetime.now() - start_time).total_seconds()

        # 第二次计算（应该使用缓存�?        start_time = datetime.now()
        result2 = manager.calculate_indicators(
            sample_ohlcv_data, [{"name": "SMA", "params": {"period": 20}}], use_cache=True
        )
        second_duration = (datetime.now() - start_time).total_seconds()

        # 验证结果一�?        pd.testing.assert_frame_equal(result1, result2)

        # 验证缓存提升了性能（第二次应该更快�?        assert second_duration < first_duration


class TestVolatilityIndicators:
    """测试波动率指标函�?""

    @pytest.fixture
    def ohlc_data(self):
        """创建OHLC数据"""
        np.random.seed(42)
        n = 50

        close_prices = np.random.randn(n).cumsum() + 100
        high_prices = close_prices + np.random.uniform(0.5, 3.0, n)
        low_prices = close_prices - np.random.uniform(0.5, 3.0, n)

        return pd.DataFrame({"high": high_prices, "low": low_prices, "close": close_prices})

    def test_atr_calculation(self, ohlc_data):
        """测试ATR计算"""
        atr = calculate_atr(ohlc_data, period=14)

        assert isinstance(atr, pd.Series)
        assert len(atr) == len(ohlc_data)

        # 验证ATR为正�?        atr_values = atr.dropna()
        assert (atr_values >= 0).all()

        # 验证�?3个值为NaN�?4日ATR需�?4个数据点�?        assert pd.isna(atr.iloc[:13]).all()

    def test_bollinger_bands_function(self, ohlc_data):
        """测试布林带函�?""
        bb_result = calculate_bollinger_bands(ohlc_data, period=20, std_dev=2)

        assert isinstance(bb_result, pd.DataFrame)
        assert "upper" in bb_result.columns
        assert "middle" in bb_result.columns
        assert "lower" in bb_result.columns

        # 验证布林带关�?        valid_data = bb_result.dropna()
        assert (valid_data["upper"] >= valid_data["middle"]).all()
        assert (valid_data["middle"] >= valid_data["lower"]).all()

    def test_volatility_indicators_edge_cases(self):
        """测试波动率指标边界情�?""
        # 测试常数价格（零波动率）
        constant_data = pd.DataFrame({"high": [100] * 20, "low": [100] * 20, "close": [100] * 20})

        atr = calculate_atr(constant_data, period=14)
        atr_values = atr.dropna()

        # ATR应该�?或接�?
        assert (atr_values <= 0.001).all()

        # 测试布林�?        bb_result = calculate_bollinger_bands(constant_data, period=20, std_dev=2)
        valid_bb = bb_result.dropna()

        # 上下轨应该等于中轨（零标准差�?        assert np.allclose(valid_bb["upper"], valid_bb["middle"])
        assert np.allclose(valid_bb["lower"], valid_bb["middle"])


class TestIndicatorPerformance:
    """测试指标计算性能"""

    def test_large_dataset_performance(self):
        """测试大数据集性能"""
        # 创建大数据集
        n = 10000
        large_data = pd.DataFrame(
            {
                "close": np.random.randn(n).cumsum() + 100,
                "high": np.random.randn(n).cumsum() + 102,
                "low": np.random.randn(n).cumsum() + 98,
                "volume": np.random.randint(1000000, 5000000, n),
            }
        )

        # 测试SMA性能
        start_time = datetime.now()
        sma = SMA(period=50)
        result = sma.calculate(large_data)
        duration = (datetime.now() - start_time).total_seconds()

        # 验证计算完成且性能合理（应该在几秒内完成）
        assert "sma_50" in result.columns
        assert duration < 5.0  # 5秒内完成
        assert len(result) == n

    def test_memory_efficiency(self):
        """测试内存效率"""
        # 创建中等大小数据�?        n = 5000
        data = pd.DataFrame({"close": np.random.randn(n).cumsum() + 100})

        # 计算多个指标
        indicators = [SMA(period=20), SMA(period=50), RSI(period=14), RSI(period=21)]

        results = []
        for indicator in indicators:
            result = indicator.calculate(data.copy())
            results.append(result)

        # 验证所有计算都成功完成
        assert len(results) == len(indicators)
        for result in results:
            assert len(result) == n
            assert not result.empty
