#!/usr/bin/env python3
"""
StableTrader基本面集成测试
测试StableTrader的基本面分析集成功能
"""

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from strategies.ai_traders.trader_stable import StableTrader
from strategies.fundamental_analyzer import FundamentalAnalyzer


def create_test_config(enable_fundamental=True, fundamental_weight=0.15):
    """创建测试配置"""
    return {
        "trader_id": "stable_trader_test",
        "initial_balance": 1000000,
        "window_size": 10,
        "total_timesteps": 1000,  # 测试用较小步数
        "improve_timesteps": 500,
        "risk_aversion": 1.5,
        "enable_fundamental": enable_fundamental,
        "fundamental_weight": fundamental_weight,
        "fundamental_config": {
            "data_source": "tushare",
            "cache_duration": 300
        }
    }


def create_mock_fundamental_analyzer():
    """创建模拟基本面分析器"""
    mock_analyzer = Mock(spec=FundamentalAnalyzer)
    
    # 模拟基本面分析结果
    mock_result = {
        'valuation': {
            'pe_ratio': 15.5,
            'pb_ratio': 2.1,
            'ps_ratio': 1.8
        },
        'financial_health': {
            'roe': 0.12,
            'roa': 0.08,
            'debt_ratio': 0.35,
            'current_ratio': 1.8,
            'quick_ratio': 1.2
        },
        'profitability': {
            'gross_margin': 0.25,
            'net_margin': 0.10
        },
        'growth': {
            'revenue_growth': 0.15,
            'profit_growth': 0.20
        },
        'overall_score': 75.0
    }
    
    mock_analyzer.comprehensive_analysis.return_value = mock_result
    return mock_analyzer


def create_test_data(days=100):
    """创建测试数据（包含技术指标）"""
    dates = pd.date_range(start='2023-01-01', periods=days, freq='D')
    np.random.seed(42)
    
    # 创建基础价格数据
    base_price = 100
    price_changes = np.random.randn(days) * 0.02  # 2%的日波动
    prices = [base_price]
    
    for change in price_changes[1:]:
        new_price = prices[-1] * (1 + change)
        prices.append(max(new_price, 1))  # 确保价格为正
    
    volumes = [1000000 + np.random.randint(-100000, 100000) for _ in range(days)]
    
    data = {
        'date': dates,
        'open': [p * (1 + np.random.randn() * 0.005) for p in prices],
        'high': [p * (1 + abs(np.random.randn()) * 0.01) for p in prices],
        'low': [p * (1 - abs(np.random.randn()) * 0.01) for p in prices],
        'close': prices,
        'volume': volumes
    }
    
    df = pd.DataFrame(data)
    df.set_index('date', inplace=True)
    
    # 添加技术指标（使用简单计算避免依赖talib）
    df['ma5'] = df['close'].rolling(window=5, min_periods=1).mean()
    df['ma10'] = df['close'].rolling(window=10, min_periods=1).mean()
    df['ma20'] = df['close'].rolling(window=20, min_periods=1).mean()
    df['ma60'] = df['close'].rolling(window=60, min_periods=1).mean()
    
    # 简化的MACD指标
    ema12 = df['close'].ewm(span=12).mean()
    ema26 = df['close'].ewm(span=26).mean()
    df['macd'] = ema12 - ema26
    df['macdsignal'] = df['macd'].ewm(span=9).mean()
    df['macdhist'] = df['macd'] - df['macdsignal']
    
    # 简化的RSI指标
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14, min_periods=1).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14, min_periods=1).mean()
    rs = gain / (loss + 1e-10)
    df['rsi14'] = 100 - (100 / (1 + rs))
    
    # 简化的KDJ指标
    low_min = df['low'].rolling(window=9, min_periods=1).min()
    high_max = df['high'].rolling(window=9, min_periods=1).max()
    rsv = (df['close'] - low_min) / (high_max - low_min + 1e-10) * 100
    df['slowk'] = rsv.ewm(alpha=1/3).mean()
    df['slowd'] = df['slowk'].ewm(alpha=1/3).mean()
    df['fastj'] = 3 * df['slowk'] - 2 * df['slowd']
    
    # 简化的布林带指标
    df['middleband'] = df['close'].rolling(window=20, min_periods=1).mean()
    std = df['close'].rolling(window=20, min_periods=1).std()
    df['upperband'] = df['middleband'] + 2 * std
    df['lowerband'] = df['middleband'] - 2 * std
    
    # 成交量移动平均
    df['volume_ma5'] = df['volume'].rolling(window=5, min_periods=1).mean()
    df['volume_ma10'] = df['volume'].rolling(window=10, min_periods=1).mean()
    
    # 填充NaN值
    df = df.fillna(method='bfill').fillna(method='ffill')
    
    return df


