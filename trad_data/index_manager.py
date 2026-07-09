import contextlib
import json
import threading
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypedDict

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.utils.fallback_evidence import write_fallback_evidence

_FALLBACK_COUNTERS: dict[str, int] = {}
JsonDict = dict[str, object]


class CoverageInfo(TypedDict):
    earliest: str | None
    latest: str | None
    segments: list[dict[str, str]]
    file_count: int


class GlobalCoverageInfo(TypedDict):
    symbols: int
    total_files: int
    earliest: str | None
    latest: str | None


def _record_fallback(counter_name: str) -> int:
    """记录一次兼容/降级路径计数，并 best-effort 落盘证据。"""

    _FALLBACK_COUNTERS[counter_name] = _FALLBACK_COUNTERS.get(counter_name, 0) + 1
    write_fallback_evidence(
        module_key="trad_data.index_manager",
        counters=_FALLBACK_COUNTERS,
    )
    return _FALLBACK_COUNTERS[counter_name]


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _str_or_none(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _int_or_default(value: object, default: int = 0) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, float | str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _dict_list(value: object) -> list[JsonDict]:
    if not isinstance(value, list):
        return []
    return [_as_dict(item) for item in value if isinstance(item, Mapping)]


def _coverage_info(value: object) -> CoverageInfo | None:
    if not isinstance(value, Mapping):
        return None
    payload = _as_dict(value)
    raw_segments = payload.get("segments", [])
    segments: list[dict[str, str]] = []
    if isinstance(raw_segments, list):
        for segment in raw_segments:
            segment_dict = _as_dict(segment)
            start = _str_or_none(segment_dict.get("start"))
            end = _str_or_none(segment_dict.get("end"))
            if start is not None and end is not None:
                segments.append({"start": start, "end": end})
    return {
        "earliest": _str_or_none(payload.get("earliest")),
        "latest": _str_or_none(payload.get("latest")),
        "segments": segments,
        "file_count": _int_or_default(payload.get("file_count", 0)),
    }


def _symbol_from_path(path: Path) -> str | None:
    stem = path.stem
    for suffix in ("_stock_daily", "_daily", "_index_daily"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    stem = stem.strip()
    return stem or None


class IndexManager(UnifiedBaseManager):
    """管理股票数据索引

    继承BaseManager以统一配置管理和初始化模式
    """

    def _initialize(self, **kwargs: object) -> None:
        """索引管理器特定的初始化逻辑

        Args:
            index_file_path: 索引文件路径
            alias_file_path: 别名文件路径
            **kwargs: 其他初始化参数

        """
        # 从配置中获取文件路径，如果配置中没有则使用默认值
        index_config = _as_dict(self.get_config_value("index_manager", {}))
        index_file_path = str(kwargs.get("index_file_path") or "/app/trad_data/unified/index.json")
        alias_file_path = str(
            kwargs.get("alias_file_path") or "/app/trad_data/unified/symbol_aliases.json"
        )

        self.index_file_path = Path(str(index_config.get("index_file_path", index_file_path)))
        self.alias_file_path = Path(str(index_config.get("alias_file_path", alias_file_path)))
        self.index_cache: dict[str, JsonDict] = {}
        self.last_update_time: datetime | None = None
        self.update_lock = threading.RLock()
        self.cache_ttl_seconds = _int_or_default(index_config.get("cache_ttl_seconds", 3600), 3600)
        self.index_version = str(index_config.get("index_version", "1.0"))
        self._alias_to_canonical: dict[str, str] = {}

        # 更新配置以包含索引管理器配置
        self.update_config(
            {
                "index_manager": {
                    "index_file_path": str(self.index_file_path),
                    "alias_file_path": str(self.alias_file_path),
                    "cache_ttl_seconds": self.cache_ttl_seconds,
                    "index_version": self.index_version,
                },
            },
        )

        self._load_symbol_aliases_safe()
        self.load_index()

    def _load_symbol_aliases_safe(self) -> None:
        """Loads symbol aliases from a JSON file, ignoring errors."""
        try:
                if self.alias_file_path.exists():
                    with self.alias_file_path.open("r", encoding="utf-8") as f:
                        alias_payload = _as_dict(json.load(f))
                    self._alias_to_canonical = {
                        str(alias): str(canonical) for alias, canonical in alias_payload.items()
                    }
                self.logger.info(
                    "Loaded %s symbol aliases from %s",
                    len(self._alias_to_canonical),
                    self.alias_file_path,
                )
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            count = _record_fallback("load_symbol_aliases_error")
            if count == 1:
                self.logger.warning(
                    "Could not load symbol aliases from %s (count=%d): %s",
                    self.alias_file_path,
                    count,
                    e,
                )
            else:
                self.logger.debug(
                    "Could not load symbol aliases from %s (count=%d): %s",
                    self.alias_file_path,
                    count,
                    e,
                )

    def load_index(self) -> None:
        """Loads the index from the file into the memory cache."""
        with self.update_lock:
            try:
                if self.index_file_path.exists():
                    with self.index_file_path.open("r", encoding="utf-8") as f:
                        data = _as_dict(json.load(f))
                        index_payload = _as_dict(data.get("index", {}))
                        self.index_cache = {
                            str(key): _as_dict(value) for key, value in index_payload.items()
                        }
                        self.last_update_time = datetime.now()
                        self.logger.info(
                            "Successfully loaded index with %s entries.",
                            len(self.index_cache),
                        )
                else:
                    count = _record_fallback("index_file_missing")
                    if count == 1:
                        self.logger.warning(
                            "Index file not found at %s. Starting with an empty index. count=%d",
                            self.index_file_path,
                            count,
                        )
                    else:
                        self.logger.debug(
                            "Index file not found at %s. Starting with an empty index. count=%d",
                            self.index_file_path,
                            count,
                        )
                    self.index_cache = {}
            except (OSError, json.JSONDecodeError) as e:
                count = _record_fallback("load_index_error")
                self.logger.error("Failed to load index file: %s", e, exc_info=True)
                self.logger.error("Index load failed; falling back to empty index. count=%d", count)
                self.index_cache = {}

    def save_index(self) -> None:
        """Saves the current index cache to the file."""
        with self.update_lock:
            try:
                self.index_file_path.parent.mkdir(parents=True, exist_ok=True)
                with self.index_file_path.open("w", encoding="utf-8") as f:
                    payload = {
                        "version": self.index_version,
                        "last_updated": datetime.now().isoformat(),
                        "index": self.index_cache,
                    }
                    json.dump(payload, f, indent=4)
                self.logger.info("Successfully saved index with %s entries.", len(self.index_cache))
            except OSError as e:
                self.logger.error("Failed to save index file: %s", e, exc_info=True)

    def _check_cache_expiry(self) -> bool:
        """Checks if the cache is expired and reloads if necessary."""
        if self.last_update_time is None:
            return True  # Was never loaded
        is_expired = (
            datetime.now() - self.last_update_time
        ).total_seconds() > self.cache_ttl_seconds
        if is_expired:
            self.logger.info("Index cache expired. Reloading...")
            self.load_index()
        return is_expired

    @staticmethod
    def _parse_date_range_from_filename(filename: str) -> tuple[str, str] | None:
        """Tries to parse a date range (YYYY-MM-DD_YYYY-MM-DD) from a filename."""
        with contextlib.suppress(TypeError, ValueError, IndexError):
            parts = Path(filename).stem.split("_")
            # Look for date-like parts
            date_parts = [p for p in parts if len(p) == 10 and p[4] == "-" and p[7] == "-"]
            if len(date_parts) >= 2:
                return date_parts[0], date_parts[1]
        return None

    @staticmethod
    def _merge_segments(segs: list[tuple[str, str]]) -> list[dict[str, str]]:
        """Merges overlapping or adjacent date segments."""
        if not segs:
            return []

        try:
            parsed = sorted(
                [
                    (datetime.strptime(s, "%Y-%m-%d"), datetime.strptime(e, "%Y-%m-%d"))
                    for s, e in segs
                    if s and e
                ],
                key=lambda x: x[0],
            )
        except (ValueError, TypeError):
            return []  # Return empty if dates are malformed

        if not parsed:
            return []

        merged: list[tuple[datetime, datetime]] = []
        for s, e in parsed:
            if not merged or s > merged[-1][1] + timedelta(days=1):
                merged.append((s, e))
            else:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))

        return [
            {"start": m[0].strftime("%Y-%m-%d"), "end": m[1].strftime("%Y-%m-%d")} for m in merged
        ]

    def _recompute_coverage(self, files: list[JsonDict]) -> CoverageInfo:
        """Recomputes the coverage field from a list of file entries."""
        segments: list[tuple[str, str]] = []
        earliest: str | None = None
        latest: str | None = None

        for f in files:
            dr = _as_dict(f.get("date_range"))
            start = _str_or_none(dr.get("start"))
            end = _str_or_none(dr.get("end"))
            if start and end:
                s, e = start, end
                segments.append((s, e))
                if earliest is None or s < earliest:
                    earliest = s
                if latest is None or e > latest:
                    latest = e

        merged_segments = self._merge_segments(segments)
        return {
            "earliest": earliest,
            "latest": latest,
            "segments": merged_segments,
            "file_count": len(files),
        }

    def _ensure_aggregated_structure(self, key: str, symbol: str, data_type: str) -> JsonDict:
        """Ensures the entry for a key is in the new aggregated format."""
        entry = _as_dict(self.index_cache.get(key, {}))
        if "files" not in entry:
            # Old structure, upgrade it
            file_like: JsonDict = {
                k: entry[k]
                for k in ("filename", "path", "full_path", "size", "last_modified", "date_range")
                if k in entry
            }
            if not file_like.get("date_range") and file_like.get("filename"):
                filename = _str_or_none(file_like["filename"])
                dr = self._parse_date_range_from_filename(filename) if filename else None
                if dr:
                    file_like["date_range"] = {"start": dr[0], "end": dr[1]}

            files = [file_like] if file_like else []
            upgraded: JsonDict = {
                "symbol": entry.get("symbol", symbol),
                "data_type": entry.get("data_type", data_type),
                "files": files,
            }
            upgraded["coverage"] = self._recompute_coverage(files)

            # Add back-compat flat fields from the latest file
            if files:
                latest_file = max(files, key=lambda f: str(f.get("last_modified", "")))
                upgraded.update(
                    {
                        k: latest_file.get(k)
                        for k in (
                            "filename",
                            "path",
                            "full_path",
                            "size",
                            "last_modified",
                            "date_range",
                        )
                    },
                )

            self.index_cache[key] = upgraded
            return upgraded
        return entry

    def _merge_file_into_entry(self, entry: JsonDict, file_info: JsonDict) -> None:
        """Merges a single file's info into an aggregated entry."""
        files = _dict_list(entry.get("files", []))
        filename = file_info.get("filename")

        try:
            existing_idx = next(i for i, f in enumerate(files) if f.get("filename") == filename)
            files[existing_idx] = file_info
        except StopIteration:
            files.append(file_info)

        entry["files"] = files
        entry["coverage"] = self._recompute_coverage(files)

        # Update flat fields to represent the most recently modified file
        if files:
            latest_file = max(files, key=lambda f: str(f.get("last_modified", "")))
            entry.update(
                {
                    k: latest_file.get(k)
                    for k in (
                        "filename",
                        "path",
                        "full_path",
                        "size",
                        "last_modified",
                        "date_range",
                    )
                },
            )

    def batch_update_index(self, data_type: str = "daily") -> None:
        """Batch updates the index by scanning the data directory."""
        from zinfra.persistence.unified_data_manager import (
            UnifiedDataManager,  # Local import to avoid circular dependency
        )

        with self.update_lock:
            data_path = UnifiedDataManager.get_data_path("raw", "stock", data_type)
            if not data_path.exists():
                self.logger.warning("Data directory does not exist: %s", data_path)
                return

            csv_files = list(data_path.rglob("*.csv"))
            self.logger.info("Found %s CSV files in %s for update.", len(csv_files), data_path)

            aggregations: dict[str, JsonDict] = {}
            processed_count = 0

            for file in csv_files:
                try:
                    symbol = _symbol_from_path(file)
                    if not symbol:
                        continue

                    key = f"{symbol}_{data_type}"
                    filename = file.name

                    # 处理文件路径，避免在测试环境中使用相对路径导致错误
                    try:
                        relative_path = str(file.relative_to(Path("/app/trad_data")))
                    except ValueError:
                        # 在测试环境中，文件可能不在 /app/trad_data 下
                        # 使用文件名作为相对路径
                        relative_path = filename

                    file_info: JsonDict = {
                        "filename": filename,
                        "path": relative_path,
                        "full_path": str(file),
                        "size": file.stat().st_size,
                        "last_modified": datetime.fromtimestamp(file.stat().st_mtime).isoformat(),
                        "data_type": data_type,
                    }

                    dr = self._parse_date_range_from_filename(filename)
                    if dr:
                        file_info["date_range"] = {"start": dr[0], "end": dr[1]}

                    if key not in aggregations:
                        aggregations[key] = self._ensure_aggregated_structure(
                            key,
                            symbol,
                            data_type,
                        )

                    self._merge_file_into_entry(aggregations[key], file_info)
                    processed_count += 1
                except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
                    self.logger.error("Error processing file %s: %s", file, e, exc_info=True)

            # Write back to the main index cache
            for key, agg_entry in aggregations.items():
                self.index_cache[key] = agg_entry
            self.save_index()
            self.logger.info(
                "Batch update complete. Processed %s files into %s index entries.",
                processed_count,
                len(aggregations),
            )

    def get_symbol_coverage_map(self, data_type: str = "daily") -> dict[str, CoverageInfo]:
        """Returns a map of symbol to its data coverage information."""
        self._check_cache_expiry()
        coverage_map: dict[str, CoverageInfo] = {}

        for key, info in self.index_cache.items():
            if not key.endswith(f"_{data_type}"):
                continue

            symbol = _str_or_none(info.get("symbol"))
            if not symbol:
                continue

            # Ensure structure is aggregated and get coverage
            agg_entry = self._ensure_aggregated_structure(key, symbol, data_type)
            coverage = _coverage_info(agg_entry.get("coverage"))
            if coverage is not None:
                coverage_map[symbol] = coverage

        # Expand with aliases
        if self._alias_to_canonical and coverage_map:
            for alias, canonical in self._alias_to_canonical.items():
                if canonical in coverage_map and alias not in coverage_map:
                    coverage_map[alias] = coverage_map[canonical]

        return coverage_map

    def get_global_coverage(self, data_type: str = "daily") -> GlobalCoverageInfo:
        """Returns global coverage statistics for a given data type."""
        cov_map = self.get_symbol_coverage_map(data_type)
        if not cov_map:
            return {"symbols": 0, "total_files": 0, "earliest": None, "latest": None}

        total_files = 0
        earliest: str | None = None
        latest: str | None = None

        for cov in cov_map.values():
            total_files += int(cov.get("file_count", 0))
            cov_earliest = cov.get("earliest")
            if cov_earliest is not None and (earliest is None or cov_earliest < earliest):
                earliest = cov_earliest
            cov_latest = cov.get("latest")
            if cov_latest is not None and (latest is None or cov_latest > latest):
                latest = cov_latest

        return {
            "symbols": len(cov_map),
            "total_files": total_files,
            "earliest": earliest,
            "latest": latest,
        }

    def _get_default_config(self) -> JsonDict:
        """获取索引管理器的默认配置

        Returns:
            dict: 默认配置

        """
        return {
            "index_manager": {
                "index_file_path": "/app/trad_data/unified/index.json",
                "alias_file_path": "/app/trad_data/unified/symbol_aliases.json",
                "cache_ttl_seconds": 3600,
                "index_version": "1.0",
                "auto_rebuild_on_corruption": True,
                "backup_count": 5,
                "enable_compression": False,
                "max_memory_usage_mb": 512,
            },
        }


# Global Index Manager Instance
global_index_manager = IndexManager("index_manager")
