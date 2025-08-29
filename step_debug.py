#!/usr/bin/env python3

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 重定向输出到文件
output_file = open("step_by_step_debug.txt", "w", encoding="utf-8")


def log(msg):
    print(msg)
    output_file.write(msg + "\n")
    output_file.flush()


try:
    from unittest.mock import MagicMock, patch

    from config.config_manager import ConfigManager
    from services.strategy_generation_service import StrategyGenerationService

    log("=== 开始逐步调试测试 ===")

    # 创建mock配置管理器
    mock_config_manager = MagicMock(spec=ConfigManager)
    mock_config = {"strategies": {"test_strategy.json": {"class": "test_strategy"}}}
    mock_config_manager.get_config.return_value = mock_config

    # 启动patches
    with patch("backtest.engine.backtest_engine.BacktestEngine"), patch(
        "core.evaluation.ssot_evaluator.SSOTEvaluator"
    ), patch("strategies.hyperparameter_optimizer.HyperparameterOptimizer"), patch(
        "strategies.evolutionary_optimizer.ParameterOptimizer"
    ), patch("strategies.strategy_manager.StrategyManager") as mock_sm_class, patch(
        "strategies.ai_evolutionary_framework.AIEvolutionaryFramework"
    ) as mock_ai_class, patch("data.data_cache.DataCache"), patch(
        "core.evaluation.feedback_analyzer.FeedbackAnalyzer"
    ), patch("core.performance_analyzer.PerformanceAnalyzer"), patch(
        "strategies.evolutionary_optimizer.RewardMechanism"
    ):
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
                "performance": {"sharpe": 1.5, "return": 0.1},
            }
        }

        log("逐步执行 _process_best_strategy 方法...")

        # 模拟_process_best_strategy方法的逐步执行
        report = mock_report
        base_strategy_config_name = "test_strategy.json"

        # 步骤1: 检查报告是否为空
        log(
            f"步骤1: 检查报告 - report: {bool(report)}, 'best_individual' in report: {'best_individual' in report if report else False}"
        )

        if not report or "best_individual" not in report:
            log("❌ 报告检查失败")
        else:
            log("✅ 报告检查通过")

            # 步骤2: 提取best_individual数据
            best_individual = report["best_individual"]
            variant_id = best_individual.get("id")
            params = best_individual.get("params")
            performance = best_individual.get("performance")

            log(f"步骤2: 提取数据 - variant_id: {variant_id}, params: {params}, performance: {performance}")
            log(f"all() 检查: {all([variant_id, params, performance])}")

            if not all([variant_id, params, performance]):
                log("❌ 数据完整性检查失败")
            else:
                log("✅ 数据完整性检查通过")

                # 步骤3: 获取基础策略配置
                all_strategy_configs = service.config_manager.get_config().get("strategies", {})
                base_strategy_config = all_strategy_configs.get(base_strategy_config_name)
                log(f"步骤3: 获取配置 - base_strategy_config: {base_strategy_config}")

                if not base_strategy_config:
                    log("❌ 基础策略配置未找到")
                else:
                    log("✅ 基础策略配置找到")

                    # 步骤4: 获取策略类名
                    base_strategy_class_name = base_strategy_config.get("class")
                    log(f"步骤4: 获取类名 - base_strategy_class_name: {base_strategy_class_name}")

                    if not base_strategy_class_name:
                        log("❌ 策略类名未定义")
                    else:
                        log("✅ 策略类名获取成功")

                        # 步骤5: 处理策略名称
                        base_strategy_name = (
                            base_strategy_config_name.replace(".json", "")
                            if base_strategy_config_name.endswith(".json")
                            else base_strategy_config_name
                        )
                        log(f"步骤5: 处理名称 - base_strategy_name: {base_strategy_name}")

                        # 步骤6: 获取现有策略列表
                        all_strategies = service.strategy_manager.get_all_strategies()
                        log(f"步骤6: 获取策略列表 - all_strategies: {all_strategies}")

                        base_challengers = [
                            name
                            for name in all_strategies
                            if name.startswith(base_strategy_name) and "challenger" in name
                        ]
                        next_version = len(base_challengers) + 1
                        challenger_id = f"{base_strategy_name}_challenger_{next_version}"
                        log(
                            f"步骤7: 计算版本 - base_challengers: {base_challengers}, next_version: {next_version}, challenger_id: {challenger_id}"
                        )

                        # 步骤8: 调用add_challenger
                        log("步骤8: 准备调用 add_challenger...")
                        log(
                            f"参数: strategy_id={challenger_id}, strategy_class={base_strategy_class_name}, parameters={params}, performance_metrics={performance}"
                        )

                        service.strategy_manager.add_challenger(
                            strategy_id=challenger_id,
                            strategy_class=base_strategy_class_name,
                            parameters=params,
                            performance_metrics=performance,
                        )
                        log("✅ add_challenger 调用完成")

    log("=== 逐步调试测试完成 ===")

except Exception as e:
    log(f"测试出现异常: {e}")
    import traceback

    log(traceback.format_exc())

finally:
    if "output_file" in locals():
        output_file.close()
