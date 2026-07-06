"""
文件路径：zservices/preflight/redis_readout_cache_service.py
文件名：redis_readout_cache_service.py
文件职责：
- 为系统只读摘要提供 Redis 短 TTL 小对象缓存；
- Redis 不可用时返回 miss，不阻断原始 Mongo / 文件 SSOT 读取；
- 不承载正式事实源、训练数据、模型产物或 latest/history/manifest。
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Iterator
from typing import Protocol, TypedDict, cast

try:
    redis: object | None = importlib.import_module("redis")
except ImportError:  # pragma: no cover - requirements 声明 redis，此处保留降级。
    redis = None
try:  # pragma: no cover - depends on optional redis package internals.
    from redis.exceptions import RedisError as _ImportedRedisError
except (ImportError, AttributeError):  # pragma: no cover
    REDIS_ERROR_TYPE: type[BaseException] = RuntimeError
else:  # pragma: no cover
    REDIS_ERROR_TYPE = _ImportedRedisError
REDIS_CLIENT_ERRORS: tuple[type[BaseException], ...] = (REDIS_ERROR_TYPE, OSError, TypeError, ValueError)
REDIS_JSON_READ_ERRORS: tuple[type[BaseException], ...] = (
    REDIS_ERROR_TYPE,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
REDIS_OPERATION_ERRORS: tuple[type[BaseException], ...] = (REDIS_ERROR_TYPE, TypeError, ValueError)

from zinfra.config.redis_settings import resolve_redis_db, resolve_redis_host, resolve_redis_port

READOUT_CACHE_SCHEMA_VERSION = "readout_cache_v1"
DEFAULT_READOUT_CACHE_TTL_SECONDS = 60
CONTEXT_HUB_INDEX_READOUT_KEY = f"trad:{READOUT_CACHE_SCHEMA_VERSION}:context_hub_index"
TRAD_DATA_ASSET_INDEX_READOUT_KEY = f"trad:{READOUT_CACHE_SCHEMA_VERSION}:trad_data_asset_index"
CATALOG_UI_MODEL_KEY_PREFIX = f"trad:{READOUT_CACHE_SCHEMA_VERSION}:catalog_ui_model"


class _ReadoutRedisClient(Protocol):
    def get(self, key: str) -> object: ...

    def setex(self, key: str, ttl: int, value: str) -> object: ...

    def delete(self, key: str) -> object: ...

    def ttl(self, key: str) -> object: ...

    def scan_iter(self, match: str, count: int = 100) -> Iterator[object]: ...


class _RedisModuleLike(Protocol):
    def Redis(
        self,
        *,
        host: str,
        port: int,
        db: int,
        socket_connect_timeout: float,
        socket_timeout: float,
        decode_responses: bool,
    ) -> _ReadoutRedisClient: ...


class ReadoutCachePayload(TypedDict, total=False):
    source: str
    status: str
    asset_count: int
    catalog: dict[str, object]


class ReadoutCacheProbeEntry(TypedDict):
    key: str
    exists: bool
    ttl_seconds: int | object | None
    json_ok: bool
    payload_type: str
    error: str


class ReadoutCacheProbeSummary(TypedDict):
    entry_count: int
    hit_count: int
    miss_count: int
    invalid_json_count: int


class ReadoutCacheProbeReport(TypedDict):
    status: str
    source: str
    fixed_keys: list[str]
    catalog_pattern: str
    entries: list[ReadoutCacheProbeEntry]
    summary: ReadoutCacheProbeSummary


def catalog_ui_model_key_pattern() -> str:
    return f"{CATALOG_UI_MODEL_KEY_PREFIX}:*"


def _client() -> _ReadoutRedisClient | None:
    if redis is None:
        return None
    try:
        redis_module = cast(_RedisModuleLike, redis)
        client: _ReadoutRedisClient = redis_module.Redis(
            host=resolve_redis_host(),
            port=resolve_redis_port(),
            db=resolve_redis_db(),
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )
        return client
    except REDIS_CLIENT_ERRORS:
        return None


def readout_cache_get_json(key: str) -> ReadoutCachePayload | None:
    client = _client()
    if client is None:
        return None
    try:
        raw = client.get(key)
        if not raw:
            return None
        payload = json.loads(str(raw))
        return cast(ReadoutCachePayload, payload) if isinstance(payload, dict) else None
    except REDIS_JSON_READ_ERRORS:
        return None


def readout_cache_set_json(
    key: str,
    payload: ReadoutCachePayload,
    *,
    ttl_seconds: int = DEFAULT_READOUT_CACHE_TTL_SECONDS,
) -> bool:
    client = _client()
    if client is None:
        return False
    try:
        client.setex(key, int(ttl_seconds), json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return True
    except REDIS_OPERATION_ERRORS:
        return False


def readout_cache_delete(key: str) -> bool:
    client = _client()
    if client is None:
        return False
    try:
        client.delete(key)
        return True
    except REDIS_OPERATION_ERRORS:
        return False


def probe_readout_cache_keys(*, catalog_limit: int = 20) -> ReadoutCacheProbeReport:
    """只读探测 Redis 试点 key 的存在、TTL 与 JSON 可解析状态。"""
    client = _client()
    fixed_keys = [
        CONTEXT_HUB_INDEX_READOUT_KEY,
        TRAD_DATA_ASSET_INDEX_READOUT_KEY,
    ]
    if client is None:
        return {
            "status": "unavailable",
            "source": "redis_readout_cache_probe",
            "fixed_keys": fixed_keys,
            "catalog_pattern": catalog_ui_model_key_pattern(),
            "entries": [],
            "summary": {
                "entry_count": 0,
                "hit_count": 0,
                "miss_count": len(fixed_keys),
                "invalid_json_count": 0,
            },
        }

    entries: list[ReadoutCacheProbeEntry] = []
    keys = list(fixed_keys)
    try:
        for key in client.scan_iter(match=catalog_ui_model_key_pattern(), count=100):
            key_text = str(key)
            if key_text not in keys:
                keys.append(key_text)
            if len(keys) >= len(fixed_keys) + int(catalog_limit):
                break
    except REDIS_OPERATION_ERRORS:
        pass

    for key in keys:
        raw = None
        ttl = None
        error = ""
        try:
            ttl = client.ttl(key)
            raw = client.get(key)
        except REDIS_OPERATION_ERRORS as exc:
            error = str(exc)
        exists = bool(raw)
        json_ok = False
        payload_type = "-"
        if raw:
            try:
                payload = json.loads(str(raw))
                payload_type = type(payload).__name__
                json_ok = isinstance(payload, dict)
            except (json.JSONDecodeError, TypeError, ValueError):
                payload_type = "invalid_json"
        entries.append(
            {
                "key": key,
                "exists": exists,
                "ttl_seconds": int(ttl) if isinstance(ttl, int) else ttl,
                "json_ok": json_ok,
                "payload_type": payload_type,
                "error": error,
            }
        )

    hit_count = len([row for row in entries if bool(row.get("exists"))])
    invalid_json_count = len(
        [row for row in entries if bool(row.get("exists")) and not bool(row.get("json_ok"))]
    )
    return {
        "status": "ok",
        "source": "redis_readout_cache_probe",
        "fixed_keys": fixed_keys,
        "catalog_pattern": catalog_ui_model_key_pattern(),
        "entries": entries,
        "summary": {
            "entry_count": len(entries),
            "hit_count": hit_count,
            "miss_count": len(entries) - hit_count,
            "invalid_json_count": invalid_json_count,
        },
    }


__all__ = [
    "CATALOG_UI_MODEL_KEY_PREFIX",
    "CONTEXT_HUB_INDEX_READOUT_KEY",
    "DEFAULT_READOUT_CACHE_TTL_SECONDS",
    "TRAD_DATA_ASSET_INDEX_READOUT_KEY",
    "catalog_ui_model_key_pattern",
    "probe_readout_cache_keys",
    "readout_cache_delete",
    "readout_cache_get_json",
    "readout_cache_set_json",
]
