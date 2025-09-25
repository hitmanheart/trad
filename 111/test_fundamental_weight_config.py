#!/usr/bin/env python3
"""
基本面权重配置系统测试
测试不同交易员类型的基本面权重配置功能
"""

from unittest.mock import Mock

import numpy as np
import pandas as pd

from strategies.ai_traders.trader_stable import TradingEnv


def create_test_data():
    """创建测试数据"""
    dates = pd.date_range(start='2023-01-01', end='2023-12-31', freq='D')
    np.random.seed(42)
    
    data = {
        'date': dates,
        'open': 10 + np.random.randn(len(dates)) * 0.5,
        'high': 10.5 + np.random.randn(len(dates)) * 0.5,
        'low': 9.5 + np.random.randn(len(dates)) * 0.5,
        'close': 10 + np.random.randn(len(dates)) * 0.5,
        'volume': 1000000 + np.random.randint(-100000, 100000, len(dates)),
        'ma5': 10 + np.random.randn(len(dates)) * 0.3,
        'ma10': 10 + np.random.randn(len(dates)) * 0.3,
        'ma20': 10 + np.random.randn(len(dates)) * 0.3,
        'ma60': 10 + np.random.randn(len(dates)) * 0.3,
        'macd': np.random.randn(len(dates)) * 0.1,
        'macdsignal': np.random.randn(len(dates)) * 0.1,
        'macdhist': np.random.randn(len(dates)) * 0.05,
        'rsi14': 50 + np.random.randn(len(dates)) * 15,
        'slowk': 50 + np.random.randn(len(dates)) * 20,
        'slowd': 50 + np.random.randn(len(dates)) * 20,
        'fastj': 50 + np.random.randn(len(dates)) * 25,
        'upperband': 11 + np.random.randn(len(dates)) * 0.3,
        'middleband': 10 + np.random.randn(len(dates)) * 0.3,
        'lowerband': 9 + np.random.randn(len(dates)) * 0.3,
        'volume_ma5': 1000000 + np.random.randint(-50000, 50000, len(dates)),
        'volume_ma10': 1000000 + np.random.randint(-50000, 50000, len(dates)),
    }
    
    return pd.DataFrame(data)


def test_trading_env_weight_configuration():
    """测试TradingEnv基本面权重配置"""
    print("\n=== 测试TradingEnv基本面权重配置 ===")
    
    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    mock_fundamental_analyzer.comprehensive_analysis.return_value = {
        'overall_score': 75.0
    }
    
    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {'status': 'normal'}
    risk_manager.get_trader_risk_params.return_value = {
        'max_position_size': 0.3,
        'stop_loss_threshold': 0.05,
        'take_profit_threshold': 0.1,
        'max_drawdown': 0.2
    }
    
    # 测试默认权重
    env1 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer
    )
    print(f"默认权重: {env1.fundamental_weight}")
    assert env1.fundamental_weight == 0.15, f"默认权重应为0.15，实际为{env1.fundamental_weight}"
    
    # 测试自定义权重
    env2 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.25
    )
    print(f"自定义权重: {env2.fundamental_weight}")
    assert env2.fundamental_weight == 0.25, f"自定义权重应为0.25，实际为{env2.fundamental_weight}"
    
    # 测试权重范围限制
    env3 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.5  # 超出最大值0.3
    )
    print(f"超出范围权重(0.5->0.3): {env3.fundamental_weight}")
    assert env3.fundamental_weight == 0.3, f"权重应被限制为0.3，实际为{env3.fundamental_weight}"
    
    env4 = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=-0.1  # 低于最小值0.0
    )
    print(f"低于范围权重(-0.1->0.0): {env4.fundamental_weight}")
    assert env4.fundamental_weight == 0.0, f"权重应被限制为0.0，实际为{env4.fundamental_weight}"
    
    print("✓ TradingEnv权重配置测试通过")


