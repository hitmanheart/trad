#!/usr/bin/env python3
"""
简化版数据源测试脚本
用于快速验证4个数据源的基本连接功能
"""

import logging
import os
import sys

from contextlib import suppress

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径
core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# 确保core模块可以被导入
sys.path.insert(0, core_path)

# 一次性导入所有需要的模块
try:
    from trad_data.sources.akshare.news_loader import AkShareNewsLoader

    print("✓ AkShareNewsLoader 导入成功")
except Exception as e:
    print(f"✗ AkShareNewsLoader 导入失败: {e}")
    AkShareNewsLoader = None

try:
    from trad_data.sources.nbs.nbs_news_loader import NBSNewsLoader

    print("✓ NBSNewsLoader 导入成功")
except Exception as e:
    print(f"✗ NBSNewsLoader 导入失败: {e}")
    NBSNewsLoader = None

try:
    from trad_data.sources.gov.nda_policy_loader import NDAPolicyLoader

    print("✓ NDAPolicyLoader 导入成功")
except Exception as e:
    print(f"✗ NDAPolicyLoader 导入失败: {e}")
    NDAPolicyLoader = None

try:
    from core.data.data_source.tushare_config import TushareConfig

    print("✓ TushareConfig 导入成功")
except Exception as e:
    print(f"✗ TushareConfig 导入失败: {e}")
    TushareConfig = None


def test_simple_instantiation():
    """测试简单实例化"""
    print("\n=== 测试简单实例化 ===")

    # 测试AkShare
    if AkShareNewsLoader:
        try:
            AkShareNewsLoader()
            print("✓ AkShareNewsLoader 实例化成功")
        except Exception as e:
            print(f"✗ AkShareNewsLoader 实例化失败: {e}")

    # 测试NBS
    if NBSNewsLoader:
        try:
            NBSNewsLoader()
            print("✓ NBSNewsLoader 实例化成功")
        except Exception as e:
            print(f"✗ NBSNewsLoader 实例化失败: {e}")

    # 测试NDA
    if NDAPolicyLoader:
        try:
            NDAPolicyLoader()
            print("✓ NDAPolicyLoader 实例化成功")
        except Exception as e:
            print(f"✗ NDAPolicyLoader 实例化失败: {e}")


def mock_logger():
    """创建一个简单的mock logger"""
    return logging.getLogger(__name__)


def test_with_mock_logger():
    """使用mock logger测试"""
    print("\n=== 使用mock logger测试 ===")

    # 临时替换logger
    original_get_logger = None
    with suppress(Exception):
        # 尝试导入原始的get_logger
        from core.logging.log_config import get_logger

        original_get_logger = get_logger

    # 创建mock get_logger函数
    def mock_get_logger(name):
        return mock_logger()

    # 替换get_logger
    try:
        import core.logging.log_config

        core.logging.log_config.get_logger = mock_get_logger

        # 现在测试AkShare
        if AkShareNewsLoader:
            try:
                loader = AkShareNewsLoader()
                print("✓ AkShareNewsLoader 使用mock logger实例化成功")

                # 测试方法存在性
                if hasattr(loader, "fetch_news_data"):
                    print("✓ fetch_news_data 方法存在")
                else:
                    print("✗ fetch_news_data 方法不存在")

            except Exception as e:
                print(f"✗ AkShareNewsLoader 使用mock logger测试失败: {e}")
    finally:
        # 恢复
        if original_get_logger:
            import core.logging.log_config

            core.logging.log_config.get_logger = original_get_logger


def main():
    """主函数"""
    print("开始简化版数据源测试")
    print("=" * 40)

    # 测试简单实例化
    test_simple_instantiation()

    # 使用mock logger测试
    test_with_mock_logger()

    print("=" * 40)
    print("简化版测试完成!")


if __name__ == "__main__":
    main()
