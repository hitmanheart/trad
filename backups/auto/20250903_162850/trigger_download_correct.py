#!/usr/bin/env python3
"""正确的数据下载触发脚本"""

import sys
import time

from datetime import datetime

sys.path.insert(0, "/app")


def trigger_data_download():
"""触发数据下载并显示进度"""
    try:
from core.data.data_update_service import DataUpdateService
from trad_data.loader.data_source_manager import DataSourceManager

        print("=== 启动数据下载 ===")

        # 初始化组件

        # 创建DataUpdateService


        # 获取股票池

        if len(stocks) == 0:
print("❌ 股票池为空，无法下载")
return False

            # 获取当前状态

            # 触发历史数据下载


            # 调用load_historical_data方法


            # 等待并监控进度
            for i in range(60):  # 等待最多5分钟
print(
f"\r[{datetime.now().strftime('%H:%M:%S')}] "
f"状态: {loading_status.get('status', 'unknown')}, "
f"进度: {loading_status.get('progress', 0):.1f}%, "
f"已完成: {loading_status.get('completed_stocks', 0)}/{loading_status.get('total_stocks', 0)}",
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

print("❌ 数据目录不存在")
return

                                print("\n=== 下载结果检查 ===")

                                if csv_files:
print("前10个文件:")
                                    for f in sorted(csv_files)[:10]:
print(f"  - {f.name}")

                                        # 检查metadata
                                            with open(metadata_file) as f:

                                                except Exception as e:
print(f"检查结果失败: {e}")


                                                    if __name__ == "__main__":
time.sleep(5)
check_download_results()
