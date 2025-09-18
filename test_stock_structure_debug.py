#!/usr/bin/env python3
"""
股票数据存储结构调试脚本
验证股票数据的特殊存储结构（每个股票一个文件夹）
"""

import os
import sys

# 添加项目根目录到Python路径
sys.path.insert(0, "/app")

from config.path_manager import get_path_manager
from core.config.data_type_config_manager import data_type_config_manager
from trad_data.metadata.metadata_config import get_data_type_config


def test_stock_directory_structure():
    """测试股票数据目录结构"""
    print("=== 股票数据存储结构调试 ===")

    # 获取stock_daily配置
    mappings = data_type_config_manager.get_all_mappings()
    stock_daily_mapping = None
    for _data_type, mapping in mappings.items():
        if mapping.catalog_string == "stock_daily":
            stock_daily_mapping = mapping
            break

    if not stock_daily_mapping:
        print("❌ 未找到stock_daily配置")
        return

    print("\n1. stock_daily配置信息:")
    print(f"  枚举类型: {stock_daily_mapping.enum_type}")
    print(f"  目录字符串: {stock_daily_mapping.catalog_string}")
    print(f"  显示名称: {stock_daily_mapping.display_name}")

    # 获取详细配置
    config = get_data_type_config("stock_daily")
    if config:
        data_dir = config["data_directory"]
        print(f"  数据目录: {data_dir}")
        print(f"  文件模式: {config.get('file_patterns', [])}")

        # 检查目录结构
        print("\n2. 目录结构分析:")
        if os.path.exists(data_dir):
            print(f"  ✅ 数据目录存在: {data_dir}")

            # 列出所有子目录（股票代码目录）
            stock_dirs = []
            for item in os.listdir(data_dir):
                item_path = os.path.join(data_dir, item)
                if os.path.isdir(item_path):
                    stock_dirs.append(item)

            print(f"  📁 股票代码目录数量: {len(stock_dirs)}")
            print(f"  📁 前5个股票目录: {stock_dirs[:5]}")

            # 检查每个股票目录的文件
            total_files = 0
            for _i, stock_code in enumerate(stock_dirs[:3]):  # 只检查前3个
                stock_path = os.path.join(data_dir, stock_code)
                csv_files = [f for f in os.listdir(stock_path) if f.endswith(".csv")]
                total_files += len(csv_files)
                print(f"  📄 {stock_code}目录: {len(csv_files)}个CSV文件")
                if csv_files:
                    print(f"    示例文件: {csv_files[0]}")

            print(f"  📊 总计CSV文件数（前3个目录）: {total_files}")
        else:
            print(f"  ❌ 数据目录不存在: {data_dir}")

    # 测试CatalogService扫描
    print("\n3. CatalogService扫描测试:")
    from core.di.bootstrap import get_initialized_container
    from core.interfaces.data_catalog_service import IDataCatalogService

    container = get_initialized_container()
    catalog_service = container.get(IDataCatalogService)

    try:
        entries = catalog_service.scan_data_directory("stock_daily")
        print(f"  ✅ 扫描成功，找到 {len(entries)} 个条目")

        # 显示前几个条目的详细信息
        for i, entry in enumerate(entries[:3]):
            print(f"  📋 条目{i + 1}: {entry.symbol} - {entry.file_path}")
            print(f"    文件大小: {entry.file_size} bytes")
            print(f"    最后修改: {entry.last_modified}")

    except Exception as e:
        print(f"  ❌ 扫描失败: {e}")


def test_all_data_types_scan():
    """测试所有数据类型的扫描"""
    print("\n=== 所有数据类型扫描测试 ===")

    from core.di.bootstrap import get_initialized_container
    from core.interfaces.data_catalog_service import IDataCatalogService

    container = get_initialized_container()
    catalog_service = container.get(IDataCatalogService)
    mappings = data_type_config_manager.get_all_mappings()

    for _data_type, mapping in mappings.items():
        try:
            entries = catalog_service.scan_data_directory(mapping.catalog_string)
            print(f"  {mapping.catalog_string}: {len(entries)} 个条目")
        except Exception as e:
            print(f"  {mapping.catalog_string}: ❌ 扫描失败 - {e}")


def test_path_manager_integration():
    """测试PathManager集成"""
    print("\n=== PathManager集成测试 ===")

    path_manager = get_path_manager()

    # 测试获取数据根目录
    try:
        data_root = path_manager.get_data_root()
        print(f"  数据根目录: {data_root}")
        print(f"  根目录存在: {os.path.exists(data_root)}")

        # 测试获取特定数据类型路径
        stock_path = path_manager.get_data_path("stock_daily")
        print(f"  stock_daily路径: {stock_path}")
        print(f"  stock_daily存在: {os.path.exists(stock_path)}")

    except Exception as e:
        print(f"  ❌ PathManager测试失败: {e}")


if __name__ == "__main__":
    test_stock_directory_structure()
    test_all_data_types_scan()
    test_path_manager_integration()
    print("\n=== 调试完成 ===")
