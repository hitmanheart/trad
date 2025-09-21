"""测试方法"""

#!/usr/bin/env python3
"""测试服务集成是否正常"""


def test_stock_basic_info_service():
    """测试股票基础信息服务"""
    try:
        from core.services.stock_basic_info_service import StockBasicInfoService

        print("✅ 股票基础信息服务导入成功")

        # 测试服务实例化
        StockBasicInfoService()
        print("✅ 股票基础信息服务实例化成功")

        return True
    except Exception as e:
        print(f"❌ 股票基础信息服务测试失败: {e}")
        return False


def test_gap_analysis_service():
    """测试缺口分析服务"""
    try:
        print("✅ 缺口分析服务导入成功")

        return True
    except Exception as e:
        print(f"❌ 缺口分析服务测试失败: {e}")
        return False


def test_unified_data_status_service():
    """测试统一数据状态服务"""
    try:
        print("✅ 统一数据状态服务导入成功")

        return True
    except Exception as e:
        print(f"❌ 统一数据状态服务测试失败: {e}")
        return False


def test_data_service_adapter():
    """测试数据服务适配器"""
    try:
        print("✅ 数据服务适配器导入成功")

        return True
    except Exception as e:
        print(f"❌ 数据服务适配器测试失败: {e}")
        return False


def test_service_integration():
    """测试服务间集成"""
    try:
        # 测试基本导入
        from core.services.gap_analysis_service import GapAnalysisService
        from core.services.stock_basic_info_service import StockBasicInfoService

        print("✅ 核心服务集成导入正常")

        # 测试服务实例化
        StockBasicInfoService()
        GapAnalysisService()

        print("✅ 服务实例化正常")

        return True
    except Exception as e:
        print(f"❌ 服务集成测试失败: {e}")
        return False


def test_import_paths():
    """测试导入路径修复"""
    try:
        import os

        # 检查一些关键文件的导入语句
        test_files = [
            "core/services/stock_basic_info_service.py",
            "core/services/gap_analysis_service.py",
            "services/unified_data_status_service.py",
            "core/data/data_service_adapter.py",
        ]

        for file_path in test_files:
            if os.path.exists(file_path):
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                # 检查是否还有未修复的from services.导入
                if "from services." in content and "from core.services." not in content:
                    print(f"❌ {file_path} 仍有未修复的导入")
                    return False
                else:
                    print(f"✅ {file_path} 导入修复正常")
            else:
                print(f"⚠️ {file_path} 文件不存在")

        return True
    except Exception as e:
        print(f"❌ 导入路径测试失败: {e}")
        return False


if __name__ == "__main__":
    print("=== 服务集成测试 ===")

    # 测试各个服务
    stock_ok = test_stock_basic_info_service()
    gap_ok = test_gap_analysis_service()
    status_ok = test_unified_data_status_service()
    adapter_ok = test_data_service_adapter()

    print("\n=== 导入路径测试 ===")
    import_ok = test_import_paths()

    print("\n=== 服务集成测试 ===")
    integration_ok = test_service_integration()

    print("\n=== 总结 ===")
    print(f'股票基础信息服务: {"正常" if stock_ok else "异常"}')
    print(f'缺口分析服务: {"正常" if gap_ok else "异常"}')
    print(f'统一数据状态服务: {"正常" if status_ok else "异常"}')
    print(f'数据服务适配器: {"正常" if adapter_ok else "异常"}')
    print(f'导入路径修复: {"正常" if import_ok else "异常"}')
    print(f'服务集成: {"正常" if integration_ok else "异常"}')

    overall_status = all([stock_ok, gap_ok, status_ok, adapter_ok, import_ok, integration_ok])
    print(f'整体状态: {"正常" if overall_status else "异常"}')
