import argparse
import json
import os
import sys
import pandas as pd

# 将项目根目录添加到Python路径中，以便导入其他模块
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategies.double_layer_arbitration import DoubleLayerArbitrator
from config.config_manager import config_manager
from utils.log_config import get_logger

# 获取日志记录器
logger = get_logger(__name__)

def find_decision_log_by_trace_id(trace_id: str) -> dict:
    """
    根据 trace_id 从决策日志文件中查找对应的日志记录。

    Args:
        trace_id (str): 要查找的决策跟踪ID。

    Returns:
        dict: 找到的JSON格式的日志记录，如果未找到则返回None。
    """
    log_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'logs', 'decision.log')
    if not os.path.exists(log_file):
        logger.error(f"决策日志文件不存在: {log_file}")
        return None

    with open(log_file, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                log_entry = json.loads(line)
                if log_entry.get('extra_data', {}).get('trace_id') == trace_id:
                    logger.info(f"成功找到 trace_id '{trace_id}' 的决策日志。")
                    return log_entry
            except json.JSONDecodeError:
                continue
    logger.warning(f"未能在日志文件中找到 trace_id '{trace_id}' 的记录。")
    return None

def reproduce_decision(trace_id: str) -> dict:
    """
    根据给定的 trace_id 复现历史决策，并返回结构化的比对结果。

    Args:
        trace_id (str): 要复现的决策的跟踪ID。

    Returns:
        dict: 包含复现状态和详细信息的字典。
    """
    log_entry = find_decision_log_by_trace_id(trace_id)
    if not log_entry:
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "log_not_found",
            "details": {}
        }

    # 从日志中提取所需信息
    extra_data = log_entry.get('extra_data', {})
    stage = extra_data.get('stage')

    if stage != 'generate_trading_signals':
        logger.error(f"此脚本目前只支持复现 'generate_trading_signals' 阶段的决策，而日志的阶段是 '{stage}'。")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "unsupported_stage",
            "details": {"stage": stage}
        }

    # 提取决策所需的核心数据
    try:
        market_data_summary = extra_data['context']['market_data_summary']
        current_positions = extra_data['context']['current_positions']
        account_info = extra_data['context']['account_info']
        # 将JSON数据转换回Pandas DataFrame
        market_data = pd.DataFrame(market_data_summary)
    except KeyError as e:
        logger.error(f"决策日志中缺少关键数据: {e}")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "missing_context_data",
            "details": {"missing_key": str(e)}
        }

    logger.info("成功从日志中提取决策所需上下文数据。")

    # 初始化策略执行器
    try:
        # 1. 导入依赖
        from core.evaluation.ssot_evaluator import SSOTEvaluator, RewardMechanism
        from strategies.strategy_evaluator_selector import StrategySelector
        from strategies.market_env_judge import MarketEnvJudge
        from strategies.risk.risk_manager import RiskManager
        from strategies.rebalance_policy import RebalancePolicy
        from strategies.planner import Planner

        # 2. 创建依赖实例
        # 注意：这里的实例化使用了默认参数。在真实的复现场景中，可能需要从配置或日志中加载更精确的参数。
        ssot_evaluator = SSOTEvaluator(reward_mechanism=RewardMechanism())
        market_judge = MarketEnvJudge()
        strategy_selector = StrategySelector(ssot_evaluator, market_judge, None)
        risk_manager = RiskManager()
        rebalance_policy = RebalancePolicy()
        
        # 从配置中读取交易成本费率，如果不存在则使用默认值
        transaction_cost_rate = config_manager.get('trading.transaction_cost_rate', 0.001)
        planner = Planner(
            rebalance_policy=rebalance_policy, 
            risk_manager=risk_manager,
            transaction_cost_rate=transaction_cost_rate
        )

        # 3. 初始化仲裁器
        arbitrator = DoubleLayerArbitrator(
            strategy_selector=strategy_selector,
            risk_manager=risk_manager,
            rebalance_policy=rebalance_policy,
            planner=planner,
        )
        logger.info("DoubleLayerArbitrator 初始化成功。")
    except Exception as e:
        logger.error(f"初始化 DoubleLayerArbitrator 失败: {e}", exc_info=True)
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "arbitrator_initialization_failed",
            "details": {"error": str(e)}
        }

    # 调用决策逻辑
    try:
        logger.info("开始调用 generate_trading_signals 方法复现决策...")
        reproduced_signals, reproduced_gate_decision = arbitrator.generate_trading_signals(
            market_data,
            current_positions,
            account_info
        )
        logger.info("决策逻辑执行完毕。")
    except Exception as e:
        logger.error(f"执行 generate_trading_signals 过程中发生错误: {e}", exc_info=True)
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "execution_error",
            "details": {"error": str(e)}
        }

    # 比较复现结果与原始结果
    original_signals = extra_data.get('result', {}).get('trading_signals')
    original_gate_decision = extra_data.get('result', {}).get('gate_decision')

    signals_match = reproduced_signals == original_signals
    gate_decision_match = reproduced_gate_decision == original_gate_decision

    if signals_match and gate_decision_match:
        logger.info(f"✅ 复现成功！trace_id '{trace_id}' 的决策结果与原始记录完全一致。")
        return {
            "trace_id": trace_id,
            "status": "success",
            "reason": "reproduction_successful",
            "details": {
                "original": {"signals": original_signals, "gate_decision": original_gate_decision},
                "reproduced": {"signals": reproduced_signals, "gate_decision": reproduced_gate_decision}
            }
        }
    else:
        logger.error(f"❌ 复现失败！trace_id '{trace_id}' 的决策结果与原始记录不一致。")
        return {
            "trace_id": trace_id,
            "status": "failure",
            "reason": "reproduction_mismatch",
            "details": {
                "signals_match": signals_match,
                "gate_decision_match": gate_decision_match,
                "original": {"signals": original_signals, "gate_decision": original_gate_decision},
                "reproduced": {"signals": reproduced_signals, "gate_decision": reproduced_gate_decision}
            }
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="根据决策日志ID复现历史决策过程。")
    parser.add_argument("trace_id", help="要复现的决策的 trace_id。")
    args = parser.parse_args()

    result = reproduce_decision(args.trace_id)
    print(json.dumps(result, indent=4))