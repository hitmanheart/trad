"""
文件路径：tests/unit/zservices/test_validation_cache_manager_type_boundaries.py
文件名：test_validation_cache_manager_type_boundaries.py
文件职责：验证 ValidationCacheManagerImpl 的 stats/metadata JSON-like 类型边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from share.interfaces import ValidationCacheEntry
from zservices.adapters.validation_cache_manager_impl import ValidationCacheManagerImpl


class _Backend:
    def cache_file_validation_result(
        self,
        *,
        file_path: str,
        data_type: str,
        rules: list[str],
        result: object,
        ttl: int | None,
    ) -> bool:
        return True

    def get_cached_file_validation_result(
        self,
        *,
        file_path: str,
        data_type: str,
        rules: list[str],
    ) -> object | None:
        return {"ok": True}

    def get_cache_stats(self) -> dict[str, object]:
        return {"cache_hits": "3", "cache_misses": 2, "hit_rate": "0.6"}


def test_validation_cache_manager_stats_normalizes_backend_payload() -> None:
    manager = ValidationCacheManagerImpl(validation_cache_manager=_Backend())

    stats = manager.get_cache_stats()

    assert stats.total_entries == 5
    assert stats.hit_count == 3
    assert stats.miss_count == 2
    assert stats.hit_rate == 0.6


def test_validation_cache_manager_accepts_mapping_metadata() -> None:
    manager = ValidationCacheManagerImpl(validation_cache_manager=_Backend())

    assert manager.update_cache_metadata("cache-key", {"source": "unit"}) is True


def test_validation_cache_entry_metadata_is_readonly_mapping_boundary() -> None:
    hints = get_type_hints(ValidationCacheEntry)
    manager = ValidationCacheManagerImpl(validation_cache_manager=_Backend())

    entry = manager.get_cached_result("validation-id")

    assert hints["metadata"] == Mapping[str, object]
    assert entry is not None
    assert entry.metadata == {}
