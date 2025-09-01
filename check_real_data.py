#!/usr/bin/env python3
"""检查真实数据状态的完整报告"""

import glob
import json
import os
import sys

# 添加路径
sys.path.insert(0, "/app")


def check_system_status():
    """检查系统状态"""
    try:
        from core.system_status import SystemStatus

        s = SystemStatus()
        return s.data_loading_status
    except Exception as e:
        return {"error": str(e)}


def scan_all_data_paths():
    """扫描所有可能的数据路径"""
    import tempfile

    temp_dir = tempfile.gettempdir()
    base_paths = ["/app/trad_data", "/app/data", "/app/backtest/data", temp_dir, "/app/trad_data/unified"]

    all_files = []
    for base_path in base_paths:
        if os.path.exists(base_path):
            # 查找股票代码格式的文件 (6位数字)
            patterns = ["**/*.csv", "**/*.parquet", "**/*.json", "**/*[0-9][0-9][0-9][0-9][0-9][0-9]*"]
            for pattern in patterns:
                files = glob.glob(os.path.join(base_path, pattern), recursive=True)
                for f in files:
                    if os.path.isfile(f) and os.path.getsize(f) > 100:
                        all_files.append(f)

    return all_files


def analyze_stock_files(files):
    """分析股票文件"""
    stock_files = []
    for f in files:
        basename = os.path.basename(f)
        # 提取股票代码 (6位数字)
        import re

        match = re.search(r"(\d{6})", basename)
        if match:
            stock_code = match.group(1)
            stock_files.append(
                {"path": f, "code": stock_code, "size": os.path.getsize(f), "modified": os.path.getmtime(f)}
            )
    return stock_files


def main():
    print("=== 真实数据状态检查报告 ===")

    # 1. 检查系统状态
    print("\n1. 系统状态:")
    try:
        status = check_system_status()
        print(json.dumps(status, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"  错误: {e}")

    # 2. 扫描所有数据文件
    print("\n2. 扫描所有数据文件...")
    all_files = scan_all_data_paths()
    print(f"  找到 {len(all_files)} 个文件")

    # 3. 分析股票文件
    print("\n3. 分析股票数据文件...")
    stock_files = analyze_stock_files(all_files)
    print(f"  找到 {len(stock_files)} 个股票数据文件")

    if stock_files:
        print("\n4. 股票文件详情:")
        for f in stock_files[:10]:  # 显示前10个
            print(f"  {f['code']} - {f['path']} ({f['size']}字节)")

        if len(stock_files) > 10:
            print(f"  ... 还有 {len(stock_files) - 10} 个文件")

    # 4. 检查预期路径
    expected_path = "/app/trad_data/unified/raw/stock/daily"
    print(f"\n5. 检查预期路径: {expected_path}")
    if os.path.exists(expected_path):
        files = os.listdir(expected_path)
        print(f"  目录存在，包含 {len(files)} 个文件: {files}")
    else:
        print("  目录不存在")


if __name__ == "__main__":
    main()
