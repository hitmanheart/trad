"""
文件路径：zservices/training/stock_selection_quality_service.py
文件名：stock_selection_quality_service.py
文件职责：
- 基于 ranker 真实分组打分与未来收益，生成 IC/IR 选股质量快照；
- 统一落盘 `stock_selection_quality_last.json + history/`；
- 为 LGBM manifest、RL manifest、后续 UI/工具页提供轻量摘要入口。
"""

from __future__ import annotations

import json
import math
import pickle
import re
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, SupportsFloat, SupportsIndex, TypedDict

import numpy as np
import pandas as pd

from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry
from share.contracts.stock_selection_quality_contracts import (
    CandidatePoolStats,
    DecileSpreadSummary,
    FeatureGroupICSummary,
    HorizonICSummary,
    StockSelectionQualitySnapshot,
    TopKQualitySummary,
    TraderQualitySnapshot,
)
from share.utils.utc_time import utc_now

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

if TYPE_CHECKING:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import SharedTraderDatasetRequest


class _CandidateHistoryTraderPayload(TypedDict):
    feature_cols: list[str]
    parts_X: dict[str, list[np.ndarray]]
    group_symbols: dict[str, list[list[str]]]
    group_sizes: dict[str, list[int]]
    group_as_of_dates: dict[str, list[str]]
    future_return_parts: dict[str, dict[str, list[np.ndarray]]]
    score_parts: dict[str, list[np.ndarray]]


_QUALITY_DESIGN_VERSION = "stock_selection_quality_service_v1"
_CANONICAL_HORIZONS = (5, 10, 20, 60)
_DEFAULT_INCLUDE_SPLITS = ("val",)
_CANONICAL_CANDIDATE_HISTORY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_candidate_symbols_by_trader\.json$")


def _utc_now_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _normalize_yyyymmdd(value: str | None) -> str:
    text = str(value or "").strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = text.replace("-", "")
    if len(text) == 8 and text.isdigit():
        return text
    raise ValueError(f"invalid_yyyymmdd:{value!r}")


def _encode_rank_labels_0_4(values: list[float]) -> list[int]:
    if not values:
        return []
    arr = np.asarray([float(v) if _safe_float(v) is not None else float("nan") for v in values], dtype=float)
    finite_mask = np.isfinite(arr)
    if int(finite_mask.sum()) <= 0:
        return [0 for _ in values]
    filled = np.where(finite_mask, arr, np.nanmedian(arr[finite_mask]))
    ranks = pd.Series(filled).rank(method="average").to_numpy(dtype=float)
    size = max(1, int(len(values)))
    buckets = np.minimum(np.floor((ranks - 1.0) * 5.0 / float(size)).astype(int), 4)
    return [int(max(0, min(4, x))) for x in buckets.tolist()]


def _safe_float(value: object) -> float | None:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return None
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(x):
        return None
    return float(x)


def _safe_int(value: object, default: int = 0) -> int:
    parsed = _safe_float(value)
    if parsed is None:
        return int(default)
    try:
        return int(parsed)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _rank_array(values: np.ndarray) -> np.ndarray:
    if values.size <= 0:
        return np.asarray([], dtype=float)
    series = pd.Series(values.astype(float, copy=False))
    return np.asarray(series.rank(method="average").to_numpy(dtype=float), dtype=float)


def _calc_spearman_rank_ic(scores: np.ndarray, future_returns: np.ndarray) -> float | None:
    if scores.size <= 1 or future_returns.size <= 1 or scores.size != future_returns.size:
        return None
    mask = np.isfinite(scores) & np.isfinite(future_returns)
    if int(mask.sum()) <= 1:
        return None
    x = np.asarray(scores[mask], dtype=float)
    y = np.asarray(future_returns[mask], dtype=float)
    if np.allclose(x, x[0]) or np.allclose(y, y[0]):
        return None
    xr = _rank_array(x)
    yr = _rank_array(y)
    corr = np.corrcoef(xr, yr)[0, 1]
    return float(corr) if math.isfinite(float(corr)) else None


def _split_scores_by_group(scores: np.ndarray, group_sizes: list[int]) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    local_idx = 0
    for raw_size in list(group_sizes or []):
        size = int(raw_size or 0)
        if size <= 0:
            out.append(np.asarray([], dtype=float))
            continue
        if local_idx + size > int(scores.size):
            break
        out.append(np.asarray(scores[local_idx : local_idx + size], dtype=float))
        local_idx += size
    return out


def _build_feature_group_indices(
    *,
    feature_cols: list[str],
    feature_set_version: str,
) -> dict[str, list[int]]:
    registry = get_stock_selection_feature_supply_registry(feature_set_version=str(feature_set_version or ""))
    groups: dict[str, list[int]] = {}
    for idx, feature_name in enumerate(list(feature_cols or [])):
        spec = dict(registry.get(str(feature_name)) or {})
        group_name = str(spec.get("source_provider") or "ungrouped")
        if not group_name:
            group_name = "ungrouped"
        groups.setdefault(group_name, []).append(int(idx))
    if not groups and feature_cols:
        groups["ungrouped"] = list(range(len(feature_cols)))
    return groups


def _calc_group_proxy_scores(X_group: np.ndarray, feature_indices: list[int]) -> np.ndarray | None:
    if X_group is None or getattr(X_group, "ndim", 0) != 2 or not feature_indices:
        return None
    if int(X_group.shape[0]) <= 1:
        return None
    proxy_parts: list[np.ndarray] = []
    for index in list(feature_indices):
        if int(index) < 0 or int(index) >= int(X_group.shape[1]):
            continue
        column = np.asarray(X_group[:, int(index)], dtype=float)
        finite = column[np.isfinite(column)]
        if finite.size <= 0:
            continue
        fill_value = float(np.nanmedian(finite))
        filled = np.where(np.isfinite(column), column, fill_value)
        proxy_parts.append(_rank_array(np.asarray(filled, dtype=float)))
    if not proxy_parts:
        return None
    stacked = np.vstack(proxy_parts)
    return np.asarray(np.nanmean(stacked, axis=0), dtype=float)


def _calc_decile_daily(
    *,
    scores: np.ndarray,
    future_returns: np.ndarray,
) -> tuple[float, float, float] | None:
    if scores.size < 10 or scores.size != future_returns.size:
        return None
    mask = np.isfinite(scores) & np.isfinite(future_returns)
    if int(mask.sum()) < 10:
        return None
    x = np.asarray(scores[mask], dtype=float)
    y = np.asarray(future_returns[mask], dtype=float)
    ranks = _rank_array(x)
    n = int(ranks.size)
    if n < 10:
        return None
    buckets = np.minimum(((ranks - 1.0) * 10.0 / max(1.0, float(n))).astype(int), 9)
    means: list[float] = []
    for bucket in range(10):
        bucket_returns = y[buckets == bucket]
        if bucket_returns.size <= 0:
            return None
        means.append(float(np.mean(bucket_returns)))
    top = float(means[-1])
    bottom = float(means[0])
    monotonic_hits = 0
    for left, right in zip(means[:-1], means[1:], strict=False):
        if float(right) >= float(left):
            monotonic_hits += 1
    monotonicity = float(monotonic_hits / 9.0)
    return top, bottom, monotonicity


def _calc_topk_returns(
    *,
    scores: np.ndarray,
    future_returns: np.ndarray,
    topk: int,
) -> np.ndarray:
    selected = _select_top_indices(scores=scores, future_returns=future_returns, count=int(topk))
    return np.asarray(future_returns[selected], dtype=float) if selected.size > 0 else np.asarray([], dtype=float)


