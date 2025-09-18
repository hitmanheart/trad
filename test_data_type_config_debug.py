#!/usr/bin/env python3
"""
数据类型配置调试脚本

检查数据类型配置与实际数据目录的匹配情况
"""

import sys
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, "/app")

from config.path_manager import PathManager
from core.config.data_type_config_manager import data_type_config_manager


def test_data_type_configs():
    """测试1: 检查数据类型配置"""
    print("=== 测试1: 数据类型配置检查 ===")

    # 获取所有映射配置
    mappings = data_type_config_manager.get_all_mappings()

    for data_type, mapping in mappings.items():
        print(f"\n数据类型: {data_type}")
        print(f"  枚举类型: {mapping.enum_type}")
        print(f"  catalog字符串: {mapping.catalog_string}")
        print(f"  显示名称: {mapping.display_name}")
        print(f"  是否活跃: {mapping.is_active}")

    # 显示配置摘要
    summary = data_type_config_manager.get_mapping_summary()
    print(f"\n配置摘要: {summary}")


def test_path_manager():
    """测试2: 检查PathManager配置"""
    print("\n=== 测试2: PathManager配置检查 ===")

    try:
        path_manager = PathManager()
        print(f"数据根目录: {path_manager.data_root}")
        print(f"统一数据目录: {path_manager.unified_data_dir}")

        # 检查各种数据路径
        test_paths = ["raw/stock/daily", "raw/fund", "raw/index", "raw/news", "raw/policy"]

        for path_str in test_paths:
            full_path = path_manager.get_data_dir(path_str)
            print(f"  {path_str}: {full_path} (存在: {full_path.exists()})")

    except Exception as e:
        print(f"PathManager初始化失败: {e}")


def test_actual_data_directories():
    """测试3: 检查实际数据目录结构"""
    print("\n=== 测试3: 实际数据目录结构检查 ===")

    base_paths = [
        "/app/trad_data/unified/raw",
        "/app/data/trad_data/unified/raw",
        "./trad_data/unified/raw",
    ]

    for base_path in base_paths:
        base_dir = Path(base_path)
        print(f"\n检查路径: {base_dir}")
        print(f"  存在: {base_dir.exists()}")

        if base_dir.exists():
            # 检查子目录
            for subdir in ["stock", "fund", "index", "news", "policy"]:
                sub_path = base_dir / subdir
                print(f"  {subdir}: {sub_path.exists()}")

                if sub_path.exists() and subdir == "stock":
                    # 详细检查stock目录
                    daily_path = sub_path / "daily"
                    print(f"    daily: {daily_path.exists()}")

                    if daily_path.exists():
                        try:
                            csv_files = list(daily_path.rglob("*.csv"))
                            print(f"    CSV文件数量: {len(csv_files)}")

                            # 检查子目录结构
                            subdirs = [d for d in daily_path.iterdir() if d.is_dir()]
                            print(f"    股票子目录数量: {len(subdirs)}")
                            if subdirs:
                                print(f"    示例股票目录: {subdirs[0].name}")

                        except Exception as e:
                            print(f"    扫描daily目录时出错: {e}")


def test_catalog_service_scan():
    """测试4: 测试CatalogService扫描功能"""
    print("\n=== 测试4: CatalogService扫描功能测试 ===")

    try:
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        print("CatalogService初始化成功")

        # 测试不同数据类型的扫描
        test_data_types = ["stock_daily", "fund", "index", "news", "policy"]

        for data_type in test_data_types:
            print(f"\n扫描数据类型: {data_type}")
            try:
                entries = catalog_service.scan_data_directory(data_type)
                print(f"  扫描到的条目数: {len(entries)}")

                if entries:
                    print(f"  示例条目: {entries[0].symbol} - {entries[0].file_path}")

            except Exception as e:
                print(f"  扫描{data_type}时出错: {e}")

    except Exception as e:
        print(f"CatalogService初始化失败: {e}")


def test_stock_daily_specific():
    """测试5: 专门测试stock_daily配置"""
    print("\n=== 测试5: stock_daily配置专项测试 ===")

    # 查找stock_daily相关的映射
    mappings = data_type_config_manager.get_all_mappings()
    stock_daily_mappings = [
        (dt, mapping) for dt, mapping in mappings.items() if mapping.catalog_string == "stock_daily"
    ]

    print(f"找到{len(stock_daily_mappings)}个stock_daily映射:")
    for data_type, mapping in stock_daily_mappings:
        print(f"  {data_type}: {mapping.display_name}")

    # 检查实际数据目录
    test_paths = [
        "/app/trad_data/unified/raw/stock/daily",
        "/app/data/trad_data/unified/raw/stock/daily",
        "./trad_data/unified/raw/stock/daily",
    ]

    for path_str in test_paths:
        data_dir = Path(path_str)
        print(f"\n检查路径: {data_dir}")
        print(f"  存在: {data_dir.exists()}")

        if data_dir.exists():
            print("  手动扫描目录内容:")
            try:
                # 扫描所有CSV文件
                csv_files = list(data_dir.rglob("*.csv"))
                print(f"    总CSV文件数: {len(csv_files)}")

                # 扫描子目录
                subdirs = [d for d in data_dir.iterdir() if d.is_dir()]
                print(f"    子目录数: {len(subdirs)}")

                # 显示前几个文件的详细信息
                for i, file_path in enumerate(csv_files[:3]):
                    print(f"    文件{i + 1}: {file_path}")
                    print(f"      大小: {file_path.stat().st_size} bytes")

            except Exception as e:
                print(f"    手动扫描时出错: {e}")
            break  # 找到存在的路径就停止


if __name__ == "__main__":
    print("数据类型配置调试脚本")
    print("=" * 50)

    test_data_type_configs()
    test_path_manager()
    test_actual_data_directories()
    test_catalog_service_scan()
    test_stock_daily_specific()

    print("\n=== 调试完成 ===")
