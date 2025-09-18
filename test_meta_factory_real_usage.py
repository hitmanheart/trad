#!/usr/bin/env python3
"""
测试MetaManagerFactory在真实使用场景中的表现
模拟unified_data_status_service中的调用方式
"""

import sys

sys.path.append("/app")

from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory


def test_real_usage_scenarios():
    """测试真实使用场景"""
    print("=== 测试MetaManagerFactory真实使用场景 ===")

    # 测试场景1: unified_data_status_service中的调用方式
    print("\n1. 测试unified_data_status_service调用方式:")
    test_data_types = ["stock", "index_daily", "fund_data"]

    for data_type in test_data_types:
        print(f"\n  测试数据类型: {data_type}")
        try:
            manager = MetaManagerFactory.get_manager(data_type)
            if manager:
                print(f"    ✓ 成功创建管理器: {type(manager).__name__}")

                # 测试关键方法调用
                try:
                    file_count = manager.get_file_count()
                    print(f"    ✓ get_file_count(): {file_count}")
                except Exception as e:
                    print(f"    ✗ get_file_count()失败: {e}")

                try:
                    latest_date = manager.get_latest_data_date()
                    print(f"    ✓ get_latest_data_date(): {latest_date}")
                except Exception as e:
                    print(f"    ✗ get_latest_data_date()失败: {e}")

            else:
                print("    ✗ 管理器创建失败: 返回None")

        except Exception as e:
            print(f"    ✗ 异常: {e}")

    # 测试场景2: 检查管理器类映射
    print("\n2. 检查管理器类映射:")
    print(f"  支持的数据类型: {list(MetaManagerFactory._manager_classes.keys())}")

    # 测试场景3: 检查DataType枚举转换
    print("\n3. 测试DataType枚举转换:")
    try:
        enum_value = DataType.INDEX_DAILY
        print(f"  DataType.INDEX_DAILY = {enum_value}")
        print(f"  DataType.INDEX_DAILY.value = {enum_value.value}")

        # 测试枚举作为参数
        manager = MetaManagerFactory.get_manager(enum_value)
        if manager:
            print(f"  ✓ 使用枚举创建成功: {type(manager).__name__}")
        else:
            print("  ✗ 使用枚举创建失败")

    except Exception as e:
        print(f"  ✗ 枚举转换异常: {e}")

    # 测试场景4: 检查实例缓存
    print("\n4. 测试实例缓存:")
    manager1 = MetaManagerFactory.get_manager("index_daily")
    manager2 = MetaManagerFactory.get_manager("index_daily")

    if manager1 and manager2:
        if manager1 is manager2:
            print("  ✓ 实例缓存正常工作 (同一实例)")
        else:
            print("  ✗ 实例缓存失效 (不同实例)")
    else:
        print("  ✗ 管理器创建失败")

    print(f"\n  当前缓存的实例: {list(MetaManagerFactory._instances.keys())}")


if __name__ == "__main__":
    test_real_usage_scenarios()
