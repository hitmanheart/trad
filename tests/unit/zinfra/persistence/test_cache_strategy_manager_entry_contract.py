"""
文件路径：tests/unit/zinfra/persistence/test_cache_strategy_manager_entry_contract.py
文件名：test_cache_strategy_manager_entry_contract.py
文件职责：验证统一缓存策略管理器的缓存项类型契约与磁盘 JSON 兼容读取。
"""

from __future__ import annotations

import inspect
import json
from datetime import datetime
from pathlib import Path

from zinfra.persistence.cache_strategy_manager import (
    CacheEntry,
    CacheLevel,
    CachePriority,
    CacheStrategy,
    UnifiedCacheManager,
)


def _disk_manager(tmp_path: Path) -> UnifiedCacheManager:
    manager = UnifiedCacheManager(
        CacheStrategy(
            name="unit_disk_contract",
            ttl_seconds=3600,
            level=CacheLevel.DISK_ONLY,
            priority=CachePriority.MEDIUM,
        )
    )
    manager.disk_cache_dir = tmp_path
    manager.disk_cache_dir.mkdir(parents=True, exist_ok=True)
    return manager


def test_cache_entry_contract_does_not_expose_open_dict() -> None:
    assert inspect.signature(UnifiedCacheManager._is_expired).parameters["entry"].annotation is CacheEntry
    assert inspect.signature(UnifiedCacheManager._load_from_disk).return_annotation == CacheEntry | None
    assert inspect.signature(UnifiedCacheManager._save_to_disk).parameters["entry"].annotation is CacheEntry


def test_disk_cache_loads_legacy_json_timestamp(tmp_path) -> None:
    manager = _disk_manager(tmp_path)
    cache_file = tmp_path / f"{manager._hash_key('legacy')}.json"
    cache_file.write_text(
        json.dumps(
            {
                "data": {"value": 1},
                "timestamp": datetime.now().isoformat(),
                "ttl": 3600,
            }
        ),
        encoding="utf-8",
    )

    entry = manager._load_from_disk("legacy")
    assert entry is not None
    assert entry["data"] == {"value": 1}
    assert isinstance(entry["timestamp"], datetime)
    assert entry["ttl"] == 3600
    assert manager.get("legacy") == {"value": 1}


def test_disk_cache_bad_timestamp_degrades_to_miss(tmp_path) -> None:
    manager = _disk_manager(tmp_path)
    cache_file = tmp_path / f"{manager._hash_key('bad')}.json"
    cache_file.write_text(
        json.dumps({"data": {"value": 1}, "timestamp": "not-a-date", "ttl": 3600}),
        encoding="utf-8",
    )

    assert manager._load_from_disk("bad") is None
    assert manager.get("bad", default="fallback") == "fallback"