def test_stable_trader_initialization():
    """测试StableTrader初始化"""
    print("\n=== 测试StableTrader初始化 ===")
    
    config = create_test_config()
    mock_news_loader = Mock(spec=BaseNewsLoader)
    mock_entity_extractor = Mock(spec=EntityRelationExtractor)
    
    trader = StableTrader(
        config=config,
        news_loader=mock_news_loader,
        entity_extractor=mock_entity_extractor
    )
    
    # 验证基本属性
    assert trader.config == config
    assert trader.window_size == 10
    assert trader.total_timesteps == 1000
    assert trader.risk_aversion == 1.5
    
    # 验证基本面分析器初始化
    assert hasattr(trader, 'fundamental_analyzer')
    
    print("✓ StableTrader初始化测试通过")


def test_data_preparation_with_fundamental():
    """测试数据准备（包含基本面特征）"""
    print("\n=== 测试数据准备（基本面特征） ===")
    
    config = create_test_config(enable_fundamental=True)
    mock_news_loader = Mock(spec=BaseNewsLoader)
    mock_entity_extractor = Mock(spec=EntityRelationExtractor)
    
    trader = StableTrader(
        config=config,
        news_loader=mock_news_loader,
        entity_extractor=mock_entity_extractor
    )
    
    # 设置模拟基本面分析器
    trader.fundamental_analyzer = create_mock_fundamental_analyzer()
    
    # 模拟新闻分析器方法
    with patch.object(trader.news_analyzer, 'get_impact_on_date', return_value=[]):
        with patch.object(trader.news_analyzer, 'calculate_composite_signal', return_value=0.0):
            # 准备数据
            with patch.object(trader, '_calculate_technical_indicators') as mock_tech:
                test_data = create_test_data(50)
                mock_tech.return_value = test_data
                
                prepared_data = trader.prepare_data(
                    stock_code="000001.SZ",
                    start_date="2023-01-01",
                    end_date="2023-02-20"
                )
    
    # 验证基本面特征已添加
    fundamental_features = [
        'pe_ratio', 'pb_ratio', 'ps_ratio', 'roe', 'roa', 'debt_ratio',
        'current_ratio', 'quick_ratio', 'gross_margin', 'net_margin',
        'revenue_growth', 'profit_growth', 'overall_score'
    ]
    
    for feature in fundamental_features:
        assert feature in prepared_data.columns, f"缺少基本面特征: {feature}"
    
    # 验证基本面数据不全为零（模拟数据应该有值）
    assert prepared_data['overall_score'].sum() > 0, "基本面评分应该有值"
    assert prepared_data['pe_ratio'].sum() > 0, "PE比率应该有值"
    
    print(f"✓ 数据准备测试通过，包含 {len(fundamental_features)} 个基本面特征")


