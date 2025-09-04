#!/usr/bin/env python3
"""
统一的数据下载触发脚本
与数据管理页面按钮保持一致的行为逻辑
"""

import argparse
import sys
import time

from datetime import datetime, timedelta

# 确保项目根目录在 sys.path 中，以便导入自定义模块
sys.path.insert(0, "/app")

from core.config_manager import ConfigManager
from core.system_status import SystemStatus
from core.task_manager import TaskManager
from trad_data.loader.data_loader import DataLoader
from trad_data.loader.data_source_manager import DataSourceManager
from trad_data.stock_pool_manager import StockPoolManager
from ui.utils.data_status_checker import DataStatusChecker


def trigger_full_load_async(config_manager, task_manager):
    """异步全量加载（与页面按钮一致）"""
    try:
        dsm = DataSourceManager()
        spm = StockPoolManager(config_manager)
        data_loader = DataLoader(dsm)
        dsm.set_data_loader(data_loader)
        spm.set_data_loader(data_loader)

        all_stocks = spm.get_stock_pool()
        if all_stocks.empty:
            print("❌ 无法获取股票列表")
            return False

        symbols = all_stocks["code"].tolist()
        today = datetime.now()
        start_date = (today - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
        today = today.strftime("%Y-%m-%d")

        task_manager.add_task(
            "batch_data_loading",
            data_loader.batch_load_stock_data,
            symbols=symbols,
            start_date=start_date,
            end_date=today,
        )
        print(f"✅ 已启动全量异步任务: {len(symbols)}只股票，{start_date}到{today}")
        return True
    except Exception as e:
        print(f"❌ 全量加载失败: {e}")
        return False


def trigger_incremental_update_async(config_manager, task_manager, data_status):
    """异步增量更新（与页面按钮一致）"""
    try:
        latest_date_str = data_status.get("latest_date")
        if not latest_date_str:
            print("❌ 无法确定最新数据日期，请考虑全量更新")
            return False

        latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")
        today = datetime.now()

        if latest_date.date() >= today.date():
            print("✅ 数据已是最新")
            return True

        start_date = (latest_date + timedelta(days=1)).strftime("%Y-%m-%d")
        end_date = today.strftime("%Y-%m-%d")

        dsm = DataSourceManager()
        spm = StockPoolManager(config_manager)
        data_loader = DataLoader(dsm)
        dsm.set_data_loader(data_loader)
        spm.set_data_loader(data_loader)

        all_stocks = spm.get_stock_pool()
        if all_stocks.empty:
            print("❌ 无法获取股票列表")
            return False

        symbols = all_stocks["code"].tolist()
        task_manager.add_task(
            "batch_data_loading",
            data_loader.batch_load_stock_data,
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
        )
        print(f"✅ 已启动增量异步任务: {len(symbols)}只股票，{start_date}到{end_date}")
        return True
    except Exception as e:
        print(f"❌ 增量更新失败: {e}")
        return False


def trigger_unified_download(config_manager, task_manager):
    """统一触发数据下载，与页面按钮保持一致"""
    try:
        print("=== 统一数据下载触发器 ===")
        checker = DataStatusChecker(config_manager)
        data_status = checker.check()

        print("当前数据状态:")
        print(f"  最新日期: {data_status.get('latest_date', '无')}")
        print(f"  消息: {data_status['message']}")

        if not data_status["has_data"] or "数据不完整" in data_status["message"]:
            print("📊 决策：触发全量3年数据加载")
            return trigger_full_load_async(config_manager, task_manager)
        elif "数据滞后" in data_status["message"]:
            print("📈 决策：触发增量更新")
            return trigger_incremental_update_async(config_manager, task_manager, data_status)
        else:
            print("✅ 数据已是最新，无需更新")
            return True
    except Exception as e:
        print(f"❌ 统一触发失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def check_task_status():
    """检查任务状态"""
    try:
        system_status = SystemStatus()
        status = system_status.get_status("data_loading_progress")
        if not status:
            print("未找到正在运行的数据加载任务。")
            return {}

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


def _decide_plan_only(config_manager):
    """仅规划模式：计算将采取的动作，但不真正触发任务"""
    try:
        checker = DataStatusChecker(config_manager)
        data_status = checker.check()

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
    except Exception as e:
        print(f"❌ 计划预估失败: {e}")
        return {"action": "error", "details": {"error": str(e)}}


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="统一数据下载触发器")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅显示将要执行的计划，不实际触发下载任务。",
    )
    args = parser.parse_args()

    config_manager = ConfigManager()

    if args.dry_run:
        _decide_plan_only(config_manager)
        return

    print("🚀 启动统一数据下载...")
    task_manager = TaskManager()
    task_manager.start_worker_pool()

    success = trigger_unified_download(config_manager, task_manager)

    if success:
        print("\n⏳ 等待任务启动...")
        time.sleep(5)
        check_task_status()
        print("\n💡 提示：")
        print("  - 使用数据管理页面查看实时进度")
        print("  - 任务在后台异步执行，不会阻塞终端")
        print("  - 支持断点续传和智能重试")
    else:
        print("❌ 下载触发失败")

    # 在脚本结束前给任务一些时间处理
    # 在实际场景中，任务管理器应该在独立的进程中运行
    time.sleep(2)
    task_manager.stop_worker_pool()
    print("脚本执行完毕。")


if __name__ == "__main__":
    main()
