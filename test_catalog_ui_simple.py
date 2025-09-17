#!/usr/bin/env python3
"""
简化的Catalog UI测试
专门测试CatalogUIDataService的初始化和基本功能
"""

import sys
import traceback
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))


def test_catalog_ui_service_init():
    """测试CatalogUIDataService初始化"""
    print("=== 测试 CatalogUIDataService 初始化 ===")
    try:
        # 导入必要的模块
        from config.path_manager import get_path_manager
        from core.data.catalog_service import CatalogService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        print("✅ 模块导入成功")

        # 初始化依赖服务
        print("初始化PathManager...")
        path_manager = get_path_manager()
        print("✅ PathManager初始化成功")

        print("初始化CatalogService...")
        catalog_service = CatalogService(path_manager)
        print("✅ CatalogService初始化成功")

        print("初始化GapAnalysisService...")
        gap_analysis_service = GapAnalysisService()
        print("✅ GapAnalysisService初始化成功")

        print("初始化CatalogUIDataService...")
        ui_service = CatalogUIDataService(catalog_service, gap_analysis_service)
        print("✅ CatalogUIDataService初始化成功")

        # 测试基本方法
        print("测试get_ui_data_model方法...")
        data_model = ui_service.get_ui_data_model()
        print(f"✅ 获取UI数据模型成功，包含 {len(data_model.data_types)} 种数据类型")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        traceback.print_exc()
        return False


def test_catalog_display_init():
    """测试CatalogDataStatusDisplay初始化"""
    print("\n=== 测试 CatalogDataStatusDisplay 初始化 ===")
    try:
        from ui.components.catalog_data_status_display import CatalogDataStatusDisplay

        print("初始化CatalogDataStatusDisplay...")
        # 注释掉未使用的变量
        # display = CatalogDataStatusDisplay()
        _ = CatalogDataStatusDisplay()
        print("✅ CatalogDataStatusDisplay初始化成功")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("开始简化的Catalog UI测试...\n")

    results = []
    results.append(test_catalog_ui_service_init())
    results.append(test_catalog_display_init())

    passed = sum(results)
    total = len(results)

    print("\n=== 测试结果 ===")
    print(f"通过: {passed}/{total}")

    if passed == total:
        print("✅ 所有测试通过")
        sys.exit(0)
    else:
        print("❌ 部分测试失败")
        sys.exit(1)
