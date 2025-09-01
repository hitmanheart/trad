#!/usr/bin/env python3
"""正确的数据下载触发脚本"""

import sys
import time

from datetime import datetime

sys.path.insert(0, "/app")


def trigger_data_download():
    """触发数据下载并显示进度"""
    try:
        from config.config_manager import ConfigManager
        from core.data.data_update_service import DataUpdateService
        from core.system_status import SystemStatus
        from trad_data.data_cache import DataCache
        from trad_data.loader.data_source_manager import DataSourceManager

        print("=== 启动数据下载 ===")

        # 初始化组件
        cm = ConfigManager()
        dsm = DataSourceManager(cm)
        system_status = SystemStatus()
        data_cache = DataCache()

        # 创建DataUpdateService
        dus = DataUpdateService(
            config_manager=cm, data_source_manager=dsm, data_cache=data_cache, system_status=system_status
        )

        # 获取股票池
        stocks = dsm.get_stock_pool()
        print(f"股票池数量: {len(stocks)}")

        if len(stocks) == 0:
            print("❌ 股票池为空，无法下载")
            return False

        # 获取当前状态
        loading_status = system_status.get_data_loading_status()
        print(f"当前数据加载状态: {loading_status}")

        # 触发历史数据下载
        start_date = "2022-01-01"
        end_date = "2024-12-31"

        print(f"开始下载 {start_date} 到 {end_date} 的历史数据...")

        # 调用load_historical_data方法
        result = dus.load_historical_data(stocks=stocks, start_date=start_date, end_date=end_date)

        print(f"下载任务启动结果: {result}")

        # 等待并监控进度
        for i in range(60):  # 等待最多5分钟
            loading_status = system_status.get_data_loading_status()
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
        import traceback

        traceback.print_exc()
        return False


def check_download_results():
    """检查下载结果"""
    try:
        import json

        from pathlib import Path

        data_dir = Path("/app/trad_data/unified/raw/stock/daily")
        if not data_dir.exists():
            print("❌ 数据目录不存在")
            return

        csv_files = list(data_dir.glob("*_daily.csv"))
        print("\n=== 下载结果检查 ===")
        print(f"CSV文件数量: {len(csv_files)}")

        if csv_files:
            print("前10个文件:")
            for f in sorted(csv_files)[:10]:
                print(f"  - {f.name}")

        # 检查metadata
        metadata_file = data_dir / "metadata.json"
        if metadata_file.exists():
            with open(metadata_file) as f:
                metadata = json.load(f)
            print(f"元数据: {metadata}")

    except Exception as e:
        print(f"检查结果失败: {e}")


if __name__ == "__main__":
    success = trigger_data_download()
    time.sleep(5)
    check_download_results()
