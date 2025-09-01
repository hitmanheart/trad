#!/usr/bin/env python3
"""
测试脚本：验证UI状态同步
"""

import time

from datetime import datetime, timedelta

from config.config_manager import ConfigManager
from core.data.data_update_service import DataUpdateService
from core.system_status import SystemStatus, TaskManager
from trad_data.data_cache import DataCache
from trad_data.loader.data_source_manager import DataSourceManager


def test_ui_sync():
    """测试UI状态同步"""
    print("=== 测试UI状态同步 ===")

    # 初始化组件
    config_manager = ConfigManager()
    config = config_manager.get_config()

    data_source_manager = DataSourceManager(config_manager=config_manager)
    data_cache = DataCache(config=config)
    system_status = SystemStatus()

    # 创建DataUpdateService
    service = DataUpdateService(
        config_manager=config_manager,
        data_source_manager=data_source_manager,
        data_cache=data_cache,
        system_status=system_status,
    )

    # 创建TaskManager
    task_manager = TaskManager(system_status=system_status, incremental_update_service=service)

    print("组件初始化完成")

    # 检查初始状态
    print("\n=== 初始状态 ===")
    initial_status = system_status.get_data_loading_status()
    print(f"初始数据加载状态: {initial_status['status']}")
    print(f"初始进度: {initial_status['progress']}%")

    # 模拟触发批量数据加载
    print("\n=== 触发批量数据加载 ===")
    stocks = data_source_manager.get_stock_pool()
    print(f"股票池大小: {len(stocks)}")

    # 使用TaskManager触发任务
    today = datetime.now().date()
    start_date = today - timedelta(days=30)  # 只测试30天数据

    # 选择少量股票测试（前10只）
    test_stocks = stocks[:10]
    print(f"测试股票: {test_stocks}")

    # 添加任务
    task_manager.add_task(
        "batch_data_loading",
        symbols=test_stocks,
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=today.strftime("%Y-%m-%d"),
    )

    print("已添加批量数据加载任务")

    # 等待并检查状态
    print("\n=== 等待状态更新 ===")
    for i in range(5):
        time.sleep(2)
        status = system_status.get_data_loading_status()
        print(
            f"状态 {i + 1}: {status['status']}, 进度: {status['progress']}%, "
            f"总股票: {status['total_stocks']}, 已完成: {status['completed_stocks']}"
        )

    print("\n=== 测试完成 ===")


if __name__ == "__main__":
    test_ui_sync()
