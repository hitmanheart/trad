#!/usr/bin/env python3
"""
检查数据文件和缺口分析的详细情况
"""

import os
import sys

sys.path.insert(0, "/app")

from datetime import datetime, timedelta

from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory


def main():
    print("=== 数据文件检查 ===")

    # 检查数据目录
    data_dir = "/app/data/stock"
    print(f"数据目录: {data_dir}")

    if os.path.exists(data_dir):
        print("数据目录存在")
        files = os.listdir(data_dir)
        sz_files = [f for f in files if "000001.SZ" in f]
        print(f"000001.SZ相关文件数: {len(sz_files)}")
        if sz_files:
            print(f"前5个文件: {sz_files[:5]}")
    else:
        print("数据目录不存在")

    print("\n=== MetaManager检查 ===")
    try:
        manager = MetaManagerFactory.get_manager(DataType.STOCK)
        print("MetaManager创建成功")

        # 检查数据覆盖
        coverage = manager.get_data_coverage(["000001.SZ"])
        print(f"数据覆盖情况: {coverage}")

        # 检查最近几天的数据
        recent_dates = []
        for i in range(10):
            date = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            recent_dates.append(date)

        print(f"\n检查最近10天的数据: {recent_dates[:3]}...")

        for symbol in ["000001.SZ"]:
            print(f"\n检查 {symbol}:")
            for date in recent_dates[:5]:
                try:
                    has_data = manager.has_data(symbol, date)
                    print(f"  {date}: {'有数据' if has_data else '无数据'}")
                except Exception as e:
                    print(f"  {date}: 检查失败 - {e}")

    except Exception as e:
        print(f"MetaManager检查失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
