#!/usr/bin/env python3
"""实时监控下载进度"""
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, "/app")

from zservices.jobs.task_queue_manager import get_task_queue_manager


def get_latest_progress_from_logs():
    """从日志中提取最新进度"""
    import subprocess
    try:
        result = subprocess.run(
            ["docker-compose", "logs", "--tail=50", "app"],
            capture_output=True,
            text=True,
            cwd="/app"
        )

        # 查找进度信息: Progress: 1110/5260 (21.1%)
        progress_lines = re.findall(
            r'Progress: (\d+)/(\d+) \((\d+\.\d+)%\)',
            result.stdout
        )

        if progress_lines:
            current, total, percent = progress_lines[-1]
            return int(current), int(total), float(percent)

        return None, None, None
    except Exception as e:
        print(f"获取日志失败: {e}")
        return None, None, None

def monitor_download():
    """监控下载进度"""
    tm = get_task_queue_manager()

    print("=" * 80)
    print("📊 开始监控下载进度 (每10秒更新一次)")
    print("=" * 80)
    print()

    iteration = 0
    last_progress = 0

    while True:
        iteration += 1
        current_time = datetime.now().strftime("%H:%M:%S")

        # 1. 获取任务状态
        running_tasks = tm.get_running_tasks()

        if not running_tasks:
            print(f"\n[{current_time}] ✅ 所有任务已完成或无运行中任务")
            break

        task = running_tasks[0]
        task_id = str(task['_id'])[:8]

        # 2. 从日志获取实际进度
        current, total, percent = get_latest_progress_from_logs()

        # 3. 计算速度
        progress_delta = 0
        if current and last_progress:
            progress_delta = current - last_progress

        speed = progress_delta  # 每10秒下载的股票数

        print(f"\n{'=' * 80}")
        print(f"📈 进度报告 #{iteration} - {current_time}")
        print(f"{'=' * 80}")
        print(f"  任务ID: {task_id}")
        print(f"  MongoDB状态: {task.get('status', 'unknown')}")
        print(f"  MongoDB进度: {task.get('progress', 0)}%")
        print(f"  当前步骤: {task.get('current_step', '未知')}")
        print()

        if current and total:
            print(f"  ✅ 实际进度: {current}/{total} ({percent:.1f}%)")
            print(f"  📊 已完成: {current} 只股票")
            print(f"  📦 剩余: {total - current} 只股票")

            if speed > 0:
                print(f"  ⚡ 速度: {speed} 只/10秒")
                remaining_minutes = (total - current) / speed * 10 / 60
                print(f"  ⏱️  预计剩余: {remaining_minutes:.1f} 分钟")

            last_progress = current
        else:
            print("  ⚠️  无法获取实际进度（可能正在切换数据类型）")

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
