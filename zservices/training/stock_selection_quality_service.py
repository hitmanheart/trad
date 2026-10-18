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
from collections.abc import Collection, Mapping
from hashlib import sha256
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
from share.utils.stock_selection_supervised_features import calc_max_intraday_drawdown
from share.utils.utc_time import utc_now
from zservices.training.lgbm_training_runtime_ranker_config import (
    LGBM_TARGET_ENCODING_DEFAULT,
    resolve_lgbm_target_encoder,
)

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
FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION = "stock_selection_quality_service_v2_same_day_adjusted_ohlc"
FORWARD_ADJUSTED_PRICE_SEMANTICS = "raw_ohlc_times_same_day_adj_factor_v1"
_CANONICAL_HORIZONS = (5, 10, 20, 60)
_SHARED_QUALITY_TRADERS = frozenset(("stable", "trend", "opportunistic", "explorer"))
_DEFAULT_INCLUDE_SPLITS = ("val",)
_CANONICAL_CANDIDATE_HISTORY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_candidate_symbols_by_trader\.json$")
_CANONICAL_SELECTOR_SNAPSHOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_stock_selection_by_trader\.json$")


def _utc_now_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _normalize_yyyymmdd(value: str | None) -> str:
    text = str(value or "").strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = text.replace("-", "")
    if len(text) == 8 and text.isdigit():
        return text
    raise ValueError(f"invalid_yyyymmdd:{value!r}")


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


def _manifest_split_date(
    exact_split_date_ranges: Mapping[str, object],
    *,
    split: str,
    boundary: str,
) -> str:
    split_range = _dict_or_empty(exact_split_date_ranges.get(split))
    return str(split_range.get(boundary) or "")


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


def _build_horizon_ic_summary(*, horizon: int, values: list[float], window_days: int) -> HorizonICSummary:
    ic_arr = np.asarray(values, dtype=float)
    mean = float(np.mean(ic_arr)) if ic_arr.size else 0.0
    std = float(np.std(ic_arr)) if ic_arr.size else 0.0
    return HorizonICSummary(
        horizon_days=int(horizon),
        rank_ic_mean=mean,
        rank_ic_std=std,
        ic_ir=float(mean / std) if std > 1e-12 else 0.0,
        positive_rate=float(np.mean(ic_arr > 0.0)) if ic_arr.size else 0.0,
        coverage=float(ic_arr.size / max(1, window_days)),
        sample_days=int(ic_arr.size),
    )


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


def _load_adj_factor_map(path: Path) -> dict[str, float]:
    try:
        frame = pd.read_csv(path, usecols=["symbol", "adj_factor"])
    except (OSError, ValueError, TypeError, UnicodeDecodeError):
        return {}
    factors: dict[str, float] = {}
    for row in frame.itertuples(index=False):
        symbol = str(getattr(row, "symbol", "") or "").strip()
        factor = _safe_float(getattr(row, "adj_factor", None))
        if symbol and factor is not None and factor > 0.0:
            factors[symbol] = float(factor)
    return factors


def _load_forward_adjusted_ohl_price_map_by_day(
    *,
    raw_daily_dir: Path,
    adj_factor_dir: Path,
    required_days: set[str],
    include_high_low: bool,
) -> tuple[dict[str, dict[str, tuple[float, float, float]]], JsonDict]:
    """Load raw bars multiplied by the same-day factor required for formal quality evidence."""
    factor_paths = {
        path.name[:8]: path
        for path in adj_factor_dir.glob("*_adj_factor.csv")
        if len(path.name) >= 8 and path.name[:8].isdigit()
    }
    if not factor_paths:
        raise ValueError("no_adj_factor_snapshots")

    out: dict[str, dict[str, tuple[float, float, float]]] = {}
    factor_cache: dict[str, dict[str, float]] = {}
    resolved_factor_days: set[str] = set()
    missing_factor_day_count = 0
    raw_bar_count = 0
    adjusted_bar_count = 0
    missing_factor_bar_count = 0
    for ymd in sorted(str(day) for day in required_days if str(day)):
        factor_path = factor_paths.get(ymd)
        if factor_path is None:
            missing_factor_day_count += 1
            continue
        resolved_factor_days.add(ymd)
        if ymd not in factor_cache:
            factor_cache[ymd] = _load_adj_factor_map(factor_path)
        factors = factor_cache[ymd]

        path = raw_daily_dir / f"{ymd}_stock_daily.csv"
        if not path.exists():
            continue
        try:
            columns = ["symbol", "open", "high", "low"] if include_high_low else ["symbol", "open"]
            df = pd.read_csv(path, usecols=columns)
        except (OSError, ValueError, TypeError, UnicodeDecodeError):
            continue
        day_map: dict[str, tuple[float, float, float]] = {}
        for row in df.itertuples(index=False):
            symbol = str(getattr(row, "symbol", "") or "").strip()
            open_px = _safe_float(getattr(row, "open", None))
            high_px = _safe_float(getattr(row, "high", open_px))
            low_px = _safe_float(getattr(row, "low", open_px))
            if not symbol or open_px is None or high_px is None or low_px is None:
                continue
            if open_px <= 0.0 or high_px <= 0.0 or low_px <= 0.0:
                continue
            raw_bar_count += 1
            factor = factors.get(symbol)
            if factor is None or factor <= 0.0:
                missing_factor_bar_count += 1
                continue
            day_map[symbol] = (
                float(open_px * factor),
                float(high_px * factor),
                float(low_px * factor),
            )
            adjusted_bar_count += 1
        out[str(ymd)] = day_map
    return out, {
        "price_adjustment_semantics": FORWARD_ADJUSTED_PRICE_SEMANTICS,
        "adj_factor_source_dir": adj_factor_dir.as_posix(),
        "required_price_day_count": int(len(required_days)),
        "resolved_price_day_count": int(len(out)),
        "resolved_factor_snapshot_count": int(len(resolved_factor_days)),
        "factor_date_policy": "same_measurement_day_required",
        "missing_factor_day_count": int(missing_factor_day_count),
        "raw_bar_count": int(raw_bar_count),
        "adjusted_bar_count": int(adjusted_bar_count),
        "missing_factor_bar_count": int(missing_factor_bar_count),
        "missing_factor_policy": "exclude_sample_no_raw_fallback",
    }


def _adjustment_coverage_is_complete(coverage: Mapping[str, object]) -> bool:
    return (
        _safe_int(coverage.get("missing_factor_day_count"), default=0) == 0
        and _safe_int(coverage.get("missing_factor_bar_count"), default=0) == 0
        and _safe_int(coverage.get("resolved_price_day_count"), default=0)
        == _safe_int(coverage.get("required_price_day_count"), default=-1)
    )


