"""统一缓存策略管理器单元测试

测试缓存策略管理器的核心功能：
1. 缓存策略配置和管理
2. 统一缓存管理器的CRUD操作
3. 缓存统计和指标收集
4. 配置文件的加载和保存
"""

import json
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from core.data.cache_strategy_manager import (
    CacheLevel,
    CacheMetrics,
    CachePriority,
    CacheStrategy,
    CacheStrategyManager,
    UnifiedCacheManager,
)
from core.interfaces.i_cache_manager import CacheStats


class TestCacheStrategy:
    """缓存策略配置测试"""

    def test_cache_strategy_creation(self):
        """测试缓存策略创建"""
        strategy = CacheStrategy(
            name="test_strategy",
            ttl_seconds=300,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            description="测试策略",
        )

        assert strategy.name == "test_strategy"
        assert strategy.ttl_seconds == 300
        assert strategy.level == CacheLevel.MEMORY_ONLY
        assert strategy.priority == CachePriority.MEDIUM
        assert strategy.description == "测试策略"

    def test_cache_strategy_validation(self):
        """测试缓存策略参数验证"""
        # TTL必须大于0
        with pytest.raises(ValueError, match="TTL必须大于0"):
            CacheStrategy(
                name="invalid_ttl",
                ttl_seconds=0,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.LOW,
            )

        # max_size必须大于0
        with pytest.raises(ValueError, match="最大大小必须大于0"):
            CacheStrategy(
                name="invalid_size",
                ttl_seconds=300,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.LOW,
                max_size=0,
            )


