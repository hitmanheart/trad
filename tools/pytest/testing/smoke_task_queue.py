#!/usr/bin/env python3
"""
文件路径：scripts/testing/smoke_task_queue.py
文件名：smoke_task_queue.py
主要职责：手工冒烟验证 MongoDB 任务队列的创建、查询、状态更新与最近任务列表。
"""

import sys

sys.path.insert(0, "/app")

from zservices.jobs.task_queue_manager import get_task_queue_manager


def test_task_queue():
    """测试任务队列基本功能"""
    print("=" * 60)
    print("测试MongoDB任务队列")
    print("=" * 60)

    task_manager = get_task_queue_manager()

    # 1. 创建测试任务
    print("\n1. 创建测试任务...")
    task_id = task_manager.create_task(
        task_type="data_download",
        metadata={"test": True, "total_gaps": 100}
    )
    print(f"✅ 任务已创建: {task_id}")

    # 2. 查询待处理任务
    print("\n2. 查询待处理任务...")
    pending_task = task_manager.get_pending_task()
    if pending_task:
        print(f"✅ 发现待处理任务: {pending_task['_id']}")
        print(f"   状态: {pending_task['status']}")
        print(f"   元数据: {pending_task['metadata']}")
    else:
        print("❌ 没有待处理任务")

    # 3. 更新任务状态
    print("\n3. 更新任务状态为running...")
    success = task_manager.update_task_status(
        task_id=task_id,
        status="running",
        progress=50,
        current_step="正在下载数据..."
    )
    print(f"{'✅' if success else '❌'} 更新状态: {success}")

    # 4. 获取任务详情
    print("\n4. 获取任务详情...")
    task = task_manager.get_task(task_id)
    if task:
        print("✅ 任务详情:")
        print(f"   ID: {task['_id']}")
        print(f"   状态: {task['status']}")
        print(f"   进度: {task['progress']}%")
        print(f"   当前步骤: {task['current_step']}")

    # 5. 完成任务
    print("\n5. 标记任务为完成...")
    success = task_manager.update_task_status(
        task_id=task_id,
        status="completed"
    )
    print(f"{'✅' if success else '❌'} 任务完成: {success}")

    # 6. 获取最近任务列表
    print("\n6. 获取最近任务列表...")
    recent_tasks = task_manager.get_recent_tasks(limit=3)
    print(f"✅ 最近 {len(recent_tasks)} 个任务:")
    for i, t in enumerate(recent_tasks, 1):
        print(f"   {i}. {t['_id'][:8]}... - {t['status']} - {t.get('metadata', {})}")

    print("\n" + "=" * 60)
    print("✅ 任务队列测试完成！")
    print("=" * 60)

    # 清理
    task_manager.close()

if __name__ == "__main__":
    test_task_queue()
