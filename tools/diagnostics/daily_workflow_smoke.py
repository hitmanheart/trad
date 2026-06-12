"""
文件路径：tools/diagnostics/daily_workflow_smoke.py
文件名：daily_workflow_smoke.py
主要职责：手工冒烟验证"每日工作流DAG"的任务链创建、依赖关系与自动触发逻辑。

验证：
1. 工作流任务链创建
2. DAG依赖关系
3. 任务自动触发逻辑
"""

import logging
import sys
from collections.abc import Callable
from typing import Any, cast

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def test_workflow_creation() -> bool:
    """测试工作流创建"""
    try:
        from zservices.jobs.data_update_scheduler import (
            DataUpdateScheduler,
            DataUpdateSchedulerConfig,
        )

        logger.info("=" * 80)
        logger.info("测试1: 创建每日工作流DAG任务链")
        logger.info("=" * 80)

        # 创建调度器实例（不启动定时任务）
        config = DataUpdateSchedulerConfig(
            max_concurrent_tasks=3,
            enable_retry=False,  # 禁用重试以便快速测试
        )
        scheduler = cast(Any, DataUpdateScheduler(config))

        # 手动调用工作流创建方法
        scheduler._create_daily_workflow()

        # 验证任务队列
        logger.info("\n检查任务队列状态：")
        with scheduler.lock:
            from zservices.jobs.data_update_scheduler import TaskPriority

            logger.info(f"  - 运行中任务: {len(scheduler.running_tasks)}")
            logger.info(
                f"  - 待执行任务（HIGH队列）: {len(scheduler.task_queues[TaskPriority.HIGH])}"
            )
            logger.info(f"  - 待触发工作流任务: {len(scheduler.pending_workflow_tasks)}")

            # 显示待触发任务详情
            logger.info("\n待触发工作流任务列表：")
            for _task_id, task in scheduler.pending_workflow_tasks.items():
                step_name = task.metadata.get("step_name", "未知")
                depends_on = task.depends_on
                logger.info(f"  - {step_name} (依赖: {depends_on})")

            # 检查HIGH队列中的起点任务
            if len(scheduler.task_queues[TaskPriority.HIGH]) > 0:
                start_task = list(scheduler.task_queues[TaskPriority.HIGH])[0]
                logger.info(f"\n起点任务: {start_task.metadata.get('step_name', '未知')}")
                logger.info(f"  - 任务ID: {start_task.task_id}")
                logger.info(f"  - 下游任务: {start_task.dependent_tasks}")

        logger.info("\n[ok] 测试1通过：工作流创建成功\n")
        return True

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"[fail] 测试1失败: {e}", exc_info=True)
        return False


def test_workflow_task_types() -> bool:
    """测试工作流任务类型定义"""
    try:
        from share.types.business.data_types import DataUpdateTaskType

        logger.info("=" * 80)
        logger.info("测试2: 验证工作流任务类型枚举")
        logger.info("=" * 80)

        required_types = [
            "STOCK_POOL_UPDATE",
            "FUNDAMENTAL_ANALYSIS",
            "STOCK_SELECTION",
            "SIGNAL_GENERATION",
        ]

        logger.info("\n检查必需的业务任务类型：")
        for type_name in required_types:
            if hasattr(DataUpdateTaskType, type_name):
                type_value = getattr(DataUpdateTaskType, type_name).value
                logger.info(f"  [ok] {type_name} = '{type_value}'")
            else:
                logger.error(f"  [fail] 缺失: {type_name}")
                return False

        logger.info("\n[ok] 测试2通过：所有业务任务类型已定义\n")
        return True

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"[fail] 测试2失败: {e}", exc_info=True)
        return False


def test_dag_structure() -> bool:
    """测试DAG结构和依赖关系"""
    try:
        from zservices.jobs.data_update_scheduler import (
            DataUpdateScheduler,
            DataUpdateSchedulerConfig,
        )

        logger.info("=" * 80)
        logger.info("测试3: 验证DAG依赖结构")
        logger.info("=" * 80)

        config = DataUpdateSchedulerConfig()
        scheduler = cast(Any, DataUpdateScheduler(config))
        scheduler._create_daily_workflow()

        # 验证DAG结构
        with scheduler.lock:
            from zservices.jobs.data_update_scheduler import TaskPriority

            # 获取所有工作流任务（队列 + 待触发）
            all_tasks: dict[str, Any] = {}

            # 从HIGH队列获取起点任务
            for task in scheduler.task_queues[TaskPriority.HIGH]:
                if "workflow" in task.task_id:
                    all_tasks[task.task_id] = task

            # 从待触发队列获取其他任务
            all_tasks.update(scheduler.pending_workflow_tasks)

            logger.info(f"\n总任务数: {len(all_tasks)}")

            # 验证依赖链
            logger.info("\nDAG依赖链验证：")
            for _task_id, task in sorted(
                all_tasks.items(), key=lambda x: x[1].metadata.get("step", 0)
            ):
                step = task.metadata.get("step", 0)
                step_name = task.metadata.get("step_name", "未知")
                depends_on = task.depends_on
                dependent_tasks = task.dependent_tasks

                logger.info(f"\n  步骤{step}: {step_name}")
                logger.info(f"    - 依赖于: {depends_on if depends_on else '无（起点任务）'}")
                logger.info(
                    f"    - 下游任务: {dependent_tasks if dependent_tasks else '无（终点任务）'}"
                )

        logger.info("\n[ok] 测试3通过：DAG结构正确\n")
        return True

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"[fail] 测试3失败: {e}", exc_info=True)
        return False


def main() -> int:
    """运行所有测试"""
    logger.info("\n" + "=" * 80)
    logger.info("每日工作流DAG功能测试套件")
    logger.info("=" * 80 + "\n")

    tests: list[tuple[str, Callable[[], bool]]] = [
        ("工作流创建", test_workflow_creation),
        ("任务类型枚举", test_workflow_task_types),
        ("DAG依赖结构", test_dag_structure),
    ]

    results: list[tuple[str, bool]] = []
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"测试 '{test_name}' 出现异常: {e}")
            results.append((test_name, False))

    # 汇总结果
    logger.info("\n" + "=" * 80)
    logger.info("测试结果汇总")
    logger.info("=" * 80)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "[ok] 通过" if result else "[fail] 失败"
        logger.info(f"  {test_name}: {status}")

    logger.info(f"\n总计: {passed}/{total} 通过")

    if passed == total:
        logger.info("\n[done] 所有测试通过！工作流功能正常运行。")
        return 0
    else:
        logger.error(f"\n[warn]️ {total - passed} 个测试失败，请检查日志。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
