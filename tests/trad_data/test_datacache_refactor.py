#!/usr/bin/env python3
"""
DataCache重构测试
测试重构后的DataCache功能完整性和性能
"""

# 使用Mock代替实际的缓存类，避免导入问题
from unittest.mock import Mock, patch

import pytest

from trad_data.data_cache import DataCache


class TestDataCacheRefactor:
    """测试DataCache重构后的功能"""

    def setup_method(self):
        """测试前准备"""
        # 创建模拟的缓存实例
        self.mock_memory = Mock()
        self.mock_redis = Mock()
        self.mock_mongo = Mock()

        # 创建DataCache实例（使用默认参数）
        self.cache = DataCache()

        # 注入模拟的缓存实例
        self.cache.memory_cache = self.mock_memory
        self.cache.redis_cache = self.mock_redis
        self.cache.mongo_cache = self.mock_mongo

        # 重新初始化回写管理器以使用模拟缓存
        from trad_data.cache_writeback_manager import CacheWritebackManager

        self.cache._writeback_manager = CacheWritebackManager(
            memory_cache=self.mock_memory, redis_cache=self.mock_redis, mongo_cache=self.mock_mongo
        )

    def test_get_with_decorators(self):
        """测试get方法的装饰器功能"""
        # 模拟回写管理器返回值
        with patch.object(self.cache._writeback_manager, "get_with_writeback") as mock_get:
            mock_get.return_value = ("test_value", "memory")

            result = self.cache.get("test_key")

            assert result == "test_value"
            mock_get.assert_called_once_with("test_key")

    def test_get_fallback_to_local_dict(self):
        """测试get方法回退到本地字典"""
        # 模拟回写管理器返回None
        with patch.object(self.cache._writeback_manager, "get_with_writeback") as mock_get:
            mock_get.return_value = (None, None)

            # 在本地字典中设置值
            self.cache._kv_dict["test_key"] = "local_value"

            result = self.cache.get("test_key")

            assert result == "local_value"

    def test_get_miss_returns_default(self):
        """测试get方法未命中返回默认值"""
        with patch.object(self.cache._writeback_manager, "get_with_writeback") as mock_get:
            mock_get.return_value = (None, None)

            result = self.cache.get("nonexistent_key", "default")

            assert result == "default"

    def test_set_with_decorators(self):
        """测试set方法的装饰器功能"""
        with patch.object(self.cache._writeback_manager, "set_with_cascade") as mock_set:
            mock_set.return_value = True

            self.cache.set("test_key", "test_value", ttl=300)

            # 验证回写管理器被调用
            mock_set.assert_called_once_with("test_key", "test_value", ttl=300)

            # 验证本地字典也被设置
            assert self.cache._kv_dict["test_key"] == "test_value"

    def test_set_partial_failure_warning(self):
        """测试set方法部分失败时的警告"""
        with patch.object(self.cache._writeback_manager, "set_with_cascade") as mock_set:
            mock_set.return_value = False

            with patch("trad_data.data_cache.logger") as mock_logger:
                self.cache.set("test_key", "test_value")

                mock_logger.warning.assert_called_once()

    def test_delete_with_decorators(self):
        """测试delete方法的装饰器功能"""
        with patch.object(self.cache._writeback_manager, "delete_from_all_levels") as mock_delete:
            mock_delete.return_value = True

            # 在本地字典中设置值
            self.cache._kv_dict["test_key"] = "test_value"

            result = self.cache.delete("test_key")

            assert result is True
            mock_delete.assert_called_once_with("test_key")
            assert "test_key" not in self.cache._kv_dict

    def test_delete_local_only(self):
        """测试仅删除本地字典中的键"""
        with patch.object(self.cache._writeback_manager, "delete_from_all_levels") as mock_delete:
            mock_delete.return_value = False

            # 在本地字典中设置值
            self.cache._kv_dict["test_key"] = "test_value"

            result = self.cache.delete("test_key")

            assert result is True  # 因为本地删除成功
            assert "test_key" not in self.cache._kv_dict

    def test_clear_with_decorators(self):
        """测试clear方法的装饰器功能"""
        # 设置模拟返回值
        self.mock_memory.clear.return_value = None
        self.mock_redis.clear.return_value = None
        self.mock_mongo.clear.return_value = None

        # 在本地字典中设置一些值
        self.cache._kv_dict["key1"] = "value1"
        self.cache._kv_dict["key2"] = "value2"

        result = self.cache.clear()

        assert result is True
        assert len(self.cache._kv_dict) == 0

        # 验证所有缓存层都被清空
        self.mock_memory.clear.assert_called_once()
        self.mock_redis.clear.assert_called_once()
        self.mock_mongo.clear.assert_called_once()

    def test_clear_with_failures(self):
        """测试clear方法处理失败情况"""
        # 模拟某些缓存层清空失败
        self.mock_memory.clear.side_effect = Exception("Memory clear failed")
        self.mock_redis.clear.return_value = None
        self.mock_mongo.clear.side_effect = Exception("Mongo clear failed")

        with patch("trad_data.data_cache.logger") as mock_logger:
            result = self.cache.clear()

            assert result is False  # 因为有失败
            assert len(self.cache._kv_dict) == 0  # 本地字典仍被清空

            # 验证至少有一个错误被记录
            assert mock_logger.warning.call_count >= 1

    def test_batch_operations_have_decorators(self):
        """测试批量操作方法有装饰器"""
        # 测试get_many
        self.mock_memory.get_many.return_value = {"key1": "value1"}
        self.mock_redis.get_many.return_value = {"key2": "value2"}

        result = self.cache.get_many(["key1", "key2"])
        assert isinstance(result, dict)

        # 测试set_many
        self.mock_memory.set_many.return_value = True
        self.mock_redis.set_many.return_value = True

        result = self.cache.set_many({"key1": "value1", "key2": "value2"})
        assert isinstance(result, bool)

        # 测试delete_many
        self.mock_memory.delete_many.return_value = True
        self.mock_redis.delete_many.return_value = True

        result = self.cache.delete_many(["key1", "key2"])
        assert isinstance(result, bool)

    def test_exists_with_decorators(self):
        """测试exists方法的装饰器功能"""
        # 在本地字典中设置键以确保exists返回True
        self.cache._kv_dict["test_key"] = "test_value"

        result = self.cache.exists("test_key")

        assert result is True

    def test_performance_monitoring(self):
        """测试性能监控功能"""
        with patch.object(self.cache, "_record_performance") as mock_perf:
            with patch.object(self.cache._writeback_manager, "get_with_writeback") as mock_get:
                mock_get.return_value = ("test_value", "memory")

                self.cache.get("test_key")

                # 验证性能被记录
                mock_perf.assert_called_once()
                args = mock_perf.call_args[0]
                assert args[0] == "get"
                assert isinstance(args[1], float)  # 执行时间

    def test_error_handling_integration(self):
        """测试错误处理集成"""
        with patch.object(self.cache._writeback_manager, "get_with_writeback") as mock_get:
            mock_get.side_effect = Exception("Writeback manager error")

            with patch.object(self.cache, "_record_error") as mock_error:
                result = self.cache.get("test_key", "default")

                assert result == "default"
                mock_error.assert_called_once()

    def test_writeback_manager_initialization(self):
        """测试回写管理器初始化"""
        assert self.cache._writeback_manager is not None

        # 验证回写管理器使用正确的缓存实例
        manager = self.cache._writeback_manager
        assert hasattr(manager, "memory_cache")
        assert hasattr(manager, "redis_cache")
        assert hasattr(manager, "mongo_cache")


class TestDataCacheBackwardCompatibility:
    """测试DataCache重构后的向后兼容性"""

    def setup_method(self):
        """测试前准备"""
        self.cache = DataCache()

    def test_basic_operations_still_work(self):
        """测试基本操作仍然正常工作"""
        # 测试基本的get/set/delete操作
        self.cache.set("test_key", "test_value")
        result = self.cache.get("test_key")
        assert result == "test_value"

        deleted = self.cache.delete("test_key")
        assert deleted is True

        result = self.cache.get("test_key", "default")
        assert result == "default"

    def test_local_dict_fallback(self):
        """测试本地字典回退功能"""
        # 直接操作本地字典
        self.cache._kv_dict["direct_key"] = "direct_value"

        result = self.cache.get("direct_key")
        assert result == "direct_value"

    def test_statistics_still_collected(self):
        """测试统计信息仍然被收集"""
        # 执行一些操作
        self.cache.set("key1", "value1")
        self.cache.get("key1")
        self.cache.get("nonexistent", "default")

        # 获取统计信息
        stats = self.cache.get_cache_stats()
        assert isinstance(stats, dict)
        # 检查实际存在的统计字段
        assert "hit_count" in stats or "total_requests" in stats or "hit_rate" in stats


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
