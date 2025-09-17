"""缓存事件通知集成测试

测试统一缓存失效通知机制的功能：
1. 缓存事件发布和订阅
2. 级联失效通知
3. 跨缓存管理器同步
4. 事件过滤和路由
"""

import time

import pytest

from core.data.cache_strategy_manager import CacheLevel, CachePriority, CacheStrategy
from core.data.event_aware_cache_manager import EventAwareCacheManager
from core.events.cache_event_manager import CacheEventManager, get_cache_event_manager
from core.events.event_queue import EventQueue
from core.events.event_types import EventType
from core.events.events import CacheClearEvent, CacheInvalidateEvent, CacheUpdateEvent


class TestCacheEventManager:
    """缓存事件管理器测试"""

    def setup_method(self):
        """测试前设置"""
        self.event_queue = EventQueue()
        self.event_manager = CacheEventManager(self.event_queue)
        self.received_events = []

    def test_event_manager_initialization(self):
        """测试事件管理器初始化"""
        assert self.event_manager is not None
        assert self.event_manager._event_queue is not None
        assert len(self.event_manager._subscribers) == 3

    def test_subscribe_and_unsubscribe(self):
        """测试事件订阅和取消订阅"""

        def callback(event):
            self.received_events.append(event)

        # 订阅事件
        subscriber_id = self.event_manager.subscribe(callback, {EventType.CACHE_INVALIDATE})
        assert subscriber_id is not None

        # 取消订阅
        result = self.event_manager.unsubscribe(subscriber_id)
        assert result is True

        # 重复取消订阅
        result = self.event_manager.unsubscribe(subscriber_id)
        assert result is False

    def test_publish_cache_invalidate_event(self):
        """测试发布缓存失效事件"""

        def callback(event):
            self.received_events.append(event)

        # 订阅失效事件
        self.event_manager.subscribe(callback, {EventType.CACHE_INVALIDATE})

        # 发布失效事件
        result = self.event_manager.publish_cache_invalidate(
            cache_key="test_key",
            cache_type="test_type",
            invalidation_reason="test_reason",
            cascade=True,
        )

        assert result is True

        # 等待异步处理
        time.sleep(0.1)

        assert len(self.received_events) == 1
        event = self.received_events[0]
        assert isinstance(event, CacheInvalidateEvent)
        assert event.cache_key == "test_key"
        assert event.cache_type == "test_type"
        assert event.invalidation_reason == "test_reason"
        assert event.cascade is True

    def test_publish_cache_update_event(self):
        """测试发布缓存更新事件"""

        def callback(event):
            self.received_events.append(event)

        # 订阅更新事件
        self.event_manager.subscribe(callback, {EventType.CACHE_UPDATE})

        # 发布更新事件
        result = self.event_manager.publish_cache_update(
            cache_key="test_key", cache_type="test_type", new_value="test_value", ttl=3600
        )

        assert result is True

        # 等待异步处理
        time.sleep(0.1)

        assert len(self.received_events) == 1
        event = self.received_events[0]
        assert isinstance(event, CacheUpdateEvent)
        assert event.cache_key == "test_key"
        assert event.cache_type == "test_type"
        assert event.new_value == "test_value"
        assert event.ttl == 3600

    def test_publish_cache_clear_event(self):
        """测试发布缓存清理事件"""

        def callback(event):
            self.received_events.append(event)

        # 订阅清理事件
        self.event_manager.subscribe(callback, {EventType.CACHE_CLEAR})

        # 发布清理事件
        result = self.event_manager.publish_cache_clear(
            clear_scope="pattern", pattern="test_*", force=True
        )

        assert result is True

        # 等待异步处理
        time.sleep(0.1)

        assert len(self.received_events) == 1
        event = self.received_events[0]
        assert isinstance(event, CacheClearEvent)
        assert event.clear_scope == "pattern"
        assert event.pattern == "test_*"
        assert event.force is True

    def test_cache_dependency_registration(self):
        """测试缓存依赖关系注册"""
        # 注册依赖关系
        self.event_manager.register_cache_dependency("parent_key", "child_key1")
        self.event_manager.register_cache_dependency("parent_key", "child_key2")

        # 获取依赖键
        dependent_keys = self.event_manager._get_dependent_keys("parent_key")
        assert "child_key1" in dependent_keys
        assert "child_key2" in dependent_keys
        assert len(dependent_keys) == 2

    def test_cascade_invalidation(self):
        """测试级联失效"""

        def callback(event):
            self.received_events.append(event)

        # 注册依赖关系
        self.event_manager.register_cache_dependency("parent_key", "child_key1")
        self.event_manager.register_cache_dependency("parent_key", "child_key2")

        # 订阅失效事件
        self.event_manager.subscribe(callback, {EventType.CACHE_INVALIDATE})

        # 发布级联失效事件
        result = self.event_manager.publish_cache_invalidate(
            cache_key="parent_key", cache_type="test_type", cascade=True
        )

        assert result is True

        # 等待异步处理
        time.sleep(0.1)

        assert len(self.received_events) == 1
        event = self.received_events[0]
        assert "child_key1" in event.affected_keys
        assert "child_key2" in event.affected_keys

    def test_get_stats(self):
        """测试获取统计信息"""
        stats = self.event_manager.get_stats()

        assert "event_stats" in stats
        assert "subscriber_count" in stats
        assert "dependency_count" in stats
        assert "queue_size" in stats

        assert stats["event_stats"]["published"] >= 0
        assert stats["event_stats"]["processed"] >= 0
        assert stats["event_stats"]["failed"] >= 0


