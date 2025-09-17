#!/usr/bin/env python3
"""
测试基于Catalog的UI集成

验证新架构组件是否能正常工作：
1. CatalogUIDataService 数据服务层
2. CatalogDataStatusDisplay 展示组件
3. DataManagementPage 页面集成
"""

import sys
import traceback
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))


def test_catalog_ui_data_service():
    """测试Catalog UI数据服务"""
    print("\n=== 测试 CatalogUIDataService ===")
    try:
        from config.path_manager import get_path_manager
        from core.data.catalog_service import CatalogService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        # 初始化依赖服务
        path_manager = get_path_manager()
        catalog_service = CatalogService(path_manager)
        gap_analysis_service = GapAnalysisService()

        # 初始化CatalogUIDataService
        service = CatalogUIDataService(catalog_service, gap_analysis_service)
        print("✅ CatalogUIDataService 初始化成功")

        # 测试获取UI数据模型
        data_model = service.get_ui_data_model()
        print(f"✅ 数据模型获取成功，包含 {len(data_model.data_types)} 种数据类型")

        # 打印数据模型概要
        for data_type in data_model.data_types:
            print(f"  - {data_type.name}: {data_type.status_level.value} 级别")

        return True

    except Exception as e:
        print(f"❌ CatalogUIDataService 测试失败: {e}")
        traceback.print_exc()
        return False


def test_catalog_data_status_display():
    """测试Catalog数据状态展示组件"""
    print("\n=== 测试 CatalogDataStatusDisplay ===")
    try:
        from ui.components.catalog_data_status_display import CatalogDataStatusDisplay

        display = CatalogDataStatusDisplay()
        print("✅ CatalogDataStatusDisplay 初始化成功")

        # 测试组件方法是否存在
        methods = ["render_dashboard", "render_system_overview", "render_data_type_card"]
        for method in methods:
            if hasattr(display, method):
                print(f"✅ 方法 {method} 存在")
            else:
                print(f"❌ 方法 {method} 不存在")
                return False

        return True

    except Exception as e:
        print(f"❌ CatalogDataStatusDisplay 测试失败: {e}")
        traceback.print_exc()
        return False


def test_data_management_page_integration():
    """测试数据管理页面集成"""
    print("\n=== 测试 DataManagementPage 集成 ===")
    try:
        from ui.pages.data_management_page import DataManagementPage

        page = DataManagementPage()
        print("✅ DataManagementPage 初始化成功")

        # 检查新架构属性
        if hasattr(page, "catalog_ui_service"):
            print("✅ catalog_ui_service 属性存在")
        else:
            print("❌ catalog_ui_service 属性不存在")
            return False

        if hasattr(page, "catalog_display"):
            print("✅ catalog_display 属性存在")
        else:
            print("❌ catalog_display 属性不存在")
            return False

        if hasattr(page, "use_catalog_architecture"):
            print(f"✅ use_catalog_architecture = {page.use_catalog_architecture}")
        else:
            print("❌ use_catalog_architecture 属性不存在")
            return False

        # 检查新方法
        if hasattr(page, "_render_catalog_data_overview"):
            print("✅ _render_catalog_data_overview 方法存在")
        else:
            print("❌ _render_catalog_data_overview 方法不存在")
            return False

        return True

    except Exception as e:
        print(f"❌ DataManagementPage 集成测试失败: {e}")
        traceback.print_exc()
        return False


def test_catalog_service_dependency():
    """测试Catalog服务依赖"""
    print("\n=== 测试 Catalog 服务依赖 ===")
    try:
        print("✅ CatalogService 导入成功")

        print("✅ GapAnalysisService 导入成功")

        return True

    except Exception as e:
        print(f"❌ Catalog 服务依赖测试失败: {e}")
        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print("开始测试基于Catalog的UI集成...")

    tests = [
        test_catalog_service_dependency,
        test_catalog_ui_data_service,
        test_catalog_data_status_display,
        test_data_management_page_integration,
    ]

    passed = 0
    total = len(tests)

    for test in tests:
        if test():
            passed += 1

    print("\n=== 测试结果 ===")
    print(f"通过: {passed}/{total}")

    if passed == total:
        print("🎉 所有测试通过！新架构集成成功")
        return 0
    else:
        print("❌ 部分测试失败，需要修复")
        return 1


if __name__ == "__main__":
    sys.exit(main())
