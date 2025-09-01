#!/usr/bin/env python3
"""
统一的数据下载触发脚本
与数据管理页面按钮保持一致的行为逻辑
"""

import sys
import time

from datetime import datetime, timedelta

sys.path.insert(0, "/app")


def trigger_unified_download():
    """统一触发数据下载，与页面按钮保持一致"""
    try:
        from config.config_manager import ConfigManager
        from core.data.data_update_service import DataUpdateService
        from core.system_status import SystemStatus
        from tasks.task_manager import get_task_manager
        from trad_data.data_cache import DataCache
        from trad_data.loader.data_source_manager import DataSourceManager
        from ui.utils.data_status_checker import DataStatusChecker

        print("=== 统一数据下载触发器 ===")

        # 初始化组件（与 app.py 保持一致的初始化顺序）
        config_manager = ConfigManager()
        config = config_manager.get_config()

        # 使用配置初始化所有依赖项
        data_source_manager = DataSourceManager(config_manager=config_manager)
        data_cache = DataCache(config=config)
        system_status = SystemStatus()

        # 创建 DataUpdateService 实例
        incremental_update_service = DataUpdateService(
            config_manager=config_manager,
            data_source_manager=data_source_manager,
            data_cache=data_cache,
            system_status=system_status,
        )

        # 初始化TaskManager并注入DataUpdateService
        task_manager = get_task_manager(incremental_update_service=incremental_update_service)
        task_manager.start()

        # 检查数据状态（与页面按钮一致）
        checker = DataStatusChecker()
        data_status = checker.check_data_status()

        print("当前数据状态:")
        print(f"  是否有数据: {data_status['has_data']}")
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
        from trad_data.loader.data_loader import DataLoader
        from trad_data.loader.data_source_manager import DataSourceManager
        from trad_data.stock_pool_manager import StockPoolManager

        # 使用单例 DataSourceManager，确保与全局一致
        dsm = DataSourceManager.get_instance(config_manager)

        # 使用StockPoolManager（与页面一致）
        spm = StockPoolManager(config_manager)
        # 创建 DataLoader 并完成双向注入，避免 _data_loader 未初始化
        data_loader = DataLoader(config_manager=config_manager, data_source_manager=dsm)
        dsm.set_data_loader(data_loader)
        spm.set_data_loader(data_loader)

        all_stocks = spm.get_all_stocks()
        if all_stocks.empty:
            print("❌ 无法获取股票列表")
            return False

        symbols = all_stocks["ts_code"].tolist()
        today = datetime.now().date()
        start_date = today - timedelta(days=365 * 3)

        # 使用TaskManager异步执行（与页面一致）
        task_manager.add_task(
            "batch_data_loading",
            symbols=symbols,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=today.strftime("%Y-%m-%d"),
        )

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
            start_date = datetime.strptime(data_status["latest_date"], "%Y-%m-%d").date() + timedelta(days=1)
        else:
            start_date = datetime.now().date() - timedelta(days=30)

        today = datetime.now().date()
        if start_date > today:
            print("✅ 数据已是最新")
            return True

        # 使用单例 DataSourceManager，确保与全局一致
        dsm = DataSourceManager.get_instance(config_manager)

        # 使用StockPoolManager（与页面一致）
        spm = StockPoolManager(config_manager)
        # 创建 DataLoader 并完成双向注入，避免 _data_loader 未初始化
        data_loader = DataLoader(config_manager=config_manager, data_source_manager=dsm)
        dsm.set_data_loader(data_loader)
        spm.set_data_loader(data_loader)

        all_stocks = spm.get_all_stocks()
        if all_stocks.empty:
            print("❌ 无法获取股票列表")
            return False

        symbols = all_stocks["ts_code"].tolist()

        # 使用TaskManager异步执行（与页面一致）
        task_manager.add_task(
            "batch_data_loading",
            symbols=symbols,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=today.strftime("%Y-%m-%d"),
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

        system_status = SystemStatus()
        status = system_status.get_data_loading_status()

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


def main():
    """主函数"""
    print("🚀 启动统一数据下载...")

    # 触发下载
    success = trigger_unified_download()

    if success:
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