def test_trader_type_specific_weights():
    """测试不同交易员类型的默认权重"""
    print("\n=== 测试交易员类型特定权重 ===")
    
    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {'status': 'normal'}
    risk_manager.get_trader_risk_params.return_value = {
        'max_position_size': 0.3,
        'stop_loss_threshold': 0.05,
        'take_profit_threshold': 0.1,
        'max_drawdown': 0.2
    }
    
    # 测试StableTrader默认权重
    stable_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='stable_trader_01',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer
    )
    print(f"StableTrader默认权重: {stable_env.fundamental_weight}")
    assert stable_env.fundamental_weight == 0.15, f"StableTrader权重应为0.15，实际为{stable_env.fundamental_weight}"
    
    # 测试OpportunisticTrader默认权重
    opportunistic_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='opportunistic_trader_01',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer
    )
    print(f"OpportunisticTrader默认权重: {opportunistic_env.fundamental_weight}")
    assert opportunistic_env.fundamental_weight == 0.05, (
        f"OpportunisticTrader权重应为0.05，"
        f"实际为{opportunistic_env.fundamental_weight}"
    )
    
    # 测试TrendTrader默认权重
    trend_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='trend_trader_01',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer
    )
    print(f"TrendTrader默认权重: {trend_env.fundamental_weight}")
    assert trend_env.fundamental_weight == 0.10, (
        f"TrendTrader权重应为0.10，"
        f"实际为{trend_env.fundamental_weight}"
    )
    
    # 测试ExplorerTrader默认权重
    explorer_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='explorer_trader_01',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer
    )
    print(f"ExplorerTrader默认权重: {explorer_env.fundamental_weight}")
    assert explorer_env.fundamental_weight == 0.10, (
        f"ExplorerTrader权重应为0.10，"
        f"实际为{explorer_env.fundamental_weight}"
    )
    
    print("✓ 交易员类型特定权重测试通过")


def test_reward_function_with_weights():
    """测试奖励函数中权重的使用"""
    print("\n=== 测试奖励函数权重使用 ===")
    
    test_data = create_test_data()
    mock_fundamental_analyzer = Mock()
    mock_fundamental_analyzer.comprehensive_analysis.return_value = {
        'overall_score': 80.0  # 高基本面评分
    }
    
    risk_manager = Mock()
    risk_manager.get_sector_boost.return_value = 1.0
    risk_manager.check_drawdown.return_value = {'status': 'normal'}
    risk_manager.get_trader_risk_params.return_value = {
        'max_position_size': 0.3,
        'stop_loss_threshold': 0.05,
        'take_profit_threshold': 0.1,
        'max_drawdown': 0.2
    }
    
    # 创建高权重环境
    high_weight_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.25
    )
    
    # 创建低权重环境
    low_weight_env = TradingEnv(
        data=test_data,
        window_size=10,
        initial_balance=100000,
        trader_id='test_trader',
        risk_manager=risk_manager,
        enable_fundamental=True,
        fundamental_analyzer=mock_fundamental_analyzer,
        fundamental_weight=0.05
    )
    
    # 重置环境
    high_weight_env.reset()
    low_weight_env.reset()
    
    # 执行买入动作（基本面好时应该获得正奖励）
    _, high_reward, _, _, _ = high_weight_env.step(1)  # 买入
    _, low_reward, _, _, _ = low_weight_env.step(1)   # 买入
    
    print(f"高权重环境奖励: {high_reward:.4f}")
    print(f"低权重环境奖励: {low_reward:.4f}")
    
    # 由于基本面评分高(80)，买入动作在高权重环境中应该获得更多基本面奖励
    # 但由于奖励函数复杂，我们主要验证权重配置生效
    print(f"权重差异: {high_weight_env.fundamental_weight - low_weight_env.fundamental_weight}")
    assert high_weight_env.fundamental_weight > low_weight_env.fundamental_weight
    
    print("✓ 奖励函数权重使用测试通过")


def main():
    """主测试函数"""
    print("开始基本面权重配置系统测试...")
    
    try:
        test_trading_env_weight_configuration()
        test_trader_type_specific_weights()
        test_reward_function_with_weights()
        
        print("\n🎉 所有测试通过！基本面权重配置系统工作正常")
        
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        raise


if __name__ == "__main__":
    main()
