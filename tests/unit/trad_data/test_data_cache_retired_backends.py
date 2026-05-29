"""
文件路径：tests/unit/trad_data/test_data_cache_retired_backends.py
文件名：test_data_cache_retired_backends.py
文件职责：保护 trad_data.DataCache 已退役未声明三层缓存后端，同时保留兼容 KV 门面。
"""

from __future__ import annotations

from pathlib import Path

from trad_data.data_cache import DataCache


def test_data_cache_retired_backends_keep_compat_facade(tmp_path: Path) -> None:
    cache = DataCache(cache_dir=str(tmp_path / "cache"))

    assert cache.memory_cache is None
    assert cache.redis_cache is None
    assert cache.mongo_cache is None
    assert cache.kv_cache is None

    cache.set("a", {"v": 1})
    assert cache.get("a") == {"v": 1}
    assert cache.exists("a") is True
    assert cache.get_many(["a", "missing"]) == {"a": {"v": 1}}

    assert cache.set_many({"b": 2, "c": 3}) is True
    assert cache.get_many(["b", "c"]) == {"b": 2, "c": 3}
    assert cache.delete("b") is True
    assert cache.exists("b") is False
    assert cache.delete_many(["a", "c"]) is True
    assert cache.get_many(["a", "c"]) == {}

    cache.set("x", 1)
    assert cache.clear() is True
    assert cache.exists("x") is False


def test_data_cache_quality_report_uses_local_dict(tmp_path: Path) -> None:
    class _Report:
        def to_dict(self) -> dict[str, str]:
            return {"data_type": "stock_price", "created_at": "2026-05-20T00:00:00"}

    cache = DataCache(cache_dir=str(tmp_path / "cache"))
    cache.save_quality_report(_Report())

    assert cache.get("quality_report:stock_price:2026-05-20T00:00:00") == {
        "data_type": "stock_price",
        "created_at": "2026-05-20T00:00:00",
    }
