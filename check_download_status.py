#!/usr/bin/env python3
"""检查数据下载状态和存储位置"""

import glob
import json
import os
import sys

sys.path.insert(0, "/app")


def check_system_status():
    """检查系统状态"""
    try:
        from system_status import SystemStatus

        ss = SystemStatus()

        status = ss.get_status()
        print("=== 系统状态 ===")
        print(f"状态: {status.get('status')}")
        print(f"总股票数: {status.get('total_stocks')}")
        print(f"已完成: {status.get('completed_stocks')}")
        print(f"失败: {status.get('failed_stocks')}")
        print(f"进度: {status.get('progress', 0):.2f}%")

        # 检查历史记录
        history = ss.get_history()
        if history:
            print("\n=== 历史记录 ===")
            for entry in history[-5:]:
                print(f"时间: {entry.get('timestamp')}")
                print(f"事件: {entry.get('event')}")
                print(f"详情: {entry.get('details', {})}")
                print("---")

        return status, history

    except Exception as e:
        print(f"检查系统状态失败: {e}")
        return {}, []


def check_download_paths():
    """检查可能的下载路径"""
    import tempfile

    temp_dir = tempfile.gettempdir()

    paths_to_check = [
        "/app/trad_data",
        "/app/trad_data/unified",
        "/app/trad_data/unified/raw",
        "/app/trad_data/unified/raw/stock",
        "/app/trad_data/unified/raw/stock/daily",
        os.path.join(temp_dir, "trad_data"),
        os.path.join(temp_dir, "stock_data"),
        "/app/data",
        "/app/backtest/data",
    ]

    print("=== 检查下载路径 ===")
    for path in paths_to_check:
        if os.path.exists(path):
            print(f"✓ {path} 存在")

            # 统计文件
            csv_files = glob.glob(f"{path}/**/*.csv", recursive=True)
            parquet_files = glob.glob(f"{path}/**/*.parquet", recursive=True)
            json_files = glob.glob(f"{path}/**/*.json", recursive=True)

            print(f"  CSV文件: {len(csv_files)}")
            print(f"  Parquet文件: {len(parquet_files)}")
            print(f"  JSON文件: {len(json_files)}")

            if csv_files:
                print(f"  前3个CSV文件: {csv_files[:3]}")
        else:
            print(f"✗ {path} 不存在")


def check_temp_files():
    """检查临时文件"""
    print("\n=== 检查临时文件 ===")

    # 使用安全的临时目录检查
    import tempfile

    temp_dir = tempfile.gettempdir()

    # 检查临时下载文件
    temp_patterns = [
        os.path.join(temp_dir, "*.tmp"),
        os.path.join(temp_dir, "*.download"),
        os.path.join(temp_dir, "trad_data*"),
        os.path.join("/app/trad_data", "*.tmp"),
        os.path.join("/app/trad_data", "*.download"),
    ]

    for pattern in temp_patterns:
        files = glob.glob(pattern)
        if files:
            print(f"找到临时文件 {pattern}: {len(files)} 个")
            for f in files[:3]:
                print(f"  {f}")


def check_metadata():
    """检查元数据文件"""
    print("\n=== 检查元数据 ===")

    metadata_path = "/app/trad_data/unified/raw/stock/daily/metadata.json"
    if os.path.exists(metadata_path):
        try:
            with open(metadata_path) as f:
                metadata = json.load(f)

            print("元数据文件存在")
            print(f"总股票数: {len(metadata.get('stocks', {}))}")
            print(f"最后更新: {metadata.get('last_updated')}")

            # 检查有多少股票有数据
            stocks_with_data = [k for k, v in metadata.get("stocks", {}).items() if v.get("has_data", False)]
            print(f"有数据的股票数: {len(stocks_with_data)}")

            return metadata

        except Exception as e:
            print(f"读取元数据失败: {e}")
    else:
        print(f"元数据文件不存在: {metadata_path}")

    return {}


def main():
    print("=== 数据下载状态全面检查 ===")

    status, history = check_system_status()
    check_download_paths()
    check_temp_files()
    check_metadata()

    print("\n=== 总结 ===")
    expected_stocks = 5743
    actual_files = 1  # 从之前的检查发现

    print(f"预期股票数: {expected_stocks}")
    print(f"实际文件数: {actual_files}")
    print(f"缺失股票数: {expected_stocks - actual_files}")

    if status.get("status") == "completed":
        print("✓ 下载状态显示已完成")
    else:
        print("⚠ 下载状态未完成或未知")


if __name__ == "__main__":
    main()
