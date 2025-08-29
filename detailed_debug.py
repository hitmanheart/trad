#!/usr/bin/env python3

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 重定向输出到文件
output_file = open('detailed_debug_output.txt', 'w', encoding='utf-8')

def log(msg):
    print(msg)
    output_file.write(msg + '\n')
    output_file.flush()

try:
    from unittest.mock import MagicMock, patch

    from config.config_manager import ConfigManager
    from services.strategy_generation_service import StrategyGenerationService

    log("=== 开始详细调试测试 ===")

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

        log("正在创建服务实例...")
        service = StrategyGenerationService(config_manager=mock_config_manager)

        # 替换ai_framework实例
        service.ai_framework = mock_ai_instance
        log("ai_framework已替换为mock实例")

        # 配置mock报告
        mock_report = {
            "best_individual": {
                "id": "test_strategy_variant_1",
                "params": {"param1": 10, "param2": 20},
                "performance": {"sharpe": 1.5, "return": 0.1}
            }
        }
        mock_ai_instance.run_evolutionary_cycle.return_value = mock_report

        log("直接测试 _process_best_strategy 方法...")

        # 直接调用_process_best_strategy来检查执行流程
        log(f"mock_config_manager.get_config() 返回: {mock_config_manager.get_config()}")
        log(f"mock_report: {mock_report}")
        log("base_strategy_config_name: test_strategy.json")

        # 调用前检查mock_sm_instance的状态
        log(f"调用前 mock_sm_instance.add_challenger.call_count: {mock_sm_instance.add_challenger.call_count}")

        # 直接调用_process_best_strategy方法
        service._process_best_strategy(mock_report, "test_strategy.json")

        # 调用后检查
        log(f"调用后 mock_sm_instance.add_challenger.call_count: {mock_sm_instance.add_challenger.call_count}")

        if mock_sm_instance.add_challenger.call_count > 0:
            log("✓ add_challenger 被调用了")
            call_args = mock_sm_instance.add_challenger.call_args[1]
            log(f"add_challenger 参数: {call_args}")
        else:
            log("✗ add_challenger 没有被调用")

        # 让我们检查配置是否正确返回
        log("\n=== 检查配置访问 ===")
        all_strategy_configs = service.config_manager.get_config().get("strategies", {})
        log(f"all_strategy_configs: {all_strategy_configs}")

        base_strategy_config = all_strategy_configs.get("test_strategy.json")
        log(f"base_strategy_config: {base_strategy_config}")

        if base_strategy_config:
            base_strategy_class_name = base_strategy_config.get("class")
            log(f"base_strategy_class_name: {base_strategy_class_name}")
        else:
            log("base_strategy_config 为 None!")

    log("=== 详细调试测试完成 ===")

except Exception as e:
    log(f"测试出现异常: {e}")
    import traceback
    log(traceback.format_exc())

finally:
    if 'output_file' in locals():
        output_file.close()
