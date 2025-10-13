#!/usr/bin/env python3
"""测试indicators模块的基本功�?""

import numpy as np
import pandas as pd

from indicators import DataPreprocessing, FeatureEngineering, RiskMetrics, TechnicalIndicators


def test_technical_indicators():
    """测试技术指标计�?""
    print("=== 测试技术指标计�?===")
    
    # 创建测试数据
    data = pd.DataFrame({
        'close': [100, 102, 101, 103, 105, 104, 106, 108, 107, 109],
        'high': [101, 103, 102, 104, 106, 105, 107, 109, 108, 110],
        'low': [99, 101, 100, 102, 104, 103, 105, 107, 106, 108],
        'volume': [1000, 1100, 900, 1200, 1300, 1000, 1400, 1500, 1100, 1600]
    })
    
    ti = TechnicalIndicators()
    
    # 测试RSI
    rsi = ti.calculate_rsi(data, 'close')
    print(f"RSI计算成功: {len(rsi)} 个�?)
    
    # 测试MACD
    macd_line, signal_line, histogram = ti.calculate_macd(data, 'close')
    print(f"MACD计算成功: MACD线{len(macd_line)}个�? 信号线{len(signal_line)}个�?)
    
    # 测试布林�?    upper, middle, lower = ti.calculate_bollinger_bands(data, 'close')
    print(f"布林带计算成�? 上轨{len(upper)}个�? 中轨{len(middle)}个�? 下轨{len(lower)}个�?)
    
    print("技术指标测试通过 �?)

def test_feature_engineering():
    """测试特征工程"""
    print("\n=== 测试特征工程 ===")
    
    data = pd.DataFrame({
        'price': [100, 102, 101, 103, 105],
        'volume': [1000, 1100, 900, 1200, 1300]
    })
    
    fe = FeatureEngineering()
    
    # 测试滞后特征
    lag_data = fe.create_lag_features(data, ['price'], [1, 2])
    print(f"滞后特征创建成功: {lag_data.shape[1]} �?)
    
    # 测试滚动特征
    rolling_data = fe.create_rolling_features(data, ['price'], [3], ['mean', 'std'])
    print(f"滚动特征创建成功: {rolling_data.shape[1]} �?)
    
    print("特征工程测试通过 �?)

def test_data_preprocessing():
    """测试数据预处�?""
    print("\n=== 测试数据预处�?===")
    
    # 创建带缺失值的数据
    data = pd.DataFrame({
        'price': [100, np.nan, 101, 103, np.nan],
        'volume': [1000, 1100, np.nan, 1200, 1300]
    })
    
    dp = DataPreprocessing()
    
    # 测试缺失值处�?    clean_data = dp.handle_missing_values(data, method='forward_fill')
    print(
        f"缺失值处理成�? 原始{data.isnull().sum().sum()}个缺失�? "
        f"处理后{clean_data.isnull().sum().sum()}个缺失�?
    )
    
    # 测试数据标准�?    normalized_data, scaler = dp.normalize_data(clean_data, method='standard')
    print(f"数据标准化成�? {normalized_data.shape}")
    
    print("数据预处理测试通过 �?)

def test_risk_metrics():
    """测试风险指标"""
    print("\n=== 测试风险指标 ===")
    
    # 创建收益率数�?    returns = pd.Series([0.01, -0.02, 0.015, -0.01, 0.02, -0.005, 0.01])
    
    rm = RiskMetrics()
    
    # 测试夏普比率
    sharpe = rm.calculate_sharpe_ratio(returns)
    print(f"夏普比率计算成功: {sharpe:.4f}")
    
    # 测试最大回�?    max_dd_result = rm.calculate_max_drawdown(returns)
    print(f"最大回撤计算成�? {max_dd_result['max_drawdown']:.4f}")
    print(f"回撤持续时间: {max_dd_result['drawdown_duration']} �?)
    print(f"恢复时间: {max_dd_result['recovery_time']} �?)
    
    # 测试VaR
    var = rm.calculate_var(returns)
    print(f"VaR计算成功: {var:.4f}")
    
    # 测试波动�?    vol = rm.calculate_volatility(returns)
    print(f"波动率计算成�? {vol:.4f}")
    
    print("风险指标测试通过 �?)

if __name__ == "__main__":
    try:
        test_technical_indicators()
        test_feature_engineering()
        test_data_preprocessing()
        test_risk_metrics()
        print("\n🎉 所有测试通过！indicators模块迁移成功�?)
    except Exception as e:
        print(f"\n�?测试失败: {e}")
        import traceback
        traceback.print_exc()
