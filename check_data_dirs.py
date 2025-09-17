#!/usr/bin/env python3

import os
from pathlib import Path


def check_data_directories():
    """检查数据目录结构和文件状态"""
    print("=== 检查数据目录结构 ===")

    # 检查的目录列表
    dirs_to_check = [
        "/app/trad_data/unified/raw/stock",
        "/app/trad_data/unified/raw/stock/daily",
        "/app/trad_data/unified/raw/stock/fundamental",
        "/app/trad_data/unified/raw/stock/basic",
        "/app/data",
        "/app/cache",
    ]

    for dir_path in dirs_to_check:
        path = Path(dir_path)
        exists = path.exists()
        if exists:
            files = list(path.glob("*"))
            csv_files = list(path.glob("*.csv"))
            subdirs = [f for f in files if f.is_dir()]
            file_count = len(files)
            csv_count = len(csv_files)
            subdir_count = len(subdirs)
            status_info = (
                f"{dir_path}: 存在 | 文件数: {file_count} | "
                f"CSV文件: {csv_count} | 子目录: {subdir_count}"
            )
            print(status_info)

            # 显示前5个文件
            if files:
                print(f"  前5个文件: {[f.name for f in files[:5]]}")
        else:
            print(f"{dir_path}: 不存在")

    print("\n=== 检查环境变量 ===")
    env_vars = ["TUSHARE_TOKEN", "DATA_DIR", "PYTHONPATH"]
    for var in env_vars:
        value = os.getenv(var, "未设置")
        print(f"{var}: {value}")

    print("\n=== 检查配置文件 ===")
    config_files = ["/app/config/config.json", "/app/.env", "/app/config/stock_pool_config.json"]

    for config_file in config_files:
        path = Path(config_file)
        exists = path.exists()
        if exists:
            size = path.stat().st_size
            print(f"{config_file}: 存在 ({size} bytes)")
        else:
            print(f"{config_file}: 不存在")


if __name__ == "__main__":
    check_data_directories()
