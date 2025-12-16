#!/usr/bin/env python3
"""僵尸任务清理脚本

自动检测并清理超时的running任务，防止僵尸任务干扰系统。

运行方式：
1. 手动运行：python scripts/cleanup_zombie_tasks.py
2. 定时任务：每小时运行一次
"""

import logging
from datetime import datetime, timedelta

from zservices.jobs.task_queue_manager import get_task_queue_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def cleanup_zombie_tasks(timeout_minutes: int = 120):
    """清理僵尸任务

    Args:
        timeout_minutes: 任务超时时间（分钟），默认2小时
    """
    try:
        task_manager = get_task_queue_manager()

        # 计算超时时间点
        timeout_threshold = datetime.now() - timedelta(minutes=timeout_minutes)

        # 查找超时的running任务
        zombie_tasks = list(
            task_manager.tasks.find({
                "status": "running",
                "started_at": {"$lt": timeout_threshold}
            })
        )

        if not zombie_tasks:
            logger.info("✅ 没有发现僵尸任务")
            return 0

        logger.warning(f"⚠️ 发现 {len(zombie_tasks)} 个僵尸任务（运行超过{timeout_minutes}分钟）")

        cleaned_count = 0
        for task in zombie_tasks:
            task_id = str(task["_id"])
            started_at = task.get("started_at")
            current_step = task.get("current_step", "未知")

            # 计算运行时长
            if isinstance(started_at, datetime):
                running_minutes = (datetime.now() - started_at).total_seconds() / 60
            else:
                running_minutes = 0

            logger.warning(
                f"  清理僵尸任务 {task_id[:8]}: "
                f"运行时长={running_minutes:.1f}分钟, "
                f"当前步骤={current_step}"
            )

            # 更新为failed状态
            task_manager.update_task_status(
                task_id=task_id,
                status="failed",
                error=f"任务超时（运行超过{timeout_minutes}分钟），已自动清理"
            )

            cleaned_count += 1

        logger.info(f"✅ 成功清理 {cleaned_count} 个僵尸任务")
        return cleaned_count

    except Exception as e:
        logger.error(f"❌ 清理僵尸任务失败: {e}", exc_info=True)
        return 0


if __name__ == "__main__":
    print("=" * 80)
    print("🧹 开始清理僵尸任务...")
    print("=" * 80)
    print()

    cleaned = cleanup_zombie_tasks(timeout_minutes=120)

    print()
    print("=" * 80)
    if cleaned > 0:
        print(f"✅ 清理完成！已清理 {cleaned} 个僵尸任务")
    else:
        print("✅ 清理完成！未发现僵尸任务")
    print("=" * 80)