class TestEventAwareCacheManager:
    """事件感知缓存管理器测试"""

    def setup_method(self):
        """测试前设置"""
        self.strategy = CacheStrategy(
            name="test_cache",
            ttl_seconds=3600,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            max_size=100,
        )

        # 创建两个缓存管理器用于测试同步
        self.cache_manager1 = EventAwareCacheManager(self.strategy, enable_events=True)
        self.cache_manager2 = EventAwareCacheManager(self.strategy, enable_events=True)

    def teardown_method(self):
        """测试后清理"""
        if hasattr(self, "cache_manager1"):
            self.cache_manager1.disable_cache_events()
        if hasattr(self, "cache_manager2"):
            self.cache_manager2.disable_cache_events()

    def test_cache_manager_initialization(self):
        """测试缓存管理器初始化"""
        assert self.cache_manager1.is_cache_events_enabled() is True
        assert self.cache_manager1._event_manager is not None
        assert self.cache_manager1._subscriber_id is not None

    def test_enable_disable_events(self):
        """测试启用和禁用事件"""
        # 禁用事件
        result = self.cache_manager1.disable_cache_events()
        assert result is True
        assert self.cache_manager1.is_cache_events_enabled() is False

        # 重新启用事件
        result = self.cache_manager1.enable_cache_events()
        assert result is True
        assert self.cache_manager1.is_cache_events_enabled() is True

    def test_cache_synchronization(self):
        """测试缓存同步"""
        # 在第一个缓存管理器中设置值
        self.cache_manager1.set("sync_key", "sync_value")
        self.cache_manager2.set("sync_key", "old_value")

        # 等待事件处理
        time.sleep(0.2)

        # 通过事件失效第一个缓存管理器的值
        self.cache_manager1.invalidate_with_dependencies("sync_key", "test_sync")

        # 等待事件处理
        time.sleep(0.2)

        # 验证第二个缓存管理器的值也被清除
        assert self.cache_manager2.exists("sync_key") is False

    def test_dependency_invalidation(self):
        """测试依赖失效"""
        # 注册依赖关系
        self.cache_manager1.register_cache_dependency("parent", "child1")
        self.cache_manager1.register_cache_dependency("parent", "child2")

        # 设置缓存值
        self.cache_manager1.set("parent", "parent_value")
        self.cache_manager1.set("child1", "child1_value")
        self.cache_manager1.set("child2", "child2_value")

        self.cache_manager2.set("parent", "parent_value")
        self.cache_manager2.set("child1", "child1_value")
        self.cache_manager2.set("child2", "child2_value")

        # 等待设置完成
        time.sleep(0.1)

        # 使父缓存失效
        self.cache_manager1.invalidate_with_dependencies("parent")

        # 等待级联失效处理
        time.sleep(0.2)

        # 验证依赖项也被清除
        assert self.cache_manager2.exists("parent") is False
        assert self.cache_manager2.exists("child1") is False
        assert self.cache_manager2.exists("child2") is False

    def test_batch_operations_with_events(self):
        """测试批量操作的事件通知"""
        # 设置多个缓存值
        keys = ["batch_key1", "batch_key2", "batch_key3"]
        for key in keys:
            self.cache_manager1.set(key, f"value_{key}")
            self.cache_manager2.set(key, f"value_{key}")

        # 等待设置完成
        time.sleep(0.1)

        # 批量删除
        deleted_count = self.cache_manager1.delete_many(keys)
        assert deleted_count == len(keys)

        # 等待事件处理
        time.sleep(0.2)

        # 验证第二个缓存管理器的值也被清除
        for key in keys:
            assert self.cache_manager2.exists(key) is False

    def test_pattern_clear_with_events(self):
        """测试模式清理的事件通知"""
        # 设置匹配模式的缓存值
        pattern_keys = ["pattern_key1", "pattern_key2", "pattern_other"]
        for key in pattern_keys:
            self.cache_manager1.set(key, f"value_{key}")
            self.cache_manager2.set(key, f"value_{key}")

        # 设置不匹配模式的缓存值
        other_key = "other_key"
        self.cache_manager1.set(other_key, "other_value")
        self.cache_manager2.set(other_key, "other_value")

        # 等待设置完成
        time.sleep(0.1)

        # 按模式清理
        cleared_count = self.cache_manager1.clear_pattern("pattern_*")
        assert cleared_count > 0

        # 等待事件处理
        time.sleep(0.2)

        # 验证匹配模式的键被清除，其他键保留
        for key in pattern_keys:
            if key.startswith("pattern_"):
                assert self.cache_manager2.exists(key) is False
        assert self.cache_manager2.exists(other_key) is True

    def test_event_stats(self):
        """测试事件统计"""
        # 执行一些缓存操作
        self.cache_manager1.set("stats_key", "stats_value")
        self.cache_manager1.delete("stats_key")

        # 等待事件处理
        time.sleep(0.1)

        # 获取统计信息
        stats = self.cache_manager1.get_event_stats()

        assert "event_stats" in stats
        assert stats["event_stats"]["published"] > 0

    def test_error_handling(self):
        """测试错误处理"""

        # 模拟事件处理错误
        def error_callback(event):
            raise Exception("Test error")

        event_manager = get_cache_event_manager()
        event_manager.subscribe(error_callback, {EventType.CACHE_INVALIDATE})

        # 发布事件，应该不会因为回调错误而崩溃
        result = self.cache_manager1.invalidate_with_dependencies("error_key")
        assert result is True

        # 等待错误处理
        time.sleep(0.1)

        # 验证统计信息记录了失败
        stats = event_manager.get_stats()
        assert stats["event_stats"]["failed"] > 0


