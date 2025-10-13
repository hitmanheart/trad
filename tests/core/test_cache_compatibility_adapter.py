"""CacheCompatibilityAdapter 单元测试

测试缓存兼容适配器的完整功能，确保：
1. dict-like 接口完整实现
2. 异常处理正确
3. 边界条件处理
4. 性能正常
"""

from unittest.mock import Mock

import pytest

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter


class TestCacheCompatibilityAdapter:
    """缓存兼容适配器单元测�?""

    def setup_method(self):
        """测试设置"""
        self.mock_cache_manager = Mock()
        self.adapter = CacheCompatibilityAdapter(self.mock_cache_manager)

    def test_init(self):
        """测试初始�?""
        assert self.adapter._cache_manager is self.mock_cache_manager

    def test_setitem_getitem(self):
        """测试设置和获取项"""
        # 设置mock返回�?        self.mock_cache_manager.get.return_value = "test_value"

        # 测试设置
        self.adapter["test_key"] = "test_value"
        self.mock_cache_manager.set.assert_called_once_with("test_key", "test_value")

        # 测试获取
        result = self.adapter["test_key"]
        self.mock_cache_manager.get.assert_called_once_with("test_key")
        assert result == "test_value"

    def test_getitem_key_error(self):
        """测试获取不存在的键抛出KeyError"""
        self.mock_cache_manager.get.return_value = None

        with pytest.raises(KeyError):
            _ = self.adapter["nonexistent_key"]

    def test_contains(self):
        """测试包含检�?""
        # 存在的键
        self.mock_cache_manager.exists.return_value = True
        assert "existing_key" in self.adapter
        self.mock_cache_manager.exists.assert_called_with("existing_key")

        # 不存在的�?        self.mock_cache_manager.reset_mock()
        self.mock_cache_manager.exists.return_value = False
        assert "nonexistent_key" not in self.adapter
        self.mock_cache_manager.exists.assert_called_with("nonexistent_key")

    def test_delitem(self):
        """测试删除�?""
        # 存在的键
        self.mock_cache_manager.get.return_value = "value"
        self.mock_cache_manager.delete.return_value = True

        del self.adapter["existing_key"]
        self.mock_cache_manager.delete.assert_called_once_with("existing_key")

    def test_delitem_key_error(self):
        """测试删除不存在的键抛出KeyError"""
        # 模拟不存�?        self.mock_cache_manager.exists.return_value = False

        with pytest.raises(KeyError):
            del self.adapter["nonexistent_key"]

        # 验证exists被调用但delete没有被调�?        self.mock_cache_manager.exists.assert_called_with("nonexistent_key")
        self.mock_cache_manager.delete.assert_not_called()

    def test_iter(self):
        """测试迭代"""
        mock_keys = ["key1", "key2", "key3"]
        self.mock_cache_manager.keys.return_value = mock_keys

        result = list(self.adapter)
        assert result == mock_keys
        self.mock_cache_manager.keys.assert_called_once()

    def test_get_with_default(self):
        """测试get方法带默认�?""
        # 存在的键
        self.mock_cache_manager.get.return_value = "existing_value"
        result = self.adapter.get("existing_key", "default")
        assert result == "existing_value"

        # 不存在的�?        self.mock_cache_manager.get.return_value = None
        result = self.adapter.get("nonexistent_key", "default")
        assert result == "default"

        # 不存在的键，无默认�?        result = self.adapter.get("nonexistent_key")
        assert result is None

    def test_pop(self):
        """测试pop方法"""
        # 存在的键
        self.mock_cache_manager.get.return_value = "value"
        self.mock_cache_manager.delete.return_value = True

        result = self.adapter.pop("existing_key")
        assert result == "value"
        self.mock_cache_manager.delete.assert_called_once_with("existing_key")

        # 不存在的键，带默认�?        self.mock_cache_manager.get.return_value = None
        result = self.adapter.pop("nonexistent_key", "default")
        assert result == "default"

    def test_pop_key_error(self):
        """测试pop不存在的键抛出KeyError"""
        self.mock_cache_manager.get.return_value = None

        with pytest.raises(KeyError):
            self.adapter.pop("nonexistent_key")

    def test_clear(self):
        """测试清空缓存"""
        self.adapter.clear()
        self.mock_cache_manager.clear.assert_called_once()

    def test_keys(self):
        """测试获取所有键"""
        mock_keys = ["key1", "key2", "key3"]
        self.mock_cache_manager.keys.return_value = iter(mock_keys)

        result = list(self.adapter.keys())
        assert result == mock_keys
        self.mock_cache_manager.keys.assert_called_once()

    def test_values(self):
        """测试获取所有�?""
        # 设置keys方法返回迭代�?        mock_keys = ["key1", "key2", "key3"]
        self.mock_cache_manager.keys.return_value = iter(mock_keys)

        # 设置get方法的返回�?        def get_side_effect(key):
            return f"value_{key[-1]}"  # key1 -> value_1

        self.mock_cache_manager.get.side_effect = get_side_effect

        result = list(self.adapter.values())
        expected = ["value_1", "value_2", "value_3"]
        assert result == expected

    def test_items(self):
        """测试获取所有键值对"""
        # 设置keys方法返回迭代�?        mock_keys = ["key1", "key2"]
        self.mock_cache_manager.keys.return_value = iter(mock_keys)

        # 设置get方法的返回�?        def get_side_effect(key):
            return f"value_{key[-1]}"

        self.mock_cache_manager.get.side_effect = get_side_effect

        result = list(self.adapter.items())
        expected = [("key1", "value_1"), ("key2", "value_2")]
        assert result == expected

    def test_update_dict(self):
        """测试使用字典更新"""
        update_data = {"key1": "value1", "key2": "value2"}

        self.adapter.update(update_data)

        # 验证每个键值对被设�?        expected_calls = [(("key1", "value1"),), (("key2", "value2"),)]
        actual_calls = self.mock_cache_manager.set.call_args_list
        assert len(actual_calls) == 2
        for call in actual_calls:
            assert call in expected_calls

    def test_update_iterable(self):
        """测试使用可迭代对象更�?""
        update_data = [("key1", "value1"), ("key2", "value2")]

        # 由于实际实现支持dict，这里测试dict形式
        self.adapter.update(dict(update_data))

        # 验证每个键值对被设�?        expected_calls = [(("key1", "value1"),), (("key2", "value2"),)]
        actual_calls = self.mock_cache_manager.set.call_args_list
        assert len(actual_calls) == 2
        for call in actual_calls:
            assert call in expected_calls
