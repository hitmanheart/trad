#!/usr/bin/env python3
"""
OpportunisticTrader基本面集成测试
测试OpportunisticTrader与FundamentalAnalyzer的集成功能
"""

import os
import sys

from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.fundamental_analyzer import FundamentalAnalyzer


def create_test_config():
    """创建测试配置"""
    return {
        "trader_id": "opportunistic_test_001",
        "version": "1.0",
        "enable_fundamental": True,  # 启用基本面分析
        "fundamental_weight": 0.05,  # OpportunisticTrader使用较低的基本面权重
        "environment": {
            "params": {
                "initial_balance": 100000,
                "commission": 0.001,
                "slippage": 0.001,
                "window_size": 30
            }
        },
        "trading_scope": {
            "series_codes": ["000001.SZ"]
        },
        "model": {
            "algorithm": "PPO",
            "total_timesteps": 1000,  # 测试用较小值
            "train_params": {
                "ppo": {
                    "n_steps": 64,
                    "batch_size": 32,
                    "n_epochs": 3
                }
            }
        }
    }

def create_mock_fundamental_analyzer():
    """创建模拟的基本面分析器"""
    mock_analyzer = Mock(spec=FundamentalAnalyzer)
    
    # 模拟基本面特征（OpportunisticTrader关注短期估值偏差）
    mock_features = {
        'pe_ratio': 15.5,
        'pb_ratio': 1.8,
        'ps_ratio': 2.1,
        'roe': 0.12,
        'debt_ratio': 0.35,
        'current_ratio': 1.5,
        'revenue_growth': 0.08,
        'profit_growth': 0.15,
        'valuation_score': 0.65,  # 中等估值水平
        'quality_score': 0.70,
        'growth_score': 0.75
    }
    
    mock_analyzer.get_fundamental_features.return_value = mock_features
    mock_analyzer.analyze_stock.return_value = {
        'valuation_metrics': mock_features,
        'recommendation': 'HOLD',
        'score': 0.68
    }
    
    return mock_analyzer

def create_mock_news_analyzer():
    """创建模拟的新闻分析器"""
    mock_analyzer = Mock(spec=NewsPolicyAnalyzer)
    
    # 模拟新闻影响（OpportunisticTrader对短期新闻敏感）
    mock_analyzer.get_impact_on_date.return_value = {
        'news_impact': 0.15,  # 轻微正面新闻影响
        'policy_impact': 0.05,
        'total_impact': 0.20
    }
    
    mock_analyzer.calculate_composite_signal.return_value = 0.18
    
    return mock_analyzer

def create_test_data(days=100):
    """创建测试数据，包含完整的技术指标"""
    # 生成基础OHLCV数据
    dates = pd.date_range(start='2023-01-01', periods=days, freq='D')
    
    # 模拟价格走势（OpportunisticTrader测试用波动较大的数据）
    np.random.seed(42)
    base_price = 10.0
    price_changes = np.random.normal(0, 0.03, days)  # 3%的日波动率
    prices = [base_price]
    
    for change in price_changes[1:]:
        new_price = prices[-1] * (1 + change)
        prices.append(max(new_price, 0.1))  # 防止价格为负
    
    # 生成OHLCV数据
    data = pd.DataFrame({
        '000001.SZ_open': [p * np.random.uniform(0.98, 1.02) for p in prices],
        '000001.SZ_high': [p * np.random.uniform(1.01, 1.05) for p in prices],
        '000001.SZ_low': [p * np.random.uniform(0.95, 0.99) for p in prices],
        '000001.SZ_close': prices,
        '000001.SZ_volume': np.random.randint(1000000, 5000000, days)
    }, index=dates)
    
    # 计算技术指标
    close_prices = data['000001.SZ_close']
    
    # 移动平均线
    data['ma5'] = close_prices.rolling(window=5).mean()
    data['ma10'] = close_prices.rolling(window=10).mean()
    data['ma20'] = close_prices.rolling(window=20).mean()
    data['ma60'] = close_prices.rolling(window=60).mean()
    
    # MACD
    exp1 = close_prices.ewm(span=12).mean()
    exp2 = close_prices.ewm(span=26).mean()
    data['macd'] = exp1 - exp2
    data['macdsignal'] = data['macd'].ewm(span=9).mean()
    data['macdhist'] = data['macd'] - data['macdsignal']
    
    # RSI
    delta = close_prices.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    data['rsi14'] = 100 - (100 / (1 + rs))
    
    # KDJ
    low_min = data['000001.SZ_low'].rolling(window=9).min()
    high_max = data['000001.SZ_high'].rolling(window=9).max()
    rsv = (close_prices - low_min) / (high_max - low_min) * 100
    data['slowk'] = rsv.ewm(com=2).mean()
    data['slowd'] = data['slowk'].ewm(com=2).mean()
    data['fastj'] = 3 * data['slowk'] - 2 * data['slowd']
    
    # 布林带
    data['middleband'] = close_prices.rolling(window=20).mean()
    bb_std = close_prices.rolling(window=20).std()
    data['upperband'] = data['middleband'] + (bb_std * 2)
    data['lowerband'] = data['middleband'] - (bb_std * 2)
    
    # 成交量指标
    data['volume_ma5'] = data['000001.SZ_volume'].rolling(window=5).mean()
    data['volume_ma10'] = data['000001.SZ_volume'].rolling(window=10).mean()
    
    # 添加标准列名映射（TradingEnv期望的列名）
    data['open'] = data['000001.SZ_open']
    data['high'] = data['000001.SZ_high']
    data['low'] = data['000001.SZ_low']
    data['close'] = data['000001.SZ_close']
    data['volume'] = data['000001.SZ_volume']
    
    # 填充NaN值
    data = data.fillna(method='bfill').fillna(method='ffill')
    
    return data

