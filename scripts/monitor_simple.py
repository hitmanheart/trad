#!/usr/bin/env python3
"""
文件路径：scripts/ops/monitor_simple.py
文件名：monitor_simple.py
主要职责：从 MongoDB 任务队列读取运行中任务，循环输出下载/任务进度信息（运维/排障用）。
"""
import sys
import time
import re
from datetime import datetime
sys.path.insert(0, "/app")

from zservices.jobs.task_queue_manager import get_task_queue_manager

def monitor_download():
    """监控下载进度"""
    tm = get_task_queue_manager()

    print("=" * 80)
    print("📊 开始监控下载进度 (每10秒更新一次)")
    print("=" * 80)
    print()

    iteration = 0

    while True:
        iteration += 1
        current_time = datetime.now().strftime("%H:%M:%S")

        # 获取任务状态
        running_tasks = tm.get_running_tasks()

        if not running_tasks:
            print(f"\n[{current_time}] ✅ 所有任务已完成或无运行中任务")
            break

        task = running_tasks[0]
        task_id = str(task['_id'])[:8]

        print(f"\n{'=' * 80}")
        print(f"📈 进度报告 #{iteration} - {current_time}")
        print(f"{'=' * 80}")
        print(f"  任务ID: {task_id}")
        print(f"  MongoDB状态: {task.get('status', 'unknown')}")
        print(f"  当前步骤: {task.get('current_step', '未知')}")
        print(f"  创建时间: {task.get('created_at')}")
        print(f"{'=' * 80}")

        # 等待10秒
        time.sleep(10)

    tm.close()
    print("\n✅ 监控结束")

if __name__ == "__main__":
    try:
        monitor_download()
    except KeyboardInterrupt:
        print("\n\n⚠️  监控已停止（用户中断）")
    except Exception as e:
        print(f"\n\n❌ 监控失败: {e}")
        import traceback
        traceback.print_exc()
