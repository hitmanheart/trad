#!/usr/bin/env python3
"""
fund→fund_data 迁移验证脚本

用于验证迁移完成后系统的一致性和正确性。
"""

import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.time_window_config import DataTypeCategory
from trad_data.metadata import SUPPORTED_DATA_TYPES, get_meta_manager


def test_metadata_manager():
    """测试元数据管理器是否正确移除fund支持"""
    print("=== 测试元数据管理器 ===")

    # 测试支持的数据类型
    print(f"支持的数据类型: {list(SUPPORTED_DATA_TYPES.keys())}")

    # 验证fund_data可以正常工作
    try:
        manager = get_meta_manager("fund_data")
        print("✓ fund_data键名正常工作")
    except Exception as e:
        print(f"✗ fund_data键名失败: {e}")
        return False

    # 验证fund键名已被移除
    try:
        manager = get_meta_manager("fund")
        print("✗ fund键名仍然可用（应该被移除）")
        return False
    except ValueError:
        print("✓ fund键名已正确移除")
    except Exception as e:
        print(f"✗ 意外错误: {e}")
        return False

    return True


def test_data_type_enum():
    """测试数据类型枚举更新"""
    print("\n=== 测试数据类型枚举 ===")

    try:
        # 测试新的FUND_DATA枚举
        fund_data_category = DataTypeCategory.FUND_DATA
        print(f"✓ DataTypeCategory.FUND_DATA = {fund_data_category.value}")

        # 测试旧的FUND枚举是否被移除
        # 使用hasattr检查而非直接访问
        if hasattr(DataTypeCategory, 'FUND'):
            print("✗ DataTypeCategory.FUND仍然存在（应该被移除）")
            return False
        else:
            print("✓ DataTypeCategory.FUND已正确移除")

        return True
    except Exception as e:
        print(f"✗ 数据类型枚举测试失败: {e}")
        return False


def test_config_consistency():
    """测试配置一致性"""
    print("\n=== 测试配置一致性 ===")

    try:
        from config.data_config import DataConfigManager

        config_manager = DataConfigManager()

        # 检查fund_data配置是否存在
        config = config_manager.get_config()
        data_types_config = config.get("data_types", {})

        if "fund_data" in data_types_config:
            print("✓ fund_data配置存在")
        else:
            print("✗ fund_data配置不存在")
            return False

        if "fund" in data_types_config:
            print("✗ fund配置仍然存在（应该被移除）")
            return False
        else:
            print("✓ fund配置已正确移除")

        return True
    except Exception as e:
        print(f"✗ 配置一致性测试失败: {e}")
        return False


def test_import_compatibility():
    """测试导入兼容性"""
    print("\n=== 测试导入兼容性 ===")

    # 测试关键模块能否正常导入
    test_imports = [
        "trad_data.metadata",
        "config.time_window_config",
        "core.interfaces.i_data_download_service",
        "core.services.data_type_specific_handler",
    ]

    all_passed = True
    for module_name in test_imports:
        try:
            __import__(module_name)
            print(f"✓ {module_name} 导入成功")
        except Exception as e:
            print(f"✗ {module_name} 导入失败: {e}")
            all_passed = False

    return all_passed


def main():
    """主测试函数"""
    print("fund→fund_data 迁移验证开始\n")

    test_results = []

    # 执行各项测试
    test_results.append(test_metadata_manager())
    test_results.append(test_data_type_enum())
    test_results.append(test_config_consistency())
    test_results.append(test_import_compatibility())

    # 汇总结果
    passed = sum(test_results)
    total = len(test_results)

    print("\n=== 测试结果汇总 ===")
    print(f"通过: {passed}/{total}")

    if passed == total:
        print("🎉 所有测试通过！fund→fund_data 迁移成功完成。")
        return 0
    else:
        print("❌ 部分测试失败，需要进一步检查。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
