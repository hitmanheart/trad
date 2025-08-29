#!/usr/bin/env python3
"""
测试策略生成服务修复
"""

from unittest.mock import MagicMock, patch

from config.config_manager import ConfigManager
from services.strategy_generation_service import StrategyGenerationService


def test_strategy_generation_fix():
    """测试策略生成服务的修复"""
    print("=== 测试策略生成服务修复 ===")

    # 设置mock配置管理器
    mock_config_manager = MagicMock(spec=ConfigManager)
    mock_config = {
        'strategies': {
            'test_strategy.json': {
                'class': 'test_strategy'
            }
        }
    }
    mock_config_manager.get_config.return_value = mock_config
    print(f"Mock配置: {mock_config}")

    with patch('services.strategy_generation_service.BacktestEngine'), \
         patch('services.strategy_generation_service.SSOTEvaluator'), \
         patch('services.strategy_generation_service.HyperparameterOptimizer'), \
         patch('services.strategy_generation_service.EvolutionaryOptimizer'), \
         patch('services.strategy_generation_service.StrategyManager') as mock_sm, \
         patch('services.strategy_generation_service.AIEvolutionaryFramework') as mock_ai:

        try:
            service = StrategyGenerationService(config_manager=mock_config_manager)
            mock_sm_instance = mock_sm.return_value
            mock_ai_instance = mock_ai.return_value

            # 模拟报告
            mock_report = {
                'best_individual': {
                    'id': 'test_strategy_variant_1',
                    'params': {'param1': 10, 'param2': 20},
                    'performance': {'sharpe': 1.5, 'return': 0.1}
                }
            }
            print(f"模拟报告: {mock_report}")

            # 直接调用_process_best_strategy测试
            print("调用_process_best_strategy...")
            service._process_best_strategy(mock_report, 'test_strategy.json')

            # 检查调用
            if mock_sm_instance.add_challenger.called:
                call_args = mock_sm_instance.add_challenger.call_args[1]
                print("✓ add_challenger被调用")
                print(f"  策略ID: {call_args.get('strategy_id')}")
                print(f"  策略类: {call_args.get('strategy_class')}")
                print(f"  参数: {call_args.get('parameters')}")
                print(f"  性能指标: {call_args.get('performance_metrics')}")

                # 验证策略ID是否正确（应该是test_strategy_challenger_X而不是test_strategy.json_challenger_X）
                strategy_id = call_args.get('strategy_id')
                if strategy_id and 'test_strategy_challenger_' in strategy_id and '.json' not in strategy_id:
                    print("✅ 策略ID生成正确，已移除.json后缀")
                    return True
                else:
                    print("❌ 策略ID生成错误，仍包含.json后缀")
                    return False
            else:
                print("❌ add_challenger未被调用")
                return False

        except Exception as e:
            print(f"❌ 测试过程中出错: {e}")
            return False

if __name__ == "__main__":
    success = test_strategy_generation_fix()
    if success:
        print("\n🎉 修复验证成功！")
    else:
        print("\n💥 修复验证失败！")