def _resolve_frozen_selector_snapshot_files(
    *,
    snapshot_root: Path,
    as_of_date: str | None = None,
) -> list[Path]:
    cutoff = _normalize_yyyymmdd(as_of_date) if str(as_of_date or "").strip() else ""
    files: list[Path] = []
    for path in sorted(snapshot_root.glob("*.json")):
        if not _CANONICAL_SELECTOR_SNAPSHOT_RE.match(path.name):
            continue
        file_ymd = path.name[:10].replace("-", "")
        if cutoff and file_ymd > cutoff:
            continue
        files.append(path)
    return files


def _frozen_snapshot_selected_rows(
    *,
    payload: Mapping[str, object],
    trader_type: str,
) -> list[tuple[str, float]]:
    by_trader = _dict_or_empty(payload.get("stock_selection_by_trader"))
    trader_payload = _dict_or_empty(by_trader.get(trader_type))
    symbols = [str(item or "").strip() for item in _list_or_empty(trader_payload.get("selected_symbols"))]
    scores = [_safe_float(item) for item in _list_or_empty(trader_payload.get("scores"))]
    if not symbols or len(symbols) != len(scores):
        return []
    rows = [(symbol, float(score)) for symbol, score in zip(symbols, scores, strict=True) if symbol and score is not None]
    return sorted(rows, key=lambda item: (-item[1], item[0]))


def _frozen_snapshot_ranked_rows(
    *,
    payload: Mapping[str, object],
    trader_type: str,
) -> list[tuple[str, float]]:
    """Read the optional complete selector ranking without changing execution TopK."""
    by_trader = _dict_or_empty(payload.get("stock_selection_by_trader"))
    trader_payload = _dict_or_empty(by_trader.get(trader_type))
    symbols = [str(item or "").strip() for item in _list_or_empty(trader_payload.get("ranked_symbols"))]
    scores = [_safe_float(item) for item in _list_or_empty(trader_payload.get("ranked_scores"))]
    schema_version = str(trader_payload.get("ranked_score_schema_version") or "").strip()
    if (
        not symbols
        or len(symbols) != len(scores)
        or len(set(symbols)) != len(symbols)
        or any(not symbol for symbol in symbols)
        or schema_version != "v1_float_aligned"
    ):
        return []
    if any(score is None for score in scores):
        return []
    rows: list[tuple[str, float]] = []
    for symbol, score in zip(symbols, scores, strict=True):
        if score is None:
            return []
        rows.append((symbol, float(score)))
    return sorted(rows, key=lambda item: (-item[1], item[0]))


def _frozen_topk_drawdown(
    *,
    bars_by_day: Mapping[str, Mapping[str, tuple[float, float, float]]],
    holding_days: list[str],
    symbol: str,
) -> float | None:
    highs: list[float] = []
    lows: list[float] = []
    for day in holding_days:
        bar = (bars_by_day.get(day) or {}).get(symbol)
        if bar is None:
            return None
        _open_px, high_px, low_px = bar
        highs.append(float(high_px))
        lows.append(float(low_px))
    return calc_max_intraday_drawdown(highs=highs, lows=lows) if highs and lows else None


def build_stock_selection_quality_snapshot_from_candidate_history(
    *,
    runtime_dir: Path,
    unified_root: Path | None = None,
    as_of_date: str | None = None,
    selector_version_id: str | None = None,
    mature_horizon_days_by_trader: Mapping[str, int] | None = None,
    recent_mature_signal_days: int | None = None,
    topk: int = 10,
    quality_run_id: str = "candidate_generation_policy_score_quality",
) -> StockSelectionQualitySnapshot:
    runtime_root = Path(runtime_dir)
    candidate_history_dir = runtime_root / "candidate_history"
    selection_history_dir = runtime_root / "stock_selection_history"
    unified_root_resolved = _resolve_unified_root(unified_root)
    raw_daily_dir = unified_root_resolved / "raw" / "stock" / "stock_daily" / "daily"
    adj_factor_dir = unified_root_resolved / "raw" / "stock" / "adj_factor" / "daily"
    if not candidate_history_dir.exists():
        raise FileNotFoundError(f"candidate_history_not_found:{candidate_history_dir.as_posix()}")
    if not raw_daily_dir.exists():
        raise FileNotFoundError(f"stock_daily_dir_not_found:{raw_daily_dir.as_posix()}")
    if not adj_factor_dir.exists():
        raise FileNotFoundError(f"adj_factor_dir_not_found:{adj_factor_dir.as_posix()}")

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

    bars_by_day, adjustment_coverage = _load_forward_adjusted_ohl_price_map_by_day(
        raw_daily_dir=raw_daily_dir,
        adj_factor_dir=adj_factor_dir,
        required_days=required_days,
        include_high_low=False,
    )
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
                    entry_map = bars_by_day.get(entry_day) or {}
                    exit_map = bars_by_day.get(exit_day) or {}
                    for symbol in symbols:
                        entry_bar = entry_map.get(symbol)
                        exit_bar = exit_map.get(symbol)
                        open_entry = _safe_float(entry_bar[0]) if entry_bar is not None else None
                        open_exit = _safe_float(exit_bar[0]) if exit_bar is not None else None
                        if open_entry is None or open_exit is None or open_entry <= 0.0:
                            future_values.append(float("nan"))
                            continue
                        gross = float(open_exit / open_entry - 1.0)
                        future_values.append(float(gross - 2.0 * (0.00012 + 0.0002)))
                state["future_return_parts"]["val"][f"{int(horizon)}d"].append(np.asarray(future_values, dtype=float))

    if not trader_payloads:
        raise ValueError("candidate_history_has_no_trader_scores")

    mature_posterior_evidence_by_trader = {
        trader: any(
            bool(np.isfinite(values).any())
            for arrays in payload["future_return_parts"]["val"].values()
            for values in arrays
        )
        for trader, payload in trader_payloads.items()
    }
    latest_as_of = max(str(iso_date) for _payload, _lineage, iso_date, _idx in candidate_rows)
    lineage_status = "candidate_generation_only"
    return build_stock_selection_quality_snapshot_from_ranker_parts(
        quality_run_id=str(quality_run_id or "candidate_generation_policy_score_quality"),
        as_of_date=str(latest_as_of),
        trader_payloads=trader_payloads,
        design_version=FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION,
        feature_set_version="candidate_generation_policy_scores",
        label_family_version="forward_adjusted_open_to_open_net_cost_v2",
        training_profile_id="candidate_generation_policy_scores",
        execution_mode="candidate_generation_policy_score_backfill",
        source="candidate_generation_policy_score_quality",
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
            "lineage_status": lineage_status,
            "score_semantics": "candidate_generation_policy_score_v1",
            "selector_quality_use_allowed": False,
            "recent_mature_signal_days_requested": int(requested_recent_days),
            "recent_mature_window_by_trader": mature_window_by_trader,
            "mature_posterior_evidence_by_trader": mature_posterior_evidence_by_trader,
            "feature_group_ic_unavailable_reason": "candidate_history_has_scores_but_not_full_feature_matrix",
            "price_adjustment_semantics": FORWARD_ADJUSTED_PRICE_SEMANTICS,
            "price_adjustment_coverage": adjustment_coverage,
            "derived_readout_eligible": False,
        },
        topk=int(topk),
    )


