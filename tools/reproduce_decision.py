#!/usr/bin/env python3
"""
决策复现工具
用于复现和分析历史交易决策
"""

import argparse
import json
import os
import sys

import pandas as pd

# 将项目根目录添加到Python路径中
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 直接导入UnifiedTrainingEvaluator，替换create_evaluator
from core.config.system_config import get_system_config
from core.logging.log_config import get_logger
from core.signal_converter import SignalConverter
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.market_env_judge import MarketEnvJudge
from strategies.strategy_evaluator_selector import create_strategy_selector

# 获取日志记录器
logger = get_logger("reproduce_decision")


def find_decision_log_by_trace_id(trace_id: str) -> dict | None:
    """
    根据 trace_id 从决策日志文件中查找对应的决策记录。
    """
    system_config = get_system_config()
    log_dir = system_config.log_dir
    decision_log_path = os.path.join(log_dir, "decision_process.log")

    if not os.path.exists(decision_log_path):
        logger.error(f"决策日志文件不存在: {decision_log_path}")
        return None

    try:
        with open(decision_log_path, encoding="utf-8") as f:
            for line in f:
                try:
                    log_entry = json.loads(line)
                    if log_entry.get("trace_id") == trace_id:
                        logger.info(f"找到 trace_id '{trace_id}' 的决策记录。")
                        return log_entry
                except json.JSONDecodeError:
                    continue
    except Exception as e:
        logger.error(f"读取决策日志文件时出错: {e}", exc_info=True)

    logger.warning(f"未在日志文件中找到 trace_id '{trace_id}' 的记录。")
    return None


def reproduce_decision(trace_id: str) -> dict:
    """
    根据具体的 trace_id 重现决策过程，并验证其结果是否一致。
    """
    log_entry = find_decision_log_by_trace_id(trace_id)

    if not log_entry:
        return {"trace_id": trace_id, "status": "failure", "reason": "log_not_found", "details": {}}

    stage = log_entry.get("stage")
    if stage != "generate_trading_signals":
        logger.error(
            f"此案例只是模拟 'generate_trading_signals' 阶段的决策，但日志的阶段是'{stage}'。"
        )
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "unsupported_stage",
            "details": {"stage": stage},
        }

    try:
        context = log_entry["context"]["before"]
        original_signals = log_entry["context"]["after"]["signals"]
        original_gate_decision = log_entry["context"]["gate_decision"]

        market_data = {k: pd.DataFrame(v) for k, v in context["market_data"].items()}
        account_snapshot = context["account_snapshot"]
        strategy_options = context["strategy_options"]

    except KeyError as e:
        logger.error(f"决策日志中缺少必要数据: {e}")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "missing_context_data",
            "details": {"missing_key": str(e)},
        }

    logger.info("从日志中成功加载相关决策数据。")

    try:
        # 初始化组件
        market_env_judge = MarketEnvJudge()

        # 直接实例化UnifiedTrainingEvaluator，替换create_evaluator调用
        system_config = get_system_config()
        reward_config = system_config.get("reward_mechanism", {})
        evaluator = UnifiedTrainingEvaluator(reward_config)

        # 创建AI进化框架
        evolutionary_framework = AIEvolutionaryFramework()

        # 使用工厂函数创建策略选择器
        strategy_selector = create_strategy_selector(
            evaluator=evaluator,
            market_judge=market_env_judge,
            evolutionary_framework=evolutionary_framework,
        )

        signal_converter = SignalConverter(
            fee_rate=system_config.get("trading", {}).get("fee_rate", 0.001),
            min_commission=system_config.get("trading", {}).get("min_commission", 5),
        )

        # 初始化仲裁器
        arbitrator = DoubleLayerArbitrator(strategy_selector, signal_converter)
        logger.info("DoubleLayerArbitrator 初始化完成。")

    except Exception as e:
        logger.error(f"初始化 DoubleLayerArbitrator 失败: {e}", exc_info=True)
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "arbitrator_initialization_failed",
            "details": {"error": str(e)},
        }

    try:
        logger.info("开始调用 generate_trading_signals 方法重现决策...")
        reproduced_signals, reproduced_gate_decision = arbitrator.generate_trading_signals(
            market_data, account_snapshot, strategy_options
        )
        logger.info("决策过程执行完成。")

    except Exception as e:
        logger.error(f"执行 generate_trading_signals 过程中出现错误: {e}", exc_info=True)
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "execution_error",
            "details": {"error": str(e)},
        }

    # 比较结果
    signals_match = original_signals == reproduced_signals
    gate_decision_match = original_gate_decision == reproduced_gate_decision

    if signals_match and gate_decision_match:
        logger.info(f"✓ 决策成功，trace_id '{trace_id}' 的决策记录在本地环境中可重现。")
        return {
            "trace_id": trace_id,
            "status": "success",
            "reason": "reproduction_successful",
            "details": {
                "original": {"signals": original_signals, "gate_decision": original_gate_decision},
                "reproduced": {
                    "signals": reproduced_signals,
                    "gate_decision": reproduced_gate_decision,
                },
            },
        }
    else:
        logger.error(f"✗ 决策失败，trace_id '{trace_id}' 的决策记录在本地环境中不可重现。")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "reproduction_mismatch",
            "details": {
                "signals_match": signals_match,
                "gate_decision_match": gate_decision_match,
                "original": {"signals": original_signals, "gate_decision": original_gate_decision},
                "reproduced": {
                    "signals": reproduced_signals,
                    "gate_decision": reproduced_gate_decision,
                },
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="重现交易决策。")
    parser.add_argument("trace_id", help="需要重现的决策的 trace_id。")
    args = parser.parse_args()

    result = reproduce_decision(args.trace_id)
    print(json.dumps(result, indent=4, ensure_ascii=False))