def _select_top_indices(
    *,
    scores: np.ndarray,
    future_returns: np.ndarray,
    count: int,
) -> np.ndarray:
    if scores.size <= 0 or scores.size != future_returns.size:
        return np.asarray([], dtype=int)
    mask = np.isfinite(scores) & np.isfinite(future_returns)
    valid_indices = np.flatnonzero(mask)
    if valid_indices.size <= 0:
        return np.asarray([], dtype=int)
    keep = int(min(max(1, int(count)), int(valid_indices.size)))
    ordered_valid = valid_indices[np.argsort(np.asarray(scores[valid_indices], dtype=float))]
    return np.asarray(ordered_valid[-keep:], dtype=int)


def _mean_selection_turnover(selections: list[tuple[str, set[str]]]) -> float:
    ordered = sorted((date, symbols) for date, symbols in selections if date and symbols)
    if len(ordered) <= 1:
        return 0.0
    values: list[float] = []
    previous = ordered[0][1]
    for _date, current in ordered[1:]:
        denominator = max(1, len(previous), len(current))
        values.append(float(1.0 - len(previous.intersection(current)) / denominator))
        previous = current
    return float(np.mean(np.asarray(values, dtype=float))) if values else 0.0


def _build_ic_decay_summary(rank_ic_by_horizon: dict[str, HorizonICSummary]) -> str:
    ordered: list[tuple[int, float]] = []
    for _key, value in (rank_ic_by_horizon or {}).items():
        horizon = int(getattr(value, "horizon_days", 0) or 0)
        ordered.append((horizon, float(getattr(value, "rank_ic_mean", 0.0) or 0.0)))
    ordered.sort(key=lambda item: item[0])
    if not ordered:
        return "no_ic_data"
    summary = " | ".join(f"{int(h)}d={float(v):.4f}" for h, v in ordered)
    if len(ordered) >= 2:
        weakening = all(ordered[idx + 1][1] <= ordered[idx][1] for idx in range(len(ordered) - 1))
        strengthening = all(ordered[idx + 1][1] >= ordered[idx][1] for idx in range(len(ordered) - 1))
        if weakening:
            return f"{summary} | decay=weakening"
        if strengthening:
            return f"{summary} | decay=strengthening"
    return f"{summary} | decay=mixed"


def _build_candidate_pool_stats(
    *,
    included_group_sizes: list[int],
    included_dates: list[str],
) -> CandidatePoolStats:
    if not included_group_sizes:
        return CandidatePoolStats()
    return CandidatePoolStats(
        avg_candidate_count=float(np.mean(np.asarray(included_group_sizes, dtype=float))),
        min_candidate_count=int(min(included_group_sizes)),
        max_candidate_count=int(max(included_group_sizes)),
        coverage_days=int(len(included_dates)),
        total_window_days=int(len(set(included_dates))),
    )


def _resolve_unified_root(explicit_root: Path | None = None) -> Path:
    return Path(explicit_root) if explicit_root is not None else Path("trad_data") / "unified"


def _resolve_candidate_history_files(
    *,
    candidate_history_dir: Path,
    as_of_date: str | None = None,
) -> list[Path]:
    cutoff = _normalize_yyyymmdd(as_of_date) if str(as_of_date or "").strip() else ""
    files: list[Path] = []
    for path in sorted(candidate_history_dir.glob("*.json")):
        if not _CANONICAL_CANDIDATE_HISTORY_RE.match(path.name):
            continue
        file_ymd = path.name[:10].replace("-", "")
        if cutoff and file_ymd > cutoff:
            continue
        files.append(path)
    return files


def _candidate_history_lineage(payload: Mapping[str, object]) -> JsonDict:
    request = _dict_or_empty(payload.get("request"))
    return {
        "stock_selector_version_id": str(
            payload.get("stock_selector_version_id") or request.get("stock_selector_version_id") or ""
        ),
        "stock_selector_manifest_path": str(
            payload.get("stock_selector_manifest_path") or request.get("stock_selector_manifest_path") or ""
        ),
        "feature_set_id": str(payload.get("feature_set_id") or request.get("feature_set_id") or ""),
        "prediction_run_id": str(payload.get("prediction_run_id") or request.get("prediction_run_id") or ""),
    }


def _load_same_day_selection_history_lineage(
    *,
    selection_history_dir: Path,
    iso_date: str,
) -> JsonDict:
    """Read same-day formal selector identity when older candidate files lack it."""
    path = selection_history_dir / f"{iso_date}_stock_selection_by_trader.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    payload = _dict_or_empty(raw)
    if str(payload.get("as_of_date") or "").strip() != str(iso_date):
        return {}
    return {
        "stock_selector_version_id": str(payload.get("stock_selector_version_id") or ""),
        "stock_selector_manifest_path": str(payload.get("stock_selector_manifest_path") or ""),
        "feature_set_id": str(
            payload.get("feature_set_id") or payload.get("feature_set_version") or ""
        ),
        "prediction_run_id": str(payload.get("prediction_run_id") or ""),
    }


def _merge_candidate_history_lineage(
    *,
    candidate_lineage: Mapping[str, object],
    selection_history_lineage: Mapping[str, object],
) -> tuple[JsonDict, bool, bool]:
    """Prefer candidate identity, use matching formal history only to fill empty fields."""
    candidate = _dict_or_empty(candidate_lineage)
    selection = _dict_or_empty(selection_history_lineage)
    candidate_selector = str(candidate.get("stock_selector_version_id") or "").strip()
    selection_selector = str(selection.get("stock_selector_version_id") or "").strip()
    conflict = bool(candidate_selector and selection_selector and candidate_selector != selection_selector)
    merged: JsonDict = {}
    used_selection_history = False
    for key in (
        "stock_selector_version_id",
        "stock_selector_manifest_path",
        "feature_set_id",
        "prediction_run_id",
    ):
        candidate_value = str(candidate.get(key) or "").strip()
        selection_value = str(selection.get(key) or "").strip()
        if candidate_value:
            merged[key] = candidate_value
        elif selection_value and not conflict:
            merged[key] = selection_value
            used_selection_history = True
        else:
            merged[key] = ""
    return merged, used_selection_history, conflict


def _collect_trading_days_from_unified(*, raw_daily_dir: Path) -> list[str]:
    return sorted(
        p.name[:8]
        for p in raw_daily_dir.glob("*_stock_daily.csv")
        if len(p.name) >= 8 and p.name[:8].isdigit()
    )


