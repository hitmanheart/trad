#!/usr/bin/env python3
"""
统一的数据下载触发脚本
与数据管理页面按钮保持一致的行为逻辑
"""

import argparse  # 新增：命令行参数解析
import sys
import time

from datetime import datetime, timedelta

sys.path.insert(0, "/app")


def trigger_unified_download():
"""统一触发数据下载，与页面按钮保持一致"""
    pass
    try:
from ui.utils.data_status_checker import DataStatusChecker

        print("=== 统一数据下载触发器 ===")

        # 统一装配：获得唯一的 system_status / task_manager / incremental_update_service
        # 启动任务线程池

        # 检查数据状态（与页面按钮一致）
print("当前数据状态:")
print(f"  最新日期: {data_status.get('latest_date', '无')}")
print(f"  消息: {data_status['message']}")

        # 智能决策：根据数据状态选择全量或增量
        if not data_status["has_data"] or "数据不完整" in data_status["message"]:
            # 首次或数据不完整 → 全量3年数据
print("📊 决策：触发全量3年数据加载")
return trigger_full_load_async(config_manager, task_manager)
        elif "数据滞后" in data_status["message"]:
            # 已有数据但不新 → 增量更新
print("📈 决策：触发增量更新")
return trigger_incremental_update_async(config_manager, task_manager, data_status)
        else:
            # 数据已最新
print("✅ 数据已是最新，无需更新")
return True

            except Exception as e:
print(f"❌ 统一触发失败: {e}")
import traceback

traceback.print_exc()
return False


                def trigger_full_load_async(config_manager, task_manager):
"""异步全量加载（与页面按钮一致）"""
                    try:
from trad_data.loader.data_source_manager import DataSourceManager
from trad_data.stock_pool_manager import StockPoolManager

                        # 使用单例 DataSourceManager，确保与全局一致

print("❌ 无法获取股票列表")
return False

"batch_data_loading",

print(f"✅ 已启动全量异步任务: {len(symbols)}只股票，{start_date}到{today}")
return True

                            except Exception as e:
print(f"❌ 全量加载失败: {e}")
return False


                                def trigger_incremental_update_async(config_manager, task_manager, data_status):
"""异步增量更新（与页面按钮一致）"""
                                    try:
from datetime import datetime

from trad_data.loader.data_loader import DataLoader
from trad_data.loader.data_source_manager import DataSourceManager
from trad_data.stock_pool_manager import StockPoolManager

                                        # 确定开始日期
                                        if data_status["latest_date"]:
print("✅ 数据已是最新")
return True

                                                # 使用单例 DataSourceManager，确保与全局一致

                                                # 使用StockPoolManager（与页面一致）
                                                # 创建 DataLoader 并完成双向注入，避免 _data_loader 未初始化
dsm.set_data_loader(data_loader)
spm.set_data_loader(data_loader)

                                                if all_stocks.empty:
print("❌ 无法获取股票列表")
return False


                                                    # 使用TaskManager异步执行（与页面一致）
task_manager.add_task(
"batch_data_loading",
)

print(f"✅ 已启动增量异步任务: {len(symbols)}只股票，{start_date}到{today}")
return True

                                                    except Exception as e:
print(f"❌ 增量更新失败: {e}")
return False


                                                        def check_task_status():
"""检查任务状态"""
                                                            try:
from core.system_status import SystemStatus

                                                                print("\n=== 任务状态 ===")
print(f"状态: {status.get('status')}")
print(f"进度: {status.get('progress', 0):.1f}%")
print(f"总股票数: {status.get('total_stocks', 0)}")
print(f"已完成: {status.get('completed_stocks', 0)}")
print(f"当前股票: {status.get('current_stock', 'N/A')}")

return status

                                                                except Exception as e:
print(f"❌ 检查状态失败: {e}")
return {}


                                                                    def _decide_plan_only():
"""仅规划模式：计算将采取的动作，但不真正触发任务
返回 dict: {action: full|incremental|noop, details: {...}}
"""
from ui.utils.data_status_checker import DataStatusChecker


                                                                        print("=== 统一数据下载（计划预估） ===")
print("当前数据状态:")
print(f"  是否有数据: {data_status['has_data']}")
print(f"  最新日期: {data_status.get('latest_date', '无')}")
print(f"  消息: {data_status['message']}")

                                                                        if not data_status["has_data"] or "数据不完整" in data_status["message"]:
print("📊 计划：将触发全量3年数据加载（dry-run，不会真正执行）")
return {"action": "full", "details": {"years": 3}}
                                                                        elif "数据滞后" in data_status["message"]:
print("📈 计划：将触发增量更新（dry-run，不会真正执行）")
return {"action": "incremental", "details": {"from_latest": True}}
                                                                        else:
print("✅ 计划：数据已是最新，无需更新（dry-run）")
return {"action": "noop", "details": {}}


                                                                            def main():
"""主函数"""
                                                                                # 新增：轻量 CLI 入口，确保 --help 与 --dry-run 不触发真实下载

                                                                                    # 仅输出将要执行的计划，不进行任务装配与启动
_decide_plan_only()
return

print("🚀 启动统一数据下载...")

                                                                                    # 触发下载

print("\n⏳ 等待任务启动...")
time.sleep(5)

                                                                                        # 检查状态
check_task_status()

print("\n💡 提示：")
print("  - 使用数据管理页面查看实时进度")
print("  - 任务在后台异步执行，不会阻塞终端")
print("  - 支持断点续传和智能重试")
                                                                                    else:
print("❌ 下载触发失败")


                                                                                        if __name__ == "__main__":
main()
