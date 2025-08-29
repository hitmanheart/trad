import numpy as np
import pandas as pd
import pytest

from data.data_processor import DataProcessor


# Mock ConfigManager for testing purposes
class MockConfigManager:
    def __init__(self, config):
        self._config = config

    def get_config(self):
        return self._config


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


def test_calculate_atr(sample_stock_data):
    """测试通过 IndicatorManager 计算 ATR 指标"""
    mock_config = {
        "enabled": True,
        "indicators_dir": "g:/gp/trad/indicators",
        "frequencies": {
            "daily": [{"name": "atr", "params": {"period": 14}}]
        }
    }
    mock_cm = MockConfigManager({})
    processor = DataProcessor(config_manager=mock_cm, indicator_config=mock_config)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")
    assert "atr" in output_df.columns
    # 由于 shift(1) 和 rolling(14)，前14个值应为 NaN
    assert output_df["atr"].iloc[:14].isnull().all(), "ATR 前14个值应为 NaN"
    assert output_df["atr"].iloc[14:].notna().all(), "ATR 后续值不应为 NaN"
    assert not output_df["atr"].dropna().empty, "ATR 列不应全为 NaN"


def test_calculate_kdj(sample_stock_data):
    """测试通过 IndicatorManager 计算 KDJ 指标"""
    mock_config = {
        "enabled": True,
        "indicators_dir": "g:/gp/trad/indicators",
        "frequencies": {
            "daily": [{"name": "kdj", "params": {"n": 9, "m1": 3, "m2": 3}}]
        }
    }
    mock_cm = MockConfigManager({})
    processor = DataProcessor(config_manager=mock_cm, indicator_config=mock_config)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")
    assert "kdj_k" in output_df.columns
    assert "kdj_d" in output_df.columns
    assert "kdj_j" in output_df.columns
    assert not output_df["kdj_k"].dropna().empty, "KDJ_K 列不应全为 NaN"


def test_calculate_roc(sample_stock_data):
    """测试通过 IndicatorManager 计算 ROC 指标"""
    mock_config = {
        "enabled": True,
        "indicators_dir": "g:/gp/trad/indicators",
        "frequencies": {
            "daily": [{"name": "roc", "params": {"period": 12}}]
        }
    }
    mock_cm = MockConfigManager({})
    processor = DataProcessor(config_manager=mock_cm, indicator_config=mock_config)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")
    assert "roc" in output_df.columns
    assert not output_df["roc"].dropna().empty, "ROC 列不应全为 NaN"


def test_calculate_cci(sample_stock_data):
    """测试通过 IndicatorManager 计算 CCI 指标"""
    mock_config = {
        "enabled": True,
        "indicators_dir": "g:/gp/trad/indicators",
        "frequencies": {
            "daily": [{"name": "cci", "params": {"period": 14}}]
        }
    }
    mock_cm = MockConfigManager({})
    processor = DataProcessor(config_manager=mock_cm, indicator_config=mock_config)
    output_df = processor.calculate_technical_indicators(sample_stock_data.copy(), frequency="daily")
    assert "cci" in output_df.columns
    assert not output_df["cci"].dropna().empty, "CCI 列不应全为 NaN"
