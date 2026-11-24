"""
文件路径：zui/services/catalog_ui_data_service.py
文件名：catalog_ui_data_service.py
主要功能：UI 层 Catalog 数据模型适配器（只返回可追溯的真实信息；不提供演示/模拟/硬编码业务数据）。

说明：
- 该服务只负责把底层 CatalogService 的“目录快照”转成 UI 可消费的数据结构。
- 当真实数据不可用时，返回空字典并在日志中记录原因（由页面层负责展示空态）。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TypedDict

from share.interfaces import CatalogSnapshot
from zinfra.logging import get_logger

_resolve_data_dir: Callable[[], str] | None
try:
    from zinfra.config.path_settings import resolve_data_dir as _resolve_data_dir
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _resolve_data_dir = None

logger = get_logger(__name__)

JsonDict = dict[str, object]


class CacheMeta(TypedDict):
    timestamp: float


class CatalogUIDataService:
    """Catalog UI 数据服务（真实数据版）。"""

    def __init__(
        self,
        catalog_service: object,
        gap_analysis_service: object | None = None,
        *,
        cache_ttl_seconds: int = 300,
        enable_cache: bool = True,
    ) -> None:
        self._catalog_service = catalog_service
        self._gap_analysis_service = gap_analysis_service
        self.cache_ttl_seconds = cache_ttl_seconds
        self.enable_cache = enable_cache
        self._cache: dict[str, JsonDict] = {}
        self._cache_meta: dict[str, CacheMeta] = {}

    def get_catalog_data(self, force_refresh: bool = False) -> JsonDict:
        """获取 Catalog UI 数据模型（仅真实数据）。"""
        cache_key = "catalog_ui_model"

        if not force_refresh and self.enable_cache:
            cached = self._get_from_cache(cache_key)
            if cached is not None:
                return cached

        try:
            model = self._build_catalog_model(force_refresh=force_refresh)
            if self.enable_cache:
                self._set_cache(cache_key, model)
            return model
        except (RuntimeError, OSError, TypeError, ValueError) as e:
            logger.error("构建 Catalog UI 数据模型失败: %s", e)
            return {}

    def get_ui_data_model(
        self,
        include_detailed_coverage: bool = True,
        force_refresh: bool = False,
        cache_key_suffix: str | None = None,
    ) -> JsonDict:
        """向后兼容接口（忽略旧参数，避免引入演示/模拟数据）。"""
        _ = include_detailed_coverage, cache_key_suffix
        return self.get_catalog_data(force_refresh=force_refresh)

    def _build_catalog_model(self, *, force_refresh: bool) -> JsonDict:
        """从 CatalogService 快照构建 UI 数据模型。"""
        if _resolve_data_dir is None:
            raise RuntimeError("path settings resolver unavailable")

        data_dir_raw = _resolve_data_dir()
        data_dir = Path(str(data_dir_raw))

        snapshot = None
        if hasattr(self._catalog_service, "get_current_snapshot"):
            snapshot = self._catalog_service.get_current_snapshot()

        # 默认不主动扫描目录：避免 UI 导入/渲染时触发昂贵 IO。
        # 需要显式刷新时（force_refresh=True）才生成快照。
        if (
            snapshot is None
            and force_refresh
            and hasattr(self._catalog_service, "create_snapshot")
        ):
            snapshot = self._catalog_service.create_snapshot(data_dir=data_dir)

        if snapshot is None or not getattr(snapshot, "entries", None):
            return {
                "catalog": {
                    "status": "no_snapshot",
                    "data_dir": str(data_dir),
                },
                "time_range": {},
            }

        if isinstance(snapshot, CatalogSnapshot):
            summary = {
                "total_entries": snapshot.total_files,
                "total_size": snapshot.total_size,
                "created_at": snapshot.created_at.isoformat(),
            }
            mtimes_raw = [entry.modified_time for entry in snapshot.entries]
        else:
            summary = snapshot.get_summary() if hasattr(snapshot, "get_summary") else {}
            mtimes_raw = [getattr(entry, "mtime", None) for entry in snapshot.entries]
        mtimes: list[datetime] = [m for m in mtimes_raw if isinstance(m, datetime)]
        mtimes.sort()

        time_range: JsonDict = {}
        if mtimes:
            time_range = {'earliest_mtime': mtimes[0].isoformat(), 'latest_mtime': mtimes[-1].isoformat()}
        return {
            "catalog": {
                "status": "active",
                "data_dir": str(data_dir),
                "snapshot_summary": summary,
            },
            "time_range": time_range,
        }

    def _get_from_cache(self, key: str) -> JsonDict | None:
        if key not in self._cache:
            return None
        meta = self._cache_meta.get(key)
        ts = meta["timestamp"] if meta is not None else 0.0
        if time.time() - ts > self.cache_ttl_seconds:
            self._cache.pop(key, None)
            self._cache_meta.pop(key, None)
            return None
        return self._cache[key]

    def _set_cache(self, key: str, value: JsonDict) -> None:
        self._cache[key] = value
        self._cache_meta[key] = {"timestamp": time.time()}

    def clear_cache(self) -> None:
        self._cache.clear()
        self._cache_meta.clear()


__all__ = ["CatalogUIDataService"]
