#!/usr/bin/env python3
"""检查最近的任务"""

import sys
from typing import Any

sys.path.insert(0, "/app")

from pymongo import DESCENDING

from zservices.jobs.task_queue_manager import get_task_queue_manager

tm: Any = get_task_queue_manager()

# 查询最近的所有任务
tasks = list(tm.tasks.find().sort("created_at", DESCENDING).limit(10))

print(f"最近的 {len(tasks)} 个任务:\n")
for idx, task in enumerate(tasks, 1):
    print(f"{idx}. ID: {str(task['_id'])[:8]}")
    print(f"   完整ID: {task['_id']}")
    print(f"   状态: {task['status']}")
    print(f"   进度: {task.get('progress', 0)}%")
    print(f"   当前步骤: {task.get('current_step', '未知')}")
    print(f"   创建时间: {task['created_at']}")
    if task.get("completed_at"):
        print(f"   完成时间: {task['completed_at']}")
        duration = (task["completed_at"] - task["created_at"]).total_seconds()
        print(f"   耗时: {duration:.1f}秒")
    if task.get("error"):
        print(f"   错误: {task['error']}")
    print()

tm.close()
