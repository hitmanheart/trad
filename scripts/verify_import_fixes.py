#!/usr/bin/env python3
"""验证所有导入修复是否成功

此脚本用于验证之前修复的所有导入问题。
应该在Docker环境中运行以确保所有依赖可用。
"""

import sys
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

def test_share_types_imports():
    """测试 share.types 导入"""
    print("1. 测试 share.types 核心导入...")
    try:
        from share.types import (
            CacheLevel,
            CacheStrategy,
            DataFormat,
            DataSource,
            DataStatus,
            DataStatusLevel,
            DataType,
            OperationType,
            ValidationIssue,
            ValidationReport,
            ValidationResultEnum,
            ValidationSeverity,
        )
        print("   ✓ share.types 所有类型导入成功")
        return True
    except ImportError as e:
        print(f"   ✗ 导入失败: {e}")
        return False


def test_cache_manager_import():
    """测试 i_cache_manager 导入"""
    print("2. 测试 share.interfaces.i_cache_manager 导入...")
    try:
        # 直接导入模块避免 __init__.py 的依赖问题
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'i_cache_manager',
            'share/interfaces/i_cache_manager.py'
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        print("   ✓ i_cache_manager.py 导入成功")
        return True
    except Exception as e:
        print(f"   ✗ 导入失败: {e}")
        return False


def test_service_registration_generic():
    """测试 ServiceRegistration 泛型支持"""
    print("3. 测试 ServiceRegistration 泛型支持...")
    try:
        from share.types.service_types import ServiceRegistration
        # 测试泛型语法
        type_hint = ServiceRegistration[str]
        print("   ✓ ServiceRegistration[T] 泛型语法支持正常")
        print(f"     类型: {type_hint}")
        return True
    except Exception as e:
        print(f"   ✗ 泛型支持失败: {e}")
        return False


def test_lifecycle_hooks_mixin():
    """测试 LifecycleHooksMixin 导入"""
    print("4. 测试 LifecycleHooksMixin 导入...")
    try:
        from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin
        print("   ✓ LifecycleHooksMixin 导入成功")
        return True
    except ImportError as e:
        print(f"   ✗ 导入失败: {e}")
        return False


def test_unified_base_manager():
    """测试 unified_base_manager 导入"""
    print("5. 测试 zinfra.base.unified_base_manager 导入...")
    try:
        from zinfra.base.unified_base_manager import BaseManager, UnifiedManager
        print("   ✓ BaseManager 和 UnifiedManager 导入成功")
        return True
    except ImportError as e:
        print(f"   ✗ 导入失败: {e}")
        return False


def test_no_old_imports():
    """验证不再有旧的错误导入"""
    print("6. 验证不再有 share.types.data_types 导入...")
    import subprocess
    result = subprocess.run(
        ['grep', '-rn', 'from share\\.types\\.data_types import',
         '--include=*.py', '.'],
        cwd=project_root,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print("   ✓ 未发现错误导入路径")
        return True
    else:
        lines = result.stdout.strip().split('\n')
        print(f"   ✗ 发现 {len(lines)} 个错误导入:")
        for line in lines[:5]:  # 只显示前5个
            print(f"     {line}")
        return False


def main():
    """主函数"""
    print("=" * 70)
    print("导入修复验证脚本")
    print("=" * 70)
    print()

    tests = [
        test_share_types_imports,
        test_cache_manager_import,
        test_service_registration_generic,
        test_lifecycle_hooks_mixin,
        test_unified_base_manager,
        test_no_old_imports,
    ]

    results = []
    for test in tests:
        try:
            result = test()
            results.append(result)
        except Exception as e:
            print(f"   ✗ 测试执行失败: {e}")
            results.append(False)
        print()

    # 统计结果
    passed = sum(results)
    total = len(results)

    print("=" * 70)
    print(f"测试结果: {passed}/{total} 通过")
    print("=" * 70)

    if passed == total:
        print("✓ 所有导入修复验证通过!")
        return 0
    else:
        print("✗ 部分测试失败,请检查上述错误")
        return 1


if __name__ == '__main__':
    sys.exit(main())