def test_opportunistic_trader_fundamental_integration():
    """测试OpportunisticTrader基本面集成功能"""
    print("\n=== 测试OpportunisticTrader基本面集成功能 ===")
    
    # 创建配置和数据
    config = create_test_config()
    test_data = create_test_data()
    
    # 模拟基本面和新闻分析器
    with patch.object(FundamentalAnalyzer, 'analyze_valuation') as mock_valuation, \
         patch.object(FundamentalAnalyzer, 'comprehensive_analysis') as mock_comprehensive, \
         patch.object(NewsPolicyAnalyzer, 'get_impact_on_date') as mock_news_impact, \
         patch.object(NewsPolicyAnalyzer, 'calculate_composite_signal') as mock_news_signal:
        
        # 设置模拟返回值
        mock_valuation.return_value = {
            'pe_ratio': 15.5, 'pb_ratio': 1.8, 'ps_ratio': 2.1,
            'valuation_score': 0.65, 'is_undervalued': False
        }
        
        mock_comprehensive.return_value = {
            'comprehensive_score': 70.0,
            'investment_suggestion': 'HOLD'
        }
        
        mock_news_impact.return_value = {
            'news_impact': 0.15, 'policy_impact': 0.05, 'total_impact': 0.20
        }
        mock_news_signal.return_value = 0.18
        
        # 创建交易员实例
        trader = OpportunisticTrader(config)
        
        # 验证基本面分析器配置
        assert hasattr(trader, 'fundamental_analyzer'), "OpportunisticTrader应该有fundamental_analyzer属性"
        assert trader.config.get('enable_fundamental') == True, "应该启用基本面分析"
        assert trader.config.get('fundamental_weight') == 0.05, "OpportunisticTrader基本面权重应为0.05"
        
        # 创建交易环境
        env = trader.create_environment(test_data)
        
        # 验证环境配置
        assert env.enable_fundamental == True, "交易环境应该启用基本面分析"
        assert env.fundamental_weight == 0.05, "交易环境基本面权重应为0.05"
        assert env.fundamental_analyzer is not None, "交易环境应该有基本面分析器"
        
        print("✓ OpportunisticTrader基本面集成配置正确")
        print(f"✓ 基本面权重: {env.fundamental_weight}")
        print(f"✓ 启用基本面分析: {env.enable_fundamental}")

def test_opportunistic_trader_training_with_fundamental():
    """测试OpportunisticTrader在基本面支持下的训练"""
    print("\n=== 测试OpportunisticTrader基本面训练 ===")
    
    config = create_test_config()
    test_data = create_test_data()
    
    # 模拟分析器
    with patch.object(FundamentalAnalyzer, 'analyze_valuation') as mock_valuation, \
         patch.object(FundamentalAnalyzer, 'comprehensive_analysis') as mock_comprehensive, \
         patch.object(NewsPolicyAnalyzer, 'get_impact_on_date') as mock_news_impact, \
         patch.object(NewsPolicyAnalyzer, 'calculate_composite_signal') as mock_news_signal:
        
        # 设置模拟返回值（OpportunisticTrader关注短期机会）
        mock_valuation.return_value = {
            'pe_ratio': 12.0, 'pb_ratio': 1.5, 'ps_ratio': 1.8,  # 相对低估值
            'valuation_score': 0.80, 'is_undervalued': True
        }
        
        mock_comprehensive.return_value = {
            'comprehensive_score': 85.0,  # 较高分数
            'investment_suggestion': 'BUY'
        }
        
        mock_news_impact.return_value = {
            'news_impact': 0.25, 'policy_impact': 0.10, 'total_impact': 0.35  # 较强正面影响
        }
        mock_news_signal.return_value = 0.30
        
        # 创建并训练交易员
        trader = OpportunisticTrader(config)
        
        try:
            # 执行训练（使用较少的时间步数进行测试）
            trader.train(test_data, force_retrain=True)
            
            # 验证训练结果
            assert trader.is_trained == True, "交易员应该已完成训练"
            assert trader.model is not None, "应该有训练好的模型"
            
            print("✓ OpportunisticTrader基本面训练成功")
            print(f"✓ 模型类型: {type(trader.model).__name__}")
            print(f"✓ 训练状态: {trader.is_trained}")
            
        except Exception as e:
            print(f"✗ 训练过程出现错误: {e}")
            raise

if __name__ == "__main__":
    try:
        # 运行测试
        test_opportunistic_trader_fundamental_integration()
        test_opportunistic_trader_training_with_fundamental()
        
        print("\n=== 所有OpportunisticTrader基本面集成测试通过 ===")
        
    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
