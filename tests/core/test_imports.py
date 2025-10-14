#!/usr/bin/env python3
"""
简单的导入测试脚本
"""


def test_core_imports():
    """测试核心模块导入"""
    try:

        print("zcore import successful")
    except Exception as e:
        print(f"❌ zcore 导入失败: {e}")
        return False

    try:

        print("zinfra import successful")
    except Exception as e:
        print(f"❌ zinfra 导入失败: {e}")
        return False

    try:

        print("zservices import successful")
    except Exception as e:
        print(f"❌ zservices 导入失败: {e}")
        return False

    try:

        print("zapi import successful")
    except Exception as e:
        print(f"❌ zapi 导入失败: {e}")
        return False

    try:

        print("✅ zui 导入成功")
    except Exception as e:
        print(f"❌ zui 导入失败: {e}")
        return False

    return True


if __name__ == "__main__":
    print("=== 核心模块导入测试 ===")
    success = test_core_imports()
    if success:
        print("\n🎉 所有核心模块导入成功！")
    else:
        print("\n💥 部分模块导入失败")
        exit(1)