def build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
    *,
    snapshot_root: Path,
    unified_root: Path | None = None,
    as_of_date: str | None = None,
    selector_version_id: str | None = None,
    mature_horizon_days_by_trader: Mapping[str, int],
    expected_label_versions_by_trader: Mapping[str, str],
    trader_types: Collection[str] | None = None,
    recent_mature_signal_days: int = 20,
    topk: int = 10,
    quality_run_id: str = "frozen_selector_topk_posterior",
    reject_mismatched_selector_versions: bool = True,
    reject_missing_selector_version: bool = True,
) -> StockSelectionQualitySnapshot:
    """Build a read-only posterior from a formal-current selector snapshot root.

    New snapshots may retain the complete ranked arrays for selector diagnostics; older
    snapshots continue to provide only the selected TopK slice and therefore keep the
    corresponding Rank IC/decile/pool metrics unavailable.
    """
    root = Path(snapshot_root)
    unified_root_resolved = _resolve_unified_root(unified_root)
    raw_daily_dir = unified_root_resolved / "raw" / "stock" / "stock_daily" / "daily"
    adj_factor_dir = unified_root_resolved / "raw" / "stock" / "adj_factor" / "daily"
    if not root.is_dir():
        raise FileNotFoundError(f"frozen_selector_snapshot_root_not_found:{root.as_posix()}")
    if not raw_daily_dir.exists():
        raise FileNotFoundError(f"stock_daily_dir_not_found:{raw_daily_dir.as_posix()}")
    if not adj_factor_dir.exists():
        raise FileNotFoundError(f"adj_factor_dir_not_found:{adj_factor_dir.as_posix()}")
    files = _resolve_frozen_selector_snapshot_files(snapshot_root=root, as_of_date=as_of_date)
    if not files:
        raise ValueError("no_canonical_frozen_selector_snapshot_files")
    trading_days = _collect_trading_days_from_unified(raw_daily_dir=raw_daily_dir)
    if str(as_of_date or "").strip():
        cutoff = _normalize_yyyymmdd(as_of_date)
        trading_days = [day for day in trading_days if day <= cutoff]
    if not trading_days:
        raise ValueError("no_stock_daily_snapshots")
    day_to_index = {day: idx for idx, day in enumerate(trading_days)}
    target_selector_version = str(selector_version_id or "").strip()
    mature_horizons = {
        str(trader or "").strip().lower(): _safe_int(days, default=0)
        for trader, days in dict(mature_horizon_days_by_trader).items()
        if str(trader or "").strip()
    }
    expected_label_versions = {
        str(trader or "").strip().lower(): str(label_version or "").strip()
        for trader, label_version in dict(expected_label_versions_by_trader).items()
        if str(trader or "").strip() and str(label_version or "").strip()
    }
    requested_traders = {
        str(trader or "").strip().lower()
        for trader in (trader_types or ())
        if str(trader or "").strip()
    }
    required_lineage_traders = set(requested_traders or mature_horizons)
    if not required_lineage_traders:
        raise ValueError("frozen_selector_snapshot_maturity_lineage_missing")
    missing_horizons = sorted(required_lineage_traders - set(mature_horizons))
    missing_labels = sorted(required_lineage_traders - set(expected_label_versions))
    if missing_horizons or missing_labels:
        raise ValueError(
            f"frozen_selector_snapshot_maturity_lineage_incomplete:missing_horizons={missing_horizons}:missing_labels={missing_labels}"
        )
    parsed_rows: list[tuple[str, int, JsonDict]] = []
    observed_selector_versions: set[str] = set()
    observed_feature_sets: set[str] = set()
    observed_profiles: set[str] = set()
    fingerprint = sha256()
    for path in files:
        iso_date = str(path.name[:10])
        index = day_to_index.get(iso_date.replace("-", ""))
        if index is None:
            continue
        try:
            payload_raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid_frozen_selector_snapshot:{path.as_posix()}") from exc
        payload = _dict_or_empty(payload_raw)
        if str(payload.get("as_of_date") or "").strip() != iso_date:
            raise ValueError(f"frozen_selector_snapshot_as_of_date_mismatch:{path.as_posix()}")
        version = str(payload.get("stock_selector_version_id") or "").strip()
        if not version:
            if reject_missing_selector_version:
                raise ValueError(f"frozen_selector_snapshot_missing_version:{path.as_posix()}")
            continue
        if target_selector_version and version != target_selector_version:
            if reject_mismatched_selector_versions:
                raise ValueError(
                    f"frozen_selector_snapshot_version_mismatch:expected={target_selector_version}:actual={version}:path={path.as_posix()}"
                )
            continue
        observed_selector_versions.add(version)
        stock_selection_by_trader = _dict_or_empty(payload.get("stock_selection_by_trader"))
        for trader in sorted(required_lineage_traders):
            trader_payload = _dict_or_empty(stock_selection_by_trader.get(trader))
            diagnostics = _dict_or_empty(trader_payload.get("diagnostics"))
            actual_label_version = str(diagnostics.get("label_version") or "").strip()
            if not actual_label_version:
                raise ValueError(f"frozen_selector_snapshot_label_version_missing:path={path.as_posix()}:trader={trader}")
            expected_label_version = expected_label_versions[trader]
            if actual_label_version != expected_label_version:
                raise ValueError(
                    "frozen_selector_snapshot_label_version_mismatch:"
                    f"path={path.as_posix()}:trader={trader}:expected={expected_label_version}:actual={actual_label_version}"
                )
        for trader_payload_raw in stock_selection_by_trader.values():
            trader_payload = _dict_or_empty(trader_payload_raw)
            diagnostics = _dict_or_empty(trader_payload.get("diagnostics"))
            feature_set = str(diagnostics.get("feature_set_version") or "").strip()
            profile = str(diagnostics.get("training_profile_id") or "").strip()
            if feature_set:
                observed_feature_sets.add(feature_set)
            if profile:
                observed_profiles.add(profile)
        fingerprint.update(path.name.encode("utf-8"))
        fingerprint.update(b"\0")
        fingerprint.update(path.read_bytes())
        parsed_rows.append((iso_date, int(index), payload))
    if not parsed_rows:
        raise ValueError("frozen_selector_snapshots_have_no_rows_on_trading_calendar")
    if len(observed_selector_versions) != 1:
        raise ValueError(f"frozen_selector_snapshot_mixed_selector_versions:{sorted(observed_selector_versions)}")
    requested_days_raw = int(recent_mature_signal_days)
    use_all_mature_days = requested_days_raw == 0
    # Keep the CLI contract: zero means do not truncate the mature history.
    # Preserve the old defensive behavior for invalid negative values.
    requested_days = max(1, requested_days_raw)
    rows_by_trader: dict[str, list[tuple[str, int, list[tuple[str, float]]]]] = {}
    full_ranked_row_dates: dict[str, set[str]] = {}
    ranked_rows_by_trader_date: dict[tuple[str, str], list[tuple[str, float]]] = {}
    for iso_date, index, payload in parsed_rows:
        for trader_raw in _dict_or_empty(payload.get("stock_selection_by_trader")).keys():
            trader = str(trader_raw or "").strip().lower()
            if not trader or (requested_traders and trader not in requested_traders):
                continue
            selected = _frozen_snapshot_selected_rows(payload=payload, trader_type=trader)
            if selected:
                rows_by_trader.setdefault(trader, []).append((iso_date, index, selected))
                ranked = _frozen_snapshot_ranked_rows(payload=payload, trader_type=trader)
                ranked_rows_by_trader_date[(trader, iso_date)] = ranked
                if ranked:
                    full_ranked_row_dates.setdefault(trader, set()).add(iso_date)

    selected_by_trader: dict[str, list[tuple[str, int, list[tuple[str, float]]]]] = {}
    window_by_trader: JsonDict = {}
    required_days: set[str] = set()
    for trader, rows in rows_by_trader.items():
        maturity_horizon = int(mature_horizons.get(trader, 0))
        if maturity_horizon <= 0:
            window_by_trader[trader] = {
                "status": "maturity_horizon_missing",
                "mature_signal_days": 0,
            }
            continue
        eligible = [
            row for row in rows if int(row[1] + 1 + maturity_horizon) < len(trading_days)
        ]
        chosen = eligible if use_all_mature_days else eligible[-requested_days:]
        selected_by_trader[trader] = chosen
        window_by_trader[trader] = {
            "status": "ready" if chosen else "insufficient_mature_signal_days",
            "label_maturity_horizon_days": int(maturity_horizon),
            "requested_signal_days": 0 if use_all_mature_days else int(requested_days),
            "mature_signal_days": int(len(chosen)),
            "window_start": str(chosen[0][0]) if chosen else "",
            "window_end": str(chosen[-1][0]) if chosen else "",
        }
        measurement_horizons = sorted(set(_CANONICAL_HORIZONS).union({int(maturity_horizon)}))
        for _date, index, _selected in chosen:
            for horizon in measurement_horizons:
                entry_index = int(index + 1)
                exit_index = int(index + 1 + horizon)
                if exit_index >= len(trading_days):
                    continue
                required_days.update(trading_days[entry_index : exit_index + 1])
    bars_by_day, adjustment_coverage = _load_forward_adjusted_ohl_price_map_by_day(
        raw_daily_dir=raw_daily_dir,
        adj_factor_dir=adj_factor_dir,
        required_days=required_days,
        include_high_low=True,
    )

    by_trader: dict[str, TraderQualitySnapshot] = {}
    report_dates: list[str] = []
    for trader, rows in selected_by_trader.items():
        if not rows:
            continue
        all_selected_sizes = [len(selected) for _date, _index, selected in rows]
        topk_quality: dict[str, TopKQualitySummary] = {}
        unavailable_horizons: list[int] = []
        maturity_horizon = int(mature_horizons.get(trader, 0))
        measurement_horizons = sorted(set(_CANONICAL_HORIZONS).union({maturity_horizon}))
        rank_ic_values: dict[int, list[float]] = {int(h): [] for h in measurement_horizons}
        decile_top_values: dict[int, list[float]] = {int(h): [] for h in measurement_horizons}
        decile_bottom_values: dict[int, list[float]] = {int(h): [] for h in measurement_horizons}
        decile_monotonicity: dict[int, list[float]] = {int(h): [] for h in measurement_horizons}
        candidate_pool_values: dict[int, list[float]] = {int(h): [] for h in measurement_horizons}
        top_decile_selections: dict[int, list[tuple[str, set[str]]]] = {
            int(h): [] for h in measurement_horizons
        }
        full_ranked_ready = all(
            date in full_ranked_row_dates.get(trader, set())
            for date, _index, _selected in rows
        )
        for horizon in measurement_horizons:
            returns: list[float] = []
            drawdowns: list[float] = []
            selections: list[tuple[str, set[str]]] = []
            for iso_date, index, selected in rows:
                entry_index = int(index + 1)
                exit_index = int(index + 1 + horizon)
                if exit_index >= len(trading_days):
                    continue
                entry_day = trading_days[entry_index]
                exit_day = trading_days[exit_index]
                holding_days = trading_days[entry_index : exit_index + 1]
                symbols_for_turnover: set[str] = set()
                full_scores: list[float] = []
                full_returns: list[float] = []
                full_symbols: list[str] = []
                for symbol, _score in selected[: max(1, int(topk))]:
                    entry_bar = (bars_by_day.get(entry_day) or {}).get(symbol)
                    exit_bar = (bars_by_day.get(exit_day) or {}).get(symbol)
                    if entry_bar is None or exit_bar is None:
                        continue
                    entry_open = float(entry_bar[0])
                    exit_open = float(exit_bar[0])
                    if entry_open <= 0.0 or exit_open <= 0.0:
                        continue
                    symbols_for_turnover.add(symbol)
                    returns.append(float(exit_open / entry_open - 1.0 - 2.0 * (0.00012 + 0.0002)))
                    drawdown = _frozen_topk_drawdown(
                        bars_by_day=bars_by_day,
                        holding_days=holding_days,
                        symbol=symbol,
                    )
                    if drawdown is not None and math.isfinite(float(drawdown)):
                        drawdowns.append(float(drawdown))
                if full_ranked_ready:
                    for symbol, score in ranked_rows_by_trader_date[(trader, iso_date)]:
                        entry_bar = (bars_by_day.get(entry_day) or {}).get(symbol)
                        exit_bar = (bars_by_day.get(exit_day) or {}).get(symbol)
                        if entry_bar is None or exit_bar is None:
                            continue
                        entry_open = float(entry_bar[0])
                        exit_open = float(exit_bar[0])
                        if entry_open <= 0.0 or exit_open <= 0.0:
                            continue
                        full_symbols.append(str(symbol))
                        full_scores.append(float(score))
                        full_returns.append(
                            float(exit_open / entry_open - 1.0 - 2.0 * (0.00012 + 0.0002))
                        )
                    if full_scores:
                        score_arr = np.asarray(full_scores, dtype=float)
                        return_full_arr = np.asarray(full_returns, dtype=float)
                        rank_ic = _calc_spearman_rank_ic(score_arr, return_full_arr)
                        if rank_ic is not None:
                            rank_ic_values[int(horizon)].append(float(rank_ic))
                        decile = _calc_decile_daily(scores=score_arr, future_returns=return_full_arr)
                        if decile is not None:
                            top_value, bottom_value, monotonicity = decile
                            decile_top_values[int(horizon)].append(float(top_value))
                            decile_bottom_values[int(horizon)].append(float(bottom_value))
                            decile_monotonicity[int(horizon)].append(float(monotonicity))
                        candidate_pool_values[int(horizon)].extend(
                            float(x) for x in return_full_arr.tolist()
                        )
                        if len(full_scores) >= 10:
                            top_count = max(1, int(math.ceil(len(full_scores) / 10.0)))
                            top_indices = _select_top_indices(
                                scores=score_arr,
                                future_returns=return_full_arr,
                                count=top_count,
                            )
                            if top_indices.size > 0:
                                top_decile_selections[int(horizon)].append(
                                    (iso_date, {full_symbols[int(i)] for i in top_indices.tolist()})
                                )
                if symbols_for_turnover:
                    selections.append((iso_date, symbols_for_turnover))
            return_arr = np.asarray(returns, dtype=float)
            drawdown_arr = np.asarray(drawdowns, dtype=float)
            if not return_arr.size:
                unavailable_horizons.append(int(horizon))
                continue
            topk_quality[f"{int(horizon)}d"] = TopKQualitySummary(
                horizon_days=int(horizon),
                k=int(topk),
                avg_return=float(np.mean(return_arr)),
                positive_rate=float(np.mean(return_arr > 0.0)),
                q10_return=float(np.quantile(return_arr, 0.1)),
                max_loss=float(np.min(return_arr)),
                avg_max_drawdown=float(np.mean(drawdown_arr)) if drawdown_arr.size else 0.0,
                worst_max_drawdown=float(np.max(drawdown_arr)) if drawdown_arr.size else 0.0,
                excess_vs_candidate_pool=(
                    float(np.mean(return_arr))
                    - float(np.mean(np.asarray(candidate_pool_values[int(horizon)], dtype=float)))
                    if full_ranked_ready and candidate_pool_values[int(horizon)]
                    else 0.0
                ),
                turnover_rate=_mean_selection_turnover(selections),
            )
        rank_ic_by_horizon: dict[str, HorizonICSummary] = {}
        decile_spread_by_horizon: dict[str, DecileSpreadSummary] = {}
        if full_ranked_ready:
            for horizon in measurement_horizons:
                candidate_arr = np.asarray(candidate_pool_values[int(horizon)], dtype=float)
                top_arr = np.asarray(decile_top_values[int(horizon)], dtype=float)
                bottom_arr = np.asarray(decile_bottom_values[int(horizon)], dtype=float)
                mono_arr = np.asarray(decile_monotonicity[int(horizon)], dtype=float)
                rank_ic_by_horizon[f"{int(horizon)}d"] = _build_horizon_ic_summary(
                    horizon=horizon, values=rank_ic_values[int(horizon)], window_days=len(rows),
                )
                candidate_avg = float(np.mean(candidate_arr)) if candidate_arr.size else 0.0
                top_avg = float(np.mean(top_arr)) if top_arr.size else 0.0
                bottom_avg = float(np.mean(bottom_arr)) if bottom_arr.size else 0.0
                decile_spread_by_horizon[f"{int(horizon)}d"] = DecileSpreadSummary(
                    horizon_days=int(horizon),
                    candidate_pool_avg_return=candidate_avg,
                    top_decile_avg_return=top_avg,
                    top_decile_positive_rate=float(np.mean(top_arr > 0.0)) if top_arr.size else 0.0,
                    top_decile_avg_max_drawdown=0.0,
                    top_decile_excess_vs_candidate_pool=float(top_avg - candidate_avg),
                    top_decile_turnover_rate=_mean_selection_turnover(top_decile_selections[int(horizon)]),
                    bottom_decile_avg_return=bottom_avg,
                    spread=float(top_avg - bottom_avg),
                    monotonicity=float(np.mean(mono_arr)) if mono_arr.size else 0.0,
                )
        candidate_sizes = all_selected_sizes
        if full_ranked_ready:
            candidate_sizes = [
                len(ranked_rows_by_trader_date[(trader, date)])
                for date, _index, _selected in rows
            ]
            candidate_sizes = [size for size in candidate_sizes if size > 0] or all_selected_sizes
        report_dates.extend(date for date, _index, _selected in rows)
        by_trader[trader] = TraderQualitySnapshot(
            trader_type=trader,
            candidate_pool_stats=_build_candidate_pool_stats(
                included_group_sizes=candidate_sizes,
                included_dates=[date for date, _index, _selected in rows],
            ),
            rank_ic_by_horizon=rank_ic_by_horizon,
            decile_spread_by_horizon=decile_spread_by_horizon,
            topk_quality_by_horizon=topk_quality,
            feature_group_ic_by_horizon={},
            ic_decay_summary=(
                _build_ic_decay_summary(rank_ic_by_horizon)
                if full_ranked_ready
                else "unavailable_frozen_selected_top_slice_only"
            ),
            diagnostics={
                "metric_scope": (
                    "frozen_full_ranked_universe"
                    if full_ranked_ready
                    else "frozen_selected_top_slice_only"
                ),
                "rank_ic_unavailable_reason": (
                    ""
                    if full_ranked_ready
                    else "frozen_selector_snapshot_does_not_retain_full_ranked_candidate_universe"
                ),
                "candidate_pool_excess_unavailable_reason": (
                    ""
                    if full_ranked_ready
                    else "frozen_selector_snapshot_does_not_retain_full_ranked_candidate_universe"
                ),
                "full_ranked_rows": bool(full_ranked_ready),
                "topk_horizons_unavailable": unavailable_horizons,
                "label_maturity_horizon_days": int(maturity_horizon),
                "topk_return_semantics": "forward_adjusted_next_open_to_horizon_open_net_cost_v2",
                "topk_drawdown_semantics": "forward_adjusted_entry_to_exit_intraday_max_drawdown_v2",
                "mature_window": _dict_or_empty(window_by_trader.get(trader)),
            },
        )
    if not by_trader:
        raise ValueError("frozen_selector_snapshots_have_no_mature_selected_rows")
    report_dates = sorted(set(report_dates))
    selector_value = next(iter(observed_selector_versions))
    feature_set = next(iter(observed_feature_sets)) if len(observed_feature_sets) == 1 else "mixed_or_not_recorded"
    profile = next(iter(observed_profiles)) if len(observed_profiles) == 1 else "mixed_or_not_recorded"
    return StockSelectionQualitySnapshot(
        quality_run_id=str(quality_run_id or "frozen_selector_topk_posterior"),
        generated_at=_utc_now_iso(),
        as_of_date=f"{trading_days[-1][:4]}-{trading_days[-1][4:6]}-{trading_days[-1][6:]}",
        window_start=str(report_dates[0]) if report_dates else "",
        window_end=str(report_dates[-1]) if report_dates else "",
        design_version=FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION,
        feature_set_version=feature_set,
        label_family_version="forward_adjusted_frozen_selector_topk_posterior_v2",
        training_profile_id=profile,
        canonical_horizons_days=[int(horizon) for horizon in _CANONICAL_HORIZONS],
        execution_mode="frozen_selector_snapshot_history_only",
        source="frozen_selector_snapshot_topk_posterior",
        by_trader=by_trader,
        metadata={
            "frozen_selector_snapshot_root": root.as_posix(),
            "frozen_snapshot_file_count": int(len(parsed_rows)),
            "frozen_snapshot_fingerprint_sha256": fingerprint.hexdigest(),
            "stock_selector_version_id": selector_value,
            "selector_version_ids_observed": sorted(observed_selector_versions),
            "feature_set_ids_observed": sorted(observed_feature_sets),
            "training_profile_ids_observed": sorted(observed_profiles),
            "recent_mature_signal_days_requested": 0 if use_all_mature_days else int(requested_days),
            "recent_mature_window_by_trader": window_by_trader,
            "full_ranked_coverage_by_trader": {
                str(trader): int(len(dates))
                for trader, dates in full_ranked_row_dates.items()
            },
            "rank_ic_unavailable_reason": (
                ""
                if all(
                    str(trader) in full_ranked_row_dates
                    and {
                        date for date, _index, _selected in (selected_by_trader.get(str(trader)) or [])
                    }.issubset(full_ranked_row_dates[str(trader)])
                    for trader in selected_by_trader
                )
                else "frozen_selector_snapshot_does_not_retain_full_ranked_candidate_universe"
            ),
            "derived_readout_eligible": False,
            "price_adjustment_semantics": FORWARD_ADJUSTED_PRICE_SEMANTICS,
            "price_adjustment_coverage": adjustment_coverage,
        },
    )


