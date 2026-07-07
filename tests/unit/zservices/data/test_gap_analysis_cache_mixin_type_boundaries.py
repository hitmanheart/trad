"""
文件路径：tests/unit/zservices/data/test_gap_analysis_cache_mixin_type_boundaries.py
文件名：test_gap_analysis_cache_mixin_type_boundaries.py
主要功能/职责：验证 GapAnalysisCacheMixin 元数据完整性诊断 payload 类型边界。
"""

from __future__ import annotations

import logging
from datetime import timedelta

from share.types import DataType
from zservices.data.gap_analysis.mixins.cache_mixin import GapAnalysisCacheMixin


class _MemoryCache:
    def __init__(self, cached: object | None = None) -> None:
        self.cached = cached
        self.written: dict[str, object] | None = None

    def get(self, _key: str, default: object = None) -> object:
        return self.cached if self.cached is not None else default

    def set(self, _key: str, value: object, ttl: int | timedelta | None = None) -> bool:
        self.written = {"value": value, "ttl": ttl}
        return True


class _MetadataManager:
    def _get_storage_mode(self, _data_type: DataType) -> str:
        return "symbol_based"

    def get_file_count(self, _data_type: DataType) -> int:
        return 2

    def get_index_mapping(self, _data_type: DataType) -> dict[str, object]:
        return {"000001.SZ": object()}


class _Harness(GapAnalysisCacheMixin):
    def __init__(self, cache: _MemoryCache) -> None:
        self.cache_manager = cache
        self.metadata_manager = _MetadataManager()
        self.logger = logging.getLogger("test-gap-cache-mixin")


def test_check_metadata_integrity_normalizes_cached_payload() -> None:
    harness = _Harness(_MemoryCache(cached={"status": "healthy"}))

    out = harness.check_metadata_integrity(["000001.SZ"], DataType.STOCK)

    assert out == {"status": "healthy", "cache_used": True}


def test_check_metadata_integrity_returns_json_like_result_and_writes_cache() -> None:
    cache = _MemoryCache()
    harness = _Harness(cache)

    out = harness.check_metadata_integrity(["000001.SZ", "000002.SZ"], DataType.STOCK)

    assert out["status"] == "warning"
    assert out["missing_symbols"] == ["000002.SZ"]
    assert cache.written is not None
    assert cache.written["ttl"] == 600
