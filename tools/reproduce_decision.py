#!/usr/bin/env python3
"""Decision Reproduction Tool
Used to reproduce and analyze historical trading decisions
"""

import argparse
import json
import os
import sys

import pandas as pd

# Add project root directory to Python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Directly import UnifiedTrainingEvaluator, replacing create_evaluator
from zcore.signal_converter import SignalConverter
from zinfra.config.system_config import get_system_config

from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.strategy_evaluator_selector import create_strategy_selector
from zinfra.logging.log_config import get_logger
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

# Get logger
logger = get_logger("reproduce_decision")


def find_decision_log_by_trace_id(trace_id: str) -> dict | None:
    """Find corresponding decision record from decision log file by trace_id."""
    system_config = get_system_config()
    log_dir = system_config.log_dir
    decision_log_path = os.path.join(log_dir, "decision_process.log")

    if not os.path.exists(decision_log_path):
        logger.error(f"Decision log file does not exist: {decision_log_path}")
        return None

    try:
        with open(decision_log_path, encoding="utf-8") as f:
            for line in f:
                try:
                    log_entry = json.loads(line)
                    if log_entry.get("trace_id") == trace_id:
                        logger.info(f"Found decision record for trace_id '{trace_id}'.")
                        return log_entry
                except json.JSONDecodeError:
                    continue
    except Exception as e:
        logger.error(f"Error reading decision log file: {e}", exc_info=True)

    logger.warning(f"Record with trace_id '{trace_id}' not found in log file.")
    return None


def reproduce_decision(trace_id: str) -> dict:
    """Reproduce decision process based on specific trace_id and verify if results are"""
    """consistent."""
    log_entry = find_decision_log_by_trace_id(trace_id)

    if not log_entry:
        return {"trace_id": trace_id, "status": "failure", "reason": "log_not_found", "details": {}}

    stage = log_entry.get("stage")
    if stage != "generate_trading_signals":
        logger.error(
            f"This case only simulates decisions in the 'generate_trading_signals' stage, "
            f"but the log stage is '{stage}'.",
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
        logger.error(f"Missing required data in decision log: {e}")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "missing_context_data",
            "details": {"missing_key": str(e)},
        }

    logger.info("Successfully loaded relevant decision data from log.")

    try:
        # Initialize components
        market_env_judge = MarketEnvJudgeService()

        # Directly instantiate UnifiedTrainingEvaluator, replacing create_evaluator call
        system_config = get_system_config()
        reward_config = system_config.get("reward_mechanism", {})
        evaluator = UnifiedTrainingEvaluator(reward_config)

        # Create AI evolutionary framework
        evolutionary_framework = AIEvolutionaryFramework()

        # Create strategy selector using factory function
        strategy_selector = create_strategy_selector(
            evaluator=evaluator,
            market_judge=market_env_judge,
            evolutionary_framework=evolutionary_framework,
        )

        signal_converter = SignalConverter(
            fee_rate=system_config.get("trading", {}).get("fee_rate", 0.001),
            min_commission=system_config.get("trading", {}).get("min_commission", 5),
        )

        # Initialize arbitrator
        arbitrator = DoubleLayerArbitrator(strategy_selector, signal_converter)
        logger.info("DoubleLayerArbitrator initialization completed.")

    except Exception as e:
        logger.error(f"Failed to initialize DoubleLayerArbitrator: {e}", exc_info=True)
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "arbitrator_initialization_failed",
            "details": {"error": str(e)},
        }

    try:
        logger.info("Starting generate_trading_signals method to reproduce decision...")
        reproduced_signals, reproduced_gate_decision = arbitrator.generate_trading_signals(
            market_data,
            account_snapshot,
            strategy_options,
        )
        logger.info("Decision process execution completed.")

    except Exception as e:
        logger.error(
            f"Error occurred during generate_trading_signals execution: {e}", exc_info=True
        )
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "execution_error",
            "details": {"error": str(e)},
        }

    # Compare results
    signals_match = original_signals == reproduced_signals
    gate_decision_match = original_gate_decision == reproduced_gate_decision

    if signals_match and gate_decision_match:
        logger.info(
            f"✓ Decision successful, trace_id '{trace_id}' decision record is reproducible "
            f"in local environment."
        )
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
    logger.error(
        f"✗ Decision failed, trace_id '{trace_id}' decision record is not reproducible "
        f"in local environment."
    )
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
    parser = argparse.ArgumentParser(description="Reproduce trading decisions.")
    parser.add_argument("trace_id", help="Trace_id of the decision to reproduce.")
    args = parser.parse_args()

    result = reproduce_decision(args.trace_id)
    print(json.dumps(result, indent=4, ensure_ascii=False))
