#!/usr/bin/env python3
import json
import os


def analyze_metadata():
    metadata_path = "/app/trad_data/unified/raw/stock/daily/metadata.json"

    if not os.path.exists(metadata_path):
        print("metadata.json文件不存在")
        return

    try:
        with open(metadata_path, encoding="utf-8") as f:
            data = json.load(f)

        print("=== metadata.json 分析 ===")
        print(f"总记录数: {len(data)}")

        symbols = set()
        dates = []

        for key, value in data.items():
            symbols.add(value.get("symbol", ""))
            dates.append(value.get("last_updated", ""))

        print(f"股票数量: {len(symbols)}")
        print(f"包含的股票: {sorted(list(symbols))[:10]}...")  # 显示前10个

        if dates:
            latest_update = max(dates)
            print(f"最新更新: {latest_update}")

        # 检查是否有2022-2024年的数据
        recent_data = []
        for key, value in data.items():
            end_date = value.get("end_date", "")
            if end_date >= "2022-01-01" and end_date <= "2024-12-31":
                recent_data.append(value)

        print(f"2022-2024年数据条目: {len(recent_data)}")

    except Exception as e:
        print(f"读取metadata.json失败: {e}")


if __name__ == "__main__":
    analyze_metadata()
