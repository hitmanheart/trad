#!/usr/bin/env python3
"""
缓存配置模板

使用建议：
1. 开发环境：仅使用内存缓存（最快、最稳定）
2. 生产环境：内存+Redis（平衡性能与持久化）
3. 大数据环境：三级缓存全部启用
"""

CACHE_CONFIG = {
    # 开发环境配置（推荐）
    "dev": {
        "disable_redis": True,
        "disable_mongo": True,
        "memory_capacity": 1000,
        "enable_biz_cache": True,
    },
    # 生产环境配置
    "prod": {
        "disable_redis": False,
        "disable_mongo": False,
        "memory_capacity": 10000,
        "redis": {"host": "redis", "port": 6379, "db": 0},
        "mongo": {"host": "mongo", "port": 27017, "db": "stock_data"},
        "enable_biz_cache": True,
    },
    # 测试环境配置
    "test": {
        "disable_redis": True,
        "disable_mongo": True,
        "memory_capacity": 100,
        "enable_biz_cache": False,  # 测试时关闭业务缓存
    },
}


def get_cache_config(env="dev"):
    """获取指定环境的缓存配置"""
    return CACHE_CONFIG.get(env, CACHE_CONFIG["dev"])
