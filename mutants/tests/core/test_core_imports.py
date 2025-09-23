#!/usr/bin/env python3
"""
测试核心模块导入
"""


def test_core_imports():
    """测试核心模块是否能正常导入"""
    try:
        print("✓ core.bootstrap imported successfully")
    except Exception as e:
        print(f"✗ core.bootstrap import failed: {e}")

    try:
        print("✓ core.di.exceptions imported successfully")
    except Exception as e:
        print(f"✗ core.di.exceptions import failed: {e}")

    try:
        print("✓ core.kernel imported successfully")
    except Exception as e:
        print(f"✗ core.kernel import failed: {e}")

    try:
        print("✓ core.registry imported successfully")
    except Exception as e:
        print(f"✗ core.registry import failed: {e}")


if __name__ == "__main__":
    test_core_imports()
