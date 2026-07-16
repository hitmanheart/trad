"""
文件路径：tests/unit/test_redis_readout_cache_service.py
文件名：test_redis_readout_cache_service.py
文件职责：验证系统只读摘要 Redis 短 TTL 缓存入口的命中、写入与失败回退行为。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import get_type_hints
from unittest.mock import Mock

import pytest

from zservices.preflight import redis_readout_cache_service as service


class _FakeRedisClient:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttl_by_key: dict[str, int] = {}
        self.deleted_keys: list[str] = []

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.ttl_by_key[key] = ttl
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.deleted_keys.append(key)
        self.values.pop(key, None)

    def ttl(self, key: str) -> int:
        return self.ttl_by_key.get(key, -2 if key not in self.values else -1)

    def scan_iter(self, match: str, count: int = 100) -> Iterator[str]:
        prefix = match.removesuffix("*")
        return (key for key in sorted(self.values) if key.startswith(prefix))


def test_readout_cache_public_contracts_are_typed() -> None:
    get_hints = get_type_hints(service.readout_cache_get_json)
    set_hints = get_type_hints(service.readout_cache_set_json)
    probe_hints = get_type_hints(service.probe_readout_cache_keys)

    assert get_hints["return"] == dict[str, object] | None
    assert set_hints["payload"] == dict[str, object]
    assert probe_hints["return"].__name__ == "ReadoutCacheProbeReport"


def test_readout_cache_get_and_set_json(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeRedisClient()

    class _RedisModule:
        @staticmethod
        def Redis(**_kwargs: object) -> _FakeRedisClient:  # noqa: N802
            return client

    monkeypatch.setattr(service, "redis", _RedisModule)

    assert service.readout_cache_set_json("k", {"source": "mongo", "asset_count": 3}, ttl_seconds=12) is True
    assert client.ttl_by_key["k"] == 12
    assert service.readout_cache_get_json("k") == {"source": "mongo", "asset_count": 3}
    assert service.readout_cache_delete("k") is True
    assert service.readout_cache_get_json("k") is None


def test_readout_cache_returns_miss_when_redis_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "redis", None)

    assert service.readout_cache_get_json("k") is None
    assert service.readout_cache_set_json("k", {"a": 1}) is False
    assert service.readout_cache_delete("k") is False


def test_readout_cache_returns_fallback_when_redis_connection_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    class _UnavailableRedisModule:
        @staticmethod
        def Redis(**_kwargs: object) -> _FakeRedisClient:  # noqa: N802
            raise service.REDIS_ERROR_TYPE("redis connection timed out")

    monkeypatch.setattr(service, "redis", _UnavailableRedisModule)

    assert service.readout_cache_get_json("k") is None
    assert service.readout_cache_set_json("k", {"a": 1}) is False
    assert service.readout_cache_delete("k") is False


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("get", None),
        ("setex", False),
        ("delete", False),
    ],
)
def test_readout_cache_returns_fallback_when_redis_operation_fails(
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    expected: dict[str, object] | bool | None,
) -> None:
    client = Mock()
    getattr(client, operation).side_effect = service.REDIS_ERROR_TYPE("redis operation timed out")
    monkeypatch.setattr(service, "_client", lambda: client)

    actual: dict[str, object] | bool | None
    if operation == "get":
        actual = service.readout_cache_get_json("k")
    elif operation == "setex":
        actual = service.readout_cache_set_json("k", {"a": 1})
    else:
        actual = service.readout_cache_delete("k")

    assert actual is expected


def test_probe_readout_cache_keys_reports_hits_and_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeRedisClient()
    client.setex(service.CONTEXT_HUB_INDEX_READOUT_KEY, 30, '{"source":"mongo"}')
    client.setex(f"{service.CATALOG_UI_MODEL_KEY_PREFIX}:summary:abc", 120, '{"catalog":{"status":"active"}}')
    client.setex(f"{service.CATALOG_UI_MODEL_KEY_PREFIX}:summary:bad", 120, 'not-json')

    class _RedisModule:
        @staticmethod
        def Redis(**_kwargs: object) -> _FakeRedisClient:  # noqa: N802
            return client

    monkeypatch.setattr(service, "redis", _RedisModule)

    report = service.probe_readout_cache_keys(catalog_limit=5)

    assert report["status"] == "ok"
    assert report["summary"]["hit_count"] == 3
    assert report["summary"]["invalid_json_count"] == 1
    entries = {row["key"]: row for row in report["entries"]}
    assert entries[service.CONTEXT_HUB_INDEX_READOUT_KEY]["ttl_seconds"] == 30
    assert entries[service.TRAD_DATA_ASSET_INDEX_READOUT_KEY]["exists"] is False
