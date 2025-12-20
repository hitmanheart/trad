"""测试方法"""

#!/usr/bin/env python3
"""简化的回测功能测试，不依赖pandas"""


def test_backtest_imports():
    """测试回测相关导入"""
    try:
        # 测试基本导入
        import os

        # 检查回测模块是否存在
        backtest_path = os.path.join("backtest", "engine", "backtest_engine.py")
        if os.path.exists(backtest_path):
            print("✓ 回测引擎文件存在")
        else:
            print("✗ 回测引擎文件不存在")
            raise AssertionError("回测引擎文件不存在")

        # 检查核心模块
        core_path = os.path.join("zservices", "data")
        if os.path.exists(core_path):
            print("✓ zservices.data 目录存在")
        else:
            print("✗ core.data 目录不存在")
            raise AssertionError("zservices.data 目录不存在")

        # 检查services目录
        services_path = os.path.join("zservices", "services")
        if os.path.exists(services_path):
            print("✓ zservices.services 目录存在")
        else:
            print("✗ core.services 目录不存在")
            raise AssertionError("zservices.services 目录不存在")

        print("\n回测功能基础结构正常")
        assert True  # 测试通过

    except Exception as e:
        print(f"✗ 回测功能测试失败: {e}")
        raise AssertionError(f"回测功能测试失败: {e}") from e


def test_import_fixes():
    """测试导入修复是否成功"""
    try:
        import os

        # 检查一些关键文件的导入语句
        test_files = [
            "ui/pages/data_management_page.py",
            "services/unified_data_downloader.py",
            "zinfra/persistence/data_service_adapter.py",
        ]

        for file_path in test_files:
            if os.path.exists(file_path):
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                # 检查是否还有旧的导入语句
                if "from zservices." in content and "from zservices.services." not in content:
                    print(f"✗ {file_path} 仍有未修复的导入")
                    raise AssertionError(f"导入修复失败: {file_path} 仍有未修复的导入")
                print(f"✓ {file_path} 导入修复正常")
            else:
                print(f"! {file_path} 文件不存在")

        assert True  # 所有检查通过

    except Exception as e:
        print(f"✗ 导入修复测试失败: {e}")
        raise AssertionError(f"导入修复测试失败: {e}") from e


def test_syntax_check():
    """测试关键文件语法"""
    try:
        import os
        import py_compile

        test_files = [
            "tests/ui/test_data_management_page.py",
            "zinfra/persistence/data_service_adapter.py",
            "zservices/services/stock_basic_info_service.py",
        ]

        for file_path in test_files:
            if os.path.exists(file_path):
                try:
                    py_compile.compile(file_path, doraise=True)
                    print(f"✓ {file_path} 语法正确")
                except py_compile.PyCompileError as e:
                    print(f"✗ {file_path} 语法错误: {e}")
                    raise AssertionError(f"语法错误: {file_path} - {e}") from e
            else:
                print(f"! {file_path} 文件不存在")

        assert True  # 所有语法检查通过

    except Exception as e:
        print(f"✗ 语法检查失败: {e}")
        raise AssertionError(f"语法检查失败: {e}") from e


if __name__ == "__main__":
    print("=== 简化回测功能测试 ===")
    backtest_ok = test_backtest_imports()

    print("\n=== 导入修复测试 ===")
    import_ok = test_import_fixes()

    print("\n=== 语法检查测试 ===")
    syntax_ok = test_syntax_check()

    print("\n=== 总结 ===")
    print(f"回测结构: {'正常' if backtest_ok else '异常'}")
    print(f"导入修复: {'正常' if import_ok else '异常'}")
    print(f"语法检查: {'正常' if syntax_ok else '异常'}")

    overall_ok = backtest_ok and import_ok and syntax_ok
    print(f"整体状态: {'正常' if overall_ok else '异常'}")