class TestCacheEventIntegration:
    """缓存事件集成测试"""

    def test_multiple_cache_managers_sync(self):
        """测试多个缓存管理器同步"""
        # 创建不同策略的缓存管理器
        strategy1 = CacheStrategy(
            name="cache1",
            ttl_seconds=3600,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.HIGH,
            max_size=50,
        )
        strategy2 = CacheStrategy(
            name="cache2",
            ttl_seconds=1800,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            max_size=100,
        )

        cache1 = EventAwareCacheManager(strategy1, enable_events=True)
        cache2 = EventAwareCacheManager(strategy2, enable_events=True)

        try:
            # 在两个缓存中设置相同的键
            cache1.set("shared_key", "value1")
            cache2.set("shared_key", "value2")

            # 等待设置完成
            time.sleep(0.1)

            # 从第一个缓存失效
            cache1.invalidate_with_dependencies("shared_key")

            # 等待事件处理
            time.sleep(0.2)

            # 验证两个缓存都被清除
            assert cache1.exists("shared_key") is False
            assert cache2.exists("shared_key") is False

        finally:
            cache1.disable_cache_events()
            cache2.disable_cache_events()

    def test_cross_type_invalidation(self):
        """测试跨类型失效"""
        # 创建不同类型的缓存管理器
        data_strategy = CacheStrategy(
            name="data_cache",
            ttl_seconds=3600,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.HIGH,
            max_size=100,
        )
        ui_strategy = CacheStrategy(
            name="ui_cache",
            ttl_seconds=300,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.LOW,
            max_size=50,
        )

        data_cache = EventAwareCacheManager(data_strategy, enable_events=True)
        ui_cache = EventAwareCacheManager(ui_strategy, enable_events=True)

        try:
            # 建立跨类型依赖关系
            data_cache.register_cache_dependency("data:symbol_AAPL", "ui:status_AAPL")

            # 设置缓存
            data_cache.set("data:symbol_AAPL", {"price": 150.0})
            ui_cache.set("ui:status_AAPL", {"display": "active"})

            # 等待设置完成
            time.sleep(0.1)

            # 数据更新导致失效
            data_cache.invalidate_with_dependencies("data:symbol_AAPL")

            # 等待级联失效
            time.sleep(0.2)

            # 验证UI缓存也被清除
            assert data_cache.exists("data:symbol_AAPL") is False
            assert ui_cache.exists("ui:status_AAPL") is False

        finally:
            data_cache.disable_cache_events()
            ui_cache.disable_cache_events()

    @pytest.mark.performance
    def test_event_performance(self):
        """测试事件性能"""
        strategy = CacheStrategy(
            name="perf_cache",
            ttl_seconds=3600,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            max_size=1000,
        )

        cache = EventAwareCacheManager(strategy, enable_events=True)

        try:
            start_time = time.time()

            # 执行大量缓存操作
            for i in range(100):
                cache.set(f"perf_key_{i}", f"value_{i}")

            for i in range(50):
                cache.delete(f"perf_key_{i}")

            end_time = time.time()
            duration = end_time - start_time

            # 验证性能在合理范围内（应该在1秒内完成）
            assert duration < 1.0

            # 等待事件处理完成
            time.sleep(0.5)

            # 验证统计信息
            stats = cache.get_event_stats()
            assert stats["event_stats"]["published"] >= 150  # 100 set + 50 delete

        finally:
            cache.disable_cache_events()
