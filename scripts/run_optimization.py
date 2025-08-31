import argparse
import json
import logging
import os
import sys

from datetime import datetime

# 将项目根目录添加到 Python 模块搜索路径，以便导入核心模块
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from autogen.autogen_service import AutogenService
from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.evaluation.optimization_loop import OptimizationLoop
from strategies.strategy_registry import StrategyRegistry

# 配置日志记录
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [%(levelname)s] - %(name)s - %(message)s",
    stream=sys.stdout,
)


def run_parameter_optimization():
    """
    运行二级火箭：参数优化
    对已发现的策略结构进行精细化参数调优
    """
    log = logging.getLogger(__name__)
    log.info("启动二级火箭：参数优化流程...")

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    log_dir = os.path.join(project_root, "logs", "audit")
    rules_path = os.path.join(project_root, "config", "adjustment_rules.json")
    queue_path = os.path.join(project_root, "trad_data", "cache", "optimization_queue.json")

    # 检查必要路径
    if not os.path.exists(log_dir):
        log.error(f"审计日志目录不存在: {log_dir}")
        return False
    if not os.path.exists(rules_path):
        log.error(f"参数调整规则文件不存在: {rules_path}")
        return False

    try:
        # 检查是否有待优化策略
        pending_strategies = []
        if os.path.exists(queue_path):
            with open(queue_path) as f:
                pending_strategies = json.load(f)
            log.info(f"发现 {len(pending_strategies)} 个待优化策略")
        else:
            log.info("没有待优化的策略，执行常规参数优化")

        # 初始化组件并运行优化
        feedback_analyzer = FeedbackAnalyzer(log_dir=log_dir)
        parameter_adjuster = DynamicParameterAdjuster(rules_path)

        # 如果有待优化策略，先处理这些策略
        if pending_strategies:
            for strategy_info in pending_strategies:
                log.info(f"正在优化策略: {strategy_info.get('strategy_id', 'unknown')}")
                # 这里可以扩展为针对特定策略的优化

            # 处理完成后清空队列
            os.remove(queue_path)
            log.info("策略优化队列处理完成")

        # 运行常规优化循环
        optimization_loop = OptimizationLoop(feedback_analyzer=feedback_analyzer, parameter_adjuster=parameter_adjuster)
        optimization_loop.run_cycle()
        log.info("参数优化流程完成")
        return True

    except Exception as e:
        log.error(f"参数优化流程失败: {e}", exc_info=True)
        return False


def run_strategy_generation():
    """
    运行一级火箭：策略生成
    在广阔空间中探索发现新的策略结构
    """
    log = logging.getLogger(__name__)
    log.info("启动一级火箭：策略生成流程...")

    try:
        # 初始化策略注册表和服务
        registry = StrategyRegistry()
        autogen_service = AutogenService()

        # 运行策略发现
        new_strategies = autogen_service.discover_strategies()

        if new_strategies:
            log.info(f"发现 {len(new_strategies)} 个新策略")

            # 注册到策略注册表并创建优化队列
            optimization_queue = []

            for strategy_data in new_strategies:
                # 注册到策略注册表
                strategy_id = registry.register_generated_strategy(strategy_data)

                # 准备优化队列数据
                queue_item = {
                    "strategy_id": strategy_id,
                    "name": strategy_data.get("name", f"Generated_{strategy_id}"),
                    "parameters": strategy_data.get("parameters", {}),
                    "performance_metrics": strategy_data.get("performance_metrics", {}),
                    "env_affinity": strategy_data.get("env_affinity", {}),
                    "priority": strategy_data.get("fitness", 0.0),  # 基于适应度排序
                    "registered_at": datetime.now().isoformat(),
                }
                optimization_queue.append(queue_item)

                log.info(f"策略已注册: {strategy_id}")

            # 将策略加入优化队列
            queue_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "trad_data",
                "cache",
                "optimization_queue.json",
            )

            with open(queue_path, "w") as f:
                json.dump(optimization_queue, f, indent=2, default=str)

            log.info(f"已将 {len(optimization_queue)} 个策略加入参数优化队列")
        else:
            log.info("本轮未发现新策略")

        return True

    except Exception as e:
        log.error(f"策略生成流程失败: {e}", exc_info=True)
        return False


def run_full_pipeline():
    """
    运行完整两级火箭：策略生成 + 参数优化
    """
    log = logging.getLogger(__name__)
    log.info("启动完整两级火箭流程...")

    # 先运行策略生成
    if run_strategy_generation():
        log.info("策略生成完成，开始参数优化...")
        # 然后运行参数优化
        return run_parameter_optimization()
    else:
        log.error("策略生成阶段失败，跳过参数优化")
        return False


def main():
    """
    统一优化任务调度入口
    支持 --level 参数选择优化模式
    """
    parser = argparse.ArgumentParser(description="统一优化任务调度器")
    parser.add_argument(
        "--level",
        choices=["strategy", "parameter", "full"],
        default="parameter",
        help="优化级别：strategy=策略生成, parameter=参数优化, full=完整流程",
    )
    parser.add_argument("--config", type=str, help="配置文件路径")

    args = parser.parse_args()

    log = logging.getLogger(__name__)
    log.info(f"启动优化流程，级别: {args.level}")

    success = False

    if args.level == "strategy":
        success = run_strategy_generation()
    elif args.level == "parameter":
        success = run_parameter_optimization()
    elif args.level == "full":
        success = run_full_pipeline()

    if success:
        log.info("优化流程执行完毕")
    else:
        log.error("优化流程执行失败")
        sys.exit(1)


if __name__ == "__main__":
    main()