def resolve_current_selector_quality_lineage(runtime_dir: Path) -> tuple[str, dict[str, int], dict[str, str]]:
    """Resolve current selector maturity and labels from each trader manifest."""
    from share.utils.stock_selection_supervised_features import resolve_ranker_label_maturity_horizon_days

    def _resolve_manifest_path(raw_path: object) -> Path | None:
        manifest_text = str(raw_path or "").strip().replace("\\", "/")
        if not manifest_text:
            return None
        if manifest_text.startswith("/app/"):
            manifest_text = manifest_text[len("/app/") :]
        manifest_path = Path(manifest_text)
        if not manifest_path.is_absolute() and not manifest_path.exists():
            repo_relative = runtime_dir.parent / manifest_path
            if repo_relative.exists():
                manifest_path = repo_relative
        return manifest_path

    def _merge_manifest_horizons(
        *,
        manifest_path: Path | None,
        horizons: dict[str, int],
        label_versions: dict[str, str],
        trader_filter: str = "",
    ) -> None:
        if manifest_path is None or not manifest_path.exists():
            return
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        models = manifest.get("models") if isinstance(manifest, dict) else []
        if not isinstance(models, list):
            return
        for model in models:
            if not isinstance(model, dict):
                continue
            trader = str(model.get("trader_type") or "").strip().lower()
            if not trader or (trader_filter and trader != trader_filter):
                continue
            horizon = model.get("horizon_days")
            if isinstance(horizon, int | float) and int(horizon) > 0:
                horizons[trader] = resolve_ranker_label_maturity_horizon_days(
                    label_family=str(model.get("label_family") or ""),
                    fallback_horizon_days=int(horizon),
                )
            label_version = str(model.get("label_version") or "").strip()
            if label_version:
                label_versions[trader] = label_version

    registry_path = runtime_dir / "stock_selector_registry__global.json"
    if not registry_path.exists():
        return "", {}, {}
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    current = registry.get("current") if isinstance(registry, dict) else None
    if not isinstance(current, dict):
        return "", {}, {}
    version_id = str(current.get("version_id") or "").strip()
    metadata = current.get("metadata")
    manifest_raw = metadata.get("manifest_path") if isinstance(metadata, dict) else ""
    horizons: dict[str, int] = {}
    label_versions: dict[str, str] = {}
    _merge_manifest_horizons(
        manifest_path=_resolve_manifest_path(manifest_raw),
        horizons=horizons,
        label_versions=label_versions,
    )
    manifest_paths_by_trader = metadata.get("manifest_path_by_trader") if isinstance(metadata, dict) else None
    if isinstance(manifest_paths_by_trader, dict):
        for trader_raw, trader_manifest_raw in manifest_paths_by_trader.items():
            trader = str(trader_raw or "").strip().lower()
            if not trader:
                continue
            _merge_manifest_horizons(
                manifest_path=_resolve_manifest_path(trader_manifest_raw),
                horizons=horizons,
                label_versions=label_versions,
                trader_filter=trader,
            )
    return version_id, horizons, label_versions


