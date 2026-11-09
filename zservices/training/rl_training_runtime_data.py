"""
文件路径：zservices/training/rl_training_runtime_data.py
文件名：rl_training_runtime_data.py
文件职责：
- 承载 `rl_training_runtime.py` 的纯数据准备 helper；
- 覆盖 OHLCV 缓存、history 读写、candidate/universe 装载、selection pool 解析；
- 不改变训练主流程、manifest 语义、registry/history 路径或正式训练入口。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager
from share.utils.runtime_parse_utils import read_json_dict, safe_int, safe_str
from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import acquire_process_lock

logger = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]

if TYPE_CHECKING:
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike


class _TrainingSelectionPools(TypedDict):
    stock_pool_symbols: list[str]
    universe_symbols: list[str]
    universe_source: str
    candidate_snapshot_facts: JsonDict
    candidate_symbols_full: list[str]
    pool_filters: JsonDict


class _Stage2DailySelectorProjection(TypedDict):
    rankings_by_date: dict[str, list[str]]
    diagnostics: JsonDict


_RL_TRAINING_PREPARED_CACHE_MAX_SIZE_MB = {
    "ohlcv_parsed": 256,
    "ohlcv_window": 512,
}
_RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO = 0.8
_RL_TRAINING_PREPARED_CACHE_PRUNE_INTERVAL_SECONDS = 120.0
_RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT: dict[str, float] = {}
READONLY_TRAINING_DATA_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
    IndexError,
    pd.errors.ParserError,
)


def _safe_int(v: object, default: int) -> int:
    parsed = safe_int(v, default)
    return int(default if parsed is None else parsed)


def _safe_str(v: object) -> str:
    return str(safe_str(v))


def _safe_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _read_json_dict(path: Path) -> JsonDict | None:
    payload = read_json_dict(path)
    return payload if isinstance(payload, dict) else None


def _get_rl_training_prepared_cache_dir(kind: str) -> Path:
    override_root = str(os.getenv("RL_TRAINING_PREPARED_CACHE_ROOT", "") or "").strip()
    root = Path(override_root) if override_root else get_path_manager().get_cache_dir("rl_training_prepared")
    out = root / str(kind or "default").strip().replace("\\", "/").strip("/")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _detect_filesystem_type_for_path(path: Path) -> str:
    target = path.resolve()
    mounts: list[tuple[Path, str]] = []
    try:
        with open("/proc/mounts", encoding="utf-8") as fh:
            for raw in fh:
                parts = raw.strip().split()
                if len(parts) < 3:
                    continue
                mount_point = Path(parts[1])
                fs_type = str(parts[2] or "").strip().lower()
                mounts.append((mount_point, fs_type))
    except OSError:
        return ""
    best = ""
    best_len = -1
    target_s = str(target)
    for mount_point, fs_type in mounts:
        mount_s = str(mount_point)
        if target_s == mount_s or target_s.startswith(mount_s.rstrip("/") + "/"):
            if len(mount_s) > best_len:
                best = fs_type
                best_len = len(mount_s)
    return best


def _is_rl_training_prepared_cache_on_slow_filesystem() -> tuple[bool, str]:
    cache_dir = _get_rl_training_prepared_cache_dir("ohlcv_parsed")
    fs_type = _detect_filesystem_type_for_path(cache_dir)
    return bool(fs_type in {"9p", "drvfs"}), fs_type


def _get_rl_training_prepared_cache_max_size_mb(kind: str) -> int:
    try:
        out = int(_RL_TRAINING_PREPARED_CACHE_MAX_SIZE_MB.get(str(kind or "").strip(), 256))
    except (TypeError, ValueError, OverflowError):
        out = 256
    return max(out, 1)


def _prune_rl_training_prepared_cache_dir(
    kind: str,
    *,
    keep_target_ratio: float = _RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO,
) -> dict[str, int]:
    cache_dir = _get_rl_training_prepared_cache_dir(kind)
    max_bytes = int(_get_rl_training_prepared_cache_max_size_mb(kind) * 1024 * 1024)
    try:
        keep_ratio = float(keep_target_ratio)
    except (TypeError, ValueError, OverflowError):
        keep_ratio = _RL_TRAINING_PREPARED_CACHE_KEEP_TARGET_RATIO
    keep_ratio = min(max(keep_ratio, 0.1), 1.0)
    target_bytes = max(int(max_bytes * keep_ratio), 1)

    entries: list[tuple[Path, int, float]] = []
    total_bytes = 0
    for path in cache_dir.glob("*.pkl"):
        try:
            if not path.is_file():
                continue
            stat = path.stat()
            size = int(getattr(stat, "st_size", 0) or 0)
            mtime = float(getattr(stat, "st_mtime", 0) or 0)
        except OSError:
            continue
        entries.append((path, size, mtime))
        total_bytes += size

    if total_bytes <= max_bytes or len(entries) <= 1:
        return {
            "removed_files": 0,
            "removed_bytes": 0,
            "remaining_files": len(entries),
            "remaining_bytes": total_bytes,
        }

    removed_files = 0
    removed_bytes = 0
    for path, size, _mtime in sorted(entries, key=lambda item: item[2]):
        if total_bytes <= target_bytes:
            break
        if len(entries) - removed_files <= 1:
            break
        try:
            path.unlink(missing_ok=True)
            total_bytes -= size
            removed_bytes += size
            removed_files += 1
        except OSError:
            continue

    if removed_files > 0:
        logger.info(
            "Pruned rl_training_prepared cache: kind=%s removed_files=%s removed_mb=%.2f remaining_mb=%.2f",
            kind,
            removed_files,
            float(removed_bytes) / (1024 * 1024),
            float(total_bytes) / (1024 * 1024),
        )

    return {
        "removed_files": removed_files,
        "removed_bytes": removed_bytes,
        "remaining_files": max(len(entries) - removed_files, 0),
        "remaining_bytes": max(total_bytes, 0),
    }


def _write_rl_training_prepared_cache_pickle(
    *,
    cache_path: Path,
    payload: pd.DataFrame,
    kind: str,
) -> None:
    tmp_path = cache_path.with_suffix(".tmp")
    payload.to_pickle(tmp_path)
    tmp_path.replace(cache_path)
    now = time.monotonic()
    last_prune_at = float(_RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT.get(str(kind), 0.0) or 0.0)
    if now - last_prune_at >= float(_RL_TRAINING_PREPARED_CACHE_PRUNE_INTERVAL_SECONDS):
        _prune_rl_training_prepared_cache_dir(kind)
        _RL_TRAINING_PREPARED_CACHE_LAST_PRUNE_AT[str(kind)] = now


def _build_source_file_signature(path: Path) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    payload = {
        "path": str(path.resolve()),
        "size": int(getattr(st, "st_size", 0) or 0),
        "mtime_ns": int(getattr(st, "st_mtime_ns", 0) or 0),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _build_ohlcv_parsed_cache_path(source_path: Path) -> Path | None:
    sig = _build_source_file_signature(source_path)
    if not sig:
        return None
    key = hashlib.md5(sig.encode("utf-8")).hexdigest()
    return _get_rl_training_prepared_cache_dir("ohlcv_parsed") / f"{key}.pkl"


def _build_ohlcv_window_cache_path(
    *,
    source_path: Path,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> Path | None:
    sig = _build_source_file_signature(source_path)
    if not sig:
        return None
    payload = {
        "source_sig": str(sig),
        "window_days": int(window_days),
        "as_of_date": str(as_of_date or ""),
        "min_rows_required": int(min_rows_required),
    }
    key = hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return _get_rl_training_prepared_cache_dir("ohlcv_window") / f"{key}.pkl"


def _build_ohlcv_session_cache_key(
    *,
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> tuple[str, str, int, str, int]:
    return (
        str(data_root.resolve()) if data_root.exists() else str(data_root),
        str(symbol or "").strip(),
        int(window_days),
        str(as_of_date or ""),
        int(min_rows_required),
    )


def _normalize_symbol_daily_frame(df: pd.DataFrame) -> pd.DataFrame | None:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    out = df.copy()
    if "date" not in out.columns and "trade_date" in out.columns:
        out = out.rename(columns={"trade_date": "date"})
    if "volume" not in out.columns and "vol" in out.columns:
        out = out.rename(columns={"vol": "volume"})
    if "date" not in out.columns:
        return None
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out = out.dropna(subset=["date"])
    if out.empty:
        return None
    out = out.sort_values("date").reset_index(drop=True)
    return out


def _load_or_parse_symbol_daily_df(path: Path) -> pd.DataFrame | None:
    cache_path = _build_ohlcv_parsed_cache_path(path)
    if cache_path is not None and cache_path.exists():
        try:
            cached = pd.read_pickle(cache_path)
            cached = _normalize_symbol_daily_frame(cached)
            if isinstance(cached, pd.DataFrame) and not cached.empty:
                return cached
        except READONLY_TRAINING_DATA_EXCEPTIONS:
            pass

    try:
        raw = pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError):
        return None
    parsed = _normalize_symbol_daily_frame(raw)
    if parsed is None or parsed.empty:
        return None

    if cache_path is not None:
        try:
            _write_rl_training_prepared_cache_pickle(
                cache_path=cache_path,
                payload=parsed,
                kind="ohlcv_parsed",
            )
        except READONLY_TRAINING_DATA_EXCEPTIONS:
            pass
    return parsed


def _normalize_window_ready_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame | None:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    out = df.copy()
    if not isinstance(out.index, pd.DatetimeIndex):
        try:
            out.index = pd.to_datetime(out.index, errors="coerce")
        except (TypeError, ValueError):
            return None
    if not isinstance(out.index, pd.DatetimeIndex):
        return None
    valid_index_mask = np.asarray(pd.notna(out.index), dtype=bool)
    out = out.loc[valid_index_mask].sort_index()
    if out.empty:
        return None
    for col in ("open", "high", "low", "close", "volume"):
        if col not in out.columns:
            return None
    return out


def _append_history(*, history_path: Path, entry: Mapping[str, object], max_keep: int = 200) -> None:
    # Parallel trader runs share one JSON history file. Serialize the whole
    # read-modify-write transaction so one finisher cannot erase another run.
    lock_path = history_path.parent / "tmp" / "locks" / f"{history_path.name}.lock"
    lock = acquire_process_lock(path=str(lock_path), timeout_seconds=30.0)
    try:
        history: JsonRows = []
        if history_path.exists():
            try:
                obj = json.loads(history_path.read_text(encoding="utf-8"))
                if isinstance(obj, list):
                    history = [x for x in obj if isinstance(x, dict)]
            except (OSError, json.JSONDecodeError):
                history = []
        history = [
            x
            for x in history
            if str(x.get("trainer") or "").strip() or str(x.get("run_id") or "").strip()
        ]
        history.append(dict(entry))
        if len(history) > int(max_keep):
            history = history[-int(max_keep) :]
        history_path.parent.mkdir(parents=True, exist_ok=True)
        AtomicFileWriter.write_text(
            history_path,
            json.dumps(history, ensure_ascii=False, indent=2) + "\n",
            backup=False,
        )
    finally:
        lock.release()


def _load_history_entries(history_path: Path) -> JsonRows:
    if not history_path.exists():
        return []
    try:
        obj = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(obj, list):
        return []
    return [x for x in obj if isinstance(x, dict)]


def _filter_history_by_trader(history: list[JsonDict], trader_type: str) -> JsonRows:
    tt = str(trader_type or "").strip().lower()
    out: JsonRows = []
    for row in history:
        metadata = _safe_dict(row.get("metadata"))
        row_tt = str(row.get("trader_type") or metadata.get("trader_type") or "").strip().lower()
        if row_tt == tt:
            out.append(dict(row))
    return out


def _load_selection_symbols_from_artifact(path: str | Path | None, *, key: str = "fine_symbols") -> list[str]:
    payload = _read_json_dict(Path(path) if path is not None else Path(""))
    if not isinstance(payload, dict):
        return []
    raw = payload.get(str(key))
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for value in raw:
        sym = str(value or "").strip()
        if sym:
            out.append(sym)
    return out


def _compute_symbol_set_overlap_ratio(left: list[str], right: list[str]) -> float | None:
    lset = {str(x).strip() for x in left if str(x).strip()}
    rset = {str(x).strip() for x in right if str(x).strip()}
    if not lset or not rset:
        return None
    union = lset | rset
    if not union:
        return None
    return float(len(lset & rset)) / float(len(union))


def _count_recent_streak(
    history: list[JsonDict],
    *,
    predicate: Callable[[JsonDict], object],
) -> int:
    streak = 0
    for row in reversed(history):
        try:
            matched = bool(predicate(row))
        except READONLY_TRAINING_DATA_EXCEPTIONS:
            matched = False
        if not matched:
            break
        streak += 1
    return int(streak)


def _build_curriculum_window_plan(
    *,
    meta: Mapping[str, object],
    window_days: int,
    min_rows_required: int,
) -> JsonDict:
    total_window = max(int(min_rows_required), int(window_days))
    recent_default = min(int(total_window), 45)
    current_default = min(int(total_window), 30)
    recent_days = max(
        int(min_rows_required),
        min(int(total_window), _safe_int(meta.get("recent_adaptation_window_days"), recent_default)),
    )
    current_days = max(
        int(min_rows_required),
        min(int(recent_days), _safe_int(meta.get("current_market_window_days"), current_default)),
    )
    return {
        "schema_version": 1,
        "long_cycle_window_days": int(total_window),
        "recent_adaptation_window_days": int(recent_days),
        "current_market_window_days": int(current_days),
        "notes": (
            "training uses a two-stage curriculum: broad uses the long-cycle base window and "
            "stage2 fine uses the recent adaptation window; current_market_window_days is the "
            "current-eval/current-market slice, not a third training stage"
        ),
    }


def _clip_df_to_recent_window(
    df: pd.DataFrame,
    *,
    keep_days: int,
    min_rows_required: int,
) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return df
    if int(keep_days) <= 0 or len(df) <= int(keep_days):
        return df
    clipped = df.iloc[-int(keep_days) :].copy()
    if len(clipped) < int(min_rows_required):
        return df
    return clipped


def _clip_symbol_map_to_recent_window(
    symbol_to_df: dict[str, pd.DataFrame],
    *,
    keep_days: int,
    min_rows_required: int,
) -> tuple[dict[str, pd.DataFrame], JsonDict]:
    out: dict[str, pd.DataFrame] = {}
    total_before = 0
    total_after = 0
    shortened = 0
    for sym, df in (symbol_to_df or {}).items():
        if not isinstance(df, pd.DataFrame):
            continue
        total_before += int(len(df))
        clipped = _clip_df_to_recent_window(df, keep_days=int(keep_days), min_rows_required=int(min_rows_required))
        total_after += int(len(clipped))
        if len(clipped) < len(df):
            shortened += 1
        out[str(sym)] = clipped
    return out, {
        "symbols": int(len(out)),
        "rows_before": int(total_before),
        "rows_after": int(total_after),
        "shortened_symbol_count": int(shortened),
        "keep_days": int(keep_days),
    }


def _load_candidate_pool(
    *,
    runtime_dir: Path,
    trader_type: str,
    explicit_path: str | Path | None = None,
) -> list[str]:
    path = Path(explicit_path) if explicit_path is not None else (runtime_dir / "candidate_symbols_by_trader.json")
    payload = _read_json_dict(path) or {}
    by_trader = payload.get("candidate_symbols_by_trader") if isinstance(payload, dict) else None
    raw_syms: object = by_trader.get(trader_type) if isinstance(by_trader, dict) else None
    if not isinstance(raw_syms, list):
        selection_by_trader = _safe_dict(payload.get("stock_selection_by_trader"))
        selection = _safe_dict(selection_by_trader.get(trader_type))
        raw_syms = selection.get("selected_symbols")
    if not isinstance(raw_syms, list):
        return []
    out: list[str] = []
    for s in raw_syms:
        sym = str(s).strip()
        if sym:
            out.append(sym)
    return list(dict.fromkeys(out))


def build_formal_training_candidate_binding(
    *, as_of_date: str, candidate_snapshot_path: Path | None = None,
    expected_selector_version_id: str | None = None, source_snapshot_root: str = "",
    source: str = "",
) -> JsonDict:
    """Build the shared CLI/leaf input contract without reading mutable latest."""
    path = candidate_snapshot_path if candidate_snapshot_path is not None else (
        Path("runtime_data/candidate_history")
        / f"{str(as_of_date).strip()}_candidate_symbols_by_trader.json"
    )
    # None resolves a new binding; an explicit empty identity stays unavailable
    # on retry instead of being silently replaced from a later file.
    selector_version = str(expected_selector_version_id or "").strip()
    if expected_selector_version_id is None and path.is_file():
        payload = _read_json_dict(path) or {}
        request = _safe_dict(payload.get("request"))
        selector_version = _safe_str(payload.get("stock_selector_version_id") or request.get("stock_selector_version_id"))
    binding: JsonDict = {
        "status": "required",
        "source": source or ("explicit_readonly_current_selector_snapshot" if candidate_snapshot_path is not None
                             else "candidate_history_canonical_by_as_of_date"),
        "candidate_snapshot_path": path.as_posix(),
        "expected_as_of_date": as_of_date,
        "expected_stock_selector_version_id": selector_version,
    }
    binding_source_root = str(source_snapshot_root or "").strip()
    if not binding_source_root and candidate_snapshot_path is None:
        binding_source_root = "runtime_data/stock_selection_history"
    if binding_source_root:
        binding["source_snapshot_root"] = binding_source_root
    result: JsonDict = {
        "candidate_snapshot_path": path.as_posix(),
        "candidate_snapshot_as_of_date": as_of_date,
        "formal_candidate_snapshot_binding": binding,
    }
    if selector_version:
        result["expected_candidate_stock_selector_version_id"] = selector_version
    return result


def build_research_training_candidate_binding(*, as_of_date: str) -> JsonDict:
    """Bind the canonical dated input before switching to an isolated runtime."""
    path = Path("runtime_data/candidate_history") / f"{as_of_date}_candidate_symbols_by_trader.json"
    exists = path.is_file()
    binding: JsonDict = {
        "status": "ready" if exists else "missing",
        "source": "candidate_history_canonical_by_as_of_date",
        "candidate_snapshot_path": path.as_posix(),
        "expected_as_of_date": as_of_date,
    }
    result: JsonDict = {"research_candidate_snapshot_binding": binding}
    if exists:
        result["candidate_snapshot_path"] = path.as_posix()
        result["candidate_snapshot_as_of_date"] = as_of_date
    return result


def _load_candidate_snapshot_facts(
    *,
    runtime_dir: Path,
    explicit_path: str | Path | None = None,
) -> JsonDict:
    path = Path(explicit_path) if explicit_path is not None else (runtime_dir / "candidate_symbols_by_trader.json")
    payload = _read_json_dict(path) or {}
    request = _safe_dict(payload.get("request"))
    diagnostics = _safe_dict(payload.get("diagnostics"))
    by_trader = _safe_dict(payload.get("candidate_symbols_by_trader"))
    selection_by_trader = _safe_dict(payload.get("stock_selection_by_trader"))
    is_selector_snapshot = bool(selection_by_trader)
    per_trader_diag = _safe_dict(diagnostics.get("per_trader"))

    candidate_generation_version_id = _safe_str(payload.get("candidate_generation_version_id"))
    if not candidate_generation_version_id:
        config_payload = _safe_dict(diagnostics.get("config"))
        candidate_generation_version_id = _safe_str(config_payload.get("config_version_id"))
    if not candidate_generation_version_id:
        versions: set[str] = set()
        for trader_diag in per_trader_diag.values():
            if not isinstance(trader_diag, dict):
                continue
            effective = _safe_dict(trader_diag.get("effective_config"))
            version = _safe_str(effective.get("config_version_id"))
            if version:
                versions.add(version)
        if len(versions) == 1:
            candidate_generation_version_id = next(iter(versions))

    candidate_stock_selector_version_id = _safe_str(payload.get("stock_selector_version_id"))
    if not candidate_stock_selector_version_id:
        candidate_stock_selector_version_id = _safe_str(request.get("stock_selector_version_id"))

    trader_counts: dict[str, int] = {}
    if is_selector_snapshot:
        for trader, selection_raw in selection_by_trader.items():
            selected_symbols = _safe_dict(selection_raw).get("selected_symbols")
            if isinstance(selected_symbols, list):
                trader_counts[str(trader)] = int(len([str(symbol).strip() for symbol in selected_symbols if str(symbol).strip()]))
    else:
        for trader, symbols in by_trader.items():
            if isinstance(symbols, list):
                trader_counts[str(trader)] = int(len([str(symbol).strip() for symbol in symbols if str(symbol).strip()]))

    path_name = str(path.name)
    history_suffix = ""
    marker = "_candidate_symbols_by_trader__"
    direct_marker = "candidate_symbols_by_trader__"
    if marker in path_name:
        history_suffix = path_name.split(marker, 1)[1].rsplit(".json", 1)[0]
    elif path_name.startswith(direct_marker):
        history_suffix = path_name[len(direct_marker) :].rsplit(".json", 1)[0]
    is_partial = bool(history_suffix.startswith("partial_"))

    return {
        "candidate_snapshot_path": str(path.as_posix()),
        "candidate_snapshot_name": str(path.name),
        "candidate_snapshot_kind": ("formal_selector_snapshot_selected_symbols_v1" if is_selector_snapshot else "candidate_symbols_snapshot_v1"),
        "candidate_snapshot_as_of_date": (_safe_str(payload.get("as_of_date")) if is_selector_snapshot else _safe_str(request.get("as_of_date"))),
        "candidate_snapshot_requested_traders": (
            sorted(str(trader).strip() for trader in selection_by_trader if str(trader).strip())
            if is_selector_snapshot
            else list(trader_types)
            if isinstance((trader_types := request.get("trader_types")), list)
            else []
        ),
        "candidate_snapshot_trader_counts": trader_counts,
        "candidate_generation_version_id": candidate_generation_version_id,
        "candidate_stock_selector_version_id": candidate_stock_selector_version_id,
        "candidate_snapshot_history_suffix": history_suffix,
        "candidate_snapshot_is_partial": bool(is_partial),
        "selector_replay_identity": _safe_dict(payload.get("selector_replay_identity")),
    }


def _build_selector_replay_identity(
    *,
    runtime_dir: Path,
    candidate_snapshot_facts: Mapping[str, object],
    required_traders: list[str],
) -> JsonDict:
    """Freeze the selector inputs needed to replay a formal training run.

    The selector registry is the only source of the effective config.  A run
    may use it only when its version matches the candidate snapshot; otherwise
    the run remains explicitly non-replayable instead of silently using a newer
    selector.  This is metadata-only and never changes the production registry.
    """
    existing = _safe_dict(candidate_snapshot_facts.get("selector_replay_identity"))
    if str(existing.get("status") or "").strip().lower() == "ready":
        existing_models = _safe_dict(existing.get("model_content_identities_by_trader"))
        existing_manifest = _safe_dict(existing.get("selector_manifest_content_identity"))
        existing_config = _safe_dict(existing.get("selector_config"))
        existing_candidate_config = _safe_dict(existing.get("candidate_generation_config"))
        required_model_ids_ready = all(
            _safe_str(_safe_dict(existing_models.get(str(trader).lower())).get("sha256"))
            for trader in required_traders
        )
        identity_is_complete = bool(
            _safe_str(existing.get("selector_version_id"))
            and _safe_str(existing.get("selector_config_digest"))
            and existing_config
            and existing_candidate_config
            and _safe_str(existing.get("candidate_generation_config_digest"))
            and required_model_ids_ready
            and _safe_str(existing_manifest.get("sha256"))
        )
        if identity_is_complete:
            return existing
    snapshot_version = _safe_str(
        candidate_snapshot_facts.get("candidate_stock_selector_version_id")
    )
    if not snapshot_version:
        return {
            "schema_version": "selector_replay_identity_v1",
            "status": "blocked",
            "reason": "candidate_snapshot_selector_version_missing",
            "facts_only": True,
        }
    try:
        from zservices.trading.candidate_generation_config.index_service import (
            load_effective_candidate_generation_config_readonly,
        )
        from zservices.trading.replay.index_service import (
            calculate_stock_selection_replay_fingerprint,
        )
        from zservices.trading.stock_selector_config_registry import (
            get_stock_selector_config_registry,
        )

        current = get_stock_selector_config_registry(bootstrap=False).get_current("global") or {}
        current_version = _safe_str(current.get("version_id")) if isinstance(current, dict) else ""
        current_config = _safe_dict(current.get("config")) if isinstance(current, dict) else {}
        if current_version != snapshot_version or not current_config:
            return {
                "schema_version": "selector_replay_identity_v1",
                "status": "blocked",
                "reason": "selector_registry_version_does_not_match_candidate_snapshot",
                "candidate_selector_version_id": snapshot_version,
                "current_selector_version_id": current_version,
                "facts_only": True,
            }

        candidate_snapshot_version = _safe_str(
            candidate_snapshot_facts.get("candidate_generation_version_id")
        )
        if not candidate_snapshot_version:
            return {
                "schema_version": "selector_replay_identity_v1",
                "status": "blocked",
                "reason": "candidate_generation_version_missing",
                "facts_only": True,
            }
        candidate_config, candidate_version = load_effective_candidate_generation_config_readonly(
            {},
            env_tag="global",
        )
        candidate_config = dict(candidate_config) if isinstance(candidate_config, dict) else {}
        candidate_version = _safe_str(candidate_version)
        if candidate_snapshot_version and not candidate_version:
            return {
                "schema_version": "selector_replay_identity_v1",
                "status": "blocked",
                "reason": "candidate_generation_version_unresolved",
                "candidate_generation_version_id": candidate_snapshot_version,
                "facts_only": True,
            }
        if candidate_version and candidate_snapshot_version and candidate_version != candidate_snapshot_version:
            return {
                "schema_version": "selector_replay_identity_v1",
                "status": "blocked",
                "reason": "candidate_generation_version_does_not_match_snapshot",
                "candidate_generation_version_id": candidate_snapshot_version,
                "current_candidate_generation_version_id": candidate_version,
                "facts_only": True,
            }
        if candidate_version:
            candidate_config["config_version_id"] = candidate_version

        model_paths_raw = _safe_dict(current_config.get("lgbm_ranker_model_paths"))
        model_paths: JsonDict = {}
        model_identities: JsonDict = {}
        missing: list[str] = []
        candidate_path = Path(_safe_str(candidate_snapshot_facts.get("candidate_snapshot_path")))
        candidate_payload = _read_json_dict(candidate_path) or {}
        candidate_selections = _safe_dict(candidate_payload.get("stock_selection_by_trader"))
        for trader in required_traders:
            trader_key = _safe_str(trader).lower()
            raw_path = _safe_str(model_paths_raw.get(trader_key) or model_paths_raw.get(trader))
            if not raw_path:
                missing.append(f"{trader_key}:path_missing")
                continue
            selection_row = _safe_dict(candidate_selections.get(trader_key))
            diagnostics = _safe_dict(selection_row.get("diagnostics"))
            observed_path = _safe_str(diagnostics.get("model_path")).replace("\\", "/")
            expected_path_text = raw_path.replace("\\", "/")
            if observed_path and observed_path != expected_path_text:
                return {
                    "schema_version": "selector_replay_identity_v1",
                    "status": "blocked",
                    "reason": "selector_snapshot_model_path_mismatch",
                    "selector_version_id": snapshot_version,
                    "trader_type": trader_key,
                    "expected_model_path": expected_path_text,
                    "observed_model_path": observed_path,
                    "facts_only": True,
                }
            if not observed_path and candidate_selections:
                missing.append(f"{trader_key}:snapshot_model_path_missing")
            path = Path(raw_path)
            if not path.is_file() and raw_path.startswith("/app/"):
                path = runtime_dir.parent / raw_path.removeprefix("/app/")
            if not path.is_file():
                missing.append(f"{trader_key}:file_missing")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            model_paths[trader_key] = str(path.as_posix())
            model_identities[trader_key] = {
                "status": "ok",
                "path": str(path.as_posix()),
                "size_bytes": int(path.stat().st_size),
                "sha256": digest,
            }
        metadata = _safe_dict(current.get("metadata")) if isinstance(current, dict) else {}
        manifest_raw = _safe_str(metadata.get("manifest_path"))
        manifest_path = Path(manifest_raw) if manifest_raw else None
        if manifest_path is not None and not manifest_path.is_file() and manifest_raw.startswith("/app/"):
            manifest_path = runtime_dir.parent / manifest_raw.removeprefix("/app/")
        if manifest_path is None or not manifest_path.is_file():
            missing.append("selector_manifest:file_missing")
        manifest_identity = (
            {
                "status": "ok",
                "path": str(manifest_path.as_posix()),
                "size_bytes": int(manifest_path.stat().st_size),
                "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            }
            if manifest_path is not None and manifest_path.is_file()
            else {"status": "missing"}
        )
        if missing:
            return {
                "schema_version": "selector_replay_identity_v1",
                "status": "blocked",
                "reason": "selector_replay_identity_files_missing",
                "selector_version_id": snapshot_version,
                "missing": missing,
                "facts_only": True,
            }
        return {
            "schema_version": "selector_replay_identity_v1",
            "status": "ready",
            "source": "candidate_snapshot_current_registry_version_match",
            "selector_version_id": snapshot_version,
            "selector_config": dict(current_config),
            "selector_config_digest": calculate_stock_selection_replay_fingerprint(dict(current_config)),
            "model_path_by_trader": model_paths,
            "model_content_identities_by_trader": model_identities,
            "selector_manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
            "selector_manifest_content_identity": manifest_identity,
            "candidate_generation_version_id": candidate_version or candidate_snapshot_version,
            "candidate_generation_config": dict(candidate_config),
            "candidate_generation_config_digest": calculate_stock_selection_replay_fingerprint(dict(candidate_config)),
            "facts_only": True,
        }
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return {
            "schema_version": "selector_replay_identity_v1",
            "status": "blocked",
            "reason": "selector_replay_identity_resolution_error",
            "error": f"{type(exc).__name__}:{exc}",
            "selector_version_id": snapshot_version,
            "facts_only": True,
        }


def _load_daily_selector_rankings(
    *,
    snapshot_root: str | Path,
    trader_type: str,
    required_dates: list[str],
) -> _Stage2DailySelectorProjection:
    root = Path(snapshot_root)
    if not root.is_dir():
        raise RuntimeError(f"daily_selector_snapshot_root_missing:{root.as_posix()}")

    normalized_required_dates: list[str] = []
    for raw_date in required_dates:
        parsed_date = pd.to_datetime(str(raw_date or ""), errors="coerce")
        if pd.isna(parsed_date):
            raise RuntimeError("daily_selector_required_date_invalid")
        date_key = pd.Timestamp(parsed_date).normalize().strftime("%Y-%m-%d")
        if date_key not in normalized_required_dates:
            normalized_required_dates.append(date_key)
    if not normalized_required_dates:
        raise RuntimeError("daily_selector_required_dates_missing")

    rankings_by_date: dict[str, list[str]] = {}
    source_files: list[str] = []
    selector_identity_by_date: dict[str, JsonDict] = {}
    allowed_score_schemas = {"v2_float_aligned", "selector_score_return_blend_v1"}

    for required_date in normalized_required_dates:
        path = root / f"{required_date}_stock_selection_by_trader.json"
        if not path.is_file():
            raise RuntimeError(f"daily_selector_required_snapshot_missing:{required_date}")
        payload = _read_json_dict(path) or {}
        raw_date = _safe_str(payload.get("as_of_date"))
        parsed_date = pd.to_datetime(raw_date, errors="coerce")
        if pd.isna(parsed_date):
            raise RuntimeError(f"daily_selector_snapshot_date_invalid:{path.as_posix()}")
        date_key = pd.Timestamp(parsed_date).normalize().strftime("%Y-%m-%d")
        if date_key != required_date:
            raise RuntimeError(f"daily_selector_snapshot_required_date_mismatch:{path.as_posix()}")
        if not path.name.startswith(f"{date_key}_"):
            raise RuntimeError(f"daily_selector_snapshot_filename_date_mismatch:{path.as_posix()}")

        observed_version = _safe_str(payload.get("stock_selector_version_id"))
        if not observed_version:
            raise RuntimeError(f"daily_selector_version_missing:{date_key}")
        selections = _safe_dict(payload.get("stock_selection_by_trader"))
        trader_selection = _safe_dict(selections.get(str(trader_type)))
        if _safe_str(trader_selection.get("trader_type")) != str(trader_type):
            raise RuntimeError(f"daily_selector_trader_identity_mismatch:{date_key}:{trader_type}")
        diagnostics = _safe_dict(trader_selection.get("diagnostics"))
        model_path = _safe_str(diagnostics.get("model_path")).replace("\\", "/")
        label_version = _safe_str(diagnostics.get("label_version"))
        score_schema = _safe_str(trader_selection.get("score_schema_version"))
        if not model_path or not label_version:
            raise RuntimeError(f"daily_selector_model_identity_missing:{date_key}:{trader_type}")
        if score_schema not in allowed_score_schemas:
            raise RuntimeError(f"daily_selector_score_schema_mismatch:{date_key}:{trader_type}")
        selected_raw = trader_selection.get("selected_symbols")
        scores_raw = trader_selection.get("scores")
        if not isinstance(selected_raw, list):
            raise RuntimeError(f"daily_selector_selected_symbols_missing:{date_key}:{trader_type}")
        if not isinstance(scores_raw, list) or len(scores_raw) != len(selected_raw):
            raise RuntimeError(f"daily_selector_scores_not_aligned:{date_key}:{trader_type}")
        scores: list[float] = []
        for value in scores_raw:
            try:
                score = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise RuntimeError(f"daily_selector_score_invalid:{date_key}:{trader_type}") from exc
            if not np.isfinite(score):
                raise RuntimeError(f"daily_selector_score_invalid:{date_key}:{trader_type}")
            scores.append(score)
        if any(left < right for left, right in zip(scores, scores[1:], strict=False)):
            raise RuntimeError(f"daily_selector_scores_not_descending:{date_key}:{trader_type}")
        selected: list[str] = []
        seen: set[str] = set()
        for value in selected_raw:
            symbol = str(value or "").strip()
            if not symbol:
                raise RuntimeError(f"daily_selector_symbol_empty:{date_key}:{trader_type}")
            if symbol in seen:
                raise RuntimeError(f"daily_selector_symbol_duplicate:{date_key}:{trader_type}:{symbol}")
            seen.add(symbol)
            selected.append(symbol)
        if not selected:
            raise RuntimeError(f"daily_selector_selected_symbols_empty:{date_key}:{trader_type}")
        if date_key in rankings_by_date:
            raise RuntimeError(f"daily_selector_duplicate_date:{date_key}")
        rankings_by_date[date_key] = selected
        selector_identity_by_date[date_key] = {
            "stock_selector_version_id": observed_version,
            "stock_selector_model_path": model_path,
            "label_version": label_version,
            "score_schema_version": score_schema,
        }
        source_files.append(path.as_posix())

    if not rankings_by_date:
        raise RuntimeError(f"daily_selector_snapshots_empty:{root.as_posix()}")
    missing_dates = [date_key for date_key in normalized_required_dates if date_key not in rankings_by_date]
    if missing_dates:
        raise RuntimeError(f"daily_selector_required_snapshot_missing:{missing_dates[0]}")
    dates = sorted(rankings_by_date)
    return {
        "rankings_by_date": rankings_by_date,
        "diagnostics": {
            "status": "ready",
            "policy": "selector_daily_held_first_v1",
            "snapshot_root": root.as_posix(),
            "trader_type": str(trader_type),
            "input_semantics": "point_in_time_daily_selector_history",
            "selector_identity_by_date": selector_identity_by_date,
            "stock_selector_version_ids": sorted({str(row["stock_selector_version_id"]) for row in selector_identity_by_date.values()}),
            "stock_selector_model_paths": sorted({str(row["stock_selector_model_path"]) for row in selector_identity_by_date.values()}),
            "score_schema_versions": sorted({str(row["score_schema_version"]) for row in selector_identity_by_date.values()}),
            "date_count": int(len(dates)),
            "date_min": str(dates[0]),
            "date_max": str(dates[-1]),
            "required_dates": list(normalized_required_dates),
            "source_file_count": int(len(source_files)),
            "facts_only": True,
        },
    }


def _resolve_stage2_action_dates_from_market_calendar(
    *,
    market_calendar: pd.DataFrame,
    keep_days: int,
    window_size: int,
) -> JsonDict:
    if not isinstance(market_calendar, pd.DataFrame) or len(market_calendar.index) == 0:
        raise RuntimeError("stage2_daily_selector_market_calendar_empty")
    dates = pd.DatetimeIndex(pd.to_datetime(market_calendar.index, errors="coerce"))
    if bool(np.asarray(pd.isna(dates), dtype=bool).any()):
        raise RuntimeError("stage2_daily_selector_market_calendar_invalid")
    dates = dates.normalize().drop_duplicates().sort_values()
    if int(keep_days) > 0 and len(dates) > int(keep_days):
        dates = dates[-int(keep_days) :]
    steps = int(len(dates)) - int(window_size)
    if steps <= 0:
        raise RuntimeError("stage2_daily_selector_no_action_steps")
    state_dates = dates[int(window_size) - 1 : int(window_size) - 1 + int(steps)]
    trade_dates = dates[int(window_size) : int(window_size) + int(steps)]
    return {
        "required_state_dates": [pd.Timestamp(value).strftime("%Y-%m-%d") for value in state_dates],
        "required_trade_dates": [pd.Timestamp(value).strftime("%Y-%m-%d") for value in trade_dates],
        "stage2_action_step_count": int(steps),
        "calendar_rows": int(len(dates)),
        "keep_days": int(keep_days),
        "window_size": int(window_size),
        "facts_only": True,
    }


def _validate_stage2_daily_selector_projection(
    *,
    rankings_by_date: Mapping[str, list[str]],
    fine_map: Mapping[str, pd.DataFrame],
    window_size: int,
    seat_symbol_count: int,
) -> _Stage2DailySelectorProjection:
    if not fine_map:
        raise RuntimeError("stage2_daily_selector_fine_map_empty")
    steps = min(max(0, int(len(frame)) - int(window_size)) for frame in fine_map.values())
    if steps <= 0:
        raise RuntimeError("stage2_daily_selector_no_action_steps")

    reference_state_dates: list[str] | None = None
    reference_trade_dates: list[str] | None = None
    for symbol, frame in fine_map.items():
        raw_dates = frame["date"] if "date" in frame.columns else frame.index
        dates = pd.to_datetime(raw_dates, errors="coerce")
        if bool(pd.isna(dates).any()):
            raise RuntimeError(f"stage2_daily_selector_invalid_frame_date:{symbol}")
        normalized = [pd.Timestamp(value).normalize().strftime("%Y-%m-%d") for value in dates]
        state_dates = normalized[int(window_size) - 1 : int(window_size) - 1 + int(steps)]
        trade_dates = normalized[int(window_size) : int(window_size) + int(steps)]
        if len(state_dates) != int(steps) or len(trade_dates) != int(steps):
            raise RuntimeError(f"stage2_daily_selector_frame_too_short:{symbol}")
        if reference_state_dates is None:
            reference_state_dates = state_dates
            reference_trade_dates = trade_dates
            continue
        if state_dates != reference_state_dates or trade_dates != reference_trade_dates:
            raise RuntimeError(f"stage2_daily_selector_action_date_mismatch:{symbol}")

    required_dates = list(reference_state_dates or [])
    available = set(str(symbol) for symbol in fine_map)
    filtered: dict[str, list[str]] = {}
    for date_key in required_dates:
        ranked = rankings_by_date.get(date_key)
        if not isinstance(ranked, list):
            raise RuntimeError(f"stage2_daily_selector_required_date_missing:{date_key}")
        missing_symbols = [str(symbol) for symbol in ranked if str(symbol) not in available]
        if missing_symbols:
            raise RuntimeError(f"stage2_daily_selector_candidate_data_missing:date={date_key}:symbols={','.join(missing_symbols[:10])}")
        selected = list(dict.fromkeys(str(symbol) for symbol in ranked))
        if len(selected) < int(seat_symbol_count):
            raise RuntimeError(f"stage2_daily_selector_insufficient_available_symbols:date={date_key}:available={len(selected)}:required={int(seat_symbol_count)}")
        filtered[date_key] = selected

    canonical = json.dumps(filtered, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return {
        "rankings_by_date": filtered,
        "diagnostics": {
            "status": "ready",
            "policy": "selector_daily_held_first_v1",
            "stage2_action_step_count": int(steps),
            "required_state_dates": required_dates,
            "required_trade_dates": list(reference_trade_dates or []),
            "fine_symbol_count": int(len(available)),
            "seat_symbol_count": int(seat_symbol_count),
            "dropped_unavailable_symbol_count": 0,
            "dropped_unavailable_symbols": [],
            "content_digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
            "facts_only": True,
        },
    }


def _validate_stage2_selector_model_time_boundary(
    *,
    runtime_dir: Path,
    trader_type: str,
    model_path: str,
    selector_version_id: str,
    expected_label_version: str,
    decision_date: str,
) -> JsonDict:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    lineage = StockSelectorConfigRegistry(base_dir=str(runtime_dir)).resolve_model_manifest_lineage(
        env_tag="global",
        trader_type=str(trader_type),
        model_path=str(model_path),
        selector_version_id=str(selector_version_id),
    )
    if str(lineage.get("status") or "") != "ready":
        raise RuntimeError(f"stage2_selector_model_lineage_invalid:{str(lineage.get('reason') or 'unknown')}")
    cutoff_raw = _safe_str(lineage.get("data_knowable_cutoff_date"))
    cutoff = pd.to_datetime(cutoff_raw, errors="coerce")
    decision = pd.to_datetime(str(decision_date or ""), errors="coerce")
    if pd.isna(cutoff) or pd.isna(decision):
        raise RuntimeError("stage2_selector_model_time_boundary_date_invalid")
    if pd.Timestamp(cutoff).normalize() > pd.Timestamp(decision).normalize():
        raise RuntimeError(f"stage2_selector_future_data_leakage:cutoff={cutoff_raw}:decision={str(decision_date)}")
    lineage_label = _safe_str(lineage.get("label_version"))
    if not lineage_label or lineage_label != str(expected_label_version or "").strip():
        raise RuntimeError("stage2_selector_model_label_version_mismatch")
    return {
        **dict(lineage),
        "decision_date": pd.Timestamp(decision).normalize().strftime("%Y-%m-%d"),
        "not_later_than_decision_date": True,
    }


def _inherit_candidate_snapshot_facts_from_selection_artifact(
    *,
    candidate_snapshot_facts: Mapping[str, object],
    selection_reuse_effective_path: Path | None,
) -> JsonDict:
    facts = dict(candidate_snapshot_facts or {})
    if selection_reuse_effective_path is None:
        return facts
    artifact = _read_json_dict(selection_reuse_effective_path) or {}
    if not isinstance(artifact, dict):
        return facts

    inherited_as_of_date = _safe_str(artifact.get("candidate_snapshot_as_of_date")) or _safe_str(artifact.get("as_of_date"))
    if inherited_as_of_date:
        facts["candidate_snapshot_as_of_date"] = inherited_as_of_date

    inherited_path = _safe_str(artifact.get("candidate_snapshot_path"))
    if inherited_path:
        facts["candidate_snapshot_path"] = inherited_path

    inherited_name = _safe_str(artifact.get("candidate_snapshot_name"))
    if inherited_name:
        facts["candidate_snapshot_name"] = inherited_name

    inherited_requested_traders = artifact.get("candidate_snapshot_requested_traders")
    if isinstance(inherited_requested_traders, list):
        facts["candidate_snapshot_requested_traders"] = list(inherited_requested_traders)

    inherited_counts = artifact.get("candidate_snapshot_trader_counts")
    if isinstance(inherited_counts, dict):
        facts["candidate_snapshot_trader_counts"] = dict(inherited_counts)

    inherited_version = _safe_str(artifact.get("candidate_generation_version_id"))
    if inherited_version:
        facts["candidate_generation_version_id"] = inherited_version

    inherited_suffix = _safe_str(artifact.get("candidate_snapshot_history_suffix"))
    if inherited_suffix:
        facts["candidate_snapshot_history_suffix"] = inherited_suffix

    if "candidate_snapshot_is_partial" in artifact:
        facts["candidate_snapshot_is_partial"] = bool(artifact.get("candidate_snapshot_is_partial"))
    inherited_selector_identity = artifact.get("selector_replay_identity")
    if isinstance(inherited_selector_identity, dict):
        facts["selector_replay_identity"] = dict(inherited_selector_identity)
    return facts


def _validate_stage2_selection_snapshot_alignment(
    *,
    runtime_dir: Path,
    trader_type: str,
    selection_artifact_path: Path | None,
    binding_snapshot_path: str | Path,
) -> None:
    if selection_artifact_path is None:
        return
    artifact = _read_json_dict(selection_artifact_path) or {}
    artifact_snapshot_raw = _safe_str(artifact.get("candidate_snapshot_path"))
    if not artifact_snapshot_raw:
        raise RuntimeError("stage2_selection_artifact_candidate_snapshot_path_missing")
    binding_snapshot_raw = str(binding_snapshot_path or "").strip()
    if not binding_snapshot_raw:
        raise RuntimeError("stage2_binding_candidate_snapshot_path_missing")

    artifact_symbols = _load_candidate_pool(
        runtime_dir=runtime_dir,
        trader_type=str(trader_type),
        explicit_path=artifact_snapshot_raw,
    )
    binding_symbols = _load_candidate_pool(
        runtime_dir=runtime_dir,
        trader_type=str(trader_type),
        explicit_path=binding_snapshot_raw,
    )
    if not artifact_symbols:
        raise RuntimeError("stage2_selection_artifact_selected_symbols_missing")
    if not binding_symbols:
        raise RuntimeError("stage2_binding_selected_symbols_missing")
    if artifact_symbols != binding_symbols:
        raise RuntimeError("stage2_selection_snapshot_selected_symbols_mismatch")


def _get_stock_pool_factory(
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> StockPoolManagerFactoryLike:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

    return resolve_stock_pool_manager_factory(stock_pool_factory)


def _load_universe_symbols_from_stock_pool(
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> list[str]:
    try:
        factory = _get_stock_pool_factory(stock_pool_factory)
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        # RL data preparation is research/training scoped. It must not refresh
        # the shared live-universe metadata consumed by UI and preflight views.
        df = spm.get_stock_pool(persist_runtime_meta=False)
        if df is None or getattr(df, "empty", True):
            return []
        if "symbol" in df.columns:
            syms = df["symbol"].astype(str).tolist()
        else:
            syms = [str(s) for s in list(df.index)]
        out = [s.strip() for s in syms if isinstance(s, str) and s.strip()]
        return list(dict.fromkeys(out))
    except READONLY_TRAINING_DATA_EXCEPTIONS:
        return []


def _restrict_symbols_to_formal_universe(
    *,
    symbols: list[str],
    allowed_symbols: list[str],
    label: str,
) -> tuple[list[str], JsonDict]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in symbols or []:
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        ordered.append(sym)

    allowed_set = {str(s).strip() for s in allowed_symbols or [] if str(s).strip()}
    kept = [sym for sym in ordered if sym in allowed_set] if allowed_set else list(ordered)
    removed = [sym for sym in ordered if sym not in set(kept)]
    diag: JsonDict = {
        "label": str(label),
        "input_count": int(len(ordered)),
        "allowed_count": int(len(allowed_set)),
        "output_count": int(len(kept)),
        "removed_count": int(len(removed)),
        "removed_sample": list(removed[:10]),
    }
    return kept, diag


def _load_universe_symbols_from_local_daily_dir(*, data_root: Path) -> list[str]:
    if not data_root.exists():
        return []
    symbols: list[str] = []
    for p in sorted(data_root.glob("*.csv")):
        name = p.name
        sym: str | None = None
        if name.endswith("_stock_daily.csv"):
            sym = name[: -len("_stock_daily.csv")].strip()
        elif name.endswith("_daily.csv"):
            sym = name[: -len("_daily.csv")].strip()
        if sym:
            symbols.append(sym)
    return list(dict.fromkeys(symbols))


def _filter_symbols_for_local_d1_features(
    *,
    symbols: list[str],
    raw_root: Path,
    enable_cyq_features: bool,
    label: str,
) -> tuple[list[str], JsonDict]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in symbols or []:
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        ordered.append(sym)

    diag: JsonDict = {
        "label": str(label),
        "input_count": int(len(ordered)),
        "output_count": int(len(ordered)),
        "removed_count": 0,
        "removed_missing_cyq_count": 0,
        "removed_missing_cyq_sample": [],
    }
    if not ordered or not bool(enable_cyq_features):
        return ordered, diag

    cyq_dir = raw_root / "stock" / "cyq_perf" / "symbol"
    ready: list[str] = []
    missing_cyq: list[str] = []
    for sym in ordered:
        if (cyq_dir / f"{sym}_cyq_perf.csv").exists():
            ready.append(sym)
        else:
            missing_cyq.append(sym)

    diag["output_count"] = int(len(ready))
    diag["removed_count"] = int(len(missing_cyq))
    diag["removed_missing_cyq_count"] = int(len(missing_cyq))
    diag["removed_missing_cyq_sample"] = list(missing_cyq[:10])
    return ready, diag


def _resolve_symbol_daily_dir(raw_or_symbol_dir: Path) -> Path:
    p = raw_or_symbol_dir if isinstance(raw_or_symbol_dir, Path) else Path(str(raw_or_symbol_dir))
    if not p.exists():
        return p
    if any(p.glob("*_stock_daily.csv")) or any(p.glob("*_daily.csv")):
        return p
    cand = p / "stock" / "stock_daily" / "symbol"
    if cand.exists():
        return cand
    legacy = p / "stock" / "daily"
    if legacy.exists():
        return legacy
    return p


def _deterministic_sample_symbols(*, symbols: list[str], seed: int, max_count: int) -> list[str]:
    if max_count <= 0:
        return []
    if len(symbols) <= max_count:
        return list(symbols)
    rng = np.random.default_rng(int(seed))
    idx = rng.choice(len(symbols), size=int(max_count), replace=False)
    picked = [symbols[int(i)] for i in idx]
    return sorted(set(picked))


def _load_ohlcv_df(
    *,
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> pd.DataFrame | None:
    path = data_root / f"{symbol}_stock_daily.csv"
    if not path.exists():
        path = data_root / f"{symbol}_daily.csv"
        if not path.exists():
            return None
    window_cache_path = _build_ohlcv_window_cache_path(
        source_path=path,
        window_days=window_days,
        as_of_date=as_of_date,
        min_rows_required=min_rows_required,
    )
    if window_cache_path is not None and window_cache_path.exists():
        try:
            cached = pd.read_pickle(window_cache_path)
            cached = _normalize_window_ready_ohlcv_df(cached)
            if isinstance(cached, pd.DataFrame) and not cached.empty:
                return cached
        except (TypeError, ValueError):
            pass
    df = _load_or_parse_symbol_daily_df(path)
    if df is None or df.empty:
        return None
    if as_of_date is not None:
        try:
            aod = pd.to_datetime(as_of_date)
            df = df[df["date"] <= aod]
        except (TypeError, ValueError, OverflowError, KeyError):
            pass
    if df.empty:
        return None
    end = df["date"].max()
    start = end - pd.Timedelta(days=int(window_days))
    df_slice = df[df["date"] >= start].copy()
    if df_slice.empty:
        return None
    if len(df_slice) < int(min_rows_required) and len(df) >= int(min_rows_required):
        df_slice = df.tail(int(min_rows_required)).copy()
    df = df_slice.set_index("date", drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        if col not in df.columns:
            return None
    if window_cache_path is not None:
        try:
            _write_rl_training_prepared_cache_pickle(
                cache_path=window_cache_path,
                payload=df,
                kind="ohlcv_window",
            )
        except READONLY_TRAINING_DATA_EXCEPTIONS:
            pass
    return cast(pd.DataFrame, df)


def _load_ohlcv_df_via_session_cache(
    *,
    session_cache: dict[tuple[str, str, int, str, int], pd.DataFrame | None],
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> pd.DataFrame | None:
    key = _build_ohlcv_session_cache_key(
        data_root=data_root,
        symbol=str(symbol),
        window_days=int(window_days),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )
    if key in session_cache:
        cached = session_cache.get(key)
        return None if cached is None else cached.copy()

    loaded = _load_ohlcv_df(
        data_root=data_root,
        symbol=str(symbol),
        window_days=int(window_days),
        as_of_date=as_of_date,
        min_rows_required=int(min_rows_required),
    )
    session_cache[key] = None if loaded is None else loaded.copy()
    return None if loaded is None else loaded.copy()


def _resolve_training_selection_pools(
    *,
    meta: Mapping[str, object],
    runtime_dir: Path,
    data_root: Path,
    raw_root: Path,
    trader_type: str,
    enable_cyq_features: bool,
) -> _TrainingSelectionPools:
    stock_pool_symbols = _load_universe_symbols_from_stock_pool()
    universe_symbols: list[str] = []
    universe_source = "unknown"
    raw_universe_symbols = meta.get("universe_symbols")
    if isinstance(raw_universe_symbols, list):
        universe_symbols = [str(s).strip() for s in raw_universe_symbols if str(s).strip()]
        if universe_symbols:
            universe_source = "metadata.universe_symbols"
    if not universe_symbols and stock_pool_symbols:
        universe_symbols = list(stock_pool_symbols)
        universe_source = "stock_pool_manager"
    if not universe_symbols:
        universe_symbols = _load_universe_symbols_from_local_daily_dir(data_root=data_root)
        if universe_symbols:
            universe_source = "local_daily_dir_degraded_read"

    candidate_path_raw = meta.get("candidate_snapshot_path")
    candidate_path = candidate_path_raw if isinstance(candidate_path_raw, str | Path) else None
    candidate_snapshot_facts = _load_candidate_snapshot_facts(
        runtime_dir=runtime_dir,
        explicit_path=candidate_path,
    )
    candidate_symbols_full = _load_candidate_pool(
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        explicit_path=candidate_path,
    )
    pool_filters: JsonDict = {}
    if stock_pool_symbols:
        universe_symbols, universe_formal_diag = _restrict_symbols_to_formal_universe(
            symbols=universe_symbols,
            allowed_symbols=stock_pool_symbols,
            label="universe_formal_stock_pool",
        )
        pool_filters["universe_formal_stock_pool"] = dict(universe_formal_diag)
        if str(universe_source).startswith("metadata.") and _safe_int(universe_formal_diag.get("removed_count"), 0) > 0:
            universe_source = "metadata.universe_symbols_restricted_to_stock_pool"
        candidate_symbols_full, candidate_formal_diag = _restrict_symbols_to_formal_universe(
            symbols=candidate_symbols_full,
            allowed_symbols=stock_pool_symbols,
            label="candidate_formal_stock_pool",
        )
        pool_filters["candidate_formal_stock_pool"] = dict(candidate_formal_diag)
    universe_symbols, universe_filter_diag = _filter_symbols_for_local_d1_features(
        symbols=universe_symbols,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="universe",
    )
    pool_filters["universe"] = dict(universe_filter_diag)
    candidate_symbols_full, candidate_filter_diag = _filter_symbols_for_local_d1_features(
        symbols=candidate_symbols_full,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="candidate",
    )
    pool_filters["candidate"] = dict(candidate_filter_diag)
    return {
        "stock_pool_symbols": list(stock_pool_symbols),
        "universe_symbols": list(universe_symbols),
        "universe_source": str(universe_source),
        "candidate_snapshot_facts": dict(candidate_snapshot_facts),
        "candidate_symbols_full": list(candidate_symbols_full),
        "pool_filters": dict(pool_filters),
    }


def _resolve_selection_artifact_path(
    *,
    selection_artifact_hint: str,
    selection_reuse_run_id: str,
    runtime_dir: Path,
) -> Path | None:
    if selection_artifact_hint:
        s = str(selection_artifact_hint).strip()
        if s.startswith("/app/"):
            s = s[len("/app/") :]
        p = Path(s)
        if not p.is_absolute():
            p = Path.cwd() / p
        return p
    if selection_reuse_run_id:
        relative_path = Path("training_runs") / selection_reuse_run_id / "selection_symbols.json"
        candidate_paths = [
            runtime_dir / relative_path,
            Path("runtime_data") / relative_path,
        ]
        for research_root in (
            Path("runtime_data") / "research" / "rl_training_batches",
            Path("runtime_data") / "research" / "optuna",
        ):
            if research_root.is_dir():
                candidate_paths.extend(research_root.glob(f"*/{relative_path.as_posix()}"))
                candidate_paths.extend(research_root.glob(f"*/*/{relative_path.as_posix()}"))
        existing_paths = {path.resolve() for path in candidate_paths if path.is_file()}
        if len(existing_paths) > 1:
            raise RuntimeError("selection_reuse_artifact_ambiguous")
        if existing_paths:
            return next(iter(existing_paths))
        return None
    return None


def _build_session_ohlcv_window_loader(
    *,
    meta: JsonDict,
    data_root: Path,
    window_days: int,
    as_of_date: str,
    min_rows_required: int,
) -> Callable[[str], pd.DataFrame | None]:
    session_ohlcv_cache: dict[tuple[str, str, int, str, int], pd.DataFrame | None] = {}
    session_ohlcv_cache_stats = {
        "status": "ready",
        "hits": 0,
        "misses": 0,
        "requested_symbols": 0,
        "cached_symbol_windows": 0,
    }
    meta["session_ohlcv_cache"] = session_ohlcv_cache_stats

    def _load_symbol_window_with_session_cache(sym: str) -> pd.DataFrame | None:
        session_ohlcv_cache_stats["requested_symbols"] = _safe_int(session_ohlcv_cache_stats["requested_symbols"], 0) + 1
        key = _build_ohlcv_session_cache_key(
            data_root=data_root,
            symbol=str(sym),
            window_days=int(window_days),
            as_of_date=as_of_date,
            min_rows_required=int(min_rows_required),
        )
        if key in session_ohlcv_cache:
            session_ohlcv_cache_stats["hits"] = _safe_int(session_ohlcv_cache_stats["hits"], 0) + 1
        else:
            session_ohlcv_cache_stats["misses"] = _safe_int(session_ohlcv_cache_stats["misses"], 0) + 1
        df = _load_ohlcv_df_via_session_cache(
            session_cache=session_ohlcv_cache,
            data_root=data_root,
            symbol=str(sym),
            window_days=int(window_days),
            as_of_date=as_of_date,
            min_rows_required=int(min_rows_required),
        )
        session_ohlcv_cache_stats["cached_symbol_windows"] = int(len(session_ohlcv_cache))
        return df

    return _load_symbol_window_with_session_cache


def _pick_symbols_with_data(
    *,
    pool: list[str],
    max_loaded: int,
    seed0: int,
    min_rows_required: int,
    load_symbol_window: Callable[[str], pd.DataFrame | None],
    preserve_candidate_order: bool = False,
    ordered_prefix_target: int = 0,
    backfill_shuffle: bool = True,
) -> tuple[list[str], dict[str, pd.DataFrame], JsonDict]:
    ordered = list(dict.fromkeys(str(s).strip() for s in pool if str(s).strip()))
    if not ordered:
        return (
            [],
            {},
            {
                "pool_size": 0,
                "scanned": 0,
                "loaded": 0,
                "missing": 0,
                "invalid": 0,
                "too_short": 0,
                "priority_mode": "empty_pool",
                "preserve_candidate_order": bool(preserve_candidate_order),
                "ordered_prefix_target": int(ordered_prefix_target),
                "ordered_prefix_loaded": 0,
                "ordered_scan_count": 0,
                "backfill_shuffle": bool(backfill_shuffle),
                "backfill_used": False,
                "backfill_loaded": 0,
            },
        )

    picked: list[str] = []
    loaded: dict[str, pd.DataFrame] = {}
    missing = 0
    invalid = 0
    too_short = 0
    scanned = 0

    def _try_load_symbol(sym: str) -> bool:
        nonlocal missing, invalid, too_short, scanned
        scanned += 1
        df = load_symbol_window(sym)
        if df is None:
            missing += 1
            return False
        if df.empty:
            invalid += 1
            return False
        if len(df) < int(min_rows_required):
            too_short += 1
            return False
        loaded[sym] = df
        picked.append(sym)
        return True

    ordered_prefix_loaded = 0
    ordered_scan_count = 0
    backfill_used = False
    backfill_loaded = 0
    priority_mode = "seeded_shuffle_scan"
    if bool(preserve_candidate_order):
        priority_mode = "candidate_order_prefix_then_seeded_backfill"
        ordered_prefix_target_eff = max(0, min(int(max_loaded), int(ordered_prefix_target)))
        if ordered_prefix_target_eff > 0:
            for sym in ordered:
                if _try_load_symbol(sym):
                    ordered_prefix_loaded += 1
                if len(loaded) >= int(ordered_prefix_target_eff):
                    break
            ordered_scan_count = int(scanned)
        remaining = [sym for sym in ordered if sym not in loaded]
        if len(loaded) < int(max_loaded) and remaining:
            backfill_used = True
            if bool(backfill_shuffle):
                rng = np.random.default_rng(int(seed0))
                remaining = [remaining[int(i)] for i in rng.permutation(len(remaining))]
            for sym in remaining:
                if len(loaded) >= int(max_loaded):
                    break
                if _try_load_symbol(sym):
                    backfill_loaded += 1
    else:
        rng = np.random.default_rng(int(seed0))
        for sym in [ordered[int(i)] for i in rng.permutation(len(ordered))]:
            if len(loaded) >= int(max_loaded):
                break
            _try_load_symbol(sym)

    stats = {
        "pool_size": int(len(ordered)),
        "scanned": int(scanned),
        "loaded": int(len(loaded)),
        "missing": int(missing),
        "invalid": int(invalid),
        "too_short": int(too_short),
        "max_loaded": int(max_loaded),
        "priority_mode": str(priority_mode),
        "preserve_candidate_order": bool(preserve_candidate_order),
        "ordered_prefix_target": int(max(0, ordered_prefix_target)),
        "ordered_prefix_loaded": int(ordered_prefix_loaded),
        "ordered_scan_count": int(ordered_scan_count),
        "backfill_shuffle": bool(backfill_shuffle),
        "backfill_used": bool(backfill_used),
        "backfill_loaded": int(backfill_loaded),
    }
    return picked, loaded, stats


def _load_fixed_symbols_with_data(
    *,
    symbols: list[str],
    label: str,
    min_rows_required: int,
    load_symbol_window: Callable[[str], pd.DataFrame | None],
) -> tuple[list[str], dict[str, pd.DataFrame], JsonDict]:
    ordered = [str(s).strip() for s in symbols if str(s).strip()]
    if not ordered:
        return (
            [],
            {},
            {
                "pool_size": 0,
                "loaded": 0,
                "missing": 0,
                "invalid": 0,
                "too_short": 0,
                "selection_mode": "reused_artifact",
            },
        )
    picked: list[str] = []
    loaded: dict[str, pd.DataFrame] = {}
    missing_syms: list[str] = []
    invalid_syms: list[str] = []
    too_short_syms: list[str] = []
    for sym in ordered:
        df = load_symbol_window(sym)
        if df is None:
            missing_syms.append(sym)
            continue
        if df.empty:
            invalid_syms.append(sym)
            continue
        if len(df) < int(min_rows_required):
            too_short_syms.append(sym)
            continue
        loaded[sym] = df
        picked.append(sym)
    stats = {
        "pool_size": int(len(ordered)),
        "loaded": int(len(loaded)),
        "missing": int(len(missing_syms)),
        "invalid": int(len(invalid_syms)),
        "too_short": int(len(too_short_syms)),
        "selection_mode": "reused_artifact",
        "requested_symbols": int(len(ordered)),
        "missing_symbols_sample": list(missing_syms[:5]),
        "invalid_symbols_sample": list(invalid_syms[:5]),
        "too_short_symbols_sample": list(too_short_syms[:5]),
        "label": str(label),
    }
    if missing_syms or invalid_syms or too_short_syms:
        raise RuntimeError(f"{label}_fixed_selection_incomplete")
    return picked, loaded, stats


__all__ = [
    "_append_history",
    "_build_curriculum_window_plan",
    "_build_ohlcv_parsed_cache_path",
    "_build_ohlcv_session_cache_key",
    "_build_ohlcv_window_cache_path",
    "_build_session_ohlcv_window_loader",
    "_build_source_file_signature",
    "_clip_df_to_recent_window",
    "_clip_symbol_map_to_recent_window",
    "_compute_symbol_set_overlap_ratio",
    "_count_recent_streak",
    "_deterministic_sample_symbols",
    "_detect_filesystem_type_for_path",
    "_filter_history_by_trader",
    "_filter_symbols_for_local_d1_features",
    "_get_rl_training_prepared_cache_dir",
    "_get_rl_training_prepared_cache_max_size_mb",
    "_is_rl_training_prepared_cache_on_slow_filesystem",
    "_load_candidate_pool",
    "_load_candidate_snapshot_facts",
    "_load_fixed_symbols_with_data",
    "_load_history_entries",
    "_load_ohlcv_df",
    "_load_ohlcv_df_via_session_cache",
    "_load_or_parse_symbol_daily_df",
    "_load_selection_symbols_from_artifact",
    "_load_universe_symbols_from_local_daily_dir",
    "_load_universe_symbols_from_stock_pool",
    "_normalize_symbol_daily_frame",
    "_normalize_window_ready_ohlcv_df",
    "_pick_symbols_with_data",
    "_prune_rl_training_prepared_cache_dir",
    "_resolve_selection_artifact_path",
    "_resolve_symbol_daily_dir",
    "_resolve_training_selection_pools",
    "_restrict_symbols_to_formal_universe",
    "_write_rl_training_prepared_cache_pickle",
]
