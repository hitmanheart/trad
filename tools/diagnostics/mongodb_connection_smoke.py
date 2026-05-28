#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/mongodb_connection_smoke.py
文件名：mongodb_connection_smoke.py
主要职责：手工冒烟验证 MongoDB 连接、任务创建与任务查询流程。
"""

import sys
from typing import Any

sys.path.insert(0, "/app")


def test_mongodb_connection() -> bool:
    """测试MongoDB连接"""
    print("=" * 60)
    print("测试MongoDB连接和任务创建")
    print("=" * 60)

    try:
        from zservices.jobs.task_queue_manager import get_task_queue_manager

        print("\n1. 获取TaskQueueManager...")
        task_manager: Any = get_task_queue_manager()
        print(f"✅ TaskQueueManager 已获取: {task_manager}")

        print("\n2. 创建测试任务...")
        task_id = task_manager.create_task(
            task_type="data_download",
            metadata={
                "total_gaps": 42086,
                "estimated_time_minutes": 60.5,
                "estimated_volume_mb": 250,
                "data_types_count": 9,
                "trigger_source": "manual_test",
            },
        )
        print(f"✅ 任务已创建: {task_id}")

        print("\n3. 查询刚创建的任务...")
        task = task_manager.get_task(task_id)
        if task:
            print("✅ 任务详情:")
            print(f"   ID: {task['_id']}")
            print(f"   状态: {task['status']}")
            print(f"   元数据: {task['metadata']}")
        else:
            print(f"❌ 无法获取任务 {task_id}")

        print("\n4. 查询待处理任务...")
        pending_task = task_manager.get_pending_task()
        if pending_task:
            print(f"✅ 发现待处理任务: {pending_task['_id']}")
        else:
            print("❌ 没有待处理任务")

        print("\n" + "=" * 60)
        print("✅ 测试完成！")
        print("=" * 60)

        task_manager.close()
        return True

    except (ImportError, RuntimeError, KeyError, TypeError, ValueError, AttributeError) as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_mongodb_connection()
    sys.exit(0 if success else 1)