def build_current_live_stock_selection_quality_snapshot(
    *,
    runtime_dir: Path,
    as_of_date: str | None,
    selector_version_id: str | None = None,
    recent_mature_signal_days: int = 20,
    short_mature_signal_days: int = 12,
    topk: int = 10,
    quality_run_id: str = "stock_selection_history_live_scores",
    unified_root: Path | None = None,
) -> StockSelectionQualitySnapshot:
    """Build the shared live readout without persisting or refreshing derivatives."""
    current_selector_version, mature_horizons, label_versions = resolve_current_selector_quality_lineage(runtime_dir)
    if not current_selector_version:
        raise RuntimeError("stock_selection_history_live_requires_current_selector_version")
    requested_selector_version = str(selector_version_id or current_selector_version).strip()
    if requested_selector_version != current_selector_version:
        raise RuntimeError("stock_selection_history_live_maturity_lineage_requires_current_selector_version")
    missing_horizons = sorted(_SHARED_QUALITY_TRADERS - mature_horizons.keys())
    missing_labels = sorted(_SHARED_QUALITY_TRADERS - label_versions.keys())
    if missing_horizons or missing_labels:
        raise ValueError(
            "stock_selection_history_live_maturity_lineage_incomplete:"
            f"missing_horizons={missing_horizons}:missing_labels={missing_labels}"
        )
    effective_run_id = str(quality_run_id or "stock_selection_history_live_scores")
    snapshot = build_stock_selection_quality_snapshot_from_live_selector_history(
        runtime_dir=runtime_dir,
        unified_root=unified_root,
        as_of_date=as_of_date,
        selector_version_id=requested_selector_version,
        mature_horizon_days_by_trader=mature_horizons,
        expected_label_versions_by_trader=label_versions,
        trader_types=_SHARED_QUALITY_TRADERS,
        recent_mature_signal_days=recent_mature_signal_days,
        topk=topk,
        quality_run_id=effective_run_id,
    )
    short_window_days = max(0, int(short_mature_signal_days))
    if short_window_days > 0:
        short_snapshot = build_stock_selection_quality_snapshot_from_live_selector_history(
            runtime_dir=runtime_dir,
            unified_root=unified_root,
            as_of_date=as_of_date,
            selector_version_id=requested_selector_version,
            mature_horizon_days_by_trader=mature_horizons,
            expected_label_versions_by_trader=label_versions,
            trader_types=_SHARED_QUALITY_TRADERS,
            recent_mature_signal_days=short_window_days,
            topk=topk,
            quality_run_id=f"{effective_run_id}__short{short_window_days}",
        )
        snapshot.metadata["short_mature_readout"] = {
            "requested_signal_days": int(short_window_days),
            "window_by_trader": short_snapshot.metadata.get("recent_mature_window_by_trader") or {},
            "by_trader": short_snapshot.to_dict().get("by_trader") or {},
        }
    return snapshot


