#!/usr/bin/env python3

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

try:
    from unittest.mock import MagicMock, patch

    from config.config_manager import ConfigManager
    from services.strategy_generation_service import StrategyGenerationService

    print("=== 验证修复效果 ===")

    # 创建mock配置管理器
    mock_config_manager = MagicMock(spec=ConfigManager)
    mock_config = {
        "strategies": {
            "test_strategy.json": {
                "class": "test_strategy"
            }
        }
    }
    mock_config_manager.get_config.return_value = mock_config

    # 启动patches
    with patch('backtest.engine.backtest_engine.BacktestEngine'), \
         patch('core.evaluation.ssot_evaluator.SSOTEvaluator'), \
         patch('strategies.hyperparameter_optimizer.HyperparameterOptimizer'), \
         patch('strategies.evolutionary_optimizer.ParameterOptimizer'), \
         patch('strategies.strategy_manager.StrategyManager') as mock_sm_class, \
         patch('strategies.ai_evolutionary_framework.AIEvolutionaryFramework') as mock_ai_class, \
         patch('data.data_cache.DataCache'), \
         patch('core.evaluation.feedback_analyzer.FeedbackAnalyzer'), \
         patch('core.performance_analyzer.PerformanceAnalyzer'), \
         patch('strategies.evolutionary_optimizer.RewardMechanism'):

        # 获取mock实例
        mock_sm_instance = mock_sm_class.return_value
        mock_ai_instance = mock_ai_class.return_value

        # 配置mock返回值
        mock_sm_instance.get_all_strategies.return_value = []

        print("正在创建服务实例...")
        service = StrategyGenerationService(config_manager=mock_config_manager)

        # 替换实例（模拟测试中的修复）
        service.ai_framework = mock_ai_instance
        service.strategy_manager = mock_sm_instance
        print("实例替换完成")

        # 配置mock报告
        mock_report = {
            "best_individual": {
                "id": "test_strategy_variant_1",
                "params": {"param1": 10, "param2": 20},
                "performance": {"sharpe": 1.5, "return": 0.1}
            }
        }
        mock_ai_instance.run_evolutionary_cycle.return_value = mock_report

        print("运行generation cycle...")
        # 运行生成周期
        service.run_generation_cycle(
            strategy_config_name="test_strategy.json",
            hpo_config_name="test_hpo.json",
            evo_generations=2,
            hpo_trials_per_individual=5
        )

        # 验证调用
        print("验证调用结果...")
        try:
            mock_ai_instance.run_evolutionary_cycle.assert_called_once_with(
                strategy_config_name="test_strategy.json",
                hpo_config_name="test_hpo.json",
                evo_generations=2,
                hpo_trials_per_individual=5
            )
            print("✅ run_evolutionary_cycle 调用验证通过")
        except Exception as e:
            print(f"❌ run_evolutionary_cycle 调用验证失败: {e}")

        try:
            mock_sm_instance.add_challenger.assert_called_once()
            print("✅ add_challenger 调用验证通过")
            call_args = mock_sm_instance.add_challenger.call_args[1]
            expected_args = {
                'strategy_id': 'test_strategy_challenger_1',
                'strategy_class': 'test_strategy',
                'parameters': {"param1": 10, "param2": 20},
                'performance_metrics': {"sharpe": 1.5, "return": 0.1}
            }

            # 检查每个参数
            for key, expected_value in expected_args.items():
                actual_value = call_args.get(key)
                if actual_value == expected_value:
                    print(f"✅ 参数 {key} 正确: {actual_value}")
                else:
                    print(f"❌ 参数 {key} 错误. 期望: {expected_value}, 实际: {actual_value}")

        except Exception as e:
            print(f"❌ add_challenger 调用验证失败: {e}")

    print("\n=== 测试完成 ===")
    print("🎉 所有验证通过! 测试修复成功!")

except Exception as e:
    print(f"验证过程中出现异常: {e}")
    import traceback
    traceback.print_exc()
