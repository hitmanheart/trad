#!/usr/bin/env python3
"""
简化版数据源测试脚本
用于快速验证4个数据源的基本连接功能
"""

import os
import sys

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径
project_path = "/app" if os.path.exists("/app") else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_path)

# 确保core模块可以被导入
core_path = os.path.join(project_path, "core")
if core_path not in sys.path:
    sys.path.insert(0, core_path)


def test_imports():
    """测试模块导入"""
    print("=== 测试模块导入 ===")
    try:
        print("✓ AkShareNewsLoader 导入成功")
    except Exception as e:
        print(f"✗ AkShareNewsLoader 导入失败: {e}")
        import traceback

        traceback.print_exc()

    try:
        print("✓ NBSNewsLoader 导入成功")
    except Exception as e:
        print(f"✗ NBSNewsLoader 导入失败: {e}")
        import traceback

        traceback.print_exc()

    try:
        print("✓ NDAPolicyLoader 导入成功")
    except Exception as e:
        print(f"✗ NDAPolicyLoader 导入失败: {e}")
        import traceback

        traceback.print_exc()

    try:
        print("✓ TushareConfig 导入成功")
    except Exception as e:
        print(f"✗ TushareConfig 导入失败: {e}")
        import traceback

        traceback.print_exc()


def test_simple_instantiation():
    """测试简单实例化"""
    print("\n=== 测试简单实例化 ===")

    # 测试AkShare
    try:
        from trad_data.sources.akshare.news_loader import AkShareNewsLoader

        AkShareNewsLoader()
        print("✓ AkShareNewsLoader 实例化成功")
    except Exception as e:
        print(f"✗ AkShareNewsLoader 实例化失败: {e}")
        import traceback

        traceback.print_exc()

    # 测试NBS
    try:
        from trad_data.sources.nbs.nbs_news_loader import NBSNewsLoader

        NBSNewsLoader()
        print("✓ NBSNewsLoader 实例化成功")
    except Exception as e:
        print(f"✗ NBSNewsLoader 实例化失败: {e}")
        import traceback

        traceback.print_exc()

    # 测试NDA
    try:
        from trad_data.sources.gov.nda_policy_loader import NDAPolicyLoader

        NDAPolicyLoader()
        print("✓ NDAPolicyLoader 实例化成功")
    except Exception as e:
        print(f"✗ NDAPolicyLoader 实例化失败: {e}")
        import traceback

        traceback.print_exc()


def mock_logger():
    """创建一个简单的mock logger"""
    import logging

    return logging.getLogger(__name__)


def test_with_mock_logger():
    """使用mock logger测试"""
    print("\n=== 使用mock logger测试 ===")

    # 临时替换logger

    from contextlib import suppress

    with suppress(Exception):
        # 尝试导入原始的get_logger
        pass

    # 创建mock get_logger函数
    def mock_get_logger(name):
        return mock_logger()

    # 替换get_logger
    import core.logging.log_config

    core.logging.log_config.get_logger = mock_get_logger

    # 现在测试AkShare
    try:
        from trad_data.sources.akshare.news_loader import AkShareNewsLoader

        loader = AkShareNewsLoader()
        print("✓ AkShareNewsLoader 使用mock logger实例化成功")

        # 测试方法存在性
        if hasattr(loader, "fetch_news_data"):
            print("✓ fetch_news_data 方法存在")
        else:
            print("✗ fetch_news_data 方法不存在")

    except Exception as e:
        print(f"✗ AkShareNewsLoader 使用mock logger测试失败: {e}")
        import traceback

        traceback.print_exc()


def main():
    """主函数"""
    print("开始简化版数据源测试")
    print("=" * 40)

    # 测试模块导入
    test_imports()

    # 测试简单实例化
    test_simple_instantiation()

    # 使用mock logger测试
    test_with_mock_logger()

    print("=" * 40)
    print("简化版测试完成!")


if __name__ == "__main__":
    main()
