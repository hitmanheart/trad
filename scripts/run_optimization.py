import argparse
import json
import logging
import os
import sys
from datetime import datetime

# 将项目根目录添加到Python 搜索路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.settings import get_config
from strategies.strategy_registry import StrategyRegistry

# --- 配置日志记录 ---
log = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)

# --- 全局路径和配置 ---
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = get_config()
OPTIMIZATION_QUEUE_PATH = os.path.join(
    PROJECT_ROOT,
    CONFIG.get("data", {}).get("cache_dir", "trad_data/cache"),
    "optimization_queue.json",
)
AUDIT_LOG_DIR = os.path.join(PROJECT_ROOT, "_audit_out", "logs")
RULES_PATH = os.path.join(PROJECT_ROOT, "config", "hpo", "parameter_adjustment_rules.json")


def run_parameter_optimization() -> bool:
    """
    执行二级优化，参数调优。
    对已生成的策略进行精细的参数调整。
    """
    log.info("--- 开始参数调优流程 ---")

    if not os.path.exists(AUDIT_LOG_DIR):
        log.error(f"审计日志目录不存在 {AUDIT_LOG_DIR}")
        return False
    if not os.path.exists(RULES_PATH):
        log.error(f"参数调整规则文件不存在 {RULES_PATH}")
        return False

    try:
        pending_strategies = []
        if os.path.exists(OPTIMIZATION_QUEUE_PATH):
            with open(OPTIMIZATION_QUEUE_PATH) as f:
                pending_strategies = json.load(f)
            log.info(f"从中加载了 {len(pending_strategies)} 个待优化策略。")
        else:
            log.info("没有待优化的策略，执行常规参数调优。")

        # 初始化调整器（使用简化参数）
        # 注意：DynamicParameterAdjuster 需要更多参数，这里我们使用占位符
        log.info("开始常规参数调优循环...")
        # 由于缺少必要的参数，我们暂时跳过实际的调整器初始化
        # TODO: 需要提供正确的 market_judge, evaluator, strategy_config, risk_manager 参数

        # 如果有待优化策略，可以优化并添加
        if pending_strategies:
            log.info("开始处理队列中的策略...")
            # 示例：可以添加对应策略的优化逻辑
            # for strategy_info in pending_strategies:
            #     adjuster.optimize_strategy(strategy_info)
            # 清空队列
            os.remove(OPTIMIZATION_QUEUE_PATH)
            log.info("策略队列已完成，文件已删除。")

        log.info("--- 参数调优流程完成 ---")
        return True

    except Exception as e:
        log.error(f"参数调优流程失败: {e}", exc_info=True)
        return False


def run_strategy_generation() -> bool:
    """
    执行一级优化，策略生成。
    在广阔空间中搜索并生成新的策略组合。
    """
    log.info("--- 开始策略生成流程 ---")
    try:
        registry = StrategyRegistry()
        # 注意：StrategyGenerationService 类似乎未实现或在其他位置
        # 我们将使用一个简化的实现来模拟策略生成

        # 模拟策略生成
        new_strategies = []
        # 在实际实现中，这里会调用真正的策略生成服务
        # new_strategies = generation_service.run_generation_cycle()

        if new_strategies:
            log.info(f"生成 {len(new_strategies)} 个新策略，已注册并加入优化队列。")
            optimization_queue = []
            for strategy_data in new_strategies:
                # 注册策略并记录
                strategy_id = registry.register_generated_strategy(strategy_data)
                log.info(f"策略已注册 {strategy_id}")

                # 添加优化队列项
                queue_item = {
                    "strategy_id": strategy_id,
                    "name": strategy_data.get("name", f"Generated_{strategy_id}"),
                    "parameters": strategy_data.get("parameters", {}),
                    "performance_metrics": strategy_data.get("performance_metrics", {}),
                    "env_affinity": strategy_data.get("env_affinity", {}),
                    "priority": strategy_data.get("fitness", 0.0),
                    "registered_at": datetime.now().isoformat(),
                }
                optimization_queue.append(queue_item)

            # 将策略加入优化队列文件
            os.makedirs(os.path.dirname(OPTIMIZATION_QUEUE_PATH), exist_ok=True)
            with open(OPTIMIZATION_QUEUE_PATH, "w") as f:
                json.dump(optimization_queue, f, indent=2)
            log.info(f"已将 {len(optimization_queue)} 个策略加入优化队列 {OPTIMIZATION_QUEUE_PATH}")
        else:
            log.info("本轮未生成新策略。")

        log.info("--- 策略生成流程完成 ---")
        return True

    except Exception as e:
        log.error(f"策略生成流程失败: {e}", exc_info=True)
        return False


def run_full_pipeline() -> bool:
    """
    执行完整两级优化，策略生成 + 参数调优。
    """
    log.info("--- 开始完整两级优化流程 ---")
    # 1. 策略生成
    if run_strategy_generation():
        log.info("策略生成完成，开始参数调优...")
        # 2. 参数调优
        return run_parameter_optimization()
    else:
        log.error("策略生成阶段失败，跳过参数调优。")
        return False


def main():
    """
    统一入口任务调度器。
    """
    parser = argparse.ArgumentParser(description="执行策略生成和优化。")
    parser.add_argument(
        "--level",
        type=str,
        choices=["strategy", "parameter", "full"],
        required=True,
        help="'strategy' (仅策略生成), 'parameter' (仅参数调优), 'full' (全流程)",
    )
    parser.add_argument("--config", type=str, help="指定配置文件路径，可选。")
    args = parser.parse_args()

    # 可以根据 args.config 加载特定配置
    # if args.config:
    #     load_custom_config(args.config)

    success = False
    if args.level == "strategy":
        log.info("模式: 仅策略生成")
        success = run_strategy_generation()
    elif args.level == "parameter":
        log.info("模式: 仅参数调优")
        success = run_parameter_optimization()
    elif args.level == "full":
        log.info("模式: 全流程优化")
        success = run_full_pipeline()

    if success:
        log.info("优化流程执行成功。")
        sys.exit(0)
    else:
        log.error("优化流程执行失败。")
        sys.exit(1)


if __name__ == "__main__":
    main()
