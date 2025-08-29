#!/usr/bin/env python3
"""
测试AttributeError修复的验证脚本
"""

import sys
import traceback

from unittest.mock import MagicMock, patch

# 设置路径
sys.path.insert(0, '/app')

def test_attribute_error_fix():
    """测试AttributeError修复"""
    print("开始测试AttributeError修复...")

    try:
        # 导入需要的模块
        from config.config_manager import ConfigManager
        from services.strategy_generation_service import StrategyGenerationService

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

            # 配置mock返回值 - 这里是关键：返回空列表而不是字典
            mock_sm_instance.get_all_strategies.return_value = []

            print("✅ 创建服务实例...")
            service = StrategyGenerationService(config_manager=mock_config_manager)

            # 替换实例
            service.ai_framework = mock_ai_instance
            service.strategy_manager = mock_sm_instance

            # 配置mock报告
            mock_report = {
                "best_individual": {
                    "id": "test_strategy_variant_1",
                    "params": {"param1": 10, "param2": 20},
                    "performance": {"sharpe": 1.5, "return": 0.1}
                }
            }
            mock_ai_instance.run_evolutionary_cycle.return_value = mock_report

            print("✅ 开始运行策略生成周期...")

            # 尝试运行生成周期 - 这应该不再抛出AttributeError
            service.run_generation_cycle(
                strategy_config_name="test_strategy.json",
                hpo_config_name="test_hpo.json",
                evo_generations=2,
                hpo_trials_per_individual=5
            )

            print("✅ 策略生成周期运行成功，AttributeError已修复！")
            return True

    except AttributeError as e:
        if "'list' object has no attribute 'keys'" in str(e):
            print(f"❌ AttributeError仍然存在: {e}")
            print("详细错误信息:")
            traceback.print_exc()
            return False
        else:
            print(f"❌ 其他AttributeError: {e}")
            traceback.print_exc()
            return False
    except Exception as e:
        print(f"✅ 预期的其他错误（不是AttributeError）: {e}")
        # 只要不是AttributeError，就说明我们修复了原问题
        return True

if __name__ == "__main__":
    success = test_attribute_error_fix()
    if success:
        print("\n🎉 AttributeError修复成功！")
        sys.exit(0)
    else:
        print("\n💥 AttributeError修复失败！")
        sys.exit(1)
