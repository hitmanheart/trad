#!/usr/bin/env python3
"""正确的数据下载触发脚本"""

import json
import sys
import time
import traceback

from datetime import datetime
from pathlib import Path

# 将 /app 添加到模块搜索路径
sys.path.insert(0, "/app")

from core.data.data_update_service import DataUpdateService
from trad_data.loader.data_source_manager import DataSourceManager


def trigger_data_download():
    """触发数据下载并显示进度"""
    try:
        print("=== 启动数据下载 ===")

        # 初始化组件
        source_manager = DataSourceManager()
        data_service = DataUpdateService(source_manager)

        # 获取股票池
        stocks = source_manager.get_stock_pool()
        if not stocks:
            print("❌ 股票池为空，无法下载")
            return False

        # 获取当前状态
        initial_status = data_service.get_loading_status()
        print(f"初始状态: {initial_status.get('status', 'unknown')}")

        # 触发历史数据下载
        print("触发历史数据下载...")
        data_service.load_historical_data(stocks, "daily")

        # 等待并监控进度
        for i in range(60):  # 等待最多5分钟
            loading_status = data_service.get_loading_status()
            print(
                f"\r[{datetime.now().strftime('%H:%M:%S')}] "
                f"状态: {loading_status.get('status', 'unknown')}, "
                f"进度: {loading_status.get('progress', 0):.1f}%, "
                f"已完成: {loading_status.get('completed_stocks', 0)}/{loading_status.get('total_stocks', 0)}",
                end="",
            )

            if loading_status.get("status") == "completed":
                print("\n✅ 下载完成！")
                break
            elif loading_status.get("status") == "idle" and i > 5:
                print("\n⚠️ 下载状态为idle，可能已停止或完成")
                break

            time.sleep(5)
        else:
            print("\n⏰ 等待超时，但下载可能在后台继续")

        return True

    except Exception as e:
        print(f"❌ 下载失败: {e}")
        traceback.print_exc()
        return False


def check_download_results():
    """检查下载结果"""
    try:
        print("\n=== 下载结果检查 ===")
        data_dir = Path("trad_data/data/daily")
        if not data_dir.exists():
            print("❌ 数据目录不存在")
            return

        csv_files = list(data_dir.glob("*.csv"))
        print(f"发现 {len(csv_files)} 个CSV文件。")

        if csv_files:
            print("前10个文件:")
            for f in sorted(csv_files)[:10]:
                print(f"  - {f.name}")

        # 检查metadata
        metadata_file = data_dir / "metadata.json"
        if metadata_file.exists():
            print(f"发现元数据文件: {metadata_file}")
            with open(metadata_file) as f:
                metadata = json.load(f)
                print(f"元数据中记录了 {len(metadata.get('stocks', []))} 个股票。")
        else:
            print("⚠️ 未找到元数据文件。")

    except Exception as e:
        print(f"检查结果失败: {e}")


if __name__ == "__main__":
    if trigger_data_download():
        time.sleep(5)  # 等待文件系统同步
        check_download_results()
