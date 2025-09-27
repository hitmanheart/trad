#!/usr/bin/env python3
"""
业务模块影响测试脚本
测试fund→fund_data迁移后关键业务模块是否正常工作
"""

import sys
import traceback
from datetime import datetime


def test_metadata_manager():
    """测试元数据管理器"""
    print("=== 测试元数据管理器 ===")
    try:
        from trad_data.metadata import SUPPORTED_DATA_TYPES, get_meta_manager

        print(f"支持的数据类型: {list(SUPPORTED_DATA_TYPES.keys())}")

        # 测试fund_data管理器
        fund_manager = get_meta_manager('fund_data')
        print(f"✓ fund_data管理器创建成功: {type(fund_manager).__name__}")

        # 测试基本功能
        metadata = fund_manager.get_metadata()
        print(f"✓ 元数据获取成功，包含键: {list(metadata.keys())}")

        return True
    except Exception as e:
        print(f"✗ 元数据管理器测试失败: {e}")
        traceback.print_exc()
        return False


def test_unified_data_manager():
    """测试统一数据管理器"""
    print("\n=== 测试统一数据管理器 ===")
    try:
        from core.unified_data_manager import UnifiedDataManager

        # 创建数据管理器实例
        manager = UnifiedDataManager()
        print("✓ UnifiedDataManager创建成功")

        # 测试配置获取
        config = manager.get_config_value('cache_dir', 'default')
        print(f"✓ 配置获取正常: cache_dir = {config}")

        return True
    except Exception as e:
        print(f"✗ 统一数据管理器测试失败: {e}")
        traceback.print_exc()
        return False


def test_fund_data_workflow():
    """测试资金数据工作流"""
    print("\n=== 测试资金数据工作流 ===")
    try:
        from services.unified_downloader.fund_workflow import FundDownloadWorkflow

        # 模拟一个配置管理器
        class MockConfigManager:
            def get_config_value(self, key, default=None):
                return default

        # 创建工作流实例
        workflow = FundDownloadWorkflow(MockConfigManager())
        print("✓ FundDownloadWorkflow创建成功")

        return True
    except Exception as e:
        print(f"✗ 资金数据工作流测试失败: {e}")
        traceback.print_exc()
        return False


def test_ui_data_model():
    """测试UI数据模型"""
    print("\n=== 测试UI数据模型 ===")
    try:
        from ui.models.catalog_ui_data_model import FundDataStatistics

        # 创建资金数据统计实例
        stats = FundDataStatistics()
        print("✓ FundDataStatistics创建成功")

        # 测试基本属性
        print(f"✓ 总覆盖率: {stats.total_coverage_rate}")
        print(f"✓ 整体状态: {stats.overall_status}")
        print(f"✓ 资金数据类型: {stats.fund_data.data_type}")

        return True
    except Exception as e:
        print(f"✗ UI数据模型测试失败: {e}")
        traceback.print_exc()
        return False


def test_business_integration():
    """测试业务集成"""
    print("\n=== 测试业务集成 ===")
    try:
        # 测试数据类型验证
        from trad_data.data_type_definitions import DataType

        fund_data_type = DataType.FUND_DATA
        print(f"✓ FUND_DATA数据类型: {fund_data_type.value}")

        # 测试数据类型工具函数
        is_fund_related = DataType.is_fund_related(fund_data_type)
        print(f"✓ is_fund_related检查: {is_fund_related}")

        return True
    except Exception as e:
        print(f"✗ 业务集成测试失败: {e}")
        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print(f"业务模块影响测试开始 - {datetime.now()}")
    print("=" * 60)

    tests = [
        test_metadata_manager,
        test_unified_data_manager,
        test_fund_data_workflow,
        test_ui_data_model,
        test_business_integration,
    ]

    results = []
    for test_func in tests:
        try:
            result = test_func()
            results.append(result)
        except Exception as e:
            print(f"测试 {test_func.__name__} 发生异常: {e}")
            results.append(False)

    # 汇总结果
    passed = sum(results)
    total = len(results)

    print(f"\n{'='*60}")
    print(f"测试结果汇总: {passed}/{total} 通过")

    if passed == total:
        print("🎉 所有业务模块测试通过！fund→fund_data迁移对业务无负面影响。")
        return 0
    else:
        print("❌ 部分业务模块测试失败，需要进一步检查。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
