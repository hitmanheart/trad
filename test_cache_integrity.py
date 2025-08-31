#!/usr/bin/env python3
"""
缓存系统完整性测试
验证缓存路径统一后的系统状态
"""

import os
import sys

from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from config.config_manager import get_config
from trad_data.data_cache import DataCache


def test_cache_system():
    """测试缓存系统"""
    print("=== 缓存系统完整性测试 ===")

    # 测试1: DataCache默认初始化
    try:
        dc = DataCache()
        print("✅ DataCache初始化成功")
        print(f"📁 缓存目录: {dc.cache_dir}")
        print(f"📁 绝对路径: {os.path.abspath(dc.cache_dir)}")
    except Exception as e:
        print(f"❌ DataCache初始化失败: {e}")
        return False

    # 测试2: 配置系统
    try:
        config = get_config()
        cache_config = config.get("cache", {})
        configured_dir = cache_config.get("cache_dir", "./trad_data/cache")
        print("✅ 配置系统读取成功")
        print(f"📁 配置缓存目录: {configured_dir}")
    except Exception as e:
        print(f"❌ 配置系统读取失败: {e}")
        return False

    # 测试3: 目录存在性
    cache_path = Path(dc.cache_dir)
    if cache_path.exists():
        print(f"✅ 缓存目录存在: {cache_path}")
        # 列出子目录
        subdirs = [d.name for d in cache_path.iterdir() if d.is_dir()]
        print(f"📂 子目录: {subdirs}")
    else:
        print(f"❌ 缓存目录不存在: {cache_path}")
        return False

    # 测试4: 写入测试
    try:
        test_key = "test_integrity"
        test_data = {"message": "缓存系统测试", "timestamp": "2025-08-31"}
        dc.set(test_key, test_data)
        retrieved = dc.get(test_key)
        if retrieved == test_data:
            print("✅ 缓存读写测试通过")
        else:
            print("❌ 缓存读写测试失败")
            return False
    except Exception as e:
        print(f"❌ 缓存读写测试异常: {e}")
        return False

    print("\n=== 所有测试通过 ✅ ===")
    return True


if __name__ == "__main__":
    success = test_cache_system()
    sys.exit(0 if success else 1)
