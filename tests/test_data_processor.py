import numpy as np
import pandas as pd
import pytest

from data.data_processor import DataProcessor


@pytest.fixture(autouse=True)
def reset_data_processor_singleton(monkeypatch):
    """
    Ensure each test gets a fresh DataProcessor instance to prevent state leakage
    due to the singleton pattern.
    """
    # Reset the singleton instance and initialized flag before each test
    monkeypatch.setattr(DataProcessor, "_instance", None, raising=False)
    monkeypatch.setattr(DataProcessor, "_initialized", False, raising=False)


# Mock ConfigManager for testing purposes
class MockConfigManager:
    def __init__(self, config):
        self._config = config

    def get_config(self):
        return self._config

    def get_logger(self, name):
        # Return a mock logger that does nothing
        class MockLogger:
            def info(self, *args, **kwargs):
                pass

            def warning(self, *args, **kwargs):
                pass

            def error(self, *args, **kwargs):
                pass

        return MockLogger()


@pytest.fixture
def sample_stock_data():
    """创建一个用于测试的DataFrame样本"""
    # 使用更长的数据序列以确保滚动窗口计算有效
    dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=30))
    data = {
        "trade_date": dates,
        "high": np.random.uniform(10, 20, 30),
        "low": np.random.uniform(5, 9, 30),
        "close": np.random.uniform(9, 19, 30),
        "open": np.random.uniform(9, 19, 30),
        "volume": np.random.uniform(1000, 5000, 30),
    }
    # 确保 high >= low and high >= close
    data["high"] = np.maximum(data["high"], data["close"])
    data["high"] = np.maximum(data["high"], data["low"])
    # 确保 low <= close
    data["low"] = np.minimum(data["low"], data["close"])
    df = pd.DataFrame(data)
    # 确保 close 在 high 和 low 之间
    df["close"] = np.clip(df["close"], df["low"], df["high"])
    return df


@pytest.fixture
def full_mock_config():
    """Provides a more complete mock config for stable initialization."""
    return {
        "redis": {},
        "mongo": {},
        "data_quality": {
            "default_policy": "strict",
            "policies": {
                "strict": {
                    "outlier": {"method": "none"},  # Provide a minimal valid config
                    "missing_value": {},
                }
            },
            "duplicate_check": {},
            "alerting": {},
        },
    }


def test_calculate_atr(sample_stock_data, full_mock_config):
    """测试通过 IndicatorManager 计算 ATR 指标"""
    period = 14
    indicator_conf = {
        "enabled": True,
        "indicators_dir": "indicators",
        "frequencies": {
            "daily": {
                "enabled": True,
                "indicators": {"atr": {"period": period}},
            }
        },
    }
    mock_cm = MockConfigManager(full_mock_config)
    processor = DataProcessor(config_manager=mock_cm, indicator_config=indicator_conf)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")

    expected_col = f"atr_{period}"
    assert expected_col in output_df.columns
    # 由于 shift(1) 和 rolling(14)，前14个值应为 NaN
    assert output_df[expected_col].iloc[:period].isnull().all(), f"ATR 前{period}个值应为 NaN"
    assert output_df[expected_col].iloc[period:].notna().all(), "ATR 后续值不应为 NaN"
    assert not output_df[expected_col].dropna().empty, "ATR 列不应全为 NaN"


def test_calculate_kdj(sample_stock_data, full_mock_config):
    """测试通过 IndicatorManager 计算 KDJ 指标"""
    n, m1, m2 = 9, 3, 3
    indicator_conf = {
        "enabled": True,
        "indicators_dir": "indicators",
        "frequencies": {
            "daily": {
                "enabled": True,
                "indicators": {"kdj": {"n": n, "m1": m1, "m2": m2}},
            }
        },
    }
    mock_cm = MockConfigManager(full_mock_config)
    processor = DataProcessor(config_manager=mock_cm, indicator_config=indicator_conf)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")

    k_col, d_col, j_col = f"k_{n}_{m1}", f"d_{n}_{m1}_{m2}", f"j_{n}_{m1}_{m2}"
    assert k_col in output_df.columns
    assert d_col in output_df.columns
    assert j_col in output_df.columns
    assert not output_df[k_col].dropna().empty, "KDJ_K 列不应全为 NaN"


def test_calculate_roc(sample_stock_data, full_mock_config):
    """测试通过 IndicatorManager 计算 ROC 指标"""
    period = 12
    indicator_conf = {
        "enabled": True,
        "indicators_dir": "indicators",
        "frequencies": {
            "daily": {
                "enabled": True,
                "indicators": {"roc": {"period": period}},
            }
        },
    }
    mock_cm = MockConfigManager(full_mock_config)
    processor = DataProcessor(config_manager=mock_cm, indicator_config=indicator_conf)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")

    expected_col = f"roc_{period}"
    assert expected_col in output_df.columns
    assert not output_df[expected_col].dropna().empty, "ROC 列不应全为 NaN"


def test_calculate_cci(sample_stock_data, full_mock_config):
    """测试通过 IndicatorManager 计算 CCI 指标"""
    period = 14
    indicator_conf = {
        "enabled": True,
        "indicators_dir": "indicators",
        "frequencies": {
            "daily": {
                "enabled": True,
                "indicators": {"cci": {"period": period}},
            }
        },
    }
    mock_cm = MockConfigManager(full_mock_config)
    processor = DataProcessor(config_manager=mock_cm, indicator_config=indicator_conf)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")

    expected_col = f"cci_{period}"
    assert expected_col in output_df.columns
    assert not output_df[expected_col].dropna().empty, "CCI 列不应全为 NaN"