def build_stock_selection_quality_snapshot_from_live_selector_history(
    *,
    runtime_dir: Path,
    unified_root: Path | None = None,
    as_of_date: str | None = None,
    selector_version_id: str,
    mature_horizon_days_by_trader: Mapping[str, int],
    expected_label_versions_by_trader: Mapping[str, str],
    trader_types: Collection[str] | None = None,
    recent_mature_signal_days: int = 20,
    topk: int = 10,
    quality_run_id: str = "stock_selection_history_live_scores",
) -> StockSelectionQualitySnapshot:
    """Build current-selector posterior from canonical live selection history.

    Complete-rank metrics are available only for signal dates whose formal
    snapshots retain aligned ranked symbols and scores; older TopK-only dates
    remain explicit evidence gaps.
    """
    runtime_root = Path(runtime_dir)
    requested_traders = {
        str(trader or "").strip().lower()
        for trader in (trader_types or mature_horizon_days_by_trader.keys())
        if str(trader or "").strip()
    }
    snapshot = build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
        snapshot_root=runtime_root / "stock_selection_history",
        unified_root=unified_root,
        as_of_date=as_of_date,
        selector_version_id=selector_version_id,
        mature_horizon_days_by_trader=mature_horizon_days_by_trader,
        expected_label_versions_by_trader=expected_label_versions_by_trader,
        trader_types=requested_traders,
        recent_mature_signal_days=recent_mature_signal_days,
        topk=topk,
        quality_run_id=quality_run_id,
        reject_mismatched_selector_versions=False,
        reject_missing_selector_version=False,
    )
    included_traders = set(snapshot.by_trader)
    all_requested_traders_mature = bool(requested_traders) and requested_traders <= included_traders
    snapshot.quality_run_id = str(quality_run_id or "stock_selection_history_live_scores")
    snapshot.execution_mode = "live_selector_history_topk_posterior"
    snapshot.source = "stock_selection_history_live_scores"
    snapshot.label_family_version = "forward_adjusted_live_selector_topk_posterior_v2"
    snapshot.metadata.update(
        {
            "score_semantics": "formal_selector_final_score",
            "score_window_source": "runtime_data/stock_selection_history/*_stock_selection_by_trader.json",
            "all_requested_traders_mature": all_requested_traders_mature,
            "derived_readout_eligible": (
                all_requested_traders_mature
                and _adjustment_coverage_is_complete(_dict_or_empty(snapshot.metadata.get("price_adjustment_coverage")))
            ),
        }
    )
    return snapshot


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
    dataset_stats_by_trader = _dict_or_empty(manifest.get("dataset_stats_by_trader"))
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
        trader_stats = _dict_or_empty(dataset_stats_by_trader.get(trader_type))
        dataset_config = _dict_or_empty(trader_stats.get("config"))
        target_encoding = str(
            model_entry.get("target_encoding")
            or dataset_config.get("target_encoding")
            or manifest.get("target_encoding")
            or LGBM_TARGET_ENCODING_DEFAULT
        ).strip()
        encode_relevance = resolve_lgbm_target_encoder(target_encoding)
        exact_split_date_ranges = _dict_or_empty(model_entry.get("exact_split_date_ranges"))
        if not exact_split_date_ranges:
            exact_split_date_ranges = _dict_or_empty(dataset_config.get("split_date_ranges"))

        entry_delay_days = _safe_int(model_entry.get("entry_delay_days"), default=1)
        horizon_days = _safe_int(horizon_days_by_trader.get(trader_type) or model_entry.get("horizon_days"), default=5)
        embargo_trading_days = (
            _safe_int(dataset_config.get("embargo_trading_days"))
            if "embargo_trading_days" in dataset_config
            else int(entry_delay_days + horizon_days)
        )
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
            train_date_start=_manifest_split_date(exact_split_date_ranges, split="train", boundary="start"),
            train_date_end=_manifest_split_date(exact_split_date_ranges, split="train", boundary="end"),
            val_date_start=_manifest_split_date(exact_split_date_ranges, split="val", boundary="start"),
            val_date_end=_manifest_split_date(exact_split_date_ranges, split="val", boundary="end"),
            test_date_start=_manifest_split_date(exact_split_date_ranges, split="test", boundary="start"),
            test_date_end=_manifest_split_date(exact_split_date_ranges, split="test", boundary="end"),
            feature_warmup_trading_days=_safe_int(dataset_config.get("feature_warmup_trading_days")),
            embargo_trading_days=int(embargo_trading_days),
            start_yyyymmdd=str(dataset_config.get("start_yyyymmdd") or bounds.get("start_yyyymmdd") or ""),
            end_yyyymmdd=str(dataset_config.get("end_yyyymmdd") or bounds.get("end_yyyymmdd") or ""),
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
            target_encoding=target_encoding,
        )
        requests.append(
            SharedTraderDatasetRequest(
                trader_type=str(trader_type),
                cfg=cfg,
                encode_relevance=encode_relevance,
                include_splits=("val", "test"),
            )
        )
        model_entry_copy = dict(model_entry)
        # Persist the resolved columns so the later model prediction uses the
        # exact contract that built this trader's replay matrix.
        model_entry_copy["effective_feature_cols"] = list(trader_feature_cols)
        market_env_binding = _dict_or_empty(trader_stats.get("market_env_daily_facts_binding"))
        model_entry_copy["market_env_model_version_id"] = str(
            model_entry.get("market_env_model_version_id")
            or market_env_binding.get("model_version_id")
            or ""
        )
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
    start_yyyymmdd = str(requests[0].cfg.start_yyyymmdd or "")
    end_yyyymmdd = str(requests[0].cfg.end_yyyymmdd or "")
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
    market_env_versions: set[str] = set()
    market_env_binding_missing: list[str] = []
    for trader_type, model_entry in model_entry_by_trader.items():
        trader_feature_cols = [str(value) for value in _list_or_empty(model_entry.get("effective_feature_cols"))]
        if not any(value.startswith("market_env_") for value in trader_feature_cols):
            continue
        version_id = str(model_entry.get("market_env_model_version_id") or "").strip()
        if version_id:
            market_env_versions.add(version_id)
        else:
            market_env_binding_missing.append(str(trader_type))
    if market_env_binding_missing:
        raise ValueError(
            "training_manifest_market_env_binding_missing:"
            + ",".join(sorted(market_env_binding_missing))
        )
    if len(market_env_versions) > 1:
        raise ValueError("training_manifest_shared_replay_has_multiple_market_env_versions")
    market_env_model_version_id = next(iter(market_env_versions), "")
    shared_parts_by_trader, shared_stats_by_trader = build_ssot_ranker_datasets_shared_scan(
        requests=requests,
        progress_callback=None,
        market_env_model_version_id=market_env_model_version_id,
    )
    if market_env_model_version_id:
        for trader_type in model_entry_by_trader:
            stats = _dict_or_empty(shared_stats_by_trader.get(trader_type))
            binding = _dict_or_empty(stats.get("market_env_daily_facts_binding"))
            if (
                str(binding.get("status") or "") != "ready"
                or str(binding.get("model_version_id") or "") != market_env_model_version_id
            ):
                raise ValueError(
                    "training_manifest_market_env_binding_not_replayed:"
                    f"trader={trader_type}:status={binding.get('status')}:"
                    f"expected={market_env_model_version_id}:actual={binding.get('model_version_id')}"
                )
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
            rank_ic_by_horizon[f"{int(horizon)}d"] = _build_horizon_ic_summary(
                horizon=horizon, values=horizon_daily_ic[int(horizon)], window_days=total_window_days,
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
    producer_eligible = metadata.get("derived_readout_eligible")
    metadata["derived_readout_eligible"] = bool(
        derived_readout_eligible and producer_eligible is not False
    )
    # `stock_selection_quality_last.json` is a four-trader shared SSOT.  A
    # targeted/partial diagnostic remains useful history, but must never make
    # the other traders appear missing in the shared latest view.
    covered_traders = {
        str(trader).strip()
        for trader in dict(payload.get("by_trader") or {}).keys()
        if str(trader).strip()
    }
    shared_latest_eligible = _SHARED_QUALITY_TRADERS.issubset(covered_traders)
    if not shared_latest_eligible:
        metadata["derived_readout_eligible"] = False
    payload["metadata"] = metadata
    base_dir = Path(runtime_dir)
    last_path = base_dir / "stock_selection_quality_last.json"
    history_dir = base_dir / "stock_selection_quality_history"
    history_name = f"{str(parsed.as_of_date or 'unknown')}_stock_selection_quality__{str(parsed.quality_run_id or 'manual')}.json"
    history_path = history_dir / history_name
    should_update_last = bool(update_last) and shared_latest_eligible
    if should_update_last:
        _write_json_atomic(last_path, payload)
    _write_json_atomic(history_path, payload)
    return {
        "last_path": str(last_path.as_posix()) if should_update_last else "",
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
    parsed = StockSelectionQualitySnapshot.from_dict(
        dict(payload) if isinstance(payload, Mapping) else {}
    )
    covered_traders = {str(key).strip() for key in parsed.by_trader if str(key).strip()}
    if not _SHARED_QUALITY_TRADERS.issubset(covered_traders):
        return {
            "status": "ineligible",
            "trader_type": str(trader_type or ""),
            "source_path": str(last_path.as_posix()),
            "snapshot_as_of_date": str(parsed.as_of_date or ""),
            "reason": "shared_latest_requires_all_four_traders",
        }
    if parsed.metadata.get("derived_readout_eligible") is not True:
        return {
            "status": "ineligible",
            "trader_type": str(trader_type or ""),
            "source_path": str(last_path.as_posix()),
            "snapshot_as_of_date": str(parsed.as_of_date or ""),
            "reason": str(
                parsed.metadata.get("rank_ic_unavailable_reason")
                or "derived_readout_ineligible"
            ),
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
    "build_current_live_stock_selection_quality_snapshot",
    "build_stock_selection_quality_snapshot_from_candidate_history",
    "build_stock_selection_quality_snapshot_from_frozen_selector_snapshots",
    "build_stock_selection_quality_snapshot_from_live_selector_history",
    "build_stock_selection_quality_snapshot_from_training_manifest",
    "build_stock_selection_quality_snapshot_from_ranker_parts",
    "build_trader_quality_manifest_summary",
    "load_latest_trader_quality_manifest_summary",
    "persist_stock_selection_quality_snapshot",
    "resolve_current_selector_quality_lineage",
]