class TestUnifiedCacheManager:
    """统一缓存管理器测试"""

    @pytest.fixture
    def memory_strategy(self):
        """内存缓存策略"""
        return CacheStrategy(
            name="memory_test",
            ttl_seconds=300,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
        )

    @pytest.fixture
    def hybrid_strategy(self):
        """混合缓存策略"""
        return CacheStrategy(
            name="hybrid_test",
            ttl_seconds=600,
            level=CacheLevel.HYBRID,
            priority=CachePriority.HIGH,
        )

    @pytest.fixture
    def cache_manager(self, memory_strategy):
        """缓存管理器实例"""
        return UnifiedCacheManager(memory_strategy)

    def test_cache_manager_initialization(self, memory_strategy):
        """测试缓存管理器初始化"""
        manager = UnifiedCacheManager(memory_strategy)

        assert manager.strategy == memory_strategy
        assert manager.memory_cache == {}
        assert manager.hit_count == 0
        assert manager.miss_count == 0

    def test_cache_set_and_get(self, cache_manager):
        """测试缓存设置和获取"""
        # 设置缓存
        result = cache_manager.set("test_key", "test_value")
        assert result is True

        # 获取缓存
        value = cache_manager.get("test_key")
        assert value == "test_value"
        assert cache_manager.hit_count == 1
        assert cache_manager.miss_count == 0

    def test_cache_miss(self, cache_manager):
        """测试缓存未命中"""
        value = cache_manager.get("nonexistent_key")
        assert value is None
        assert cache_manager.hit_count == 0
        assert cache_manager.miss_count == 1

    def test_cache_expiration(self, memory_strategy):
        """测试缓存过期"""
        # 创建短TTL的策略
        short_ttl_strategy = CacheStrategy(
            name="short_ttl",
            ttl_seconds=1,  # 1秒过期
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.LOW,
        )

        manager = UnifiedCacheManager(short_ttl_strategy)

        # 设置缓存
        manager.set("expire_key", "expire_value")

        # 立即获取应该成功
        value = manager.get("expire_key")
        assert value == "expire_value"

        # 模拟时间过去
        import time

        time.sleep(1.1)  # 等待超过TTL

        # 再次获取应该失败
        value = manager.get("expire_key")
        assert value is None

    def test_cache_delete(self, cache_manager):
        """测试缓存删除"""
        # 设置缓存
        cache_manager.set("delete_key", "delete_value")

        # 确认存在
        assert cache_manager.get("delete_key") == "delete_value"

        # 删除缓存
        result = cache_manager.delete("delete_key")
        assert result is True

        # 确认已删除
        assert cache_manager.get("delete_key") is None

    def test_cache_clear(self, cache_manager):
        """测试缓存清理"""
        # 设置多个缓存
        cache_manager.set("key1", "value1")
        cache_manager.set("key2", "value2")
        cache_manager.set("prefix_key3", "value3")

        # 按模式清理
        result = cache_manager.clear("prefix_")
        assert result is True

        # 检查清理结果
        assert cache_manager.get("key1") == "value1"
        assert cache_manager.get("key2") == "value2"
        assert cache_manager.get("prefix_key3") is None

        # 清理所有
        result = cache_manager.clear()
        assert result is True
        assert cache_manager.get("key1") is None
        assert cache_manager.get("key2") is None

    def test_cache_stats(self, cache_manager):
        """测试缓存统计"""
        # 设置一些缓存
        cache_manager.set("stats_key1", "value1")
        cache_manager.set("stats_key2", "value2")

        # 执行一些操作
        cache_manager.get("stats_key1")  # 命中
        cache_manager.get("nonexistent")  # 未命中

        # 获取统计
        stats = cache_manager.get_stats()

        assert isinstance(stats, CacheStats)
        assert stats.memory_entries == 2
        assert stats.hit_rate > 0
        assert stats.miss_rate > 0
        assert stats.total_memory_size > 0

    @pytest.mark.parametrize(
        "cache_level", [CacheLevel.MEMORY_ONLY, CacheLevel.HYBRID, CacheLevel.DISK_ONLY]
    )
    def test_different_cache_levels(self, cache_level):
        """测试不同缓存级别"""
        strategy = CacheStrategy(
            name=f"test_{cache_level.value}",
            ttl_seconds=300,
            level=cache_level,
            priority=CachePriority.MEDIUM,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            # 使用真实的临时目录作为缓存目录
            manager = UnifiedCacheManager(strategy)
            # 重新设置磁盘缓存目录为临时目录
            manager.disk_cache_dir = Path(temp_dir) / "cache" / strategy.name

            # 基本操作应该都能工作
            assert manager.set("test_key", "test_value") is True
            assert manager.get("test_key") == "test_value"
            assert manager.delete("test_key") is True


class TestCacheStrategyManager:
    """缓存策略管理器测试"""

    @pytest.fixture
    def temp_config_file(self):
        """临时配置文件"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            config = {
                "strategies": {
                    "test_service": {
                        "name": "test_service",
                        "ttl_seconds": 300,
                        "level": "memory_only",
                        "priority": "medium",
                        "description": "测试服务缓存",
                    }
                },
                "global_settings": {"default_ttl": 600, "max_memory_usage": 1073741824},
                "metadata": {"version": "1.0", "updated_at": datetime.now().isoformat()},
            }
            json.dump(config, f, ensure_ascii=False, indent=2)
            temp_file_path = f.name

        yield temp_file_path

        # 清理
        Path(temp_file_path).unlink(missing_ok=True)

    def test_manager_initialization(self, temp_config_file):
        """测试管理器初始化"""
        manager = CacheStrategyManager(temp_config_file)

        assert len(manager._strategies) > 0
        assert "test_service" in manager._strategies

    def test_get_cache_manager(self, temp_config_file):
        """测试获取缓存管理器"""
        manager = CacheStrategyManager(temp_config_file)

        # 获取缓存管理器
        cache_mgr = manager.get_cache_manager("test_service")

        assert isinstance(cache_mgr, UnifiedCacheManager)
        assert cache_mgr.strategy.name == "test_service"

        # 再次获取应该返回同一个实例
        cache_mgr2 = manager.get_cache_manager("test_service")
        assert cache_mgr is cache_mgr2

    def test_strategy_management(self, temp_config_file):
        """测试策略管理"""
        manager = CacheStrategyManager(temp_config_file)

        # 添加新策略
        new_strategy = CacheStrategy(
            name="new_service",
            ttl_seconds=900,
            level=CacheLevel.HYBRID,
            priority=CachePriority.HIGH,
            description="新服务缓存",
        )

        manager.add_strategy(new_strategy)

        # 验证策略已添加
        retrieved_strategy = manager.get_strategy("new_service")
        assert retrieved_strategy is not None
        assert retrieved_strategy.name == "new_service"
        assert retrieved_strategy.ttl_seconds == 900

    def test_strategy_update(self, temp_config_file):
        """测试策略更新"""
        manager = CacheStrategyManager(temp_config_file)

        # 更新现有策略
        updated_strategy = CacheStrategy(
            name="test_service",
            ttl_seconds=1200,  # 更新TTL
            level=CacheLevel.HYBRID,  # 更新级别
            priority=CachePriority.HIGH,  # 更新优先级
            description="更新的测试服务缓存",
        )

        result = manager.update_strategy("test_service", updated_strategy)
        assert result is True

        # 验证更新
        strategy = manager.get_strategy("test_service")
        assert strategy.ttl_seconds == 1200
        assert strategy.level == CacheLevel.HYBRID
        assert strategy.priority == CachePriority.HIGH

    def test_strategy_removal(self, temp_config_file):
        """测试策略删除"""
        manager = CacheStrategyManager(temp_config_file)

        # 删除策略
        result = manager.remove_strategy("test_service")
        assert result is True

        # 验证已删除
        strategy = manager.get_strategy("test_service")
        assert strategy is None

    def test_config_persistence(self, temp_config_file):
        """测试配置持久化"""
        manager = CacheStrategyManager(temp_config_file)

        # 添加新策略
        new_strategy = CacheStrategy(
            name="persistent_service",
            ttl_seconds=1800,
            level=CacheLevel.DISK_ONLY,
            priority=CachePriority.LOW,
            description="持久化测试服务",
        )

        manager.add_strategy(new_strategy)

        # 保存配置
        manager.save_config()

        # 创建新的管理器实例
        new_manager = CacheStrategyManager(temp_config_file)

        # 验证策略已持久化
        strategy = new_manager.get_strategy("persistent_service")
        assert strategy is not None
        assert strategy.name == "persistent_service"
        assert strategy.ttl_seconds == 1800

    def test_metrics_collection(self, temp_config_file):
        """测试指标收集"""
        manager = CacheStrategyManager(temp_config_file)

        # 获取缓存管理器并执行操作
        cache_mgr = manager.get_cache_manager("test_service")
        cache_mgr.set("metrics_key", "metrics_value")
        cache_mgr.get("metrics_key")
        cache_mgr.get("nonexistent")

        # 更新指标
        manager.update_metrics("test_service")

        # 获取指标
        metrics = manager.get_metrics("test_service")
        assert metrics is not None
        assert metrics.strategy_name == "test_service"

    def test_error_handling(self, temp_config_file):
        """测试错误处理"""
        manager = CacheStrategyManager(temp_config_file)

        # 获取不存在的策略
        strategy = manager.get_strategy("nonexistent_service")
        assert strategy is None

        # 删除不存在的策略
        result = manager.remove_strategy("nonexistent_service")
        assert result is False

        # 更新不存在的策略
        dummy_strategy = CacheStrategy(
            name="dummy", ttl_seconds=300, level=CacheLevel.MEMORY_ONLY, priority=CachePriority.LOW
        )
        result = manager.update_strategy("nonexistent_service", dummy_strategy)
        assert result is False


class TestCacheMetrics:
    """缓存指标测试"""

    def test_metrics_creation(self):
        """测试指标创建"""
        metrics = CacheMetrics(
            strategy_name="test_metrics", hits=100, misses=20, memory_usage=1024, disk_usage=2048
        )

        assert metrics.strategy_name == "test_metrics"
        assert metrics.hits == 100
        assert metrics.misses == 20
        assert metrics.hit_rate == 100 / 120  # 100 / (100 + 20)
        assert metrics.total_usage == 3072  # 1024 + 2048

    def test_hit_rate_calculation(self):
        """测试命中率计算"""
        # 无请求时命中率为0
        metrics = CacheMetrics(strategy_name="test")
        assert metrics.hit_rate == 0.0

        # 有请求时正确计算
        metrics.hits = 75
        metrics.misses = 25
        assert metrics.hit_rate == 0.75


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
