#!/usr/bin/env python3
"""检查任务详情"""

import sys
from typing import Any

sys.path.insert(0, "/app")

from zservices.jobs.task_queue_manager import get_task_queue_manager

tm: Any = get_task_queue_manager()

# 查询最近完成的任务
task = tm.get_task("68f50cad59ace14646da0cd3")
if task:
    print("任务详情:")
    print(f"  状态: {task['status']}")
    print(f"  进度: {task.get('progress', 0)}%")
    print(f"  当前步骤: {task.get('current_step', '未知')}")
    print(f"  创建时间: {task['created_at']}")
    print(f"  开始时间: {task.get('started_at', '未设置')}")
    print(f"  完成时间: {task.get('completed_at', '未设置')}")
    print(f"  错误信息: {task.get('error', '无')}")
    print(f"  元数据: {task.get('metadata', {})}")
else:
    print("未找到任务")

tm.close()