def _load_open_price_map_by_day(*, raw_daily_dir: Path, required_days: set[str]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for ymd in sorted(str(day) for day in required_days if str(day)):
        path = raw_daily_dir / f"{ymd}_stock_daily.csv"
        if not path.exists():
            continue
        try:
            df = pd.read_csv(path, usecols=["symbol", "open"])
        except (OSError, ValueError, TypeError, UnicodeDecodeError):
            continue
        if df.empty or "symbol" not in df.columns or "open" not in df.columns:
            continue
        day_map: dict[str, float] = {}
        for row in df.itertuples(index=False):
            symbol = str(getattr(row, "symbol", "") or "").strip()
            if not symbol:
                continue
            open_px = _safe_float(getattr(row, "open", None))
            if open_px is None or open_px <= 0.0:
                continue
            day_map[symbol] = float(open_px)
        out[str(ymd)] = day_map
    return out


def build_stock_selection_quality_snapshot_from_candidate_history(
    *,
    runtime_dir: Path,
    unified_root: Path | None = None,
    as_of_date: str | None = None,
    selector_version_id: str | None = None,
    mature_horizon_days_by_trader: Mapping[str, int] | None = None,
    recent_mature_signal_days: int | None = None,
    topk: int = 10,
    quality_run_id: str = "candidate_history_live_scores",
) -> StockSelectionQualitySnapshot:
    runtime_root = Path(runtime_dir)
    candidate_history_dir = runtime_root / "candidate_history"
    selection_history_dir = runtime_root / "stock_selection_history"
    raw_daily_dir = _resolve_unified_root(unified_root) / "raw" / "stock" / "stock_daily" / "daily"
    if not candidate_history_dir.exists():
        raise FileNotFoundError(f"candidate_history_not_found:{candidate_history_dir.as_posix()}")
    if not raw_daily_dir.exists():
        raise FileNotFoundError(f"stock_daily_dir_not_found:{raw_daily_dir.as_posix()}")

    candidate_files = _resolve_candidate_history_files(candidate_history_dir=candidate_history_dir, as_of_date=as_of_date)
    if not candidate_files:
        raise ValueError("no_canonical_candidate_history_files")

    trading_days = _collect_trading_days_from_unified(raw_daily_dir=raw_daily_dir)
    if not trading_days:
        raise ValueError("no_stock_daily_snapshots")
    day_to_index = {str(day): idx for idx, day in enumerate(trading_days)}

    target_selector_version = str(selector_version_id or "").strip()
    candidate_rows: list[tuple[JsonDict, JsonDict, str, int]] = []
    required_days: set[str] = set()
    lineage_missing_file_count = 0
    lineage_rejected_file_count = 0
    lineage_selection_history_fill_file_count = 0
    lineage_conflict_file_count = 0
    for path in candidate_files:
        iso_date = str(path.name[:10])
        idx = day_to_index.get(iso_date.replace("-", ""))
        if idx is None:
            continue
        raw_payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw_payload, Mapping):
            raise ValueError(f"invalid_candidate_history_payload:{path.as_posix()}")
        payload = dict(raw_payload)
        candidate_lineage = _candidate_history_lineage(payload)
        selection_history_lineage = _load_same_day_selection_history_lineage(
            selection_history_dir=selection_history_dir,
            iso_date=iso_date,
        )
        lineage, used_selection_history, lineage_conflict = _merge_candidate_history_lineage(
            candidate_lineage=candidate_lineage,
            selection_history_lineage=selection_history_lineage,
        )
        snapshot_selector_version = str(lineage.get("stock_selector_version_id") or "")
        if target_selector_version and snapshot_selector_version != target_selector_version:
            lineage_rejected_file_count += 1
            continue
        if not snapshot_selector_version:
            lineage_missing_file_count += 1
        if used_selection_history:
            lineage_selection_history_fill_file_count += 1
        if lineage_conflict:
            lineage_conflict_file_count += 1
        candidate_rows.append((payload, lineage, iso_date, idx))
        for horizon in _CANONICAL_HORIZONS:
            entry_idx = int(idx + 1)
            exit_idx = int(idx + 1 + int(horizon))
            if entry_idx < len(trading_days):
                required_days.add(str(trading_days[entry_idx]))
            if exit_idx < len(trading_days):
                required_days.add(str(trading_days[exit_idx]))
    if not candidate_rows:
        raise ValueError("candidate_history_has_no_rows_on_trading_calendar")

    mature_dates_by_trader: dict[str, set[str]] = {}
    mature_window_by_trader: JsonDict = {}
    requested_recent_days = max(0, int(recent_mature_signal_days or 0))
    for raw_trader, raw_horizon in dict(mature_horizon_days_by_trader or {}).items():
        trader_key = str(raw_trader or "").strip().lower()
        horizon_days = _safe_int(raw_horizon, default=0)
        if not trader_key or horizon_days <= 0 or requested_recent_days <= 0:
            continue
        eligible_dates = [
            iso_date
            for _payload, _lineage, iso_date, idx in candidate_rows
            if int(idx + 1 + horizon_days) < len(trading_days)
        ]
        selected_dates = sorted(set(eligible_dates))[-requested_recent_days:]
        mature_dates_by_trader[trader_key] = set(selected_dates)
        mature_window_by_trader[trader_key] = {
            "horizon_days": int(horizon_days),
            "requested_signal_days": int(requested_recent_days),
            "mature_signal_days": int(len(selected_dates)),
            "window_start": str(selected_dates[0]) if selected_dates else "",
            "window_end": str(selected_dates[-1]) if selected_dates else "",
        }

    open_by_day = _load_open_price_map_by_day(raw_daily_dir=raw_daily_dir, required_days=required_days)
    trader_payloads: dict[str, _CandidateHistoryTraderPayload] = {}
    latest_stock_selector_version = ""
    latest_candidate_generation_version = ""

    lineage_selector_versions: set[str] = set()
    lineage_manifest_paths: set[str] = set()
    lineage_feature_set_ids: set[str] = set()
    lineage_prediction_run_ids: set[str] = set()
    for payload, lineage, iso_date, idx in candidate_rows:
        latest_stock_selector_version = str(lineage.get("stock_selector_version_id") or latest_stock_selector_version)
        latest_candidate_generation_version = str(payload.get("candidate_generation_version_id") or latest_candidate_generation_version)
        for value, collector in (
            (lineage.get("stock_selector_version_id"), lineage_selector_versions),
            (lineage.get("stock_selector_manifest_path"), lineage_manifest_paths),
            (lineage.get("feature_set_id"), lineage_feature_set_ids),
            (lineage.get("prediction_run_id"), lineage_prediction_run_ids),
        ):
            if str(value or ""):
                collector.add(str(value))
        scores_by_trader = _dict_or_empty(payload.get("candidate_scores_by_trader"))
        for trader_type, rows in scores_by_trader.items():
            if not isinstance(rows, list) or not rows:
                continue
            parsed_rows: list[tuple[str, float]] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                symbol = str(row.get("symbol") or "").strip()
                score = _safe_float(row.get("score"))
                if not symbol or score is None:
                    continue
                parsed_rows.append((symbol, float(score)))
            if len(parsed_rows) <= 1:
                continue
            trader_key = str(trader_type or "")
            selected_mature_dates = mature_dates_by_trader.get(trader_key.lower())
            if selected_mature_dates is not None and iso_date not in selected_mature_dates:
                continue
            state = trader_payloads.get(trader_key)
            if state is None:
                state = {
                    "feature_cols": [],
                    "parts_X": {"val": []},
                    "group_symbols": {"val": []},
                    "group_sizes": {"val": []},
                    "group_as_of_dates": {"val": []},
                    "future_return_parts": {"val": {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS}},
                    "score_parts": {"val": []},
                }
                trader_payloads[trader_key] = state
            symbols = [symbol for symbol, _score in parsed_rows]
            scores = np.asarray([score for _symbol, score in parsed_rows], dtype=float)
            group_size = int(scores.size)
            state["parts_X"]["val"].append(np.zeros((group_size, 0), dtype=float))
            state["group_symbols"]["val"].append(list(symbols))
            state["group_sizes"]["val"].append(group_size)
            state["group_as_of_dates"]["val"].append(str(iso_date))
            state["score_parts"]["val"].append(scores)
            for horizon in _CANONICAL_HORIZONS:
                future_values: list[float] = []
                entry_idx = int(idx + 1)
                exit_idx = int(idx + 1 + int(horizon))
                if entry_idx >= len(trading_days) or exit_idx >= len(trading_days):
                    future_values = [float("nan")] * group_size
                else:
                    entry_day = str(trading_days[entry_idx])
                    exit_day = str(trading_days[exit_idx])
                    entry_map = open_by_day.get(entry_day) or {}
                    exit_map = open_by_day.get(exit_day) or {}
                    for symbol in symbols:
                        open_entry = _safe_float(entry_map.get(symbol))
                        open_exit = _safe_float(exit_map.get(symbol))
                        if open_entry is None or open_exit is None or open_entry <= 0.0:
                            future_values.append(float("nan"))
                            continue
                        gross = float(open_exit / open_entry - 1.0)
                        future_values.append(float(gross - 2.0 * (0.00012 + 0.0002)))
                state["future_return_parts"]["val"][f"{int(horizon)}d"].append(np.asarray(future_values, dtype=float))

    if not trader_payloads:
        raise ValueError("candidate_history_has_no_trader_scores")

    latest_as_of = max(str(iso_date) for _payload, _lineage, iso_date, _idx in candidate_rows)
    return build_stock_selection_quality_snapshot_from_ranker_parts(
        quality_run_id=str(quality_run_id or "candidate_history_live_scores"),
        as_of_date=str(latest_as_of),
        trader_payloads=trader_payloads,
        design_version=_QUALITY_DESIGN_VERSION,
        feature_set_version="candidate_history_live_scores",
        label_family_version="open_to_open_net_cost_v1",
        training_profile_id="candidate_history_live_scores",
        execution_mode="candidate_history_backfill",
        source="candidate_history_live_scores",
        include_splits=("val",),
        metadata={
            "score_window_source": "runtime_data/candidate_history/*_candidate_symbols_by_trader.json",
            "score_file_count": int(len(candidate_rows)),
            "latest_stock_selector_version_id": str(latest_stock_selector_version),
            "latest_candidate_generation_version_id": str(latest_candidate_generation_version),
            "selector_version_id_filter": target_selector_version,
            "selector_version_ids_observed": sorted(lineage_selector_versions),
            "stock_selector_manifest_paths_observed": sorted(lineage_manifest_paths),
            "feature_set_ids_observed": sorted(lineage_feature_set_ids),
            "prediction_run_ids_observed": sorted(lineage_prediction_run_ids),
            "lineage_missing_file_count": int(lineage_missing_file_count),
            "lineage_rejected_file_count": int(lineage_rejected_file_count),
            "lineage_selection_history_fill_file_count": int(lineage_selection_history_fill_file_count),
            "lineage_conflict_file_count": int(lineage_conflict_file_count),
            "lineage_status": (
                "qualified_current_selector"
                if (
                    target_selector_version
                    and len(lineage_selector_versions) == 1
                    and lineage_missing_file_count == 0
                    and lineage_conflict_file_count == 0
                )
                else "mixed_or_unqualified"
            ),
            "recent_mature_signal_days_requested": int(requested_recent_days),
            "recent_mature_window_by_trader": mature_window_by_trader,
            "feature_group_ic_unavailable_reason": "candidate_history_has_scores_but_not_full_feature_matrix",
        },
        topk=int(topk),
    )


