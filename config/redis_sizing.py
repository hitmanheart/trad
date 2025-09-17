#!/usr/bin/env python3
"""
Redis缓存容量规划
基于GB级数据量的Redis配置建议
"""

# 数据量估算
DATA_ESTIMATION = {
    "stock_data": {
        "stocks": 5000,
        "days": 750,
        "bytes_per_record": 70,
        "total_raw": "262.5MB",
        "with_indexes": "~400MB",
    },
    "fundamental_data": {"stocks": 5000, "quarters": 12, "bytes_per_record": 500, "total": "30MB"},
    "news_data": {
        "daily_articles": 1000,
        "days": 750,
        "bytes_per_article": 2000,
        "total": "~1.5GB",
    },
}

# Redis内存配置建议
REDIS_CONFIGS = {
    "development": {
        "memory_limit": "256MB",
        "maxmemory_policy": "allkeys-lru",
        "use_cases": ["开发测试", "小规模回测"],
        "estimated_data": "50-100MB",
    },
    "production": {
        "memory_limit": "2GB",
        "maxmemory_policy": "allkeys-lru",
        "use_cases": ["全量数据", "高频缓存", "AI模型缓存"],
        "estimated_data": "1-1.5GB",
    },
    "enterprise": {
        "memory_limit": "8GB",
        "maxmemory_policy": "volatile-lru",
        "use_cases": ["历史数据", "多策略并行", "集群部署"],
        "estimated_data": "5GB+",
    },
}


def recommend_redis_config(env="production", data_gb=2):
    """根据数据量推荐Redis配置"""
    pass
    # if data_gb <= 0.5:
    # elif data_gb <= 3:
    # else:

    # 缓存命中率优化
    return REDIS_CONFIGS.get(env, REDIS_CONFIGS["production"])


# 缓存策略配置
CACHE_STRATEGIES = {
    "股票数据": {
        "ttl": 86400,  # 24小时
        "pattern": "stock:{symbol}:{date}",
        "priority": "high",
    },
    "市场环境": {
        "ttl": 3600,  # 1小时
        "pattern": "market_state:{hash}",
        "priority": "high",
    },
    "AI模型": {
        "ttl": 7200,  # 2小时
        "pattern": "model:{name}:{version}",
        "priority": "medium",
    },
    "新闻数据": {
        "ttl": 1800,  # 30分钟
        "pattern": "news:{date}:{source}",
        "priority": "low",
    },
}

# 内存优化建议
OPTIMIZATION_SETTINGS = {
    "compression": True,  # 启用Redis压缩
    "serialization": "msgpack",  # 比JSON更高效
    "batch_operations": True,  # 批量读写
    "pipeline": True,  # 管道操作减少网络开销
}
