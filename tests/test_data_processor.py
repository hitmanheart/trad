import pandas as pd
import numpy as np
import pytest
from data.data_processor import DataProcessor

@pytest.fixture
def sample_stock_data():
    """创建一个用于测试的DataFrame样本"""
    # 使用更长的数据序列以确保滚动窗口计算有效
    dates = pd.to_datetime(pd.date_range(start='2023-01-01', periods=30))
    data = {
        'trade_date': dates,
        'high': np.random.uniform(10, 20, 30),
        'low': np.random.uniform(5, 9, 30),
        'close': np.random.uniform(9, 19, 30),
    }
    # 确保 high >= low and high >= close
    data['high'] = np.maximum(data['high'], data['close'])
    data['high'] = np.maximum(data['high'], data['low'])
    # 确保 low <= close
    data['low'] = np.minimum(data['low'], data['close'])
    df = pd.DataFrame(data)
    # 确保 close 在 high 和 low 之间
    df['close'] = np.clip(df['close'], df['low'], df['high'])
    return df

def test_add_atr(sample_stock_data):
    """测试 ATR 指标计算"""
    processor = DataProcessor()
    output_df = processor.add_atr(sample_stock_data.copy())
    assert 'atr' in output_df.columns
    # 由于 shift(1) 和 rolling(14)，前14个值应为 NaN
    assert output_df['atr'].iloc[:14].isnull().all(), "ATR 前14个值应为 NaN"
    assert output_df['atr'].iloc[14:].notna().all(), "ATR 后续值不应为 NaN"
    assert not output_df['atr'].dropna().empty, "ATR 列不应全为 NaN"

def test_add_kdj(sample_stock_data):
    """测试 KDJ 指标计算"""
    processor = DataProcessor()
    output_df = processor.add_kdj(sample_stock_data.copy())
    assert 'kdj_k' in output_df.columns
    assert 'kdj_d' in output_df.columns
    assert 'kdj_j' in output_df.columns
    assert not output_df['kdj_k'].dropna().empty, "KDJ_K 列不应全为 NaN"

def test_add_roc(sample_stock_data):
    """测试 ROC 指标计算"""
    processor = DataProcessor()
    output_df = processor.add_roc(sample_stock_data.copy())
    assert 'roc' in output_df.columns
    assert not output_df['roc'].dropna().empty, "ROC 列不应全为 NaN"

def test_add_cci(sample_stock_data):
    """测试 CCI 指标计算"""
    processor = DataProcessor()
    output_df = processor.add_cci(sample_stock_data.copy())
    assert 'cci' in output_df.columns
    assert not output_df['cci'].dropna().empty, "CCI 列不应全为 NaN"