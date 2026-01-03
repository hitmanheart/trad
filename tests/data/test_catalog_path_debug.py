from __future__ import annotations

"""
调试CatalogService路径配置问题

检查 DATA_TYPE_CONFIGS 中的路径配置与实际数据存在路径的匹配情况。
"""

from pathlib import Path

from config.path_manager import get_path_manager
from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS, get_data_type_config


def test_path_configuration() -> None:
    """测试路径配置问题（调试用）"""

    print("=== CatalogService路径配置调试 ===")

    # 1. 检查 DATA_TYPE_CONFIGS 中 stock 的配置
    print("\\n1. 检查DATA_TYPE_CONFIGS配置:")
    try:
        stock_config = get_data_type_config("stock")
        configured_path = stock_config["data_directory"]
        print(f"  配置的数据目录: {configured_path}")
        print(f"  配置路径存在: {Path(configured_path).exists()}")

        if Path(configured_path).exists():
            csv_files = list(Path(configured_path).rglob("*.csv"))
            print(f"  配置路径下CSV文件数: {len(csv_files)}")

    except Exception as e:  # noqa: BLE001 - 调试脚本保留宽泛异常
        print(f"  获取stock配置失败: {e}")

    # 2. 检查实际数据存在路径
    print("\\n2. 检查实际数据存在路径:")
    pm = get_path_manager()
    actual_paths = [
        str(pm.get_data_dir("raw/stock/daily")),
        str(pm.get_trad_data_root() / "unified" / "raw" / "stock" / "daily"),
        "./trad_data/unified/raw/stock/daily",
    ]

    for path_str in actual_paths:
        path = Path(path_str)
        print(f"  路径: {path_str}")
        print(f"    存在: {path.exists()}")
        if path.exists():
            csv_files = list(path.rglob("*.csv"))
            print(f"    CSV文件数: {len(csv_files)}")
            if csv_files:
                print(f"    示例文件: {csv_files[0]}")

    # 3. 测试 CatalogService 扫描
    print("\\n3. 测试CatalogService扫描:")
    try:
        from zinfra.di.bootstrap import get_initialized_container
        from zinfra.interfaces.data_catalog_service import IDataCatalogService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        entries = catalog_service.scan_data_directory("stock")
        print(f"  CatalogService扫描结果数: {len(entries)}")

        if entries:
            print(f"  示例条目: {entries[0].symbol} - {entries[0].filepath}")

    except Exception as e:  # noqa: BLE001 - 调试脚本保留宽泛异常
        print(f"  CatalogService扫描失败: {e}")

    # 4. 路径配置建议
    print("\\n4. 路径配置建议:")
    print("  推荐配置: 确保路径与实际存在路径一致")
    print(f"  推荐路径: {pm.get_data_dir('raw/stock/daily')}")
    print("  历史错误: /app/data/trad_data/... 这类路径多了'data' 目录")

    # 5. 检查所有数据类型的路径配置
    print("\\n5. 检查所有数据类型的路径配置:")
    for data_type, config in DATA_TYPE_CONFIGS.items():
        configured_path = config.get("data_directory", "")
        path_exists = Path(configured_path).exists()
        print(f"  {data_type}: {configured_path} (存在: {path_exists})")

        if not path_exists:
            corrected_path = configured_path.replace("/app/data/trad_data/", "/app/trad_data/")
            corrected_exists = Path(corrected_path).exists()
            print(f"    修正路径: {corrected_path} (存在: {corrected_exists})")


if __name__ == "__main__":
    test_path_configuration()
