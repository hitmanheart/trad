"""
Technical indicators module unit tests. Test calculation accuracy and boundary condition handling for various technical indicators.
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

# Import test targets
from indicators.base import BaseIndicator
from indicators.bb import BB
from indicators.cci import CCI
from indicators.kdj import KDJ
from indicators.macd import MACD
from indicators.manager import IndicatorManager
from indicators.roc import ROC
from indicators.rsi import RSI
from indicators.sma import SMA
from indicators.volatility import calculate_atr, calculate_bollinger_bands


class TestBaseIndicator:
    """Test base indicator abstract class"""

    def test_base_indicator_initialization_rejects_unknown_kwargs(self):
        """Test base indicator rejects unknown parameters."""

        # Create concrete implementation
        class TestIndicator(BaseIndicator):
            def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
                return data

        indicator = TestIndicator()

        assert isinstance(indicator, TestIndicator)
        with pytest.raises(TypeError, match="peroid"):
            TestIndicator(peroid=20)

    def test_indicator_constructor_rejects_misspelled_kwargs(self):
        """Test concrete indicators fail fast on misspelled parameters."""
        with pytest.raises(TypeError, match="peroid"):
            RSI(peroid=14)

    def test_base_indicator_abstract_method(self):
        """Test abstract method must be implemented"""
        with pytest.raises(TypeError):
            # Direct instantiation of abstract class should fail
            BaseIndicator()


class TestSMA:
    """Test Simple Moving Average indicator"""

    @pytest.fixture
    def sample_data(self):
        """Create sample data"""
        return pd.DataFrame({"close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]})

    def test_sma_calculation(self, sample_data):
        """Test SMA calculation"""
        sma = SMA(period=5)
        result = sma.calculate(sample_data)

        # Verify result contains SMA column
        assert "sma_5" in result.columns

        # Verify first 4 values are NaN (insufficient data points)
        assert pd.isna(result["sma_5"].iloc[:4]).all()

        # Verify 5th value (index 4) calculation
        expected_sma_5 = (10 + 11 + 12 + 13 + 14) / 5
        assert result["sma_5"].iloc[4] == expected_sma_5

    def test_sma_different_periods(self, sample_data):
        """Test SMA with different periods"""
        periods = [3, 5, 10]

        for period in periods:
            sma = SMA(period=period)
            result = sma.calculate(sample_data)

            column_name = f"sma_{period}"
            assert column_name in result.columns

            # Verify first period-1 values are NaN
            assert pd.isna(result[column_name].iloc[: period - 1]).all()

            # Verify not NaN when sufficient data
            if len(sample_data) >= period:
                assert not pd.isna(result[column_name].iloc[period - 1])

    def test_sma_empty_data(self):
        """Test empty data handling"""
        empty_data = pd.DataFrame({"close": []})
        sma = SMA(period=5)

        result = sma.calculate(empty_data)
        assert "sma_5" in result.columns
        assert len(result) == 0

    def test_sma_insufficient_data(self):
        """Test insufficient data scenario"""
        insufficient_data = pd.DataFrame({"close": [10, 11, 12]})
        sma = SMA(period=5)

        result = sma.calculate(insufficient_data)
        assert "sma_5" in result.columns
        assert pd.isna(result["sma_5"]).all()


class TestRSI:
    """Test Relative Strength Index indicator"""

    @pytest.fixture
    def trending_data(self):
        """Create trending data"""
        # Create upward trending data
        prices = [50]
        for _i in range(20):
            change = np.random.normal(0.5, 1.0)  # Bias towards upward movement
            prices.append(max(prices[-1] + change, 1))  # Ensure positive prices

        return pd.DataFrame({"close": prices})

    def test_rsi_calculation(self, trending_data):
        """Test RSI calculation"""
        rsi = RSI(period=14)
        result = rsi.calculate(trending_data)

        # Verify RSI column exists
        assert "rsi_14" in result.columns

        # Verify RSI values are in 0-100 range
        rsi_values = result["rsi_14"].dropna()
        assert (rsi_values >= 0).all()
        assert (rsi_values <= 100).all()

    def test_rsi_boundary_conditions(self):
        """Test RSI boundary conditions"""
        # Create continuously rising data
        up_trend = pd.DataFrame({"close": list(range(1, 21))})
        rsi = RSI(period=14)
        result = rsi.calculate(up_trend)

        # RSI should approach 100
        final_rsi = result["rsi_14"].iloc[-1]
        assert final_rsi > 80  # Strong uptrend should have high RSI

        # Create continuously falling data
        down_trend = pd.DataFrame({"close": list(range(20, 0, -1))})
        result = rsi.calculate(down_trend)

        # RSI should approach 0
        final_rsi = result["rsi_14"].iloc[-1]
        assert final_rsi < 20  # Strong downtrend should have low RSI

    def test_rsi_zero_loss_and_flat_windows_are_finite(self):
        """Test RSI zero-denominator windows do not leak inf or ambiguous NaN."""
        rsi = RSI(period=3)

        up_result = rsi.calculate(pd.DataFrame({"close": [1, 2, 3, 4, 5]}))
        assert up_result["rsi_3"].iloc[-1] == 100
        assert np.isfinite(up_result["rsi_3"].dropna()).all()

        down_result = rsi.calculate(pd.DataFrame({"close": [5, 4, 3, 2, 1]}))
        assert down_result["rsi_3"].iloc[-1] == 0
        assert np.isfinite(down_result["rsi_3"].dropna()).all()

        flat_result = rsi.calculate(pd.DataFrame({"close": [5, 5, 5, 5, 5]}))
        assert flat_result["rsi_3"].iloc[-1] == 50
        assert np.isfinite(flat_result["rsi_3"].dropna()).all()

    def test_rsi_different_periods(self):
        """Test RSI with different periods"""
        data = pd.DataFrame({"close": np.random.randn(50).cumsum() + 100})

        for period in [9, 14, 21]:
            rsi = RSI(period=period)
            result = rsi.calculate(data)

            column_name = f"rsi_{period}"
            assert column_name in result.columns

            # Verify RSI value range
            rsi_values = result[column_name].dropna()
            assert (rsi_values >= 0).all()
            assert (rsi_values <= 100).all()


class TestKDJ:
    """Test KDJ indicator"""

    def test_kdj_flat_range_is_finite_and_returns_full_dataframe(self):
        """Test KDJ handles high==low and appends columns to original data."""
        data = pd.DataFrame(
            {
                "high": [10, 10, 10, 10],
                "low": [10, 10, 10, 10],
                "close": [10, 10, 10, 10],
            },
        )

        result = KDJ(n=3, m1=3, m2=3).calculate(data)

        expected_cols = {"high", "low", "close", "KDJ_K_3_3", "KDJ_D_3_3", "KDJ_J_3"}
        assert expected_cols.issubset(result.columns)
        assert result is data
        assert np.isfinite(result[["KDJ_K_3_3", "KDJ_D_3_3", "KDJ_J_3"]].to_numpy()).all()
        assert (result[["KDJ_K_3_3", "KDJ_D_3_3", "KDJ_J_3"]] == 0).all().all()


class TestROC:
    """Test ROC indicator"""

    def test_roc_zero_previous_close_does_not_emit_inf(self):
        """Test ROC handles zero previous close without leaking inf."""
        data = pd.DataFrame({"close": [0.0, 10.0, 12.0, 0.0, 15.0]})

        result = ROC(period=1).calculate(data)

        assert "roc" in result.columns
        assert np.isfinite(result["roc"].dropna()).all()


class TestMACD:
    """Test MACD indicator"""

    @pytest.fixture
    def price_data(self):
        """Create price data"""
        # Create trending price data
        np.random.seed(42)
        trend = np.linspace(100, 120, 100)
        noise = np.random.normal(0, 2, 100)
        prices = trend + noise

        return pd.DataFrame({"close": prices})

    def test_macd_calculation(self, price_data):
        """Test MACD calculation"""
        macd = MACD(fast_period=12, slow_period=26, signal_period=9)
        result = macd.calculate(price_data)

        # Verify MACD related columns exist - using actual dynamic column names
        expected_columns = ["dif_12_26", "dea_12_26_9", "macd_12_26_9"]
        for col in expected_columns:
            assert col in result.columns

    def test_macd_signal_crossover(self, price_data):
        """Test MACD signal crossover"""
        macd = MACD()
        result = macd.calculate(price_data)

        # Use actual dynamic column names
        macd_line = result["dif_12_26"].dropna()
        signal_line = result["dea_12_26_9"].dropna()

        # Verify signal line is smoothed version of MACD line
        assert len(signal_line) <= len(macd_line)

        # Verify histogram calculation
        histogram = result["macd_12_26_9"].dropna()
        expected_histogram = (macd_line.iloc[-len(histogram) :] - signal_line) * 2

        # Allow for small numerical differences
        np.testing.assert_array_almost_equal(
            histogram.values, expected_histogram.values, decimal=10
        )


class TestCCI:
    """Test Commodity Channel Index indicator"""

    @pytest.fixture
    def ohlc_data(self):
        """Create OHLC data for CCI testing"""
        np.random.seed(42)
        n = 50

        close_prices = np.random.randn(n).cumsum() + 100
        high_prices = close_prices + np.random.uniform(0.5, 3.0, n)
        low_prices = close_prices - np.random.uniform(0.5, 3.0, n)

        return pd.DataFrame({"high": high_prices, "low": low_prices, "close": close_prices})

    def test_cci_calculation(self, ohlc_data):
        """Test CCI calculation"""
        cci = CCI(period=20)
        result = cci.calculate(ohlc_data)

        # Verify CCI column exists
        assert "cci_20" in result.columns

        # Verify first 19 values are NaN (20-period CCI needs 20 data points)
        assert pd.isna(result["cci_20"].iloc[:19]).all()

        # Verify CCI values are reasonable (typically between -300 and +300)
        cci_values = result["cci_20"].dropna()
        assert (cci_values >= -500).all()  # Allow some margin
        assert (cci_values <= 500).all()


class TestBB:
    """Test Bollinger Bands indicator"""

    @pytest.fixture
    def price_data(self):
        """Create price data for BB testing"""
        np.random.seed(42)
        prices = np.random.randn(50).cumsum() + 100
        return pd.DataFrame({"close": prices})

    def test_bb_calculation(self, price_data):
        """Test Bollinger Bands calculation"""
        bb = BB(period=20, std_dev=2)
        result = bb.calculate(price_data)

        # Verify BB columns exist
        expected_columns = ["bb_upper_20_2.0", "bb_middle_20_2.0", "bb_lower_20_2.0"]
        for col in expected_columns:
            assert col in result.columns

        # Verify Bollinger Bands relationship
        valid_data = result.dropna()
        assert (valid_data["bb_upper_20_2.0"] >= valid_data["bb_middle_20_2.0"]).all()
        assert (valid_data["bb_middle_20_2.0"] >= valid_data["bb_lower_20_2.0"]).all()

    def test_bb_different_parameters(self, price_data):
        """Test BB with different parameters"""
        bb1 = BB(period=10, std_dev=1.5)
        bb2 = BB(period=20, std_dev=2.5)

        result1 = bb1.calculate(price_data)
        result2 = bb2.calculate(price_data)

        # Verify different column names
        assert "bb_upper_10_1.5" in result1.columns
        assert "bb_upper_20_2.5" in result2.columns

        # Verify wider bands for higher std_dev
        valid_data1 = result1.dropna()
        valid_data2 = result2.dropna()

        if len(valid_data1) > 0 and len(valid_data2) > 0:
            band_width1 = valid_data1["bb_upper_10_1.5"] - valid_data1["bb_lower_10_1.5"]
            band_width2 = valid_data2["bb_upper_20_2.5"] - valid_data2["bb_lower_20_2.5"]
            # Higher std_dev should generally result in wider bands
            assert band_width2.mean() > band_width1.mean()


class TestIndicatorManager:
    """Test IndicatorManager functionality"""

    @pytest.fixture
    def sample_data(self):
        """Create sample data for manager testing"""
        return pd.DataFrame({"close": np.random.randn(100).cumsum() + 100})

    def test_manager_initialization(self):
        """Test IndicatorManager initialization"""
        manager = IndicatorManager()
        assert hasattr(manager, "indicators")
        assert len(manager.indicators) == 0

    def test_add_indicator(self, sample_data):
        """Test adding indicators to manager"""
        manager = IndicatorManager()

        sma = SMA(period=20)
        rsi = RSI(period=14)

        manager.add_indicator("sma_20", sma)
        manager.add_indicator("rsi_14", rsi)

        assert len(manager.indicators) == 2
        assert "sma_20" in manager.indicators
        assert "rsi_14" in manager.indicators

    def test_calculate_all(self, sample_data):
        """Test calculating all indicators"""
        manager = IndicatorManager()

        manager.add_indicator("sma_20", SMA(period=20))
        manager.add_indicator("rsi_14", RSI(period=14))

        result = manager.calculate_all(sample_data)

        # Verify all indicator columns are present
        assert "sma_20" in result.columns
        assert "rsi_14" in result.columns

        # Verify original data is preserved
        assert "close" in result.columns
        assert not result.columns.duplicated().any()

    def test_calculate_merges_only_new_columns(self, sample_data):
        """Indicators returning full DataFrames must not duplicate original columns."""
        manager = IndicatorManager(auto_load=True)

        result = manager.calculate(
            sample_data,
            [{"name": "rsi", "params": {"period": 14}}],
        )

        assert "rsi_14" in result.columns
        assert not result.columns.duplicated().any()

    def test_calculate_config_annotation_is_mapping_contract(self, sample_data):
        """IndicatorManager configs should keep the mapping contract."""
        manager = IndicatorManager(auto_load=True)

        result = manager.calculate(
            sample_data,
            ({"name": "rsi", "params": {"period": 14}},),
        )

        assert "rsi_14" in result.columns
        assert IndicatorManager.calculate.__annotations__["indicator_configs"].__origin__.__name__ == "Sequence"


class TestVolatilityIndicators:
    """Test volatility indicator functions"""

    @pytest.fixture
    def ohlc_data(self):
        """Create OHLC data"""
        np.random.seed(42)
        n = 50

        close_prices = np.random.randn(n).cumsum() + 100
        high_prices = close_prices + np.random.uniform(0.5, 3.0, n)
        low_prices = close_prices - np.random.uniform(0.5, 3.0, n)

        return pd.DataFrame({"high": high_prices, "low": low_prices, "close": close_prices})

    def test_atr_calculation(self, ohlc_data):
        """Test ATR calculation"""
        atr = calculate_atr(ohlc_data, period=14)

        assert isinstance(atr, pd.Series)
        assert len(atr) == len(ohlc_data)

        # Verify ATR is positive
        atr_values = atr.dropna()
        assert (atr_values >= 0).all()

        # Verify first 13 values are NaN (14-day ATR needs 14 data points)
        assert pd.isna(atr.iloc[:13]).all()

    def test_bollinger_bands_function(self, ohlc_data):
        """Test Bollinger Bands function"""
        bb_result = calculate_bollinger_bands(ohlc_data, period=20, std_dev=2)

        assert isinstance(bb_result, pd.DataFrame)
        assert "upper" in bb_result.columns
        assert "middle" in bb_result.columns
        assert "lower" in bb_result.columns

        # Verify Bollinger Bands relationship
        valid_data = bb_result.dropna()
        assert (valid_data["upper"] >= valid_data["middle"]).all()
        assert (valid_data["middle"] >= valid_data["lower"]).all()

    def test_volatility_indicators_edge_cases(self):
        """Test volatility indicator edge cases"""
        # Test constant prices (zero volatility)
        constant_data = pd.DataFrame({"high": [100] * 20, "low": [100] * 20, "close": [100] * 20})

        atr = calculate_atr(constant_data, period=14)
        atr_values = atr.dropna()

        # ATR should be zero or close to zero
        assert (atr_values <= 0.001).all()


class TestPerformance:
    """Test performance characteristics of indicators"""

    def test_large_dataset_performance(self):
        """Test performance with large dataset"""
        # Create large dataset
        n = 10000
        large_data = pd.DataFrame(
            {
                "close": np.random.randn(n).cumsum() + 100,
                "high": np.random.randn(n).cumsum() + 105,
                "low": np.random.randn(n).cumsum() + 95,
                "volume": np.random.randint(1000000, 5000000, n),
            }
        )

        # Test SMA performance
        start_time = datetime.now()
        sma = SMA(period=50)
        result = sma.calculate(large_data)
        duration = (datetime.now() - start_time).total_seconds()

        # Verify calculation completes with reasonable performance (should complete within seconds)
        assert "sma_50" in result.columns
        assert duration < 5.0  # Complete within 5 seconds
        assert len(result) == n

    def test_memory_efficiency(self):
        """Test memory efficiency"""
        # Create medium-sized dataset
        n = 5000
        data = pd.DataFrame({"close": np.random.randn(n).cumsum() + 100})

        # Calculate multiple indicators
        indicators = [SMA(period=20), SMA(period=50), RSI(period=14), RSI(period=21)]

        results = []
        for indicator in indicators:
            result = indicator.calculate(data.copy())
            results.append(result)

        # Verify all calculations completed successfully
        assert len(results) == len(indicators)
        for result in results:
            assert len(result) == n
            assert not result.empty
