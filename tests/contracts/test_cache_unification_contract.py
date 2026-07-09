"""缓存统一契约测试

SSOT:
- share.interfaces.i_cache_manager.ICacheManager

目标（长期方案，避免 shim/向后兼容扩大导入面）：
- UnifiedDataManager.cache 必须是 ICacheManager（不再通过 dict-like 兼容适配器）。
- UnifiedDataManager.cache_metadata 必须是本地 dict，并通过 cache_metadata.json 落盘。
- cache_strategy_manager 必须能提供隔离的命名 cache manager。
"""

from __future__ import annotations

import pytest

from share.interfaces.i_cache_manager import ICacheManager
from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager
from zinfra.persistence.unified_data_manager import UnifiedDataManager


class TestCacheUnificationContract:
    """缓存统一契约测试（migration 结束后仍保留为稳定契约守门）。"""

    def setup_method(self) -> None:
        self.cache_manager = resolve_cache_strategy_manager()

        # 清理所有缓存，确保测试隔离（失败不影响其余断言）
        try:
            for cache_name in ["metadata", "data", "config", "default", "indicators"]:
                cache_mgr = self.cache_manager.get_cache_manager(cache_name)
                if cache_mgr is not None:
                    cache_mgr.clear()
        except RuntimeError:
            pass

    def test_unified_data_manager_cache_contract(self) -> None:
        manager = UnifiedDataManager()
        assert isinstance(manager.cache, ICacheManager)
        assert isinstance(manager.cache_metadata, dict)

    def test_unified_data_manager_cache_basic_ops(self) -> None:
        manager = UnifiedDataManager()

        manager.cache.set("test_key", {"data": "test_value"})
        assert manager.cache.get("test_key") == {"data": "test_value"}
        assert manager.cache.exists("test_key") is True

    def test_cache_strategy_manager_isolation(self) -> None:
        cache1 = self.cache_manager.get_cache_manager("metadata")
        cache2 = self.cache_manager.get_cache_manager("indicators")

        assert cache1 is not None
        assert cache2 is not None

        cache1.set("shared_key", "value1")
        cache2.set("shared_key", "value2")

        assert cache1.get("shared_key") == "value1"
        assert cache2.get("shared_key") == "value2"


@pytest.mark.parametrize("cache_name", ["metadata", "data", "config", "default", "indicators"])
def test_cache_managers_are_icachemanager(cache_name: str) -> None:
    """所有命名 cache manager 都必须遵守 ICacheManager（契约优先）。"""

    mgr = resolve_cache_strategy_manager().get_cache_manager(cache_name)
    assert mgr is not None
    assert isinstance(mgr, ICacheManager)
