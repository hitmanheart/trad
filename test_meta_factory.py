#!/usr/bin/env python3
"""测试MetaManagerFactory创建IndexDataMetaManager的问题"""

from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory


def test_meta_factory():
    print("=== 测试MetaManagerFactory创建IndexDataMetaManager ===")

    # 1. 检查支持的类型
    supported_types = MetaManagerFactory.get_supported_types()
    print(f"支持的类型: {supported_types}")

    # 2. 检查index_daily是否在支持列表中
    if "index_daily" in supported_types:
        print("✓ index_daily 在支持列表中")
    else:
        print("✗ index_daily 不在支持列表中")

    # 3. 测试使用字符串创建
    print("\n--- 测试字符串方式创建 ---")
    try:
        manager1 = MetaManagerFactory.get_manager("index_daily")
        if manager1:
            print(f"✓ 字符串方式创建成功: {type(manager1)}")
            print(f"  管理器数据类型: {getattr(manager1, 'data_type', 'N/A')}")
        else:
            print("✗ 字符串方式创建返回None")
    except Exception as e:
        print(f"✗ 字符串方式创建失败: {e}")
        import traceback

        traceback.print_exc()

    # 4. 测试使用枚举创建
    print("\n--- 测试枚举方式创建 ---")
    try:
        manager2 = MetaManagerFactory.get_manager(DataType.INDEX_DAILY)
        if manager2:
            print(f"✓ 枚举方式创建成功: {type(manager2)}")
            print(f"  管理器数据类型: {getattr(manager2, 'data_type', 'N/A')}")
        else:
            print("✗ 枚举方式创建返回None")
    except Exception as e:
        print(f"✗ 枚举方式创建失败: {e}")
        import traceback

        traceback.print_exc()

    # 5. 检查DataType枚举值
    print("\n--- DataType.INDEX_DAILY 信息 ---")
    print(f"DataType.INDEX_DAILY.value: {DataType.INDEX_DAILY.value}")
    print(f"DataType.INDEX_DAILY: {DataType.INDEX_DAILY}")

    # 6. 检查管理器类映射
    print("\n--- 管理器类映射检查 ---")
    manager_classes = MetaManagerFactory._manager_classes
    if DataType.INDEX_DAILY.value in manager_classes:
        manager_class = manager_classes[DataType.INDEX_DAILY.value]
        print(f"✓ 找到管理器类: {manager_class}")
    else:
        print("✗ 未找到管理器类映射")
        print(f"  可用的映射: {list(manager_classes.keys())}")


if __name__ == "__main__":
    test_meta_factory()
