#!/usr/bin/env python3
"""
UI显示配置重构验证脚本
"""

if __name__ == "__main__":
    try:
        from trad_data.data_type_definitions import DataType
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        print("=== UI显示配置重构验证 ===")

        # 初始化依赖服务
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService
        from services.gap_analysis_service import GapAnalysisService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        gap_analysis_service = GapAnalysisService()

        # 初始化UI数据服务
        service = CatalogUIDataService(catalog_service, gap_analysis_service)
        print("✓ CatalogUIDataService初始化成功")

        # 导入统一数据类型管理器
        from core.config.unified_data_type_manager import unified_data_type_manager

        # 测试数据类型显示名称
        print("\n✓ 数据类型显示名称测试:")
        test_types = [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]

        for dt in test_types:
            display_name = unified_data_type_manager.get_display_name(dt)
            print(f"  {dt.value} -> {display_name}")

        # 测试主要类型获取
        print("\n✓ 主要数据类型获取测试:")
        primary_types = unified_data_type_manager.get_primary_types()
        print(f"  主要类型数量: {len(primary_types)}")
        for dt in primary_types[:5]:  # 只显示前5个
            print(f"  - {dt.value}: {unified_data_type_manager.get_display_name(dt)}")

        # 测试类别分组
        print("\n✓ 数据类型类别分组测试:")
        for category in ["stock", "fund", "index"]:
            types_in_category = unified_data_type_manager.get_types_by_category(category)
            print(f"  {category}类别: {len(types_in_category)}个类型")

        print("\n=== UI显示配置重构验证完成 ===")

    except Exception as e:
        print(f"❌ 验证失败: {e}")
        import traceback

        traceback.print_exc()
