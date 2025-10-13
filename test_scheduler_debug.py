#!/usr/bin/env python3
"""优化任务调度器调试脚本"""

import sys
import traceback
from datetime import datetime

# 添加项目路径
sys.path.append(".")

def debug_scheduler():
    """调试优化任务调度器"""
    print("=== 优化任务调度器调试 ===")
    print(f"调试时间: {datetime.now()}")

    try:
        # 导入必要的模块
        print("1. 导入模块...")
        from zservices.jobs.optimization_scheduler import OptimizationScheduler
        print("   ✅ OptimizationScheduler 导入成功")

        # 创建调度器实例
        print("2. 创建调度器实例...")
        scheduler = OptimizationScheduler()
        print("   ✅ 调度器实例创建成功")

        # 测试基本属性
        print("3. 测试基本属性...")
        print(f"   - 配置管理器: {type(scheduler.config_manager)}")
        print(f"   - 调度器配置: {type(scheduler.scheduler_config)}")
        print(f"   - AI框架: {type(scheduler.ai_framework)}")
        print(f"   - 任务字典: {type(scheduler.tasks)}, 大小: {len(scheduler.tasks)}")
        print(f"   - 任务队列: {type(scheduler.task_queue)}, 大小: {len(scheduler.task_queue)}")
        print(
            f"   - 运行中任务: {type(scheduler.running_tasks)}, "
            f"大小: {len(scheduler.running_tasks)}",
        )
        print(
            f"   - 已完成任务: {type(scheduler.completed_tasks)}, "
            f"大小: {len(scheduler.completed_tasks)}",
        )

        # 测试配置内容
        print("4. 测试配置内容...")
        config_keys = (
            list(scheduler.scheduler_config.keys())
            if hasattr(scheduler.scheduler_config, "keys")
            else "N/A"
        )
        print(f"   - 配置键: {config_keys}")

        # 关闭调度器
        print("5. 关闭调度器...")
        scheduler.shutdown()
        print("   ✅ 调度器关闭成功")

        print("\n🎉 调度器调试完成，所有基本功能正常")
        return True

    except Exception as e:
        print(f"\n❌ 调度器调试失败: {e}")
        print("\n详细错误信息:")
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = debug_scheduler()
    sys.exit(0 if success else 1)
