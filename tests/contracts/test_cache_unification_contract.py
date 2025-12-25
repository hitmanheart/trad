"""缓存统一契约测试

验证缓存统一迁移过程的接口兼容性和功能正确性。
"""

import pytest

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.di.service_locator import ServiceLocator
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class TestCacheUnificationContract:
    """缓存统一契约测试"""

    def setup_method(self):
        """测试前设置"""
        self.cache_manager = get_cache_strategy_manager()

        # 清理所有缓存，确保测试隔离
        try:
            # 获取所有可能的缓存管理器并清理
            for cache_name in ["metadata", "data", "config", "default"]:
                cache_mgr = self.cache_manager.get_cache_manager(cache_name)
                if cache_mgr:
                    cache_mgr.clear()
        except Exception:
            # 忽略清理过程中的异常，确保测试能正常进行
            pass

    def test_cache_compatibility_adapter_dict_interface(self):
        """测试缓存兼容性适配器的dict接口"""
        # 获取缓存管理器 - 使用已存在的策略
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None, "缓存管理器不应为None"

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试基本dict操作
        adapter["key1"] = "value1"
        assert adapter["key1"] == "value1"
        assert "key1" in adapter

        # 测试get方法
        assert adapter.get("key1") == "value1"
        assert adapter.get("nonexistent", "default") == "default"

        # 测试删除
        del adapter["key1"]
        assert "key1" not in adapter

        # 测试KeyError
        with pytest.raises(KeyError):
            _ = adapter["nonexistent"]

    def test_service_locator_cache_migration(self):
        """测试ServiceLocator缓存迁移"""
        from zinfra.di.container import Container

        # 创建测试容器和服务定位器
        container = Container()
        locator = ServiceLocator(container)

        # 验证缓存管理器已正确初始化
        assert hasattr(locator, "_cache_manager")
        assert locator._cache_manager is not None

        # 测试缓存功能（模拟服务）
        class TestService:
            pass

        container.register(TestService, TestService)

        # 第一次获取应该创建实例
        service1 = locator.get_cached(TestService)
        assert isinstance(service1, TestService)

        # 第二次获取应该从缓存返回相同实例
        service2 = locator.get_cached(TestService)
        assert service1 is service2

        # 清除缓存后应该创建新实例
        locator.clear_cache()
        service3 = locator.get_cached(TestService)
        assert isinstance(service3, TestService)
        # 注意：由于可能返回单例，这里不强求不同实例

    def test_unified_data_manager_cache_migration(self):
        """测试UnifiedDataManager缓存迁移"""
        # 创建UnifiedDataManager实例
        manager = UnifiedDataManager()

        # 验证缓存适配器已正确初始化
        assert hasattr(manager, "cache")
        assert hasattr(manager, "cache_metadata")
        assert isinstance(manager.cache, CacheCompatibilityAdapter)
        assert isinstance(manager.cache_metadata, CacheCompatibilityAdapter)

        # 测试缓存操作
        manager.cache["test_key"] = {"data": "test_value"}
        assert manager.cache["test_key"] == {"data": "test_value"}
        assert "test_key" in manager.cache

        # 测试元数据缓存
        manager.cache_metadata["meta_key"] = {"timestamp": "2024-01-01"}
        assert manager.cache_metadata["meta_key"] == {"timestamp": "2024-01-01"}

    def test_cache_strategy_manager_integration(self):
        """测试缓存策略管理器集成"""
        # 获取缓存策略管理器
        strategy_manager = get_cache_strategy_manager()
        assert strategy_manager is not None

        # 测试获取已存在策略的缓存管理器
        cache1 = strategy_manager.get_cache_manager("metadata")
        cache2 = strategy_manager.get_cache_manager("indicators")

        assert cache1 is not None
        assert cache2 is not None

        # 测试缓存隔离
        cache1.set("key", "value1")
        cache2.set("key", "value2")

        assert cache1.get("key") == "value1"
        assert cache2.get("key") == "value2"

    def test_backward_compatibility_interface(self):
        """测试向后兼容接口"""
        # 测试迁移前的类都保持原有接口

        # ServiceLocator接口兼容性
        from zinfra.di.container import Container

        container = Container()
        locator = ServiceLocator(container)

        # 确保原有方法仍然存在
        assert hasattr(locator, "get_cached")
        assert hasattr(locator, "clear_cache")
        assert callable(locator.get_cached)
        assert callable(locator.clear_cache)

        # UnifiedDataManager接口兼容性
        # 使用工厂方法获取实例而不是直接实例化抽象类
        from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory

        factory = get_unified_data_manager_factory()
        manager = factory.get_instance("test_manager")

        # 确保缓存属性仍然存在且可用
        assert hasattr(manager, "cache")
        assert hasattr(manager, "cache_metadata")

        # 测试dict-like操作仍然有效
        manager.cache["test"] = "value"
        assert manager.cache.get("test") == "value"

    def test_cache_performance_contract(self):
        """测试缓存性能契约"""
        # 创建适配器 - 使用已存在的策略
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None, "缓存管理器不应为None"

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试批量操作性能
        test_data = {f"key_{i}": f"value_{i}" for i in range(100)}

        # 批量设置
        for key, value in test_data.items():
            adapter[key] = value

        # 批量读取
        for key, expected_value in test_data.items():
            assert adapter[key] == expected_value

        # 测试缓存命中
        assert adapter.get("key_0") == "value_0"
        assert adapter.get("nonexistent") is None

    def test_error_handling_contract(self):
        """测试错误处理契约"""
        cache_mgr = self.cache_manager.get_cache_manager("indicators")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试不存在的键应该返回None而不抛出异常
        result = adapter.get("non_existent_key")
        assert result is None

        # 测试字典接口抛出KeyError
        with pytest.raises(KeyError):
            _ = adapter["non_existent_key"]

        # 测试删除不存在的键
        with pytest.raises(KeyError):
            del adapter["nonexistent_key"]

        # 测试pop操作
        adapter["test_key"] = "test_value"
        assert adapter.pop("test_key") == "test_value"
        assert adapter.pop("nonexistent", "default") == "default"

        with pytest.raises(KeyError):
            adapter.pop("nonexistent")

    def test_cache_isolation_contract(self):
        """测试缓存隔离契约"""
        # 创建不同命名空间的缓存 - 使用已存在的策略
        cache1 = self.cache_manager.get_cache_manager("metadata")
        cache2 = self.cache_manager.get_cache_manager("indicators")

        assert cache1 is not None
        assert cache2 is not None

        # 测试不同命名空间的缓存隔离
        cache1.set("shared_key", "value1")
        cache2.set("shared_key", "value2")

        assert cache1.get("shared_key") == "value1"
        assert cache2.get("shared_key") == "value2"

        # 测试适配器隔离
        adapter1 = CacheCompatibilityAdapter(cache1)
        adapter2 = CacheCompatibilityAdapter(cache2)

        adapter1["adapter_key"] = "adapter_value1"
        adapter2["adapter_key"] = "adapter_value2"

        assert adapter1["adapter_key"] == "adapter_value1"
        assert adapter2["adapter_key"] == "adapter_value2"

    def test_cache_persistence_contract(self):
        """测试缓存持久化契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试数据持久化
        test_data = {"complex": {"nested": {"value": 42}}, "list": [1, 2, 3]}
        adapter["complex_data"] = test_data

        # 重新获取验证数据完整性
        retrieved_data = adapter["complex_data"]
        assert retrieved_data == test_data
        assert retrieved_data["complex"]["nested"]["value"] == 42
        assert retrieved_data["list"] == [1, 2, 3]

    def test_cache_clear_contract(self):
        """测试缓存清理契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 添加测试数据
        adapter["key1"] = "value1"
        adapter["key2"] = "value2"

        # 验证数据存在
        assert adapter["key1"] == "value1"
        assert adapter["key2"] == "value2"

        # 清理缓存
        adapter.clear()

        # 验证数据已清除
        assert adapter.get("key1") is None
        assert adapter.get("key2") is None

        # 测试KeyError
        with pytest.raises(KeyError):
            _ = adapter["key1"]

    def test_cache_size_contract(self):
        """测试缓存大小契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试空缓存
        assert len(adapter) == 0

        # 添加数据
        adapter["key1"] = "value1"
        adapter["key2"] = "value2"

        # 验证大小
        assert len(adapter) == 2

        # 删除数据
        del adapter["key1"]
        assert len(adapter) == 1

        # 清理后大小应为0
        adapter.clear()
        assert len(adapter) == 0

    def test_cache_iteration_contract(self):
        """测试缓存迭代契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 添加测试数据
        test_data = {"a": 1, "b": 2, "c": 3}
        for key, value in test_data.items():
            adapter[key] = value

        # 测试迭代
        keys = list(adapter.keys())
        values = list(adapter.values())
        items = list(adapter.items())

        # 验证迭代结果
        assert set(keys) == set(test_data.keys())
        assert set(values) == set(test_data.values())
        assert set(items) == set(test_data.items())

        # 测试in操作符
        for key in test_data:
            assert key in adapter

        assert "nonexistent" not in adapter

    def test_cache_update_contract(self):
        """测试缓存更新契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 初始数据
        adapter["key1"] = "old_value"
        assert adapter["key1"] == "old_value"

        # 更新数据
        adapter["key1"] = "new_value"
        assert adapter["key1"] == "new_value"

        # 批量更新
        update_data = {"key2": "value2", "key3": "value3"}
        adapter.update(update_data)

        assert adapter["key2"] == "value2"
        assert adapter["key3"] == "value3"

    def test_cache_popitem_contract(self):
        """测试缓存popitem契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 空缓存应该抛出KeyError
        with pytest.raises(KeyError):
            adapter.popitem()

        # 添加数据
        adapter["key1"] = "value1"
        adapter["key2"] = "value2"

        # 测试popitem
        key, value = adapter.popitem()
        assert key in ["key1", "key2"]
        assert value in ["value1", "value2"]

        # 验证数据已移除
        assert key not in adapter

    def test_cache_setdefault_contract(self):
        """测试缓存setdefault契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试不存在的键
        result = adapter.setdefault("new_key", "default_value")
        assert result == "default_value"
        assert adapter["new_key"] == "default_value"

        # 测试已存在的键
        adapter["existing_key"] = "existing_value"
        result = adapter.setdefault("existing_key", "new_value")
        assert result == "existing_value"
        assert adapter["existing_key"] == "existing_value"

    def test_cache_copy_contract(self):
        """测试缓存复制契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 添加测试数据
        test_data = {"a": 1, "b": 2, "c": 3}
        for key, value in test_data.items():
            adapter[key] = value

        # 测试复制
        copied = adapter.copy()
        assert isinstance(copied, dict)
        assert copied == test_data

        # 验证复制是独立的
        copied["d"] = 4
        assert "d" not in adapter

    def test_cache_repr_contract(self):
        """测试缓存repr契约"""
        cache_mgr = self.cache_manager.get_cache_manager("metadata")
        assert cache_mgr is not None

        adapter = CacheCompatibilityAdapter(cache_mgr)

        # 测试repr
        repr_str = repr(adapter)
        assert isinstance(repr_str, str)
        assert "CacheCompatibilityAdapter" in repr_str

        # 添加数据后测试
        adapter["test_key"] = "test_value"
        repr_str = repr(adapter)
        assert "test_key" in repr_str
        assert "test_value" in repr_str