def _resolve_latest_lgbm_manifest_path(*, runtime_dir: Path, as_of_date: str | None = None) -> Path:
    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    if not manifest_dir.exists():
        raise FileNotFoundError(f"lgbm_manifest_dir_not_found:{manifest_dir.as_posix()}")
    cutoff = str(as_of_date or "").strip()
    candidates = sorted(manifest_dir.glob("*_lgbm_ranker_manifest__*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in candidates:
        if not cutoff or str(path.name[:10]) <= cutoff:
            return path
    raise FileNotFoundError("no_lgbm_manifest_found")


def _ensure_unified_ready_for_end_date(*, unified_root: Path, required_end_ymd: str) -> JsonDict:
    from zservices.data.trad_data_snapshot_runtime import collect_unified_data_latest_dates

    diag = collect_unified_data_latest_dates(unified_root=unified_root)
    latest_common = str(diag.get("latest_common_trade_date") or "")
    if required_end_ymd and (not latest_common or latest_common < required_end_ymd):
        raise ValueError(
            f"unified_snapshot_not_ready:required_end_ymd={required_end_ymd}:latest_common_trade_date={latest_common or 'missing'}"
        )
    return dict(diag)


def _ensure_stock_behavior_read_ready(*, feature_cols: list[str], start_yyyymmdd: str, end_yyyymmdd: str) -> JsonDict:
    from zservices.data.stock_behavior_runtime import STOCK_BEHAVIOR_FEATURE_COLUMNS, ensure_stock_behavior_range_ready

    if not any(str(col) in set(STOCK_BEHAVIOR_FEATURE_COLUMNS) for col in feature_cols):
        return {"status": "not_required", "success": True}
    out = ensure_stock_behavior_range_ready(
        start_date=str(start_yyyymmdd),
        end_date=str(end_yyyymmdd),
        allow_refresh=False,
        refresh_reason="training_quality_readonly_preflight",
    )
    if not bool(out.get("success")):
        raise ValueError(
            "stock_behavior_not_ready_in_current_container:"
            f"start={start_yyyymmdd}:end={end_yyyymmdd}:missing_days={_safe_int(out.get('missing_days'))}"
        )
    return dict(out)


def _build_shared_requests_from_manifest(
    *,
    manifest: Mapping[str, object],
    trader_filter: set[str] | None,
) -> tuple[list[SharedTraderDatasetRequest], dict[str, JsonDict], list[str]]:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    feature_cols = [str(col) for col in _list_or_empty(manifest.get("feature_cols")) if str(col)]
    if not feature_cols:
        raise ValueError("manifest_missing_feature_cols")
    bounds = _dict_or_empty(manifest.get("train_window_bounds"))
    if not bounds:
        raise ValueError("manifest_missing_train_window_bounds")
    models = _list_or_empty(manifest.get("models"))
    label_version_by_trader = _dict_or_empty(manifest.get("label_version_by_trader"))
    label_family_by_trader = _dict_or_empty(manifest.get("label_family_by_trader"))
    horizon_days_by_trader = _dict_or_empty(manifest.get("horizon_days_by_trader"))
    feature_set_version = str(manifest.get("feature_set_version") or "")
    universe_policy = _dict_or_empty(manifest.get("universe_policy"))
    if not universe_policy:
        # Older manifests predate the explicit policy field. Their formal
        # dataset contract was all_tradable_v1, so preserve that exact legacy
        # meaning instead of guessing from today's stock-pool settings.
        universe_policy = {"policy_id": "all_tradable_v1", "thresholds": {}}
    universe_policy_id = str(universe_policy.get("policy_id") or "all_tradable_v1")
    universe_thresholds = _dict_or_empty(universe_policy.get("thresholds"))

    requests: list[SharedTraderDatasetRequest] = []
    model_entry_by_trader: dict[str, JsonDict] = {}
    trader_keys: list[str] = []
    for model_entry in models:
        if not isinstance(model_entry, Mapping) or not bool(model_entry.get("success")):
            continue
        trader_type = str(model_entry.get("trader_type") or "").strip().lower()
        if not trader_type:
            continue
        if trader_filter and trader_type not in trader_filter:
            continue
        effective_feature_cols = [
            str(value).strip()
            for value in _list_or_empty(model_entry.get("effective_feature_cols"))
            if str(value).strip()
        ]
        trader_feature_cols = effective_feature_cols or list(feature_cols)
        entry_delay_days = _safe_int(model_entry.get("entry_delay_days"), default=1)
        horizon_days = _safe_int(horizon_days_by_trader.get(trader_type) or model_entry.get("horizon_days"), default=5)
        cfg = SSOTRankerDatasetConfig(
            label_version=str(label_version_by_trader.get(trader_type) or model_entry.get("label_version") or ""),
            label_family=str(label_family_by_trader.get(trader_type) or model_entry.get("label_family") or "raw_return_v1"),
            entry_delay_days=int(entry_delay_days),
            horizon_days=int(horizon_days),
            commission=float(_safe_float(model_entry.get("commission")) or 0.0),
            slippage=float(_safe_float(model_entry.get("slippage")) or 0.0),
            risk_adjusted_label=bool(model_entry.get("risk_adjusted_label")),
            risk_adjusted_epsilon=float(_safe_float(model_entry.get("risk_adjusted_epsilon")) or 0.005),
            industry_neutral_label=bool(model_entry.get("industry_neutral_label")),
            tail_risk_threshold=float(_safe_float(model_entry.get("tail_risk_threshold")) or 0.08),
            feature_set_version=str(feature_set_version or ""),
            feature_cols=tuple(trader_feature_cols),
            train_month_start=_safe_int(bounds.get("train_month_start")),
            train_month_end=_safe_int(bounds.get("train_month_end")),
            val_month_start=_safe_int(bounds.get("val_month_start")),
            val_month_end=_safe_int(bounds.get("val_month_end")),
            test_month_start=_safe_int(bounds.get("test_month_start")),
            test_month_end=_safe_int(bounds.get("test_month_end")),
            train_window_months=_safe_int(manifest.get("train_window_months") or bounds.get("train_window_months")) or None,
            val_window_months=_safe_int(manifest.get("val_window_months") or bounds.get("val_window_months")) or None,
            test_window_months=_safe_int(manifest.get("test_window_months") or bounds.get("test_window_months")) or None,
            embargo_trading_days=int(entry_delay_days + horizon_days),
            start_yyyymmdd=str(bounds.get("start_yyyymmdd") or ""),
            end_yyyymmdd=str(bounds.get("end_yyyymmdd") or ""),
            universe_policy_id=universe_policy_id,
            stock_pool_float_cap_threshold_billion=float(
                _safe_float(universe_thresholds.get("float_cap_threshold_billion")) or 12.0
            ),
            stock_pool_avg_amount_threshold_wan=float(
                _safe_float(universe_thresholds.get("avg_amount_threshold_wan")) or 5000.0
            ),
            stock_pool_price_threshold_yuan=float(
                _safe_float(universe_thresholds.get("price_threshold_yuan")) or 1.0
            ),
        )
        requests.append(
            SharedTraderDatasetRequest(
                trader_type=str(trader_type),
                cfg=cfg,
                encode_relevance=_encode_rank_labels_0_4,
                include_splits=("val", "test"),
            )
        )
        model_entry_copy = dict(model_entry)
        # Persist the resolved columns so the later model prediction uses the
        # exact contract that built this trader's replay matrix.
        model_entry_copy["effective_feature_cols"] = list(trader_feature_cols)
        model_entry_by_trader[trader_type] = model_entry_copy
        trader_keys.append(trader_type)
    if not requests:
        raise ValueError("manifest_has_no_successful_models_for_requested_traders")
    return requests, model_entry_by_trader, feature_cols


def build_stock_selection_quality_snapshot_from_training_manifest(
    *,
    runtime_dir: Path,
    unified_root: Path | None = None,
    manifest_path: Path | None = None,
    trader_types: list[str] | None = None,
    topk: int = 10,
    include_splits: tuple[str, ...] = ("val", "test"),
    quality_run_id: str = "",
) -> StockSelectionQualitySnapshot:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import build_ssot_ranker_datasets_shared_scan

    runtime_root = Path(runtime_dir)
    unified = _resolve_unified_root(unified_root)
    resolved_manifest_path = Path(manifest_path) if manifest_path is not None else _resolve_latest_lgbm_manifest_path(runtime_dir=runtime_root)
    manifest = json.loads(resolved_manifest_path.read_text(encoding="utf-8"))
    trader_filter = {str(x).strip().lower() for x in list(trader_types or []) if str(x).strip()}
    requests, model_entry_by_trader, feature_cols = _build_shared_requests_from_manifest(
        manifest=manifest,
        trader_filter=(trader_filter or None),
    )
    bounds = manifest.get("train_window_bounds") if isinstance(manifest.get("train_window_bounds"), dict) else {}
    start_yyyymmdd = str(bounds.get("start_yyyymmdd") or "")
    end_yyyymmdd = str(bounds.get("end_yyyymmdd") or "")
    if not start_yyyymmdd or not end_yyyymmdd:
        raise ValueError("manifest_missing_train_window_bounds_dates")
    unified_diag = _ensure_unified_ready_for_end_date(unified_root=unified, required_end_ymd=str(end_yyyymmdd))
    replay_feature_cols = [
        str(column)
        for model_entry in model_entry_by_trader.values()
        for column in _list_or_empty(model_entry.get("effective_feature_cols"))
        if str(column)
    ]
    stock_behavior_preflight = _ensure_stock_behavior_read_ready(
        feature_cols=replay_feature_cols,
        start_yyyymmdd=str(start_yyyymmdd),
        end_yyyymmdd=str(end_yyyymmdd),
    )
    shared_parts_by_trader, _shared_stats_by_trader = build_ssot_ranker_datasets_shared_scan(requests=requests, progress_callback=None)
    trader_payloads: dict[str, JsonDict] = {}
    effective_feature_column_count_by_trader: JsonDict = {}
    for trader_type, model_entry in model_entry_by_trader.items():
        shared_parts = dict(shared_parts_by_trader.get(str(trader_type)) or {})
        if not shared_parts:
            continue
        model_path = Path(str(model_entry.get("model_path") or ""))
        if not model_path.exists():
            raise FileNotFoundError(f"model_path_not_found:{model_path.as_posix()}")
        bundle = pickle.loads(model_path.read_bytes())
        model = bundle.get("model") if isinstance(bundle, dict) else None
        if model is None or not hasattr(model, "predict"):
            raise ValueError(f"invalid_model_bundle:{model_path.as_posix()}")
        trader_feature_cols = [
            str(value).strip()
            for value in _list_or_empty(model_entry.get("effective_feature_cols"))
            if str(value).strip()
        ]
        bundle_feature_cols = [
            str(value).strip()
            for value in _list_or_empty(bundle.get("feature_cols") if isinstance(bundle, dict) else None)
            if str(value).strip()
        ]
        if bundle_feature_cols and bundle_feature_cols != trader_feature_cols:
            raise ValueError(
                "training_manifest_model_feature_contract_mismatch:"
                f"trader={trader_type}:manifest_count={len(trader_feature_cols)}:"
                f"bundle_count={len(bundle_feature_cols)}"
            )
        parts_X = _dict_or_empty(shared_parts.get("parts_X"))
        score_parts: dict[str, list[np.ndarray]] = {}
        for split in include_splits:
            split_key = str(split)
            groups = [np.asarray(group, dtype=float) for group in _list_or_empty(parts_X.get(split_key))]
            score_parts[split_key] = [np.asarray(model.predict(group), dtype=float) for group in groups] if groups else []
        trader_payloads[str(trader_type)] = {
            "feature_cols": list(trader_feature_cols),
            "parts_X": shared_parts.get("parts_X"),
            "group_symbols": shared_parts.get("group_symbols"),
            "group_sizes": shared_parts.get("group_sizes"),
            "group_as_of_dates": shared_parts.get("group_as_of_dates"),
            "future_return_parts": shared_parts.get("future_return_parts"),
            "future_max_drawdown_parts": shared_parts.get("future_max_drawdown_parts"),
            "score_parts": score_parts,
        }
        effective_feature_column_count_by_trader[str(trader_type)] = int(len(trader_feature_cols))
    if not trader_payloads:
        raise ValueError("training_manifest_shared_scan_produced_no_payloads")
    manifest_name = resolved_manifest_path.stem
    return build_stock_selection_quality_snapshot_from_ranker_parts(
        quality_run_id=str(quality_run_id or f"training_manifest__{manifest_name}"),
        as_of_date=str(manifest.get("as_of_date") or ""),
        trader_payloads=trader_payloads,
        design_version=_QUALITY_DESIGN_VERSION,
        feature_set_version=str(manifest.get("feature_set_version") or ""),
        label_family_version=str(manifest.get("label_family_version") or ""),
        training_profile_id=str(manifest.get("training_profile_id") or ""),
        execution_mode="training_manifest_replay",
        source="training_manifest_full_features",
        include_splits=tuple(str(x) for x in include_splits if str(x)),
        metadata={
            "source_manifest_path": str(resolved_manifest_path.as_posix()),
            "source_manifest_name": str(resolved_manifest_path.name),
            "selected_traders": sorted(trader_payloads.keys()),
            "unified_latest_common_trade_date": str(unified_diag.get("latest_common_trade_date") or ""),
            "stock_behavior_read_preflight": dict(stock_behavior_preflight),
            "effective_feature_column_count_by_trader": dict(effective_feature_column_count_by_trader),
        },
        topk=int(topk),
    )


def build_trader_quality_manifest_summary(
    snapshot: StockSelectionQualitySnapshot | Mapping[str, object] | None,
    *,
    trader_type: str,
    source_path: str | None = None,
) -> JsonDict:
    parsed = (
        snapshot
        if isinstance(snapshot, StockSelectionQualitySnapshot)
        else StockSelectionQualitySnapshot.from_dict(dict(snapshot) if isinstance(snapshot, Mapping) else {})
    )
    trader_key = str(trader_type or "")
    trader_snapshot = parsed.by_trader.get(trader_key)
    if trader_snapshot is None:
        return {
            "status": "missing_trader",
            "trader_type": trader_key,
            "source_path": str(source_path or ""),
            "snapshot_as_of_date": str(parsed.as_of_date or ""),
        }
    return {
        "status": "ready",
        "trader_type": trader_key,
        "source_path": str(source_path or ""),
        "snapshot_as_of_date": str(parsed.as_of_date or ""),
        "window_start": str(parsed.window_start or ""),
        "window_end": str(parsed.window_end or ""),
        "execution_mode": str(parsed.execution_mode or ""),
        "candidate_pool_stats": trader_snapshot.candidate_pool_stats.to_dict(),
        "rank_ic_by_horizon": {
            str(key): {
                "rank_ic_mean": float(value.rank_ic_mean),
                "ic_ir": float(value.ic_ir),
                "positive_rate": float(value.positive_rate),
                "coverage": float(value.coverage),
                "sample_days": int(value.sample_days),
            }
            for key, value in trader_snapshot.rank_ic_by_horizon.items()
        },
        "decile_spread_by_horizon": {
            str(key): {
                "spread": float(value.spread),
                "top_decile_avg_return": float(value.top_decile_avg_return),
                "bottom_decile_avg_return": float(value.bottom_decile_avg_return),
                "monotonicity": float(value.monotonicity),
            }
            for key, value in trader_snapshot.decile_spread_by_horizon.items()
        },
        "topk_quality_by_horizon": {
            str(key): {
                "k": int(value.k),
                "avg_return": float(value.avg_return),
                "positive_rate": float(value.positive_rate),
                "q10_return": float(value.q10_return),
                "max_loss": float(value.max_loss),
                "avg_max_drawdown": float(value.avg_max_drawdown),
                "worst_max_drawdown": float(value.worst_max_drawdown),
            }
            for key, value in trader_snapshot.topk_quality_by_horizon.items()
        },
        "ic_decay_summary": str(trader_snapshot.ic_decay_summary or ""),
    }


def build_stock_selection_quality_snapshot_from_ranker_parts(
    *,
    quality_run_id: str,
    as_of_date: str,
    trader_payloads: Mapping[str, Mapping[str, object]],
    design_version: str = _QUALITY_DESIGN_VERSION,
    feature_set_version: str,
    label_family_version: str,
    training_profile_id: str,
    execution_mode: str = "manual",
    source: str = "ssot_cross_section_ranker_groups",
    include_splits: tuple[str, ...] = _DEFAULT_INCLUDE_SPLITS,
    metadata: Mapping[str, object] | None = None,
    topk: int = 10,
) -> StockSelectionQualitySnapshot:
    chosen_splits = tuple(str(x) for x in (include_splits or _DEFAULT_INCLUDE_SPLITS) if str(x))
    if not chosen_splits:
        chosen_splits = _DEFAULT_INCLUDE_SPLITS

    by_trader: dict[str, TraderQualitySnapshot] = {}
    all_dates: list[str] = []
    meta = dict(metadata or {})
    meta.setdefault("feature_group_mapping_source", "stock_selection_feature_supply_registry.source_provider")
    meta.setdefault("feature_group_ic_method", "mean_rank_proxy_v1")
    meta.setdefault("quality_window_splits", list(chosen_splits))
    meta.setdefault("canonical_horizons_days", [int(x) for x in _CANONICAL_HORIZONS])

    for trader_type, payload in dict(trader_payloads or {}).items():
        trader_key = str(trader_type or "")
        if not trader_key or not isinstance(payload, dict):
            continue
        feature_cols = [str(x) for x in list(payload.get("feature_cols") or [])]
        parts_X = _dict_or_empty(payload.get("parts_X"))
        group_sizes = _dict_or_empty(payload.get("group_sizes"))
        group_as_of_dates = _dict_or_empty(payload.get("group_as_of_dates"))
        future_return_parts = _dict_or_empty(payload.get("future_return_parts"))
        future_max_drawdown_parts = _dict_or_empty(payload.get("future_max_drawdown_parts"))
        score_parts = _dict_or_empty(payload.get("score_parts"))
        group_symbols_parts = _dict_or_empty(payload.get("group_symbols"))

        included_group_sizes: list[int] = []
        included_dates: list[str] = []
        horizon_daily_ic: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        top_decile_returns: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        bottom_decile_returns: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        decile_monotonicity: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        candidate_pool_returns: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        top_decile_positive_returns: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        top_decile_max_drawdowns: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        topk_returns_by_horizon: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        topk_max_drawdown_by_horizon: dict[int, list[float]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        top_decile_selections: dict[int, list[tuple[str, set[str]]]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        topk_selections: dict[int, list[tuple[str, set[str]]]] = {int(h): [] for h in _CANONICAL_HORIZONS}
        feature_group_ic_lists: dict[int, dict[str, list[float]]] = {int(h): {} for h in _CANONICAL_HORIZONS}
        feature_groups = _build_feature_group_indices(
            feature_cols=feature_cols,
            feature_set_version=str(feature_set_version or ""),
        )
        skipped_groups = 0

        for split in chosen_splits:
            split_key = str(split)
            split_dates = [str(x) for x in _list_or_empty(group_as_of_dates.get(split_key))]
            split_sizes = [_safe_int(x) for x in _list_or_empty(group_sizes.get(split_key))]
            split_X_groups = _list_or_empty(parts_X.get(split_key))
            split_score_groups = _list_or_empty(score_parts.get(split_key))
            split_future_parts = _dict_or_empty(future_return_parts.get(split_key))
            split_future_max_drawdown_parts = _dict_or_empty(future_max_drawdown_parts.get(split_key))
            split_group_symbols = _list_or_empty(group_symbols_parts.get(split_key))
            group_count = min(len(split_dates), len(split_sizes), len(split_X_groups), len(split_score_groups))
            for group_index in range(group_count):
                emit_date = str(split_dates[group_index] or "")
                size = int(split_sizes[group_index] or 0)
                X_group = np.asarray(split_X_groups[group_index], dtype=float)
                score_group = np.asarray(split_score_groups[group_index], dtype=float)
                if size <= 1 or int(score_group.size) != size or int(getattr(X_group, "shape", (0, 0))[0]) != size:
                    skipped_groups += 1
                    continue
                included_group_sizes.append(int(size))
                included_dates.append(emit_date)
                all_dates.append(emit_date)
                for horizon in _CANONICAL_HORIZONS:
                    horizon_key = f"{int(horizon)}d"
                    split_horizon_groups = _list_or_empty(split_future_parts.get(horizon_key))
                    if group_index >= len(split_horizon_groups):
                        continue
                    future_group = np.asarray(split_horizon_groups[group_index], dtype=float)
                    if int(future_group.size) != int(score_group.size):
                        continue
                    finite_future = future_group[np.isfinite(future_group)]
                    if finite_future.size > 0:
                        candidate_pool_returns[int(horizon)].extend(float(value) for value in finite_future.tolist())
                    ic = _calc_spearman_rank_ic(score_group, future_group)
                    if ic is not None:
                        horizon_daily_ic[int(horizon)].append(float(ic))
                    decile_daily = _calc_decile_daily(scores=score_group, future_returns=future_group)
                    if decile_daily is not None:
                        top_ret, bottom_ret, mono = decile_daily
                        top_decile_returns[int(horizon)].append(float(top_ret))
                        bottom_decile_returns[int(horizon)].append(float(bottom_ret))
                        decile_monotonicity[int(horizon)].append(float(mono))
                    valid_count = int((np.isfinite(score_group) & np.isfinite(future_group)).sum())
                    top_decile_count = max(1, int(math.ceil(valid_count / 10.0)))
                    top_decile_indices = _select_top_indices(
                        scores=score_group,
                        future_returns=future_group,
                        count=top_decile_count,
                    )
                    if top_decile_indices.size > 0:
                        selected_decile_returns = np.asarray(future_group[top_decile_indices], dtype=float)
                        top_decile_positive_returns[int(horizon)].extend(
                            float(value) for value in selected_decile_returns.tolist()
                        )
                    topk_indices = _select_top_indices(
                        scores=score_group,
                        future_returns=future_group,
                        count=int(topk),
                    )
                    topk_returns = np.asarray(future_group[topk_indices], dtype=float)
                    if topk_returns.size > 0:
                        topk_returns_by_horizon[int(horizon)].extend(float(x) for x in topk_returns.tolist())
                    split_dd_groups = _list_or_empty(split_future_max_drawdown_parts.get(horizon_key))
                    if group_index < len(split_dd_groups):
                        dd_group = np.asarray(split_dd_groups[group_index], dtype=float)
                        if int(dd_group.size) == int(score_group.size):
                            selected_decile_dd = dd_group[top_decile_indices]
                            selected_decile_dd = selected_decile_dd[np.isfinite(selected_decile_dd)]
                            if selected_decile_dd.size > 0:
                                top_decile_max_drawdowns[int(horizon)].extend(
                                    float(value) for value in selected_decile_dd.tolist()
                                )
                            selected_dd = dd_group[topk_indices]
                            selected_dd = selected_dd[np.isfinite(selected_dd)]
                            if selected_dd.size > 0:
                                topk_max_drawdown_by_horizon[int(horizon)].extend(float(x) for x in selected_dd.tolist())
                    if group_index < len(split_group_symbols):
                        raw_symbols = _list_or_empty(split_group_symbols[group_index])
                        if len(raw_symbols) == int(score_group.size):
                            symbols = [str(symbol) for symbol in raw_symbols]
                            top_decile_selections[int(horizon)].append(
                                (emit_date, {symbols[int(index)] for index in top_decile_indices.tolist()})
                            )
                            topk_selections[int(horizon)].append(
                                (emit_date, {symbols[int(index)] for index in topk_indices.tolist()})
                            )
                    for group_name, feature_indices in feature_groups.items():
                        proxy_scores = _calc_group_proxy_scores(X_group, feature_indices)
                        if proxy_scores is None or int(proxy_scores.size) != int(future_group.size):
                            continue
                        group_ic = _calc_spearman_rank_ic(proxy_scores, future_group)
                        if group_ic is None:
                            continue
                        feature_group_ic_lists[int(horizon)].setdefault(str(group_name), []).append(float(group_ic))

        total_window_days = len(set(included_dates))
        candidate_pool_stats = _build_candidate_pool_stats(
            included_group_sizes=included_group_sizes,
            included_dates=included_dates,
        )

        rank_ic_by_horizon: dict[str, HorizonICSummary] = {}
        decile_spread_by_horizon: dict[str, DecileSpreadSummary] = {}
        topk_quality_by_horizon: dict[str, TopKQualitySummary] = {}
        feature_group_ic_by_horizon: dict[str, dict[str, FeatureGroupICSummary]] = {}

        for horizon in _CANONICAL_HORIZONS:
            daily_ic = np.asarray(horizon_daily_ic[int(horizon)], dtype=float)
            if daily_ic.size > 0:
                ic_mean = float(np.mean(daily_ic))
                ic_std = float(np.std(daily_ic))
                positive_rate = float(np.mean(daily_ic > 0.0))
                coverage = float(daily_ic.size / max(1, total_window_days))
                ic_ir = float(ic_mean / ic_std) if ic_std > 1e-12 else 0.0
            else:
                ic_mean = 0.0
                ic_std = 0.0
                positive_rate = 0.0
                coverage = 0.0
                ic_ir = 0.0
            rank_ic_by_horizon[f"{int(horizon)}d"] = HorizonICSummary(
                horizon_days=int(horizon),
                rank_ic_mean=float(ic_mean),
                rank_ic_std=float(ic_std),
                ic_ir=float(ic_ir),
                positive_rate=float(positive_rate),
                coverage=float(coverage),
                sample_days=int(daily_ic.size),
            )

            top_decile = np.asarray(top_decile_returns[int(horizon)], dtype=float)
            bottom_decile = np.asarray(bottom_decile_returns[int(horizon)], dtype=float)
            mono_list = np.asarray(decile_monotonicity[int(horizon)], dtype=float)
            candidate_pool_values = np.asarray(candidate_pool_returns[int(horizon)], dtype=float)
            top_decile_values = np.asarray(top_decile_positive_returns[int(horizon)], dtype=float)
            top_decile_drawdowns = np.asarray(top_decile_max_drawdowns[int(horizon)], dtype=float)
            candidate_pool_avg_return = float(np.mean(candidate_pool_values)) if candidate_pool_values.size > 0 else 0.0
            top_decile_avg_return = float(np.mean(top_decile)) if top_decile.size > 0 else 0.0
            decile_spread_by_horizon[f"{int(horizon)}d"] = DecileSpreadSummary(
                horizon_days=int(horizon),
                candidate_pool_avg_return=candidate_pool_avg_return,
                top_decile_avg_return=top_decile_avg_return,
                top_decile_positive_rate=float(np.mean(top_decile_values > 0.0)) if top_decile_values.size > 0 else 0.0,
                top_decile_avg_max_drawdown=float(np.mean(top_decile_drawdowns)) if top_decile_drawdowns.size > 0 else 0.0,
                top_decile_excess_vs_candidate_pool=float(top_decile_avg_return - candidate_pool_avg_return),
                top_decile_turnover_rate=_mean_selection_turnover(top_decile_selections[int(horizon)]),
                bottom_decile_avg_return=float(np.mean(bottom_decile)) if bottom_decile.size > 0 else 0.0,
                spread=float(np.mean(top_decile - bottom_decile)) if top_decile.size > 0 and bottom_decile.size > 0 else 0.0,
                monotonicity=float(np.mean(mono_list)) if mono_list.size > 0 else 0.0,
            )

            topk_values = np.asarray(topk_returns_by_horizon[int(horizon)], dtype=float)
            topk_drawdowns = np.asarray(topk_max_drawdown_by_horizon[int(horizon)], dtype=float)
            topk_quality_by_horizon[f"{int(horizon)}d"] = TopKQualitySummary(
                horizon_days=int(horizon),
                k=int(topk),
                avg_return=float(np.mean(topk_values)) if topk_values.size > 0 else 0.0,
                positive_rate=float(np.mean(topk_values > 0.0)) if topk_values.size > 0 else 0.0,
                q10_return=float(np.quantile(topk_values, 0.1)) if topk_values.size > 0 else 0.0,
                max_loss=float(np.min(topk_values)) if topk_values.size > 0 else 0.0,
                avg_max_drawdown=float(np.mean(topk_drawdowns)) if topk_drawdowns.size > 0 else 0.0,
                worst_max_drawdown=float(np.max(topk_drawdowns)) if topk_drawdowns.size > 0 else 0.0,
                excess_vs_candidate_pool=float(
                    (float(np.mean(topk_values)) if topk_values.size > 0 else 0.0) - candidate_pool_avg_return
                ),
                turnover_rate=_mean_selection_turnover(topk_selections[int(horizon)]),
            )

            group_summary: dict[str, FeatureGroupICSummary] = {}
            for group_name, ic_values in dict(feature_group_ic_lists[int(horizon)]).items():
                group_arr = np.asarray(ic_values, dtype=float)
                if group_arr.size <= 0:
                    continue
                feature_count = int(len(feature_groups.get(str(group_name)) or []))
                mean_value = float(np.mean(group_arr))
                std_value = float(np.std(group_arr))
                group_summary[str(group_name)] = FeatureGroupICSummary(
                    group_name=str(group_name),
                    horizon_days=int(horizon),
                    feature_count=int(feature_count),
                    rank_ic_mean=float(mean_value),
                    ic_ir=float(mean_value / std_value) if std_value > 1e-12 else 0.0,
                    positive_rate=float(np.mean(group_arr > 0.0)),
                )
            feature_group_ic_by_horizon[f"{int(horizon)}d"] = group_summary

        trader_snapshot = TraderQualitySnapshot(
            trader_type=trader_key,
            candidate_pool_stats=candidate_pool_stats,
            rank_ic_by_horizon=rank_ic_by_horizon,
            decile_spread_by_horizon=decile_spread_by_horizon,
            topk_quality_by_horizon=topk_quality_by_horizon,
            feature_group_ic_by_horizon=feature_group_ic_by_horizon,
            ic_decay_summary=_build_ic_decay_summary(rank_ic_by_horizon),
            diagnostics={
                "included_splits": list(chosen_splits),
                "feature_group_count": int(len(feature_groups)),
                "skipped_groups": int(skipped_groups),
                "feature_group_mapping_source": "stock_selection_feature_supply_registry.source_provider",
            },
        )
        by_trader[trader_key] = trader_snapshot

    dates = sorted({str(x) for x in all_dates if str(x)})
    snapshot = StockSelectionQualitySnapshot(
        quality_run_id=str(quality_run_id or ""),
        generated_at=_utc_now_iso(),
        as_of_date=str(as_of_date or ""),
        window_start=str(dates[0]) if dates else "",
        window_end=str(dates[-1]) if dates else "",
        design_version=str(design_version or _QUALITY_DESIGN_VERSION),
        feature_set_version=str(feature_set_version or ""),
        label_family_version=str(label_family_version or ""),
        training_profile_id=str(training_profile_id or ""),
        canonical_horizons_days=[int(x) for x in _CANONICAL_HORIZONS],
        execution_mode=str(execution_mode or "manual"),
        source=str(source or "ssot_cross_section_ranker_groups"),
        by_trader=by_trader,
        metadata=meta,
    )
    return snapshot


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def persist_stock_selection_quality_snapshot(
    *,
    runtime_dir: Path,
    snapshot: StockSelectionQualitySnapshot | Mapping[str, object],
    update_last: bool = True,
    derived_readout_eligible: bool = True,
) -> dict[str, str]:
    parsed = (
        snapshot
        if isinstance(snapshot, StockSelectionQualitySnapshot)
        else StockSelectionQualitySnapshot.from_dict(dict(snapshot) if isinstance(snapshot, Mapping) else {})
    )
    payload = parsed.to_dict()
    metadata = _dict_or_empty(payload.get("metadata"))
    metadata["derived_readout_eligible"] = bool(derived_readout_eligible)
    payload["metadata"] = metadata
    base_dir = Path(runtime_dir)
    last_path = base_dir / "stock_selection_quality_last.json"
    history_dir = base_dir / "stock_selection_quality_history"
    history_name = f"{str(parsed.as_of_date or 'unknown')}_stock_selection_quality__{str(parsed.quality_run_id or 'manual')}.json"
    history_path = history_dir / history_name
    if bool(update_last):
        _write_json_atomic(last_path, payload)
    _write_json_atomic(history_path, payload)
    return {
        "last_path": str(last_path.as_posix()) if bool(update_last) else "",
        "history_path": str(history_path.as_posix()),
    }


def load_latest_trader_quality_manifest_summary(
    *,
    runtime_dir: Path,
    trader_type: str,
    as_of_date: str | None = None,
) -> JsonDict:
    last_path = Path(runtime_dir) / "stock_selection_quality_last.json"
    if not last_path.exists():
        return {
            "status": "missing",
            "trader_type": str(trader_type or ""),
            "source_path": str(last_path.as_posix()),
        }
    try:
        payload = json.loads(last_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, TypeError, ValueError) as exc:
        return {
            "status": "error",
            "trader_type": str(trader_type or ""),
            "source_path": str(last_path.as_posix()),
            "error": str(exc),
        }
    summary = build_trader_quality_manifest_summary(payload, trader_type=str(trader_type or ""), source_path=str(last_path.as_posix()))
    if str(summary.get("status") or "") != "ready":
        return summary
    expected_as_of = str(as_of_date or "").strip()
    snapshot_as_of = str(summary.get("snapshot_as_of_date") or "").strip()
    if expected_as_of and snapshot_as_of and expected_as_of != snapshot_as_of:
        summary["status"] = "stale"
        summary["expected_as_of_date"] = expected_as_of
    return summary


__all__ = [
    "build_stock_selection_quality_snapshot_from_candidate_history",
    "build_stock_selection_quality_snapshot_from_training_manifest",
    "build_stock_selection_quality_snapshot_from_ranker_parts",
    "build_trader_quality_manifest_summary",
    "load_latest_trader_quality_manifest_summary",
    "persist_stock_selection_quality_snapshot",
]
