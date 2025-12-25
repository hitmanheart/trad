#!/usr/bin/env python3
"""缓存事件演示脚本

演示事件驱动缓存系统的核心功能，
1. 缓存更新事件广播
2. 缓存失效事件传播
3. 跨缓存级别的同步
4. 级联失效传播
"""

import time

from zinfra.logging.log_config import get_logger
from zinfra.persistence.cache_strategy_manager import (
    CacheLevel,
    CachePriority,
    CacheStrategy,
    get_cache_strategy_manager,
)
from zservices.events.cache_event_manager import get_cache_event_manager


def demo_cache_events():
    """演示缓存事件机制"""
    logger = get_logger("CacheEventsDemo")
    logger.info("=== 缓存事件演示脚本 ===")

    # 1. 获取缓存策略管理器
    strategy_manager = get_cache_strategy_manager()

    # 2. 注册缓存策略
    user_strategy = CacheStrategy(
        name="user_cache",
        ttl_seconds=300,
        level=CacheLevel.HYBRID,
        priority=CachePriority.HIGH,
    )

    product_strategy = CacheStrategy(
        name="product_cache",
        ttl_seconds=600,
        level=CacheLevel.MEMORY_ONLY,
        priority=CachePriority.MEDIUM,
    )

    strategy_manager.register_strategy(user_strategy)
    strategy_manager.register_strategy(product_strategy)

    # 3. 获取缓存管理器实例
    user_cache = strategy_manager.get_cache_manager("user_cache")
    product_cache = strategy_manager.get_cache_manager("product_cache")

    logger.info(f"用户缓存事件启用? {user_cache.is_cache_events_enabled()}")
    logger.info(f"产品缓存事件启用? {product_cache.is_cache_events_enabled()}")

    # 4. 设置缓存依赖关系
    product_cache.register_cache_dependency("user:123")
    logger.info("已注册缓存依赖: 产品缓存依赖用户数据")

    # 5. 演示缓存更新事件广播
    logger.info("\n--- 演示缓存更新事件 ---")
    user_cache.set("user:123", {"name": "张三", "level": "VIP"})
    product_cache.set("product:456", {"name": "产品A", "price": 100})

    # 6. 演示缓存失效级联传播
    logger.info("\n--- 演示缓存失效级联传播 ---")
    logger.info("模拟用户缓存失效，触发产品缓存级联失效...")
    user_cache.delete("user:123")

    # 等待事件处理
    time.sleep(0.1)

    # 7. 验证级联失效效果
    user_data = user_cache.get("user:123")
    product_data = product_cache.get("user:123")  # 模拟依赖数据是否被清除
    logger.info(f"用户数据查询结果: {user_data}")
    logger.info(f"产品缓存中依赖数据: {product_data}")

    # 8. 演示批量删除
    logger.info("\n--- 演示批量删除 ---")
    user_cache.set("user:124", {"name": "李四"})
    user_cache.set("user:125", {"name": "王五"})

    deleted_count = user_cache.delete_many(["user:124", "user:125"])
    logger.info(f"批量删除了 {deleted_count} 个缓存项")

    # 9. 演示模式清除
    logger.info("\n--- 演示模式清除 ---")
    user_cache.set("temp:001", "临时数据1")
    user_cache.set("temp:002", "临时数据2")

    cleared_count = user_cache.clear_pattern("temp:*")
    logger.info(f"清除了 {cleared_count} 个缓存项")

    # 10. 获取缓存统计信息
    logger.info("\n--- 缓存统计信息 ---")
    user_stats = user_cache.get_stats()
    product_stats = product_cache.get_stats()

    logger.info(f"用户缓存统计: 命中={user_stats.hits}, 未命中={user_stats.misses}")
    logger.info(f"产品缓存统计: 命中={product_stats.hits}, 未命中={product_stats.misses}")

    # 11. 获取事件系统统计
    event_manager = get_cache_event_manager()
    event_stats = event_manager.get_stats()

    logger.info("\n--- 事件系统统计 ---")
    logger.info(f"订阅者数量: {event_stats.get('total_subscribers', 0)}")
    logger.info(f"发布事件总数: {event_stats.get('events_published', 0)}")
    logger.info(f"处理事件总数: {event_stats.get('events_processed', 0)}")
    logger.info(f"事件统计详情: {event_stats}")

    logger.info("\n=== 演示完成 ===")


if __name__ == "__main__":
    demo_cache_events()