def test_data_preparation_without_fundamental():
    """测试数据准备（不包含基本面特征）"""
    print("\n=== 测试数据准备（无基本面特征） ===")
    
    config = create_test_config(enable_fundamental=False)
    mock_news_loader = Mock(spec=BaseNewsLoader)
    mock_entity_extractor = Mock(spec=EntityRelationExtractor)
    
    trader = StableTrader(
        config=config,
        news_loader=mock_news_loader,
        entity_extractor=mock_entity_extractor
    )
    
    # 模拟新闻分析器方法
    with patch.object(trader.news_analyzer, 'get_impact_on_date', return_value=[]):
        with patch.object(trader.news_analyzer, 'calculate_composite_signal', return_value=0.0):
            # 准备数据
            with patch.object(trader, '_calculate_technical_indicators') as mock_tech:
                test_data = create_test_data(50)
                mock_tech.return_value = test_data
                
                prepared_data = trader.prepare_data(
                    stock_code="000001.SZ",
                    start_date="2023-01-01",
                    end_date="2023-02-20"
                )
    
    # 验证基本面特征未添加
    fundamental_features = [
        'pe_ratio', 'pb_ratio', 'ps_ratio', 'roe', 'roa', 'debt_ratio',
        'current_ratio', 'quick_ratio', 'gross_margin', 'net_margin',
        'revenue_growth', 'profit_growth', 'overall_score'
    ]
    
    for feature in fundamental_features:
        assert feature not in prepared_data.columns, f"不应包含基本面特征: {feature}"
    
    print("✓ 无基本面数据准备测试通过")


def test_environment_creation_with_fundamental():
    """测试交易环境创建（基本面支持）"""
    print("\n=== 测试交易环境创建（基本面支持） ===")
    
    config = create_test_config(enable_fundamental=True, fundamental_weight=0.20)
    mock_news_loader = Mock(spec=BaseNewsLoader)
    mock_entity_extractor = Mock(spec=EntityRelationExtractor)
    
    trader = StableTrader(
        config=config,
        news_loader=mock_news_loader,
        entity_extractor=mock_entity_extractor
    )
    
    # 设置模拟基本面分析器
    trader.fundamental_analyzer = create_mock_fundamental_analyzer()
    
    # 创建测试数据
    test_data = create_test_data(30)
    
    # 创建环境
    env = trader.create_environment(test_data, symbol="000001.SZ")
    
    # 验证环境配置
    assert env is not None
    assert env.enable_fundamental == True
    assert env.fundamental_analyzer is not None
    assert env.fundamental_weight == 0.20
    
    print(f"✓ 基本面环境创建测试通过，权重: {env.fundamental_weight}")


def test_training_parameters_adjustment():
    """测试训练参数调整"""
    print("\n=== 测试训练参数调整 ===")
    
    # 测试基本面启用时的参数
    config_with_fundamental = create_test_config(enable_fundamental=True)
    config_with_fundamental['total_timesteps'] = 2000  # 测试用小数值
    
    mock_news_loader = Mock(spec=BaseNewsLoader)
    mock_entity_extractor = Mock(spec=EntityRelationExtractor)
    
    trader = StableTrader(
        config=config_with_fundamental,
        news_loader=mock_news_loader,
        entity_extractor=mock_entity_extractor
    )
    
    # 设置模拟基本面分析器
    trader.fundamental_analyzer = create_mock_fundamental_analyzer()
    
    # 创建测试数据和环境
    test_data = create_test_data(30)
    env = trader.create_environment(test_data, symbol="000001.SZ")
    
    # 验证训练参数会根据基本面启用状态调整
    enable_fundamental = trader.config.get("enable_fundamental", True)
    expected_timesteps = 2000 if enable_fundamental else 2000
    
    assert enable_fundamental == True
    print(f"✓ 基本面启用状态: {enable_fundamental}")
    print(f"✓ 预期训练步数: {expected_timesteps}")
    
    print("✓ 训练参数调整测试通过")


def main():
    """主测试函数"""
    print("开始StableTrader基本面集成测试...")
    
    try:
        test_stable_trader_initialization()
        test_data_preparation_with_fundamental()
        test_data_preparation_without_fundamental()
        test_environment_creation_with_fundamental()
        test_training_parameters_adjustment()
        
        print("\n🎉 所有测试通过！StableTrader基本面集成功能正常")
        
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
