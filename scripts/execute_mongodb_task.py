#!/usr/bin/env python3
"""手动执行MongoDB中的待处理任务"""

import sys

sys.path.insert(0, "/app")

from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig
from zservices.jobs.task_queue_manager import get_task_queue_manager


def execute_pending_tasks():
    """执行所有待处理的任务"""
    print("=" * 70)
    print("开始执行MongoDB中的待处理任务")
    print("=" * 70)

    # 获取任务管理器
    task_manager = get_task_queue_manager()

    # 获取待处理任务
    pending_task = task_manager.get_pending_task()

    if not pending_task:
        print("\n❌ 没有待处理的任务")
        return

    print(f"\n✅ 发现待处理任务: {pending_task['_id']}")
    print(f"   元数据: {pending_task['metadata']}")

    # 创建调度器配置
    config = DataUpdateSchedulerConfig(
        max_concurrent_tasks=1,
        queue_check_interval=1,
        enable_retry=False,  # 手动执行不重试
    )

    # 创建调度器实例
    scheduler = DataUpdateScheduler(config)

    print("\n🚀 开始执行任务...")

    # 手动调用处理队列方法（会检查MongoDB任务）
    scheduler._process_queues()

    # 等待任务完成
    import time

    max_wait = 300  # 最多等待5分钟

    for i in range(max_wait):
        time.sleep(1)

        # 检查任务状态
        task = task_manager.get_task(pending_task["_id"])
        if task:
            status = task["status"]
            progress = task.get("progress", 0)
            current_step = task.get("current_step", "")

            if status == "running":
                print(
                    f"\r⏳ 任务执行中: {progress}% - {current_step}".ljust(100), end="", flush=True
                )
            elif status == "completed":
                print("\n\n✅ 任务执行完成！")
                print(f"   耗时: {i} 秒")
                break
            elif status == "failed":
                error = task.get("error", "未知错误")
                print(f"\n\n❌ 任务执行失败: {error}")
                break
    else:
        print(f"\n\n⏰ 任务执行超时（超过{max_wait}秒）")

    # 停止调度器
    scheduler.stop_scheduler()

    print("\n" + "=" * 70)
    print("任务执行结束")
    print("=" * 70)


if __name__ == "__main__":
    execute_pending_tasks()
