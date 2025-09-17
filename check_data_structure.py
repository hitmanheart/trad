#!/usr/bin/env python3
import os

# 检查数据目录结构
data_dir = "/app/trad_data/unified"
print(f"数据目录存在: {os.path.exists(data_dir)}")

if os.path.exists(data_dir):
    print("\n子目录:")
    for item in os.listdir(data_dir):
        item_path = os.path.join(data_dir, item)
        if os.path.isdir(item_path):
            print(f"  📁 {item}/")
        else:
            print(f"  📄 {item}")

    # 检查raw目录
    raw_dir = os.path.join(data_dir, "raw")
    if os.path.exists(raw_dir):
        print("\nraw目录下:")
        for item in os.listdir(raw_dir):
            item_path = os.path.join(raw_dir, item)
            if os.path.isdir(item_path):
                print(f"  📁 {item}/")
            else:
                print(f"  📄 {item}")

        # 检查股票数据目录
        stock_dir = os.path.join(raw_dir, "stock")
        if os.path.exists(stock_dir):
            print("\nstock目录下:")
            for item in os.listdir(stock_dir):
                item_path = os.path.join(stock_dir, item)
                if os.path.isdir(item_path):
                    print(f"  📁 {item}/")
                else:
                    print(f"  📄 {item}")

            # 检查股票日线数据
            stock_daily_dir = os.path.join(stock_dir, "daily")
            print(f"\n股票日线数据目录存在: {os.path.exists(stock_daily_dir)}")
            if os.path.exists(stock_daily_dir):
                files = os.listdir(stock_daily_dir)
                print(f"股票日线数据文件数量: {len(files)}")
                if files:
                    print(f"前5个文件: {files[:5]}")
                else:
                    print("📭 无数据文件")
else:
    print("❌ 数据目录不存在")
