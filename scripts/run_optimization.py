import argparse
import json
import logging
import os
import sys
from datetime import datetime

# 将项目根目录添加到 Python 模块搜索路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config_utils import get_config
from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from services.strategy_generation_service import StrategyGenerationService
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
    运行二级火箭：参数优化。
    对已发现的策略结构进行精细化参数调优。
    """
    log.info("--- 开始参数优化流程 ---")

    if not os.path.exists(AUDIT_LOG_DIR):
        log.error(f"审计日志目录不存在: {AUDIT_LOG_DIR}")
        return False
    if not os.path.exists(RULES_PATH):
        log.error(f"参数调整规则文件不存在: {RULES_PATH}")
        return False

    try:
        pending_strategies = []
        if os.path.exists(OPTIMIZATION_QUEUE_PATH):
            with open(OPTIMIZATION_QUEUE_PATH) as f:
                pending_strategies = json.load(f)
            log.info(f"从队列中加载了 {len(pending_strategies)} 个待优化策略。")
        else:
            log.info("没有待优化的策略队列，执行常规参数优化。")

        # 初始化优化器
        adjuster = DynamicParameterAdjuster(rules_path=RULES_PATH, audit_log_dir=AUDIT_LOG_DIR)

        # 如果有待优化策略，可以优先处理
        if pending_strategies:
            log.info("开始处理优先队列中的策略...")
            # 示例：这里可以添加针对性优化逻辑
            # for strategy_info in pending_strategies:
            #     adjuster.optimize_strategy(strategy_info)
            # 清空队列
            os.remove(OPTIMIZATION_QUEUE_PATH)
            log.info("策略优化队列处理完成，文件已删除。")

        # 运行常规优化循环
        log.info("开始常规参数优化循环...")
        adjuster.run_optimization_cycle()
        log.info("--- 参数优化流程完成 ---")
        return True

    except Exception as e:
        log.error(f"参数优化流程失败: {e}", exc_info=True)
        return False


def run_strategy_generation() -> bool:
    """
    运行一级火箭：策略生成。
    在广阔空间中探索发现新的策略结构。
    """
    log.info("--- 开始策略生成流程 ---")
    try:
        registry = StrategyRegistry()
        generation_service = StrategyGenerationService(registry)

        # 运行策略发现
        new_strategies = generation_service.run_generation_cycle()

        if new_strategies:
            log.info(f"发现 {len(new_strategies)} 个新策略，准备注册并加入优化队列。")
            optimization_queue = []
            for strategy_data in new_strategies:
                # 注册到策略注册表
                strategy_id = registry.register_strategy(strategy_data)
                log.info(f"策略已注册: {strategy_id}")

                # 准备优化队列数据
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
            log.info(
                f"已将 {len(optimization_queue)} 个策略加入参数优化队列: {OPTIMIZATION_QUEUE_PATH}"
            )
        else:
            log.info("本轮未发现新策略。")

        log.info("--- 策略生成流程完成 ---")
        return True

    except Exception as e:
        log.error(f"策略生成流程失败: {e}", exc_info=True)
        return False


def run_full_pipeline() -> bool:
    """
    运行完整两级火箭：策略生成 + 参数优化。
    """
    log.info("--- 开始完整两级火箭优化流程 ---")
    # 1. 策略生成
    if run_strategy_generation():
        log.info("策略生成完成，开始参数优化...")
        # 2. 参数优化
        return run_parameter_optimization()
    else:
        log.error("策略生成阶段失败，跳过参数优化。")
        return False


def main():
    """
    统一优化任务调度入口。
    """
    parser = argparse.ArgumentParser(description="运行策略优化框架。")
    parser.add_argument(
        "--level",
        type=str,
        choices=["strategy", "parameter", "full"],
        required=True,
        help="'strategy' (仅策略生成), 'parameter' (仅参数优化), 'full' (全流程)",
    )
    parser.add_argument("--config", type=str, help="自定义配置文件路径（可选）")
    args = parser.parse_args()

    # 这里可以根据 args.config 加载特定配置
    # if args.config:
    #     load_custom_config(args.config)

    success = False
    if args.level == "strategy":
        log.info("执行: 仅策略生成")
        success = run_strategy_generation()
    elif args.level == "parameter":
        log.info("执行: 仅参数优化")
        success = run_parameter_optimization()
    elif args.level == "full":
        log.info("执行: 全流程优化")
        success = run_full_pipeline()

    if success:
        log.info("优化流程执行完毕。")
        sys.exit(0)
    else:
        log.error("优化流程执行失败。")
        sys.exit(1)


if __name__ == "__main__":
    main()
