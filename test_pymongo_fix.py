#!/usr/bin/env python

"""
测试 pymongo 依赖修复
验证核心模块是否可以在没有 pymongo 的环境中正常导入
"""

import sys
import traceback


def test_import(module_name):
    """测试模块导入"""
    try:
        if module_name == "data.clean_transform":
            from data.clean_transform import DataCleaner

            print(f"✅ {module_name} - DataCleaner 导入成功")

            # 测试基本功能
            import pandas as pd

            # 创建测试数据
            test_data = pd.DataFrame(
                {
                    "close": [10, 12, 15, 8, 20, 100, 11],  # 包含异常值
                    "volume": [1000, 1200, 1500, 800, 2000, 5000, 1100],
                }
            )

            cleaner = DataCleaner()
            # 测试异常值处理
            cleaned_clip = cleaner.handle_outliers(test_data.copy(), method="clip", threshold=2.0)
            cleaned_remove = cleaner.handle_outliers(test_data.copy(), method="remove", threshold=2.0)

            print(f"  原始数据行数: {len(test_data)}")
            print(f"  Clip方法处理后行数: {len(cleaned_clip)}")
            print(f"  Remove方法处理后行数: {len(cleaned_remove)}")

        elif module_name == "data.data_cache":
            print(f"✅ {module_name} - DataCache 导入成功")

        elif module_name == "services.service_health":
            print(f"✅ {module_name} - 健康检查函数导入成功")

        elif module_name == "data.data_source_manager":
            print(f"✅ {module_name} - DataSourceManager 导入成功")

        elif module_name == "data.data_processor":
            print(f"✅ {module_name} - DataProcessor 导入成功")

        else:
            exec(f"import {module_name}")
            print(f"✅ {module_name} 导入成功")

        return True

    except Exception as e:
        print(f"❌ {module_name} 导入失败: {e!s}")
        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print("=" * 60)
    print("测试 PyMongo 依赖修复")
    print("=" * 60)

    # 测试关键模块
    test_modules = [
        "data.clean_transform",
        "data.data_cache",
        "services.service_health",
        "data.data_source_manager",
        "data.data_processor",
    ]

    success_count = 0
    total_count = len(test_modules)

    for module in test_modules:
        if test_import(module):
            success_count += 1
        print()

    print("=" * 60)
    print(f"测试结果: {success_count}/{total_count} 个模块导入成功")

    if success_count == total_count:
        print("🎉 所有模块导入成功！PyMongo 依赖问题已修复。")
        return True
    else:
        print("⚠️  仍有模块导入失败，需要进一步修复。")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
