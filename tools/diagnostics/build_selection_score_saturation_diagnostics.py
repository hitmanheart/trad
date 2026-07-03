#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_selection_score_saturation_diagnostics.py
文件名：build_selection_score_saturation_diagnostics.py
文件职责：只读诊断选股分数与 effective_scores 顶部饱和、微小分差和计划信号透传风险。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

JsonDict = dict[str, object]
JsonDictMap = dict[str, JsonDict]


class PlanGenerator(Protocol):
    def __call__(
        self,
        *,
        as_of_date: str,
        trader_types: list[str] | None,
        account_config: dict[str, Any] | None,
        output_dir: str,
        plan_inputs: dict[str, Any],
        prefer_governed_output: bool,
    ) -> object: ...

TRADERS = ("stable", "trend", "opportunistic", "explorer")
SCHEMA_VERSION = "selection_score_saturation_diagnostics_v5"
DEFAULT_SNAPSHOT_ROOT = Path("runtime_data/stock_selection_history")
DEFAULT_PLAN_ROOT = Path("reports/trader_plans")
DEFAULT_RESET_ARCHIVE_ROOT = Path("runtime_data/reset_archives")
DEFAULT_STOCK_DAILY_SYMBOL_ROOT = Path("trad_data/unified/raw/stock/stock_daily/symbol")
DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER = Path("runtime_data/market_env_daily_facts_last.json")
DEFAULT_CANDIDATE_PLAN_DIFF_OUTPUT_ROOT = Path("runtime_data/tmp/selector_score_return_candidate_plan_diff")
DEFAULT_ACCOUNTING_ROOT = Path("runtime_data/accounting")
DEFAULT_CANDIDATE_LANE_SAMPLE_POOL_DAYS = 20
RAW_SCORE_BLEND_WEIGHT = 0.05
RAW_SCORE_BLEND_CONTRACT_WEIGHT_MIN = 0.03
RAW_SCORE_BLEND_CONTRACT_WEIGHT_MAX = 0.07
PROTECTED_CANDIDATE_PLAN_OUTPUT_ROOTS: tuple[tuple[str, Path], ...] = (
    ("formal_trading_plan_root", Path("reports/trader_plans")),
    ("formal_stock_selection_history_root", Path("runtime_data/stock_selection_history")),
    ("formal_accounting_root", Path("runtime_data/accounting")),
    ("model_artifact_root", Path("runtime_data/models")),
)
SMALL_SCORE_DELTA = 0.01
MODERATE_SCORE_DELTA = 0.05


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _safe_float(value: object) -> float | None:
    if not isinstance(value, int | float | str):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _safe_int(value: object) -> int | None:
    parsed = _safe_float(value)
    return int(parsed) if parsed is not None else None


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _median(values: list[float]) -> float | None:
    return float(statistics.median(values)) if values else None


def _rate(count: int, total: int) -> float | None:
    return float(count) / float(total) if total > 0 else None


def _round_or_none(value: float | None, ndigits: int = 6) -> float | None:
    return round(float(value), ndigits) if value is not None and math.isfinite(float(value)) else None


def _build_effective_selection_scores(
    *,
    symbols: list[str],
    scores_by_symbol: dict[str, float],
) -> dict[str, float]:
    """Mirror current rank_shift_v1 for diagnostics only."""

    ordered_rows: list[tuple[str, float]] = []
    for sym in symbols:
        sym_s = str(sym or "").strip()
        if not sym_s:
            continue
        raw = _safe_float(scores_by_symbol.get(sym_s, 0.0))
        ordered_rows.append((sym_s, float(raw or 0.0)))
    if not ordered_rows:
        return {}
    ordered_rows.sort(key=lambda item: (float(item[1]), str(item[0])), reverse=True)
    raw_values = [float(v) for _sym, v in ordered_rows]
    raw_min = float(min(raw_values))
    raw_max = float(max(raw_values))
    denom = float(raw_max - raw_min)
    total = int(len(ordered_rows))
    out: dict[str, float] = {}
    for idx, (sym_s, raw) in enumerate(ordered_rows):
        rank_component = float(total - idx) / float(total) if total > 0 else 0.0
        shifted_component = float(raw - raw_min) / float(denom) if denom > 1e-12 else 1.0
        out[sym_s] = float(max(1e-6, 0.7 * rank_component + 0.3 * shifted_component))
    return out


def _build_open_interval_rank_scores(*, symbols: list[str]) -> dict[str, float]:
    """Build rank-only open-interval shadow scores without changing formal behavior."""

    unique_symbols: list[str] = []
    seen: set[str] = set()
    for raw_symbol in symbols:
        symbol = str(raw_symbol or "").strip()
        if not symbol or symbol in seen:
            continue
        seen.add(symbol)
        unique_symbols.append(symbol)
    total = len(unique_symbols)
    if total <= 0:
        return {}
    denom = float(total + 1)
    return {symbol: float((total - index) / denom) for index, symbol in enumerate(unique_symbols)}


def _build_zscore_sigmoid_scores(*, scores_by_symbol: dict[str, float]) -> dict[str, float]:
    values = [float(v) for v in scores_by_symbol.values() if math.isfinite(float(v))]
    if not values:
        return {}
    mean = float(sum(values) / len(values))
    variance = float(sum((float(v) - mean) ** 2 for v in values) / len(values))
    std = math.sqrt(max(variance, 0.0))
    out: dict[str, float] = {}
    for symbol, raw_score in scores_by_symbol.items():
        if std <= 1e-12:
            out[str(symbol)] = 0.5
            continue
        z_value = max(-20.0, min(20.0, (float(raw_score) - mean) / std))
        out[str(symbol)] = float(1.0 / (1.0 + math.exp(-z_value)))
    return out


def _sigmoid_from_z(value: float, *, mean: float, std: float) -> float | None:
    if std <= 1e-12:
        return None
    z_value = max(-20.0, min(20.0, (float(value) - float(mean)) / float(std)))
    return float(1.0 / (1.0 + math.exp(-z_value)))


def _ranked_symbols_from_scores(scores: dict[str, float]) -> list[str]:
    return [
        str(symbol)
        for symbol, _score in sorted(
            ((str(symbol), float(score)) for symbol, score in dict(scores or {}).items()),
            key=lambda item: (float(item[1]), str(item[0])),
            reverse=True,
        )
    ]


def _top10_min_gap(values: list[float]) -> float | None:
    top10 = values[:10]
    if len(top10) < 2:
        return None
    return float(min(top10[idx] - top10[idx + 1] for idx in range(len(top10) - 1)))


def _empty_snapshot_stats() -> dict[str, Any]:
    return {
        "snapshot_count": 0,
        "candidate_rows": 0,
        "raw_top1_ge_1_count": 0,
        "raw_top1_ge_0999_count": 0,
        "raw_score_ge_099_count": 0,
        "raw_score_ge_0999_count": 0,
        "top1_top2_gap_le_001_count": 0,
        "top1_top2_gap_le_005_count": 0,
        "top_tie_gt1_count": 0,
        "effective_top1_ge_1_count": 0,
        "effective_score_ge_099_count": 0,
        "shadow_open_interval_top1_ge_1_count": 0,
        "shadow_open_interval_score_ge_099_count": 0,
        "shadow_open_interval_order_mismatch_count": 0,
        "shadow_open_interval_top1_values": [],
        "shadow_open_interval_top10_min_gaps": [],
        "top10_min_gaps": [],
        "top1_top2_gaps": [],
    }


def _summarize_snapshot_stats(stats: dict[str, Any]) -> dict[str, Any]:
    snapshot_count = int(stats.get("snapshot_count") or 0)
    candidate_rows = int(stats.get("candidate_rows") or 0)
    top10_min_gaps = [float(v) for v in stats.get("top10_min_gaps") or []]
    top1_top2_gaps = [float(v) for v in stats.get("top1_top2_gaps") or []]
    shadow_top1_values = [float(v) for v in stats.get("shadow_open_interval_top1_values") or []]
    shadow_top10_min_gaps = [float(v) for v in stats.get("shadow_open_interval_top10_min_gaps") or []]
    return {
        "snapshot_count": snapshot_count,
        "candidate_rows": candidate_rows,
        "raw_top1_ge_1_rate": _round_or_none(_rate(int(stats.get("raw_top1_ge_1_count") or 0), snapshot_count), 4),
        "raw_top1_ge_0999_rate": _round_or_none(
            _rate(int(stats.get("raw_top1_ge_0999_count") or 0), snapshot_count),
            4,
        ),
        "raw_score_ge_099_per_snapshot": _round_or_none(
            float(stats.get("raw_score_ge_099_count") or 0) / float(snapshot_count),
            3,
        )
        if snapshot_count > 0
        else None,
        "raw_score_ge_0999_per_snapshot": _round_or_none(
            float(stats.get("raw_score_ge_0999_count") or 0) / float(snapshot_count),
            3,
        )
        if snapshot_count > 0
        else None,
        "top1_top2_gap_le_001_rate": _round_or_none(
            _rate(int(stats.get("top1_top2_gap_le_001_count") or 0), snapshot_count),
            4,
        ),
        "top1_top2_gap_le_005_rate": _round_or_none(
            _rate(int(stats.get("top1_top2_gap_le_005_count") or 0), snapshot_count),
            4,
        ),
        "top1_top2_gap_median": _round_or_none(_median(top1_top2_gaps), 6),
        "top10_min_gap_median": _round_or_none(_median(top10_min_gaps), 6),
        "top_tie_gt1_rate": _round_or_none(_rate(int(stats.get("top_tie_gt1_count") or 0), snapshot_count), 4),
        "effective_top1_ge_1_rate": _round_or_none(
            _rate(int(stats.get("effective_top1_ge_1_count") or 0), snapshot_count),
            4,
        ),
        "effective_score_ge_099_per_snapshot": _round_or_none(
            float(stats.get("effective_score_ge_099_count") or 0) / float(snapshot_count),
            3,
        )
        if snapshot_count > 0
        else None,
        "shadow_open_interval_top1_ge_1_rate": _round_or_none(
            _rate(int(stats.get("shadow_open_interval_top1_ge_1_count") or 0), snapshot_count),
            4,
        ),
        "shadow_open_interval_score_ge_099_per_snapshot": _round_or_none(
            float(stats.get("shadow_open_interval_score_ge_099_count") or 0) / float(snapshot_count),
            3,
        )
        if snapshot_count > 0
        else None,
        "shadow_open_interval_order_mismatch_rate": _round_or_none(
            _rate(int(stats.get("shadow_open_interval_order_mismatch_count") or 0), snapshot_count),
            4,
        ),
        "shadow_open_interval_top1_median": _round_or_none(_median(shadow_top1_values), 6),
        "shadow_open_interval_top10_min_gap_median": _round_or_none(_median(shadow_top10_min_gaps), 6),
    }


def _collect_snapshot_diagnostics(snapshot_root: Path, *, max_snapshots: int) -> dict[str, Any]:
    paths = sorted(snapshot_root.glob("*_stock_selection_by_trader.json"))
    if max_snapshots > 0:
        paths = paths[-int(max_snapshots) :]
    by_trader = {trader: _empty_snapshot_stats() for trader in TRADERS}
    latest_rows: list[dict[str, Any]] = []

    for path in paths:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        as_of_date = path.name.split("_stock_selection_by_trader.json")[0]
        selection_by_trader = payload.get("stock_selection_by_trader")
        if not isinstance(selection_by_trader, dict):
            continue
        for trader in TRADERS:
            trader_payload = selection_by_trader.get(trader)
            if not isinstance(trader_payload, dict):
                continue
            symbols_obj = trader_payload.get("selected_symbols") or []
            scores_obj = trader_payload.get("scores") or []
            if not isinstance(symbols_obj, list) or not isinstance(scores_obj, list):
                continue
            pairs: list[tuple[str, float]] = []
            for sym, score in zip(symbols_obj, scores_obj, strict=False):
                score_f = _safe_float(score)
                sym_s = str(sym or "").strip()
                if score_f is None or not sym_s:
                    continue
                pairs.append((sym_s, float(score_f)))
            if not pairs:
                continue
            pairs.sort(key=lambda item: (item[1], item[0]), reverse=True)
            values = [float(v) for _sym, v in pairs]
            top1 = values[0]
            top2_gap = float(values[0] - values[1]) if len(values) > 1 else None
            top_ties = sum(1 for value in values if abs(float(value) - float(top1)) <= 1e-12)
            effective_scores = _build_effective_selection_scores(
                symbols=[sym for sym, _score in pairs],
                scores_by_symbol=dict(pairs),
            )
            effective_values = sorted((float(v) for v in effective_scores.values()), reverse=True)
            current_order = _ranked_symbols_from_scores(effective_scores)
            shadow_scores = _build_open_interval_rank_scores(symbols=current_order)
            shadow_values = sorted((float(v) for v in shadow_scores.values()), reverse=True)
            shadow_order = _ranked_symbols_from_scores(shadow_scores)

            stats = by_trader[trader]
            stats["snapshot_count"] += 1
            stats["candidate_rows"] += len(values)
            stats["raw_top1_ge_1_count"] += int(top1 >= 1.0 - 1e-12)
            stats["raw_top1_ge_0999_count"] += int(top1 >= 0.999)
            stats["raw_score_ge_099_count"] += sum(1 for value in values if value >= 0.99)
            stats["raw_score_ge_0999_count"] += sum(1 for value in values if value >= 0.999)
            stats["top_tie_gt1_count"] += int(top_ties > 1)
            if top2_gap is not None:
                stats["top1_top2_gaps"].append(float(top2_gap))
                stats["top1_top2_gap_le_001_count"] += int(top2_gap <= 0.01)
                stats["top1_top2_gap_le_005_count"] += int(top2_gap <= 0.005)
            top10_gap = _top10_min_gap(values)
            if top10_gap is not None:
                stats["top10_min_gaps"].append(float(top10_gap))
            if effective_values:
                stats["effective_top1_ge_1_count"] += int(effective_values[0] >= 1.0 - 1e-12)
                stats["effective_score_ge_099_count"] += sum(1 for value in effective_values if value >= 0.99)
            if shadow_values:
                stats["shadow_open_interval_top1_ge_1_count"] += int(shadow_values[0] >= 1.0 - 1e-12)
                stats["shadow_open_interval_score_ge_099_count"] += sum(1 for value in shadow_values if value >= 0.99)
                stats["shadow_open_interval_top1_values"].append(float(shadow_values[0]))
                shadow_top10_gap = _top10_min_gap(shadow_values)
                if shadow_top10_gap is not None:
                    stats["shadow_open_interval_top10_min_gaps"].append(float(shadow_top10_gap))
                stats["shadow_open_interval_order_mismatch_count"] += int(current_order != shadow_order)

            latest_rows.append(
                {
                    "as_of_date": as_of_date,
                    "trader": trader,
                    "candidate_count": len(values),
                    "top1": _round_or_none(top1, 6),
                    "top1_top2_gap": _round_or_none(top2_gap, 6),
                    "top_ties": top_ties,
                    "top10_min_gap": _round_or_none(top10_gap, 6),
                    "effective_top1": _round_or_none(effective_values[0] if effective_values else None, 6),
                    "shadow_open_interval_top1": _round_or_none(shadow_values[0] if shadow_values else None, 6),
                }
            )

    return {
        "file_count_considered": len(paths),
        "by_trader": {trader: _summarize_snapshot_stats(stats) for trader, stats in by_trader.items()},
        "latest_samples": latest_rows[-8:],
    }


def _rank_ic(pairs: list[tuple[float, float]]) -> float | None:
    if len(pairs) < 3:
        return None
    n = len(pairs)
    score_order = sorted(range(n), key=lambda idx: (pairs[idx][0], idx))
    return_order = sorted(range(n), key=lambda idx: (pairs[idx][1], idx))
    score_ranks = [0.0] * n
    return_ranks = [0.0] * n
    for rank, idx in enumerate(score_order, start=1):
        score_ranks[idx] = float(rank)
    for rank, idx in enumerate(return_order, start=1):
        return_ranks[idx] = float(rank)
    score_mean = float(sum(score_ranks) / n)
    return_mean = float(sum(return_ranks) / n)
    cov = sum((score_ranks[idx] - score_mean) * (return_ranks[idx] - return_mean) for idx in range(n))
    score_var = sum((score_ranks[idx] - score_mean) ** 2 for idx in range(n))
    return_var = sum((return_ranks[idx] - return_mean) ** 2 for idx in range(n))
    denom = math.sqrt(score_var * return_var)
    if denom <= 1e-12:
        return None
    return float(cov / denom)


def _bucketize_by_score(rows: list[dict[str, float]], *, bucket_count: int = 5) -> list[dict[str, Any]]:
    if not rows:
        return []
    ordered = sorted(rows, key=lambda row: (float(row["score"]), float(row["return"])), reverse=True)
    total = len(ordered)
    out: list[dict[str, Any]] = []
    for bucket_idx in range(bucket_count):
        start = int(bucket_idx * total / bucket_count)
        end = int((bucket_idx + 1) * total / bucket_count)
        bucket = ordered[start:end]
        if not bucket:
            continue
        returns = [float(row["return"]) for row in bucket]
        scores = [float(row["score"]) for row in bucket]
        out.append(
            {
                "bucket": int(bucket_idx + 1),
                "count": len(bucket),
                "score_min": _round_or_none(min(scores), 6),
                "score_max": _round_or_none(max(scores), 6),
                "return_mean": _round_or_none(float(sum(returns) / len(returns)), 6),
                "return_median": _round_or_none(_median(returns), 6),
                "hit_rate": _round_or_none(_rate(sum(1 for value in returns if value > 0.0), len(returns)), 4),
            }
        )
    return out


def _summarize_score_return_rows(rows: list[dict[str, float]], *, score_key: str) -> dict[str, Any]:
    valid_rows = []
    for row in rows:
        if score_key not in row:
            continue
        score = _safe_float(row.get(score_key))
        ret = _safe_float(row.get("return"))
        rank = _safe_float(row.get("rank"))
        if score is None or ret is None or rank is None:
            continue
        valid_rows.append({"score": float(score), "return": float(ret), "rank": float(rank)})
    if not valid_rows:
        return {
            "sample_count": 0,
            "status": "missing_samples",
        }
    pairs = [(float(row["score"]), float(row["return"])) for row in valid_rows]
    top10_returns = [float(row["return"]) for row in valid_rows if int(row["rank"]) <= 10]
    buckets = _bucketize_by_score(valid_rows, bucket_count=5)
    bucket_means = [float(bucket["return_mean"]) for bucket in buckets if bucket.get("return_mean") is not None]
    monotonic_down_steps = sum(
        1 for idx in range(len(bucket_means) - 1) if bucket_means[idx] >= bucket_means[idx + 1]
    )
    top_bucket_mean = bucket_means[0] if bucket_means else None
    bottom_bucket_mean = bucket_means[-1] if bucket_means else None
    return {
        "status": "ready",
        "sample_count": len(valid_rows),
        "rank_ic": _round_or_none(_rank_ic(pairs), 6),
        "return_mean": _round_or_none(float(sum(float(row["return"]) for row in valid_rows) / len(valid_rows)), 6),
        "return_median": _round_or_none(_median([float(row["return"]) for row in valid_rows]), 6),
        "top10_return_mean": _round_or_none(float(sum(top10_returns) / len(top10_returns)), 6)
        if top10_returns
        else None,
        "top_bucket_minus_bottom_bucket_return_mean": _round_or_none(
            float(top_bucket_mean - bottom_bucket_mean)
            if top_bucket_mean is not None and bottom_bucket_mean is not None
            else None,
            6,
        ),
        "bucket_monotonic_down_step_rate": _round_or_none(_rate(monotonic_down_steps, max(len(bucket_means) - 1, 0)), 4),
        "buckets": buckets,
    }


def _parse_horizons(raw: str) -> list[int]:
    out: list[int] = []
    for part in str(raw or "").split(","):
        try:
            value = int(str(part).strip())
        except ValueError:
            continue
        if value > 0 and value not in out:
            out.append(value)
    return out or [1, 5, 10, 20]


def _mean_std(values: list[float]) -> tuple[float | None, float | None]:
    valid = [float(value) for value in values if math.isfinite(float(value))]
    if not valid:
        return None, None
    mean = float(sum(valid) / len(valid))
    variance = float(sum((float(value) - mean) ** 2 for value in valid) / len(valid))
    return mean, math.sqrt(max(variance, 0.0))


def _load_market_env_slice_by_day(pointer_path: Path) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    pointer = _try_read_json(pointer_path)
    if not isinstance(pointer, dict):
        return {}, {"status": "missing_market_env_daily_facts_pointer", "pointer_path": pointer_path.as_posix()}
    files_by_symbol = _as_dict(pointer.get("files_by_index_symbol"))
    csv_path = Path("")
    index_symbol = ""
    for candidate in ("000001.SH", "000300.SH", "000905.SH", "000852.SH"):
        meta = files_by_symbol.get(candidate)
        if isinstance(meta, dict) and str(meta.get("path") or "").strip():
            csv_path = Path(str(meta.get("path") or ""))
            index_symbol = candidate
            break
    if not str(csv_path) or not csv_path.exists():
        return {}, {
            "status": "missing_market_env_daily_facts_csv",
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix() if str(csv_path) else "",
        }
    by_day: dict[str, dict[str, str]] = {}
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                day = _normalize_yyyymmdd(str(row.get("trade_date") or ""))
                if len(day) != 8:
                    continue
                probability_values = {
                    "high_volatility": _safe_float(row.get("market_env_prob_high_volatility")),
                    "low_volatility": _safe_float(row.get("market_env_prob_low_volatility")),
                    "trend_up": _safe_float(row.get("market_env_prob_trend_up")),
                    "trend_down": _safe_float(row.get("market_env_prob_trend_down")),
                    "neutral": _safe_float(row.get("market_env_prob_neutral")),
                }
                valid_probabilities = {
                    label: float(value)
                    for label, value in probability_values.items()
                    if value is not None and float(value) > 0.0
                }
                top1 = str(row.get("market_env_probability_top1") or "").strip()
                if top1 not in probability_values and valid_probabilities:
                    top1 = max(valid_probabilities.items(), key=lambda item: item[1])[0]
                by_day[day] = {
                    "market_env_probability_top1": top1 or "missing",
                    "market_risk_level": str(row.get("market_risk_level") or "missing"),
                    "market_trend_direction": str(row.get("market_trend_direction") or "missing"),
                    "market_volatility_state": str(row.get("market_volatility_state") or "missing"),
                }
    except (OSError, UnicodeDecodeError, csv.Error):
        return {}, {
            "status": "failed_to_read_market_env_daily_facts_csv",
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix(),
        }
    return by_day, {
        "status": "ready" if by_day else "empty_market_env_daily_facts_csv",
        "pointer_path": pointer_path.as_posix(),
        "facts_csv_path": csv_path.as_posix(),
        "index_symbol": index_symbol,
        "row_count": len(by_day),
    }


def _score_return_expected_bucket_map(rows: list[dict[str, float]], *, bucket_count: int = 10) -> list[dict[str, float]]:
    valid = [row for row in rows if math.isfinite(float(row["raw_score"])) and math.isfinite(float(row["return"]))]
    if not valid:
        return []
    ordered = sorted(valid, key=lambda row: float(row["raw_score"]), reverse=True)
    total = len(ordered)
    out: list[dict[str, float]] = []
    for bucket_idx in range(bucket_count):
        start = int(bucket_idx * total / bucket_count)
        end = int((bucket_idx + 1) * total / bucket_count)
        bucket = ordered[start:end]
        if not bucket:
            continue
        scores = [float(row["raw_score"]) for row in bucket]
        returns = [float(row["return"]) for row in bucket]
        out.append(
            {
                "score_min": float(min(scores)),
                "score_max": float(max(scores)),
                "expected_return": float(sum(returns) / len(returns)),
            }
        )
    return out


def _score_return_expected_score(raw_score: float, bucket_map: list[dict[str, float]]) -> float | None:
    if not bucket_map:
        return None
    for bucket in bucket_map:
        if float(bucket["score_min"]) <= float(raw_score) <= float(bucket["score_max"]):
            return float(bucket["expected_return"])
    if raw_score > max(float(bucket["score_max"]) for bucket in bucket_map):
        return float(bucket_map[0]["expected_return"])
    return float(bucket_map[-1]["expected_return"])


def _summarize_calibration_stability(rows: list[dict[str, float]], *, score_key: str) -> dict[str, Any]:
    valid_rows = []
    for row in rows:
        if score_key not in row:
            continue
        score = _safe_float(row.get(score_key))
        ret = _safe_float(row.get("return"))
        if score is None or ret is None:
            continue
        next_row = dict(row)
        next_row[score_key] = float(score)
        next_row["return"] = float(ret)
        valid_rows.append(next_row)
    if len(valid_rows) < 20:
        return {"status": "insufficient_samples", "day_bucket_count": 0}
    scores = [float(row[score_key]) for row in valid_rows]
    score_min = min(scores)
    score_max = max(scores)
    score_range = float(score_max - score_min)
    by_day_bucket: dict[tuple[str, int], list[float]] = {}
    for row in valid_rows:
        score = float(row[score_key])
        if score_range <= 1e-12:
            bucket = 0
        else:
            bucket = int(max(0.0, min(0.999999, (score - score_min) / score_range)) * 10.0)
        day = str(row.get("as_of_date") or "")
        by_day_bucket.setdefault((day, bucket), []).append(float(row["return"]))
    bucket_day_means: dict[int, list[float]] = {}
    for (_day, bucket), values in by_day_bucket.items():
        if values:
            bucket_day_means.setdefault(int(bucket), []).append(float(sum(values) / len(values)))
    rows_out = []
    for bucket in sorted(bucket_day_means):
        values = bucket_day_means[bucket]
        mean, std = _mean_std(values)
        rows_out.append(
            {
                "score_decile": int(bucket),
                "day_count": len(values),
                "day_return_mean": _round_or_none(mean, 6),
                "day_return_std": _round_or_none(std, 6),
            }
        )
    std_values = [
        float(std_value)
        for row in rows_out
        for std_value in [_safe_float(row.get("day_return_std"))]
        if std_value is not None
    ]
    day_bucket_count = sum(int(_safe_int(row.get("day_count")) or 0) for row in rows_out)
    return {
        "status": "ready",
        "score_min": _round_or_none(score_min, 6),
        "score_max": _round_or_none(score_max, 6),
        "day_bucket_count": int(day_bucket_count),
        "mean_bucket_day_return_std": _round_or_none(float(sum(std_values) / len(std_values)), 6)
        if std_values
        else None,
        "score_decile_rows": rows_out,
    }


def _summarize_score_return_by_year(rows: list[dict[str, float]]) -> dict[str, Any]:
    years = sorted(
        {
            str(row.get("as_of_date") or "")[:4]
            for row in rows
            if len(str(row.get("as_of_date") or "")) >= 4
        }
    )
    out: dict[str, Any] = {}
    for year in years:
        year_rows = [row for row in rows if str(row.get("as_of_date") or "").startswith(year)]
        if not year_rows:
            continue
        out[year] = {
            "sample_count": len(year_rows),
            "baseline_raw_score": _summarize_score_return_rows(year_rows, score_key="raw_score"),
            "candidate_rolling_zscore_sigmoid_score": _summarize_score_return_rows(
                year_rows,
                score_key="rolling_zscore_sigmoid_score",
            ),
            "candidate_score_return_expected_score": _summarize_score_return_rows(
                year_rows,
                score_key="rolling_score_return_expected_score",
            ),
        }
    return out


def _build_score_return_candidate_lane_preview(
    *,
    as_of_date: str,
    horizon: int,
    current_order: list[str],
    raw_scores: dict[str, float],
    candidate_scores: dict[str, float],
) -> dict[str, Any]:
    candidate_order = _ranked_symbols_from_scores(candidate_scores)
    raw_top10 = list(current_order[:10])
    candidate_top10 = list(candidate_order[:10])
    mismatch_count = sum(
        1
        for idx, symbol in enumerate(raw_top10)
        if idx >= len(candidate_top10) or str(candidate_top10[idx]) != str(symbol)
    )
    candidate_rank = {symbol: idx + 1 for idx, symbol in enumerate(candidate_order)}
    raw_rank = {symbol: idx + 1 for idx, symbol in enumerate(current_order)}
    preview_rows = []
    for symbol in candidate_top10:
        preview_rows.append(
            {
                "symbol": str(symbol),
                "candidate_score": _round_or_none(candidate_scores.get(symbol), 6),
                "raw_score": _round_or_none(raw_scores.get(symbol), 6),
                "candidate_rank": int(candidate_rank.get(symbol, 0)),
                "raw_rank": int(raw_rank.get(symbol, 0)),
            }
        )
    values = [float(v) for v in candidate_scores.values() if math.isfinite(float(v))]
    rounded_values = [round(float(v), 8) for v in values]
    top_score = max(rounded_values) if rounded_values else None
    top_score_tie_count = sum(1 for value in rounded_values if value == top_score) if top_score is not None else 0
    candidate_top10_scores = [
        round(float(candidate_scores[symbol]), 8)
        for symbol in candidate_top10
        if symbol in candidate_scores and math.isfinite(float(candidate_scores[symbol]))
    ]
    return {
        "status": "ready" if values else "insufficient_calibration_history",
        "diagnostics_only": True,
        "no_behavior_change": True,
        "candidate_lane": "selector_score_return_calibrated_v1",
        "source_score": "rolling_score_return_expected_score",
        "as_of_date": str(_normalize_yyyymmdd(as_of_date)),
        "horizon_days": int(horizon),
        "symbol_count": int(len(current_order)),
        "calibrated_symbol_count": int(len(candidate_scores)),
        "uncalibrated_symbol_count": int(max(0, len(current_order) - len(candidate_scores))),
        "formal_scores_replaced": False,
        "formal_behavior_changed": False,
        "raw_order_top_symbols": raw_top10,
        "candidate_order_top_symbols": candidate_top10,
        "top10_order_mismatch_count": int(mismatch_count),
        "candidate_score_min": _round_or_none(min(values), 6) if values else None,
        "candidate_score_max": _round_or_none(max(values), 6) if values else None,
        "candidate_score_distinct_count": int(len(set(rounded_values))),
        "candidate_top_score_tie_count": int(top_score_tie_count),
        "candidate_top10_distinct_score_count": int(len(set(candidate_top10_scores))),
        "candidate_top10_all_tied": bool(len(candidate_top10_scores) > 1 and len(set(candidate_top10_scores)) == 1),
        "candidate_tie_breaker": "score_then_symbol_desc",
        "candidate_scores_by_symbol": {
            str(symbol): _round_or_none(float(candidate_scores[symbol]), 8)
            for symbol in current_order
            if symbol in candidate_scores
        },
        "preview_rows": preview_rows,
    }


def _collect_score_return_calibration_diagnostics(
    *,
    snapshot_root: Path,
    stock_daily_symbol_root: Path,
    market_env_daily_facts_pointer: Path,
    max_snapshots: int,
    horizons: list[int],
    min_score_return_calibration_samples: int,
) -> dict[str, Any]:
    paths = sorted(snapshot_root.glob("*_stock_selection_by_trader.json"))
    if max_snapshots > 0:
        paths = paths[-int(max_snapshots) :]
    cache: dict[str, list[tuple[str, float]]] = {}
    by_trader: dict[str, dict[str, Any]] = {
        trader: {f"{int(h)}d": [] for h in horizons}
        for trader in TRADERS
    }
    history_by_trader: dict[str, list[float]] = {trader: [] for trader in TRADERS}
    calibration_history_by_trader_horizon: dict[str, dict[int, list[dict[str, float]]]] = {
        trader: {int(horizon): [] for horizon in horizons}
        for trader in TRADERS
    }
    candidate_lane_by_trader_horizon: dict[str, dict[int, dict[str, Any]]] = {
        trader: {int(horizon): {"status": "not_built"} for horizon in horizons}
        for trader in TRADERS
    }
    candidate_lane_sample_pool_by_horizon: dict[int, dict[str, dict[str, Any]]] = {
        int(horizon): {} for horizon in horizons
    }
    market_slices, market_slice_meta = _load_market_env_slice_by_day(market_env_daily_facts_pointer)
    missing_forward_return_count = 0
    candidate_count = 0

    for path in paths:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        as_of_date = path.name.split("_stock_selection_by_trader.json")[0]
        selection_by_trader = payload.get("stock_selection_by_trader")
        if not isinstance(selection_by_trader, dict):
            continue
        for trader in TRADERS:
            trader_payload = selection_by_trader.get(trader)
            if not isinstance(trader_payload, dict):
                continue
            symbols_obj = trader_payload.get("selected_symbols") or []
            scores_obj = trader_payload.get("scores") or []
            if not isinstance(symbols_obj, list) or not isinstance(scores_obj, list):
                continue
            pairs: list[tuple[str, float]] = []
            for sym, score in zip(symbols_obj, scores_obj, strict=False):
                sym_s = str(sym or "").strip()
                score_f = _safe_float(score)
                if sym_s and score_f is not None:
                    pairs.append((sym_s, float(score_f)))
            if not pairs:
                continue
            pairs.sort(key=lambda item: (item[1], item[0]), reverse=True)
            rolling_mean, rolling_std = _mean_std(list(history_by_trader[trader]))
            current_order = [symbol for symbol, _score in pairs]
            raw_scores = dict(pairs)
            open_scores = _build_open_interval_rank_scores(symbols=current_order)
            zscore_scores = _build_zscore_sigmoid_scores(scores_by_symbol=raw_scores)
            rolling_scores = {
                symbol: _sigmoid_from_z(score, mean=float(rolling_mean or 0.0), std=float(rolling_std or 0.0))
                for symbol, score in raw_scores.items()
            }
            market_slice = market_slices.get(_normalize_yyyymmdd(as_of_date), {})
            current_rows_by_horizon: dict[int, list[dict[str, float]]] = {int(horizon): [] for horizon in horizons}
            bucket_maps_by_horizon = {
                int(horizon): (
                    _score_return_expected_bucket_map(
                        calibration_history_by_trader_horizon[trader][int(horizon)],
                        bucket_count=10,
                    )
                    if len(calibration_history_by_trader_horizon[trader][int(horizon)])
                    >= int(min_score_return_calibration_samples)
                    else []
                )
                for horizon in horizons
            }
            for horizon in horizons:
                bucket_map = bucket_maps_by_horizon[int(horizon)]
                candidate_scores = {}
                for symbol in current_order:
                    expected_score = _score_return_expected_score(float(raw_scores[symbol]), bucket_map)
                    if expected_score is not None:
                        candidate_scores[symbol] = float(expected_score)
                lane_preview = _build_score_return_candidate_lane_preview(
                    as_of_date=as_of_date,
                    horizon=int(horizon),
                    current_order=current_order,
                    raw_scores=raw_scores,
                    candidate_scores=candidate_scores,
                )
                candidate_lane_by_trader_horizon[trader][int(horizon)] = lane_preview
                if str(lane_preview.get("status") or "") == "ready":
                    sample_day = str(_normalize_yyyymmdd(as_of_date))
                    day_bucket = candidate_lane_sample_pool_by_horizon[int(horizon)].setdefault(sample_day, {})
                    day_bucket[trader] = lane_preview
            for rank_idx, symbol in enumerate(current_order, start=1):
                if symbol not in cache:
                    cache[symbol] = _load_symbol_close_series(stock_daily_symbol_root, symbol)
                for horizon in horizons:
                    future_return = _forward_return_from_series(
                        cache.get(symbol, []),
                        as_of_yyyymmdd=as_of_date,
                        horizon_days=int(horizon),
                    )
                    if future_return is None:
                        missing_forward_return_count += 1
                        continue
                    bucket_map = bucket_maps_by_horizon[int(horizon)]
                    rolling_expected = _score_return_expected_score(float(raw_scores[symbol]), bucket_map)
                    row = {
                        "as_of_date": str(_normalize_yyyymmdd(as_of_date)),
                        "raw_score": float(raw_scores[symbol]),
                        "open_interval_rank_score": float(open_scores.get(symbol, 0.0)),
                        "zscore_sigmoid_score": float(zscore_scores.get(symbol, 0.5)),
                        "rolling_zscore_sigmoid_score": float(rolling_scores.get(symbol) or 0.5),
                        "rolling_score_return_expected_score": float(rolling_expected)
                        if rolling_expected is not None
                        else None,
                        "return": float(future_return),
                        "rank": float(rank_idx),
                        "market_env_probability_top1": str(market_slice.get("market_env_probability_top1") or "missing"),
                    }
                    by_trader[trader][f"{int(horizon)}d"].append(row)
                    current_rows_by_horizon[int(horizon)].append(
                        {"raw_score": float(raw_scores[symbol]), "return": float(future_return)}
                    )
                    candidate_count += 1
            for horizon, current_rows in current_rows_by_horizon.items():
                calibration_history_by_trader_horizon[trader][int(horizon)].extend(current_rows)
            history_by_trader[trader].extend(float(score) for _symbol, score in pairs)

    summary_by_trader: dict[str, Any] = {}
    for trader in TRADERS:
        summary_by_trader[trader] = {}
        for horizon in horizons:
            rows = list(by_trader[trader].get(f"{int(horizon)}d") or [])
            rows_with_expected = list(rows)
            by_market_slice: dict[str, Any] = {}
            for slice_name in sorted({str(row.get("market_env_probability_top1") or "missing") for row in rows_with_expected}):
                slice_rows = [
                    row for row in rows_with_expected
                    if str(row.get("market_env_probability_top1") or "missing") == slice_name
                ]
                by_market_slice[slice_name] = {
                    "sample_count": len(slice_rows),
                    "baseline_raw_score": _summarize_score_return_rows(slice_rows, score_key="raw_score"),
                    "candidate_rolling_zscore_sigmoid_score": _summarize_score_return_rows(
                        slice_rows,
                        score_key="rolling_zscore_sigmoid_score",
                    ),
                    "candidate_score_return_expected_score": _summarize_score_return_rows(
                        slice_rows,
                        score_key="rolling_score_return_expected_score",
                    ),
                }
            summary_by_trader[trader][f"{int(horizon)}d"] = {
                "baseline_raw_score": _summarize_score_return_rows(rows_with_expected, score_key="raw_score"),
                "candidate_open_interval_rank_score": _summarize_score_return_rows(
                    rows_with_expected,
                    score_key="open_interval_rank_score",
                ),
                "candidate_zscore_sigmoid_score": _summarize_score_return_rows(
                    rows_with_expected,
                    score_key="zscore_sigmoid_score",
                ),
                "candidate_rolling_zscore_sigmoid_score": _summarize_score_return_rows(
                    rows_with_expected,
                    score_key="rolling_zscore_sigmoid_score",
                ),
                "candidate_score_return_expected_score": _summarize_score_return_rows(
                    rows_with_expected,
                    score_key="rolling_score_return_expected_score",
                ),
                "cross_day_calibration_stability": {
                    "baseline_raw_score": _summarize_calibration_stability(rows_with_expected, score_key="raw_score"),
                    "candidate_rolling_zscore_sigmoid_score": _summarize_calibration_stability(
                        rows_with_expected,
                        score_key="rolling_zscore_sigmoid_score",
                    ),
                    "candidate_score_return_expected_score": _summarize_calibration_stability(
                        rows_with_expected,
                        score_key="rolling_score_return_expected_score",
                    ),
                },
                "by_year": _summarize_score_return_by_year(rows_with_expected),
                "by_market_env_probability_top1": by_market_slice,
            }

    return {
        "status": "ready" if candidate_count > 0 else "missing_forward_return_samples",
        "diagnostics_only": True,
        "no_behavior_change": True,
        "file_count_considered": len(paths),
        "horizons": [int(horizon) for horizon in horizons],
        "min_score_return_calibration_samples": int(min_score_return_calibration_samples),
        "stock_daily_symbol_root": stock_daily_symbol_root.as_posix(),
        "market_env_daily_facts": market_slice_meta,
        "evaluated_candidate_return_count": int(candidate_count),
        "missing_forward_return_count": int(missing_forward_return_count),
        "by_trader": summary_by_trader,
        "candidate_lane_preview": {
            "status": "ready" if candidate_count > 0 else "missing_forward_return_samples",
            "diagnostics_only": True,
            "no_behavior_change": True,
            "formal_scores_replaced": False,
            "formal_behavior_changed": False,
            "candidate_lane": "selector_score_return_calibrated_v1",
            "by_trader": {
                trader: {
                    f"{int(horizon)}d": candidate_lane_by_trader_horizon[trader][int(horizon)]
                    for horizon in horizons
                }
                for trader in TRADERS
            },
        },
        "candidate_lane_sample_pool": {
            "status": "ready" if candidate_count > 0 else "missing_forward_return_samples",
            "diagnostics_only": True,
            "no_behavior_change": True,
            "max_days_per_horizon": int(DEFAULT_CANDIDATE_LANE_SAMPLE_POOL_DAYS),
            "by_horizon": {
                f"{int(horizon)}d": {
                    "sample_day_count": int(
                        len(sorted(candidate_lane_sample_pool_by_horizon[int(horizon)])[-DEFAULT_CANDIDATE_LANE_SAMPLE_POOL_DAYS:])
                    ),
                    "by_date": {
                        day: {
                            "as_of_date": str(day),
                            "by_trader": candidate_lane_sample_pool_by_horizon[int(horizon)][day],
                        }
                        for day in sorted(candidate_lane_sample_pool_by_horizon[int(horizon)])[
                            -DEFAULT_CANDIDATE_LANE_SAMPLE_POOL_DAYS:
                        ]
                    },
                }
                for horizon in horizons
            },
        },
        "interpretation": {
            "baseline_raw_score": "current formal selector scores from stock_selection_history",
            "candidate_open_interval_rank_score": "same-day monotonic rank transform; should not change ordering",
            "candidate_zscore_sigmoid_score": "same-day monotonic z-score sigmoid transform; should not change ordering",
            "candidate_rolling_zscore_sigmoid_score": "cross-day rolling z-score sigmoid based on prior snapshots only",
            "candidate_score_return_expected_score": (
                "readonly rolling score-return bucket expectation fitted only on prior snapshots "
                "after min_score_return_calibration_samples is reached"
            ),
            "formal_behavior_changed": False,
        },
    }


def _build_formal_score_change_review(score_return_calibration: dict[str, Any]) -> dict[str, Any]:
    status = str(score_return_calibration.get("status") or "not_requested")
    requested = status != "not_requested"
    return {
        "status": "ready_for_contract_and_shadow_design" if requested and status == "ready" else status,
        "diagnostics_only": True,
        "current_formal_score_policy": "selector_score_return_blend_v1",
        "current_formal_score_signoff_state": "blend_v1_signed_off",
        "formal_score_change_allowed_now": False,
        "formal_score_change_allowed_now_scope": "further_replacement_beyond_blend_v1",
        "further_score_replacement_allowed": False,
        "recommended_formal_candidate": (
            "selector_score_return_calibrated_v1" if requested and status == "ready" else None
        ),
        "recommended_next_action": "monitor_selector_score_return_blend_v1_only",
        "candidate_source_metric": "rolling_score_return_expected_score",
        "rejected_formal_candidates": [
            "open_interval_rank_score",
            "zscore_sigmoid_score",
            "rolling_zscore_sigmoid_score",
        ],
        "primary_review_horizons": [5, 10, 20],
        "one_day_horizon_policy": "diagnostic_noise_observation_not_standalone_gate",
        "minimum_history_samples": int(score_return_calibration.get("min_score_return_calibration_samples") or 2000),
        "required_before_formal_behavior": [
            "README_or_PROJECT_CONTRACTS_contract_synced",
            "selector_version_trace_added",
            "stock_selection_history_schema_compat_verified",
            "trading_plan_no_behavior_or_bounded_diff_verified",
            "formal_blend_fail_fast_verified",
        ],
        "forbidden_changes": [
            "selector_registry_write",
            "model_latest_history_manifest_write",
            "rl_reward_observation_action_space_training_label_change",
            "trading_policy_position_sizing_team_gate_behavior_change",
            "orders_or_positions_change",
            "scheduler_main_loop_change",
        ],
        "fallback_policy": (
            "complete_formal_snapshot_must_fail_fast_when_selector_score_return_blend_v1_is_unavailable;"
            "partial_snapshot_keeps_v2_float_aligned_with_partial_suffix"
        ),
    }


def _yyyymmdd_to_iso(day: str) -> str:
    normalized = _normalize_yyyymmdd(day)
    if len(normalized) != 8:
        return str(day or "")
    return f"{normalized[:4]}-{normalized[4:6]}-{normalized[6:8]}"


def _extract_plan_symbols(plan_path: Path) -> dict[str, Any]:
    payload = _try_read_json(plan_path)
    if not isinstance(payload, dict):
        return {
            "status": "missing_plan",
            "plan_path": plan_path.as_posix(),
            "signal_symbols": [],
            "order_symbols": [],
        }
    signals_obj = payload.get("signals")
    if not isinstance(signals_obj, list):
        trading_plan = _as_dict(payload.get("trading_plan"))
        signals_obj = _as_list(trading_plan.get("signals"))
    orders_obj = payload.get("orders")
    if not isinstance(orders_obj, list):
        trading_plan = _as_dict(payload.get("trading_plan"))
        orders_obj = _as_list(trading_plan.get("orders"))

    def _symbols(rows: list[Any]) -> list[str]:
        out: list[str] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or row.get("ts_code") or row.get("stock_code") or "").strip()
            if symbol:
                out.append(symbol)
        return list(dict.fromkeys(out))

    return {
        "status": "ready",
        "plan_path": plan_path.as_posix(),
        "signal_symbols": _symbols(list(signals_obj or [])),
        "order_symbols": _symbols(list(orders_obj or [])),
    }


def _build_trading_plan_candidate_diff_precheck(
    score_return_calibration: dict[str, Any],
    *,
    plan_root: Path,
) -> dict[str, Any]:
    lane = score_return_calibration.get("candidate_lane_preview")
    if not isinstance(lane, dict):
        return {
            "status": "not_requested",
            "diagnostics_only": True,
            "formal_behavior_change_allowed_now": False,
        }
    by_trader = _as_dict(lane.get("by_trader"))
    ready_lane_count = 0
    lanes_with_top10_diff = 0
    max_top10_order_mismatch_count = 0
    lanes_with_baseline_signal_outside_candidate_top10 = 0
    lanes_with_baseline_order_outside_candidate_top10 = 0
    by_trader_out: dict[str, Any] = {}
    for trader in TRADERS:
        trader_payload = _as_dict(by_trader.get(trader))
        trader_ready = 0
        trader_diff = 0
        trader_max_mismatch = 0
        trader_signal_outside = 0
        trader_order_outside = 0
        horizons_out: dict[str, Any] = {}
        for horizon_key, preview in sorted(trader_payload.items()):
            if not isinstance(preview, dict):
                continue
            ready = str(preview.get("status") or "") == "ready"
            mismatch = int(preview.get("top10_order_mismatch_count") or 0)
            as_of_date = _yyyymmdd_to_iso(str(preview.get("as_of_date") or ""))
            plan_symbols = _extract_plan_symbols(plan_root / as_of_date / f"trading_plan_{trader}.json") if as_of_date else {
                "status": "missing_as_of_date",
                "signal_symbols": [],
                "order_symbols": [],
            }
            candidate_top10 = {
                str(symbol)
                for symbol in list(preview.get("candidate_order_top_symbols") or [])
                if str(symbol).strip()
            }
            signal_symbols = [str(symbol) for symbol in list(plan_symbols.get("signal_symbols") or [])]
            order_symbols = [str(symbol) for symbol in list(plan_symbols.get("order_symbols") or [])]
            signal_outside = [symbol for symbol in signal_symbols if symbol not in candidate_top10]
            order_outside = [symbol for symbol in order_symbols if symbol not in candidate_top10]
            overlap_requires_bounded_diff = bool(signal_outside or order_outside)
            if ready:
                ready_lane_count += 1
                trader_ready += 1
                max_top10_order_mismatch_count = max(max_top10_order_mismatch_count, mismatch)
                trader_max_mismatch = max(trader_max_mismatch, mismatch)
                if mismatch > 0:
                    lanes_with_top10_diff += 1
                    trader_diff += 1
                if signal_outside:
                    lanes_with_baseline_signal_outside_candidate_top10 += 1
                    trader_signal_outside += 1
                if order_outside:
                    lanes_with_baseline_order_outside_candidate_top10 += 1
                    trader_order_outside += 1
            horizons_out[str(horizon_key)] = {
                "status": str(preview.get("status") or "missing"),
                "top10_order_mismatch_count": int(mismatch),
                "no_behavior_replacement_possible": bool(
                    ready and mismatch == 0 and not overlap_requires_bounded_diff
                ),
                "requires_bounded_behavior_diff": bool(
                    ready and (mismatch > 0 or overlap_requires_bounded_diff)
                ),
                "baseline_plan_overlap": {
                    "status": str(plan_symbols.get("status") or "missing_plan"),
                    "plan_path": str(plan_symbols.get("plan_path") or ""),
                    "signal_symbol_count": int(len(signal_symbols)),
                    "order_symbol_count": int(len(order_symbols)),
                    "signal_symbols_outside_candidate_top10": signal_outside,
                    "order_symbols_outside_candidate_top10": order_outside,
                    "candidate_top10_contains_all_baseline_signal_symbols": bool(not signal_outside),
                    "candidate_top10_contains_all_baseline_order_symbols": bool(not order_outside),
                },
            }
        by_trader_out[trader] = {
            "ready_lane_count": int(trader_ready),
            "lanes_with_top10_diff": int(trader_diff),
            "max_top10_order_mismatch_count": int(trader_max_mismatch),
            "lanes_with_baseline_signal_outside_candidate_top10": int(trader_signal_outside),
            "lanes_with_baseline_order_outside_candidate_top10": int(trader_order_outside),
            "by_horizon": horizons_out,
        }
    if ready_lane_count <= 0:
        status = "missing_candidate_lane_preview"
    elif (
        lanes_with_top10_diff > 0
        or lanes_with_baseline_signal_outside_candidate_top10 > 0
        or lanes_with_baseline_order_outside_candidate_top10 > 0
    ):
        status = "requires_bounded_behavior_diff_before_formal_score_change"
    else:
        status = "candidate_order_no_behavior_precheck_passed"
    overlap_gap_count = (
        lanes_with_baseline_signal_outside_candidate_top10 + lanes_with_baseline_order_outside_candidate_top10
    )
    return {
        "status": status,
        "diagnostics_only": True,
        "no_behavior_change": True,
        "formal_behavior_change_allowed_now": False,
        "formal_scores_replaced": False,
        "ready_lane_count": int(ready_lane_count),
        "lanes_with_top10_diff": int(lanes_with_top10_diff),
        "lanes_with_baseline_signal_outside_candidate_top10": int(
            lanes_with_baseline_signal_outside_candidate_top10
        ),
        "lanes_with_baseline_order_outside_candidate_top10": int(
            lanes_with_baseline_order_outside_candidate_top10
        ),
        "max_top10_order_mismatch_count": int(max_top10_order_mismatch_count),
        "no_behavior_replacement_possible": bool(
            ready_lane_count > 0 and lanes_with_top10_diff == 0 and overlap_gap_count == 0
        ),
        "requires_bounded_behavior_diff": bool(lanes_with_top10_diff > 0 or overlap_gap_count > 0),
        "protected_fields_evaluated": False,
        "baseline_plan_overlap_checked": True,
        "protected_fields_required_for_next_step": [
            "target_position",
            "action_hint",
            "projection",
            "seat_action_mode",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "rl_training_label",
        ],
        "next_action": "run_isolated_trading_plan_bounded_diff_before_any_formal_score_change",
        "by_trader": by_trader_out,
    }


def _resolve_for_guard(path: Path) -> Path:
    return path.expanduser().resolve(strict=False)


def _path_is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _reject_protected_candidate_output_root(output_root: Path) -> None:
    resolved_output = _resolve_for_guard(output_root)
    for protected_name, protected_root in PROTECTED_CANDIDATE_PLAN_OUTPUT_ROOTS:
        resolved_protected = _resolve_for_guard(protected_root)
        if (
            resolved_output == resolved_protected
            or _path_is_relative_to(resolved_output, resolved_protected)
            or _path_is_relative_to(resolved_protected, resolved_output)
        ):
            raise ValueError(
                "selector_score_return_candidate_plan_diff_output_root_points_to_formal_root:"
                f"protected_root={protected_name}:"
                f"output_root={output_root.as_posix()}"
            )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _find_snapshot_path(snapshot_root: Path, as_of_yyyymmdd: str) -> Path | None:
    normalized = _normalize_yyyymmdd(as_of_yyyymmdd)
    if len(normalized) != 8:
        return None
    names = [
        f"{normalized}_stock_selection_by_trader.json",
        f"{_yyyymmdd_to_iso(normalized)}_stock_selection_by_trader.json",
    ]
    for name in names:
        path = snapshot_root / name
        if path.exists():
            return path
    return None


def _candidate_plan_inputs(
    *,
    as_of_date: str,
    snapshot_path: Path,
    source: str = "selector_score_return_calibrated_v1_isolated_candidate_snapshot",
) -> dict[str, Any]:
    snapshot_path_s = snapshot_path.as_posix()
    base_candidate_pool = {
        "stock_selection_snapshot_paths": {
            "runtime_history": snapshot_path_s,
            "runtime_latest": snapshot_path_s,
        },
        "source": str(source),
        "formal_use_allowed": False,
    }
    out: dict[str, Any] = {
        "default": {
            "as_of_date": str(as_of_date),
            "trader_type": None,
            "candidate_pool": dict(base_candidate_pool),
        }
    }
    for trader in TRADERS:
        out[trader] = {
            "as_of_date": str(as_of_date),
            "trader_type": trader,
            "candidate_pool": dict(base_candidate_pool),
        }
    return out


def _readonly_account_config_from_accounting(
    *,
    accounting_root: Path,
    as_of_date: str,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    as_of_iso = _yyyymmdd_to_iso(_normalize_yyyymmdd(as_of_date))
    snapshot_candidates = [
        accounting_root / "account_snapshot_history" / f"{as_of_iso}_account_snapshot.json",
        accounting_root / "account_snapshot_last.json",
    ]
    snapshot_path: Path | None = None
    snapshot: dict[str, Any] | None = None
    for path in snapshot_candidates:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        if path.name == "account_snapshot_last.json" and str(payload.get("as_of_date") or "") != as_of_iso:
            continue
        snapshot_path = path
        snapshot = payload
        break
    if not isinstance(snapshot, dict) or snapshot_path is None:
        return None, {
            "status": "missing_account_snapshot",
            "accounting_root": accounting_root.as_posix(),
            "as_of_date": as_of_iso,
        }
    if str(snapshot.get("status") or "").lower() != "ok":
        return None, {
            "status": "invalid_account_snapshot_status",
            "account_snapshot_path": snapshot_path.as_posix(),
            "account_snapshot_status": str(snapshot.get("status") or ""),
            "as_of_date": as_of_iso,
        }

    positions = snapshot.get("positions") if isinstance(snapshot.get("positions"), dict) else {}
    total_value = _safe_float(snapshot.get("current_portfolio_value"))
    cash = _safe_float(snapshot.get("cash"))
    if total_value is None or total_value <= 0.0:
        return None, {
            "status": "invalid_account_total_value",
            "account_snapshot_path": snapshot_path.as_posix(),
            "as_of_date": as_of_iso,
            "current_portfolio_value": snapshot.get("current_portfolio_value"),
        }

    seat_ledger_candidates = [
        accounting_root / "seat_ledger_history" / f"{as_of_iso}_seat_ledger.json",
        accounting_root / "seat_ledger_last.json",
    ]
    seat_ledger_path: Path | None = None
    seat_ledger: dict[str, Any] | None = None
    for path in seat_ledger_candidates:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        if path.name == "seat_ledger_last.json" and str(payload.get("as_of_date") or "") != as_of_iso:
            continue
        seat_ledger_path = path
        seat_ledger = payload
        break

    account_config: dict[str, Any] = {
        "as_of_date": as_of_iso,
        "source": "readonly_ssot(runtime_data/accounting)",
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash or 0.0),
        "available_cash": float(cash or 0.0),
        "positions": _as_dict(positions),
        "risk_inputs": {
            "current_portfolio_value": float(snapshot.get("current_portfolio_value") or 0.0),
            "peak_portfolio_value": float(snapshot.get("peak_portfolio_value") or 0.0),
            "day_start_portfolio_value": float(snapshot.get("day_start_portfolio_value") or 0.0),
            "intraday_peak_portfolio_value": float(snapshot.get("intraday_peak_portfolio_value") or 0.0),
        },
    }
    seat_summary = seat_ledger.get("summary") if isinstance(seat_ledger, dict) else None
    if isinstance(seat_summary, dict):
        account_config["seat_ledger"] = {
            "path": seat_ledger_path.as_posix() if seat_ledger_path is not None else "",
            "summary": dict(seat_summary),
        }
        account_config["seat_ownership_summary"] = dict(seat_summary)

    return account_config, {
        "status": "ready",
        "source": "readonly_accounting_snapshot",
        "account_snapshot_path": snapshot_path.as_posix(),
        "seat_ledger_path": seat_ledger_path.as_posix() if seat_ledger_path is not None else "",
        "as_of_date": as_of_iso,
        "total_value": float(total_value),
        "cash": float(cash or 0.0),
        "position_count": int(len(_as_dict(positions))),
        "formal_accounting_write_allowed": False,
    }


def _topk_overlap_summary(
    *,
    baseline_symbols: list[str],
    candidate_symbols: list[str],
    k: int = 10,
) -> dict[str, Any]:
    baseline_top = [str(symbol) for symbol in list(baseline_symbols or [])[: int(k)]]
    candidate_top = [str(symbol) for symbol in list(candidate_symbols or [])[: int(k)]]
    baseline_set = set(baseline_top)
    candidate_set = set(candidate_top)
    union = baseline_set | candidate_set
    overlap = baseline_set & candidate_set
    order_mismatch_count = sum(
        1
        for idx, symbol in enumerate(baseline_top)
        if idx >= len(candidate_top) or str(candidate_top[idx]) != str(symbol)
    )
    return {
        "top_k": int(k),
        "baseline_top_symbols": baseline_top,
        "candidate_top_symbols": candidate_top,
        "overlap_count": int(len(overlap)),
        "jaccard": _round_or_none(float(len(overlap) / len(union)), 6) if union else None,
        "order_mismatch_count": int(order_mismatch_count),
        "membership_changed": bool(baseline_set != candidate_set),
        "order_changed": bool(order_mismatch_count > 0),
    }


def _score_shape_observation_summary(score_shapes: dict[str, Any]) -> dict[str, Any]:
    ready_shapes = [
        shape
        for trader in TRADERS
        for shape in [score_shapes.get(trader)]
        if isinstance(shape, dict)
    ]
    jaccards: list[float] = []
    for shape in ready_shapes:
        jaccard = _safe_float(shape.get("candidate_top10_jaccard_with_raw"))
        if jaccard is not None:
            jaccards.append(float(jaccard))
    order_mismatch_counts = [
        int(shape.get("candidate_top10_order_mismatch_count") or 0)
        for shape in ready_shapes
    ]
    return {
        "trader_count": int(len(ready_shapes)),
        "min_candidate_top10_jaccard_with_raw": _round_or_none(min(jaccards), 6) if jaccards else None,
        "avg_candidate_top10_jaccard_with_raw": (
            _round_or_none(float(sum(jaccards) / len(jaccards)), 6) if jaccards else None
        ),
        "max_candidate_top10_order_mismatch_count": (
            int(max(order_mismatch_counts)) if order_mismatch_counts else 0
        ),
        "lanes_with_candidate_top10_membership_changed": int(
            sum(1 for shape in ready_shapes if bool(shape.get("candidate_top10_membership_changed")))
        ),
        "lanes_with_candidate_top10_order_changed": int(
            sum(1 for count in order_mismatch_counts if int(count) > 0)
        ),
        "lanes_with_candidate_top10_all_tied": int(
            sum(1 for shape in ready_shapes if bool(shape.get("candidate_top10_all_tied")))
        ),
    }


def _build_candidate_snapshot_payload(
    *,
    source_snapshot: dict[str, Any],
    lane_by_trader: dict[str, Any],
    horizon_key: str,
    as_of_yyyymmdd: str,
    score_policy: str = "expected_score",
    raw_score_blend_weight: float = RAW_SCORE_BLEND_WEIGHT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    candidate_snapshot = json.loads(json.dumps(source_snapshot, ensure_ascii=False))
    by_trader = candidate_snapshot.get("stock_selection_by_trader")
    if not isinstance(by_trader, dict):
        return candidate_snapshot, {"status": "missing_stock_selection_by_trader", "updated_trader_count": 0}

    updated_traders: list[str] = []
    skipped: dict[str, str] = {}
    score_shape_by_trader: dict[str, Any] = {}
    fallback_raw_score_count = 0
    blend_weight = min(max(float(raw_score_blend_weight), 0.0), 1.0)
    for trader in TRADERS:
        trader_payload = by_trader.get(trader)
        if not isinstance(trader_payload, dict):
            skipped[trader] = "missing_trader_payload"
            continue
        preview = _as_dict(lane_by_trader.get(trader))
        horizon_preview = _as_dict(preview.get(horizon_key))
        if str(horizon_preview.get("status") or "") != "ready":
            skipped[trader] = str(horizon_preview.get("status") or "missing_candidate_lane")
            continue
        candidate_scores_obj = horizon_preview.get("candidate_scores_by_symbol")
        if not isinstance(candidate_scores_obj, dict) or not candidate_scores_obj:
            skipped[trader] = "missing_candidate_scores_by_symbol"
            continue
        symbols_obj = trader_payload.get("selected_symbols")
        scores_obj = trader_payload.get("scores")
        if not isinstance(symbols_obj, list) or not isinstance(scores_obj, list):
            skipped[trader] = "invalid_snapshot_scores_schema"
            continue

        rows: list[tuple[str, float]] = []
        candidate_score_values: list[float] = []
        for raw_symbol in symbols_obj:
            score_value = _safe_float(candidate_scores_obj.get(str(raw_symbol or "").strip()))
            if score_value is not None:
                candidate_score_values.append(float(score_value))
        candidate_min = min(candidate_score_values) if candidate_score_values else None
        candidate_max = max(candidate_score_values) if candidate_score_values else None
        total_symbols = int(len(symbols_obj))
        for idx, raw_symbol in enumerate(symbols_obj):
            symbol = str(raw_symbol or "").strip()
            if not symbol:
                continue
            score = _safe_float(candidate_scores_obj.get(symbol))
            raw_score = _safe_float(scores_obj[idx] if idx < len(scores_obj) else None)
            raw_rank_component = (
                float(total_symbols - idx) / float(total_symbols)
                if total_symbols > 0
                else 0.0
            )
            if score is None:
                score = raw_score
                fallback_raw_score_count += 1
            if score is None:
                score = 0.0
            if str(score_policy) == "expected_score_raw_rank_tiebreak":
                score = float(score) + (1e-6 * raw_rank_component)
            if str(score_policy) == "expected_score_raw_score_blend":
                raw_score = float(raw_score) if raw_score is not None else 0.0
                if (
                    candidate_min is None
                    or candidate_max is None
                    or abs(float(candidate_max) - float(candidate_min)) <= 1e-12
                ):
                    normalized_score = 0.5
                else:
                    normalized_score = (float(score) - float(candidate_min)) / (
                        float(candidate_max) - float(candidate_min)
                    )
                score = ((1.0 - blend_weight) * raw_score) + (blend_weight * normalized_score)
            rows.append((symbol, float(score)))
        rows.sort(key=lambda item: (float(item[1]), str(item[0])), reverse=True)
        candidate_symbols = [symbol for symbol, _score in rows]
        top10_overlap = _topk_overlap_summary(
            baseline_symbols=[str(symbol) for symbol in symbols_obj if str(symbol)],
            candidate_symbols=candidate_symbols,
            k=10,
        )
        rounded_scores = [round(float(score), 8) for _symbol, score in rows]
        top_score = rounded_scores[0] if rounded_scores else None
        top_score_tie_count = sum(1 for score in rounded_scores if score == top_score) if top_score is not None else 0
        top10_scores = rounded_scores[:10]
        score_shape_by_trader[trader] = {
            "symbol_count": int(len(rows)),
            "candidate_score_distinct_count": int(len(set(rounded_scores))),
            "candidate_top_score_tie_count": int(top_score_tie_count),
            "candidate_top10_distinct_score_count": int(len(set(top10_scores))),
            "candidate_top10_all_tied": bool(len(top10_scores) > 1 and len(set(top10_scores)) == 1),
            "top10_overlap": top10_overlap,
            "candidate_top10_jaccard_with_raw": top10_overlap.get("jaccard"),
            "candidate_top10_order_mismatch_count": int(top10_overlap.get("order_mismatch_count") or 0),
            "candidate_top10_membership_changed": bool(top10_overlap.get("membership_changed")),
            "candidate_tie_breaker": (
                "raw_rank_epsilon_then_symbol_desc"
                if str(score_policy) == "expected_score_raw_rank_tiebreak"
                else (
                    f"raw_score_{1.0 - blend_weight:.2f}_"
                    f"expected_score_rank_{blend_weight:.2f}"
                )
                if str(score_policy) == "expected_score_raw_score_blend"
                else "score_then_symbol_desc"
            ),
            "raw_score_blend_weight": (
                float(blend_weight) if str(score_policy) == "expected_score_raw_score_blend" else None
            ),
            "score_policy": str(score_policy),
        }
        trader_payload["selected_symbols"] = candidate_symbols
        trader_payload["scores"] = [float(score) for _symbol, score in rows]
        trader_payload["score_schema_version"] = "selector_score_return_calibrated_v1_candidate_shadow"
        trader_payload["score_candidate_lane"] = {
            "candidate_lane": "selector_score_return_calibrated_v1",
            "source_score": "rolling_score_return_expected_score",
            "horizon": str(horizon_key),
            "score_policy": str(score_policy),
            "raw_score_blend_weight": (
                float(blend_weight) if str(score_policy) == "expected_score_raw_score_blend" else None
            ),
            "formal_use_allowed": False,
        }
        updated_traders.append(trader)

    candidate_snapshot["candidate_snapshot_metadata"] = {
        "schema_version": "selector_score_return_candidate_snapshot_v1",
        "as_of_date": _yyyymmdd_to_iso(as_of_yyyymmdd),
        "horizon": str(horizon_key),
        "candidate_lane": "selector_score_return_calibrated_v1",
        "source_score": "rolling_score_return_expected_score",
        "score_policy": str(score_policy),
        "raw_score_blend_weight": (
            float(blend_weight) if str(score_policy) == "expected_score_raw_score_blend" else None
        ),
        "formal_use_allowed": False,
        "source": "build_selection_score_saturation_diagnostics",
    }
    return candidate_snapshot, {
        "status": "ready" if updated_traders else "no_candidate_trader_updated",
        "updated_trader_count": int(len(updated_traders)),
        "updated_traders": updated_traders,
        "skipped_traders": skipped,
        "score_shape_by_trader": score_shape_by_trader,
        "fallback_raw_score_count": int(fallback_raw_score_count),
    }


def _extract_symbol_rows(plan: dict[str, Any], field: str) -> list[dict[str, Any]]:
    rows = plan.get(field)
    if not isinstance(rows, list):
        trading_plan = _as_dict(plan.get("trading_plan"))
        rows = trading_plan.get(field)
    if not isinstance(rows, list):
        return []
    return [dict(row) for row in rows if isinstance(row, dict)]


def _rows_by_symbol(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = str(row.get("symbol") or row.get("ts_code") or row.get("stock_code") or "").strip()
        if symbol:
            out[symbol] = row
    return out


def _value_changed(left: object, right: object) -> bool:
    left_f = _safe_float(left)
    right_f = _safe_float(right)
    if left_f is not None or right_f is not None:
        return left_f is None or right_f is None or abs(float(left_f) - float(right_f)) > 1e-9
    return str(left or "") != str(right or "")


def _compare_symbol_rows(baseline_rows: list[dict[str, Any]], candidate_rows: list[dict[str, Any]]) -> dict[str, Any]:
    baseline = _rows_by_symbol(baseline_rows)
    candidate = _rows_by_symbol(candidate_rows)
    baseline_symbols = set(baseline)
    candidate_symbols = set(candidate)
    common = sorted(baseline_symbols & candidate_symbols)
    field_change_counts: dict[str, int] = {}
    for field in ("target_position", "final_target_position", "action_hint", "action", "seat_action_mode"):
        field_change_counts[field] = sum(
            1
            for symbol in common
            if _value_changed(baseline.get(symbol, {}).get(field), candidate.get(symbol, {}).get(field))
        )
    return {
        "baseline_count": int(len(baseline_symbols)),
        "candidate_count": int(len(candidate_symbols)),
        "added_symbols": sorted(candidate_symbols - baseline_symbols),
        "removed_symbols": sorted(baseline_symbols - candidate_symbols),
        "common_symbol_count": int(len(common)),
        "field_change_counts": field_change_counts,
        "has_diff": bool(
            baseline_symbols != candidate_symbols
            or any(int(count) > 0 for count in field_change_counts.values())
        ),
    }


def _compare_plan_files(*, baseline_path: Path, candidate_path: Path) -> dict[str, Any]:
    baseline = _try_read_json(baseline_path)
    candidate = _try_read_json(candidate_path)
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        return {
            "status": "missing_plan_for_diff",
            "baseline_path": baseline_path.as_posix(),
            "candidate_path": candidate_path.as_posix(),
            "baseline_exists": baseline_path.exists(),
            "candidate_exists": candidate_path.exists(),
            "has_diff": True,
        }
    signal_diff = _compare_symbol_rows(_extract_symbol_rows(baseline, "signals"), _extract_symbol_rows(candidate, "signals"))
    order_diff = _compare_symbol_rows(_extract_symbol_rows(baseline, "orders"), _extract_symbol_rows(candidate, "orders"))
    baseline_trading_plan = _as_dict(baseline.get("trading_plan"))
    candidate_trading_plan = _as_dict(candidate.get("trading_plan"))
    baseline_trader_diag = _as_dict(_as_dict(baseline.get("diagnostics")).get("trader"))
    candidate_trader_diag = _as_dict(_as_dict(candidate.get("diagnostics")).get("trader"))
    baseline_rl = _as_dict(baseline_trader_diag.get("rl_serving_summary"))
    candidate_rl = _as_dict(candidate_trader_diag.get("rl_serving_summary"))
    baseline_capital_context = {
        "live_total_capital_estimate": baseline_rl.get("live_total_capital_estimate"),
        "live_balance_cash": baseline_rl.get("live_balance_cash"),
        "deployable_cash": baseline_rl.get("deployable_cash"),
        "approved_buying_power": baseline_rl.get("approved_buying_power"),
    }
    candidate_capital_context = {
        "live_total_capital_estimate": candidate_rl.get("live_total_capital_estimate"),
        "live_balance_cash": candidate_rl.get("live_balance_cash"),
        "deployable_cash": candidate_rl.get("deployable_cash"),
        "approved_buying_power": candidate_rl.get("approved_buying_power"),
    }
    return {
        "status": "ready",
        "baseline_path": baseline_path.as_posix(),
        "candidate_path": candidate_path.as_posix(),
        "baseline_exists": True,
        "candidate_exists": True,
        "baseline_plan_status": str(baseline_trading_plan.get("status") or ""),
        "candidate_plan_status": str(candidate_trading_plan.get("status") or ""),
        "baseline_plan_reason": str(baseline_trading_plan.get("reason") or ""),
        "candidate_plan_reason": str(candidate_trading_plan.get("reason") or ""),
        "baseline_trader_reason": str(baseline_trader_diag.get("reason") or ""),
        "candidate_trader_reason": str(candidate_trader_diag.get("reason") or ""),
        "baseline_rl_action_counts": _as_dict(baseline_rl.get("action_counts")),
        "candidate_rl_action_counts": _as_dict(candidate_rl.get("action_counts")),
        "baseline_capital_context": baseline_capital_context,
        "candidate_capital_context": candidate_capital_context,
        "baseline_no_actionable_signals": bool(
            str(baseline_trader_diag.get("reason") or "") == "rl_serving_no_actionable_signals"
        ),
        "candidate_no_actionable_signals": bool(
            str(candidate_trader_diag.get("reason") or "") == "rl_serving_no_actionable_signals"
        ),
        "new_candidate_no_actionable_signals": bool(
            str(candidate_trader_diag.get("reason") or "") == "rl_serving_no_actionable_signals"
            and str(baseline_trader_diag.get("reason") or "") != "rl_serving_no_actionable_signals"
        ),
        "signals": signal_diff,
        "orders": order_diff,
        "has_diff": bool(signal_diff.get("has_diff") or order_diff.get("has_diff")),
    }


def _run_isolated_candidate_plan_diff(
    report: dict[str, Any],
    *,
    snapshot_root: Path,
    baseline_plan_root: Path,
    output_root: Path,
    horizon_days: int,
    score_policy: str = "expected_score",
    raw_score_blend_weight: float = RAW_SCORE_BLEND_WEIGHT,
    accounting_root: Path = DEFAULT_ACCOUNTING_ROOT,
    as_of_date: str | None = None,
    plan_generator: PlanGenerator | None = None,
) -> dict[str, Any]:
    _reject_protected_candidate_output_root(output_root)
    calibration = report.get("selector_score_return_calibration")
    lane = calibration.get("candidate_lane_preview") if isinstance(calibration, dict) else None
    if not isinstance(lane, dict) or str(lane.get("status") or "") != "ready":
        return {"status": "missing_candidate_lane_preview", "formal_use_allowed": False}
    horizon_key = f"{int(horizon_days)}d"
    as_of_yyyymmdd = _normalize_yyyymmdd(str(as_of_date or ""))
    sample_pool = _as_dict(calibration.get("candidate_lane_sample_pool")) if isinstance(calibration, dict) else {}
    by_trader: dict[str, Any]
    if as_of_yyyymmdd:
        horizon_pool = _as_dict(_as_dict(sample_pool.get("by_horizon")).get(horizon_key))
        by_date = _as_dict(horizon_pool.get("by_date"))
        day_payload = _as_dict(by_date.get(as_of_yyyymmdd))
        sample_by_trader = _as_dict(day_payload.get("by_trader"))
        if not isinstance(sample_by_trader, dict):
            return {
                "status": "missing_candidate_lane_sample_for_date",
                "as_of_date": _yyyymmdd_to_iso(as_of_yyyymmdd),
                "horizon": horizon_key,
                "formal_use_allowed": False,
            }
        by_trader = {
            trader: {horizon_key: sample_by_trader[trader]}
            for trader in TRADERS
            if isinstance(sample_by_trader.get(trader), dict)
        }
    else:
        by_trader = _as_dict(lane.get("by_trader"))
        as_of_values = []
        for trader in TRADERS:
            trader_payload = _as_dict(by_trader.get(trader))
            preview = _as_dict(trader_payload.get(horizon_key))
            if str(preview.get("status") or "") == "ready":
                as_of_values.append(str(preview.get("as_of_date") or ""))
        as_of_yyyymmdd = _normalize_yyyymmdd(as_of_values[-1] if as_of_values else "")
    if len(as_of_yyyymmdd) != 8:
        return {"status": "missing_candidate_as_of_date", "formal_use_allowed": False}
    source_snapshot_path = _find_snapshot_path(snapshot_root, as_of_yyyymmdd)
    if source_snapshot_path is None:
        return {
            "status": "missing_source_snapshot",
            "as_of_date": _yyyymmdd_to_iso(as_of_yyyymmdd),
            "formal_use_allowed": False,
        }
    source_snapshot = _try_read_json(source_snapshot_path)
    if not isinstance(source_snapshot, dict):
        return {
            "status": "invalid_source_snapshot",
            "source_snapshot_path": source_snapshot_path.as_posix(),
            "formal_use_allowed": False,
        }

    as_of_iso = _yyyymmdd_to_iso(as_of_yyyymmdd)
    score_policy_normalized = str(score_policy or "expected_score").strip()
    if score_policy_normalized not in {
        "expected_score",
        "expected_score_raw_rank_tiebreak",
        "expected_score_raw_score_blend",
    }:
        return {
            "status": "invalid_candidate_plan_score_policy",
            "score_policy": score_policy_normalized,
            "formal_use_allowed": False,
        }
    blend_weight = min(max(float(raw_score_blend_weight), 0.0), 1.0)
    score_policy_dir = score_policy_normalized
    if score_policy_normalized == "expected_score_raw_score_blend":
        score_policy_dir = f"{score_policy_normalized}_{int(round(blend_weight * 10000)):04d}bp"
    run_root = output_root / as_of_iso / f"selector_score_return_calibrated_v1_{horizon_key}_{score_policy_dir}"
    snapshot_out = run_root / "snapshots" / f"{as_of_iso}_stock_selection_by_trader.json"
    baseline_plan_out_dir = run_root / "baseline_plans" / as_of_iso
    plan_out_dir = run_root / "plans" / as_of_iso
    diff_out = run_root / "candidate_plan_bounded_diff.json"
    candidate_snapshot, snapshot_summary = _build_candidate_snapshot_payload(
        source_snapshot=source_snapshot,
        lane_by_trader=by_trader,
        horizon_key=horizon_key,
        as_of_yyyymmdd=as_of_yyyymmdd,
        score_policy=score_policy_normalized,
        raw_score_blend_weight=blend_weight,
    )
    if str(snapshot_summary.get("status") or "") != "ready":
        return {
            "status": str(snapshot_summary.get("status") or "candidate_snapshot_not_ready"),
            "formal_use_allowed": False,
            "snapshot_summary": snapshot_summary,
        }
    _write_json(snapshot_out, candidate_snapshot)

    if plan_generator is None:
        from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date

        plan_generator = generate_trading_plan_for_date
    account_config, account_context_summary = _readonly_account_config_from_accounting(
        accounting_root=accounting_root,
        as_of_date=as_of_iso,
    )
    baseline_plan_inputs = _candidate_plan_inputs(
        as_of_date=as_of_iso,
        snapshot_path=source_snapshot_path,
        source="selector_score_return_baseline_isolated_source_snapshot",
    )
    candidate_plan_inputs = _candidate_plan_inputs(
        as_of_date=as_of_iso,
        snapshot_path=snapshot_out,
        source="selector_score_return_calibrated_v1_isolated_candidate_snapshot",
    )
    baseline_plan_out_dir.mkdir(parents=True, exist_ok=True)
    plan_out_dir.mkdir(parents=True, exist_ok=True)
    plan_generator(
        as_of_date=as_of_iso,
        trader_types=None,
        account_config=account_config,
        output_dir=baseline_plan_out_dir.as_posix(),
        plan_inputs=baseline_plan_inputs,
        prefer_governed_output=False,
    )
    plan_generator(
        as_of_date=as_of_iso,
        trader_types=None,
        account_config=account_config,
        output_dir=plan_out_dir.as_posix(),
        plan_inputs=candidate_plan_inputs,
        prefer_governed_output=False,
    )
    for trader in TRADERS:
        plan_generator(
            as_of_date=as_of_iso,
            trader_types=[trader],
            account_config=account_config,
            output_dir=baseline_plan_out_dir.as_posix(),
            plan_inputs=baseline_plan_inputs,
            prefer_governed_output=False,
        )
        plan_generator(
            as_of_date=as_of_iso,
            trader_types=[trader],
            account_config=account_config,
            output_dir=plan_out_dir.as_posix(),
            plan_inputs=candidate_plan_inputs,
            prefer_governed_output=False,
        )

    by_plan: dict[str, Any] = {}
    diff_count = 0
    missing_count = 0
    no_actionable_count = 0
    new_no_actionable_count = 0
    for label in ["default", *TRADERS]:
        baseline_path = baseline_plan_out_dir / f"trading_plan_{label}.json"
        candidate_path = plan_out_dir / f"trading_plan_{label}.json"
        row = _compare_plan_files(baseline_path=baseline_path, candidate_path=candidate_path)
        row["historical_baseline_path"] = (baseline_plan_root / as_of_iso / f"trading_plan_{label}.json").as_posix()
        by_plan[label] = row
        if str(row.get("status") or "") != "ready":
            missing_count += 1
        if bool(row.get("has_diff")):
            diff_count += 1
        if bool(row.get("candidate_no_actionable_signals")):
            no_actionable_count += 1
        if bool(row.get("new_candidate_no_actionable_signals")):
            new_no_actionable_count += 1
    score_shapes = _as_dict(snapshot_summary.get("score_shape_by_trader"))
    score_shape_observation = _score_shape_observation_summary(score_shapes)
    lanes_with_top10_all_tied = int(score_shape_observation.get("lanes_with_candidate_top10_all_tied") or 0)
    weight_within_contract_bounds = (
        bool(RAW_SCORE_BLEND_CONTRACT_WEIGHT_MIN <= float(blend_weight) <= RAW_SCORE_BLEND_CONTRACT_WEIGHT_MAX)
        if score_policy_normalized == "expected_score_raw_score_blend"
        else None
    )
    root_cause_summary = {
        "candidate_score_collapse_detected": bool(lanes_with_top10_all_tied > 0),
        "lanes_with_candidate_top10_all_tied": int(lanes_with_top10_all_tied),
        "score_shape_observation": score_shape_observation,
        "candidate_no_actionable_signal_plan_count": int(no_actionable_count),
        "new_candidate_no_actionable_signal_plan_count": int(new_no_actionable_count),
        "account_context_status": str(account_context_summary.get("status") or "unknown"),
        "primary_hypothesis": (
            "rolling_score_return_expected_score_bucket_output_too_coarse_causes_large_ties_and_symbol_code_tie_breaking"
            if lanes_with_top10_all_tied > 0
            else "candidate_plan_diff_account_context_missing_or_invalid"
            if str(account_context_summary.get("status") or "") != "ready"
            else "candidate_plan_diff_requires_manual_review"
        ),
        "recommended_next_action": (
            "test_candidate_score_tie_break_or_blend_with_raw_rank_before_formal_score_change"
            if lanes_with_top10_all_tied > 0
            else "rerun_with_readonly_account_context_before_reviewing_candidate_score_policy"
            if str(account_context_summary.get("status") or "") != "ready"
            else "review_candidate_plan_diagnostics"
        ),
    }

    payload = {
        "schema_version": "selector_score_return_candidate_plan_bounded_diff_v1",
        "generated_at": _utc_now_iso(),
        "status": "ready",
        "candidate_lane": "selector_score_return_calibrated_v1",
        "source_score": "rolling_score_return_expected_score",
        "score_policy": score_policy_normalized,
        "raw_score_blend_weight": (
            float(blend_weight) if score_policy_normalized == "expected_score_raw_score_blend" else None
        ),
        "contract_weight_bounds": (
            {
                "min": float(RAW_SCORE_BLEND_CONTRACT_WEIGHT_MIN),
                "max": float(RAW_SCORE_BLEND_CONTRACT_WEIGHT_MAX),
            }
            if score_policy_normalized == "expected_score_raw_score_blend"
            else None
        ),
        "score_policy_weight_within_contract_bounds": weight_within_contract_bounds,
        "horizon": horizon_key,
        "as_of_date": as_of_iso,
        "formal_use_allowed": False,
        "formal_behavior_change_allowed_now": False,
        "writes_only_isolated_outputs": True,
        "source_snapshot_path": source_snapshot_path.as_posix(),
        "candidate_snapshot_path": snapshot_out.as_posix(),
        "baseline_plan_dir": baseline_plan_out_dir.as_posix(),
        "candidate_plan_dir": plan_out_dir.as_posix(),
        "historical_baseline_plan_root": baseline_plan_root.as_posix(),
        "baseline_compare_mode": "isolated_regenerated_baseline_vs_isolated_candidate",
        "account_context_summary": account_context_summary,
        "snapshot_summary": snapshot_summary,
        "score_shape_observation": score_shape_observation,
        "plan_diff_count": int(diff_count),
        "missing_plan_diff_count": int(missing_count),
        "candidate_no_actionable_signal_plan_count": int(no_actionable_count),
        "new_candidate_no_actionable_signal_plan_count": int(new_no_actionable_count),
        "requires_bounded_behavior_review": bool(diff_count > 0 or missing_count > 0),
        "root_cause_summary": root_cause_summary,
        "protected_fields_compared": [
            "signals.symbol",
            "signals.target_position",
            "signals.action_hint",
            "signals.seat_action_mode",
            "orders.symbol",
            "orders.target_position",
            "orders.action",
        ],
        "by_plan": by_plan,
    }
    _write_json(diff_out, payload)
    _write_json(output_root / "candidate_plan_bounded_diff_last.json", payload)
    return payload


def _run_isolated_candidate_plan_diff_samples(
    report: dict[str, Any],
    *,
    snapshot_root: Path,
    baseline_plan_root: Path,
    output_root: Path,
    horizon_days: int,
    sample_days: int,
    score_policy: str = "expected_score",
    raw_score_blend_weight: float = RAW_SCORE_BLEND_WEIGHT,
    accounting_root: Path = DEFAULT_ACCOUNTING_ROOT,
    plan_generator: PlanGenerator | None = None,
) -> dict[str, Any]:
    calibration = report.get("selector_score_return_calibration")
    sample_pool = calibration.get("candidate_lane_sample_pool") if isinstance(calibration, dict) else None
    horizon_key = f"{int(horizon_days)}d"
    horizon_pool = _as_dict(_as_dict(sample_pool).get("by_horizon")).get(horizon_key)
    horizon_pool = _as_dict(horizon_pool)
    by_date = _as_dict(horizon_pool.get("by_date"))
    ready_dates: list[str] = []
    if isinstance(by_date, dict):
        for day in sorted(by_date):
            day_payload = _as_dict(by_date.get(day))
            by_trader = _as_dict(day_payload.get("by_trader"))
            if all(isinstance(by_trader.get(trader), dict) for trader in TRADERS):
                ready_dates.append(str(day))
    selected_dates = ready_dates[-int(max(0, sample_days)) :]
    if not selected_dates:
        return {
            "status": "missing_candidate_lane_sample_dates",
            "horizon": horizon_key,
            "sample_days_requested": int(sample_days),
            "formal_use_allowed": False,
        }

    by_sample: dict[str, Any] = {}
    for day in selected_dates:
        sample_payload = _run_isolated_candidate_plan_diff(
            report,
            snapshot_root=snapshot_root,
            baseline_plan_root=baseline_plan_root,
            output_root=output_root,
            horizon_days=int(horizon_days),
            score_policy=score_policy,
            raw_score_blend_weight=float(raw_score_blend_weight),
            accounting_root=accounting_root,
            as_of_date=day,
            plan_generator=plan_generator,
        )
        by_sample[_yyyymmdd_to_iso(day)] = sample_payload

    ready_samples = [row for row in by_sample.values() if isinstance(row, dict) and str(row.get("status") or "") == "ready"]
    samples_with_diff = sum(1 for row in ready_samples if int(row.get("plan_diff_count") or 0) > 0)
    samples_with_missing = sum(1 for row in ready_samples if int(row.get("missing_plan_diff_count") or 0) > 0)
    samples_with_no_actionable = sum(
        1
        for row in ready_samples
        if int(row.get("candidate_no_actionable_signal_plan_count") or 0) > 0
    )
    samples_with_new_no_actionable = sum(
        1
        for row in ready_samples
        if int(row.get("new_candidate_no_actionable_signal_plan_count") or 0) > 0
    )
    score_shape_observations: list[dict[str, Any]] = []
    for row in ready_samples:
        score_shape_observation = _as_dict(row.get("score_shape_observation"))
        if score_shape_observation:
            score_shape_observations.append(score_shape_observation)
    min_jaccards: list[float] = []
    for obs in score_shape_observations:
        min_jaccard = _safe_float(obs.get("min_candidate_top10_jaccard_with_raw"))
        if min_jaccard is not None:
            min_jaccards.append(float(min_jaccard))
    samples_with_top10_membership_change = sum(
        1
        for obs in score_shape_observations
        if int(_safe_int(obs.get("lanes_with_candidate_top10_membership_changed")) or 0) > 0
    )
    samples_with_top10_order_change = sum(
        1
        for obs in score_shape_observations
        if int(_safe_int(obs.get("lanes_with_candidate_top10_order_changed")) or 0) > 0
    )
    samples_outside_contract_weight_bounds = sum(
        1
        for row in ready_samples
        if row.get("score_policy_weight_within_contract_bounds") is False
    )
    payload = {
        "schema_version": "selector_score_return_candidate_plan_bounded_diff_sample_v1",
        "generated_at": _utc_now_iso(),
        "status": "ready" if ready_samples else "no_ready_samples",
        "candidate_lane": "selector_score_return_calibrated_v1",
        "source_score": "rolling_score_return_expected_score",
        "score_policy": str(score_policy),
        "raw_score_blend_weight": (
            float(raw_score_blend_weight) if str(score_policy) == "expected_score_raw_score_blend" else None
        ),
        "horizon": horizon_key,
        "formal_use_allowed": False,
        "formal_behavior_change_allowed_now": False,
        "writes_only_isolated_outputs": True,
        "baseline_compare_mode": "isolated_regenerated_baseline_vs_isolated_candidate",
        "sample_days_requested": int(sample_days),
        "sample_day_count": int(len(selected_dates)),
        "ready_sample_count": int(len(ready_samples)),
        "samples_with_plan_diff_count": int(samples_with_diff),
        "samples_with_missing_plan_count": int(samples_with_missing),
        "samples_with_candidate_no_actionable_signal_count": int(samples_with_no_actionable),
        "samples_with_new_candidate_no_actionable_signal_count": int(samples_with_new_no_actionable),
        "score_shape_observation": {
            "min_candidate_top10_jaccard_with_raw": (
                _round_or_none(min(min_jaccards), 6) if min_jaccards else None
            ),
            "samples_with_candidate_top10_membership_change": int(samples_with_top10_membership_change),
            "samples_with_candidate_top10_order_change": int(samples_with_top10_order_change),
        },
        "samples_outside_contract_weight_bounds_count": int(samples_outside_contract_weight_bounds),
        "requires_bounded_behavior_review": bool(
            samples_with_diff > 0
            or samples_with_missing > 0
            or samples_with_new_no_actionable > 0
            or samples_outside_contract_weight_bounds > 0
        ),
        "sample_dates": [_yyyymmdd_to_iso(day) for day in selected_dates],
        "by_sample": by_sample,
    }
    _write_json(output_root / "candidate_plan_bounded_diff_sample_last.json", payload)
    return payload


def _empty_plan_stats() -> dict[str, Any]:
    return {
        "plan_count": 0,
        "signal_count": 0,
        "new_buy_count": 0,
        "held_other_count": 0,
        "reduce_sell_count": 0,
        "effective_present_count": 0,
        "effective_ge_1_count": 0,
        "effective_ge_099_count": 0,
        "confidence_ge_1_count": 0,
        "policy_entry_ge_1_count": 0,
        "effective_values": [],
        "new_buy_effective_values": [],
        "micro_turnover_pair_count": 0,
        "micro_turnover_pair_missing_score_count": 0,
        "micro_turnover_gap_values": [],
        "micro_turnover_gap_le_001_count": 0,
        "micro_turnover_gap_le_005_count": 0,
        "micro_turnover_gap_negative_count": 0,
        "micro_turnover_near_full_score_pair_count": 0,
        "micro_turnover_samples": [],
    }


def _signal_rows(plan_payload: dict[str, Any]) -> list[dict[str, Any]]:
    signals = plan_payload.get("signals")
    if isinstance(signals, list):
        return [dict(row) for row in signals if isinstance(row, dict)]
    if isinstance(signals, dict):
        return [dict(row) for row in signals.values() if isinstance(row, dict)]
    return []


def _is_reduce_or_sell_row(row: dict[str, Any]) -> bool:
    action = str(row.get("signal_action") or row.get("action_hint") or "").strip().lower()
    mode = str(row.get("seat_action_mode") or "").strip().lower()
    target = _safe_float(row.get("target_position"))
    delta = _safe_float(row.get("delta_target_position"))
    has_position = bool(row.get("has_position"))
    return bool(
        action in {"sell", "reduce"}
        or mode in {"held_reduce", "held_exit"}
        or (has_position and target is not None and float(target) <= 0.0 and delta is not None and float(delta) < 0.0)
    )


def _is_new_buy_row(row: dict[str, Any]) -> bool:
    action = str(row.get("signal_action") or row.get("action_hint") or "").strip().lower()
    mode = str(row.get("seat_action_mode") or "").strip().lower()
    target = _safe_float(row.get("target_position"))
    delta = _safe_float(row.get("delta_target_position"))
    has_position = bool(row.get("has_position"))
    return bool(
        not has_position
        and (
            action == "buy"
            or mode == "active_buy"
            or (target is not None and float(target) > 0.0)
            or (delta is not None and float(delta) > 0.0)
        )
    )


def _collect_rows_into_stats(stats: dict[str, Any], rows: list[dict[str, Any]], *, source_id: str = "") -> None:
    stats["signal_count"] += len(rows)
    new_buy_rows: list[dict[str, Any]] = []
    reduce_sell_rows: list[dict[str, Any]] = []
    for row in rows:
        has_position = bool(row.get("has_position"))
        if _is_reduce_or_sell_row(row):
            stats["reduce_sell_count"] += 1
            reduce_sell_rows.append(row)
        elif _is_new_buy_row(row):
            stats["new_buy_count"] += 1
            new_buy_rows.append(row)
        elif has_position:
            stats["held_other_count"] += 1

        effective = _safe_float(row.get("effective_selection_score"))
        if effective is not None:
            stats["effective_present_count"] += 1
            stats["effective_values"].append(float(effective))
            stats["effective_ge_1_count"] += int(effective >= 1.0 - 1e-12)
            stats["effective_ge_099_count"] += int(effective >= 0.99)
            if _is_new_buy_row(row):
                stats["new_buy_effective_values"].append(float(effective))
        confidence = _safe_float(row.get("confidence"))
        if confidence is not None:
            stats["confidence_ge_1_count"] += int(confidence >= 1.0 - 1e-12)
        policy_entry = _safe_float(row.get("policy_entry_score"))
        if policy_entry is not None:
            stats["policy_entry_ge_1_count"] += int(policy_entry >= 1.0 - 1e-12)
    _collect_plan_micro_turnover_pairs(
        stats,
        new_buy_rows=new_buy_rows,
        reduce_sell_rows=reduce_sell_rows,
        source_id=source_id,
    )


def _collect_plan_signal_diagnostics(plan_root: Path, *, max_plan_days: int) -> dict[str, Any]:
    day_dirs = [path for path in sorted(plan_root.glob("20*")) if path.is_dir()]
    if max_plan_days > 0:
        day_dirs = day_dirs[-int(max_plan_days) :]
    by_trader = {trader: _empty_plan_stats() for trader in TRADERS}
    file_count = 0
    for day_dir in day_dirs:
        for trader in TRADERS:
            path = day_dir / f"trading_plan_{trader}.json"
            payload = _try_read_json(path)
            if not isinstance(payload, dict):
                continue
            file_count += 1
            rows = _signal_rows(payload)
            stats = by_trader[trader]
            stats["plan_count"] += 1
            _collect_rows_into_stats(stats, rows, source_id=day_dir.name)

    return {
        "plan_day_count_considered": len(day_dirs),
        "file_count_considered": file_count,
        "by_trader": {trader: _summarize_plan_stats(stats) for trader, stats in by_trader.items()},
    }


def _discover_reset_plan_roots(reset_archive_root: Path) -> list[Path]:
    if not reset_archive_root.exists():
        return []
    return sorted(path for path in reset_archive_root.glob("*/reports__trader_plans") if path.is_dir())


def _iter_plan_files(
    *,
    root: Path,
    plan_name: str,
    recursive: bool,
) -> list[Path]:
    if recursive:
        return sorted(path for path in root.rglob(f"trading_plan_{plan_name}.json") if path.is_file())
    return sorted(path for path in root.glob(f"20*/trading_plan_{plan_name}.json") if path.is_file())


def _collect_plan_file_diagnostics(
    paths: list[Path],
    *,
    max_files: int,
    evaluate_forward_returns: bool,
    stock_daily_symbol_root: Path,
    forward_horizon_days: int,
    cost_floor: float,
) -> dict[str, Any]:
    selected_paths = list(paths)
    if max_files > 0:
        selected_paths = selected_paths[-int(max_files) :]
    stats = _empty_plan_stats()
    source_roots: set[str] = set()
    for path in selected_paths:
        payload = _try_read_json(path)
        if not isinstance(payload, dict):
            continue
        stats["plan_count"] += 1
        source_roots.add(path.parent.parent.as_posix())
        _collect_rows_into_stats(stats, _signal_rows(payload), source_id=path.parent.name)
    summary = _summarize_plan_stats(stats)
    if evaluate_forward_returns:
        summary["micro_turnover"]["forward_return"] = _evaluate_micro_turnover_forward_returns(
            samples=list(stats.get("micro_turnover_samples") or []),
            stock_daily_symbol_root=stock_daily_symbol_root,
            horizon_days=int(forward_horizon_days),
            cost_floor=float(cost_floor),
        )
    return {
        "plan_file_count_considered": len(selected_paths),
        "plan_count": int(stats.get("plan_count") or 0),
        "source_root_count": int(len(source_roots)),
        "source_roots_sample": sorted(source_roots)[:10],
        "summary": summary,
    }


def _collect_default_plan_diagnostics(
    *,
    plan_root: Path,
    extra_plan_roots: list[Path],
    include_reset_archives: bool,
    recursive_extra_roots: bool,
    max_plan_days: int,
    evaluate_forward_returns: bool,
    stock_daily_symbol_root: Path,
    forward_horizon_days: int,
    cost_floor: float,
) -> dict[str, Any]:
    official_paths = _iter_plan_files(root=plan_root, plan_name="default", recursive=False)
    reset_roots = _discover_reset_plan_roots(DEFAULT_RESET_ARCHIVE_ROOT) if include_reset_archives else []
    reset_paths: list[Path] = []
    for root in reset_roots:
        reset_paths.extend(_iter_plan_files(root=root, plan_name="default", recursive=False))
    extra_paths: list[Path] = []
    for root in extra_plan_roots:
        extra_paths.extend(_iter_plan_files(root=root, plan_name="default", recursive=recursive_extra_roots))
    combined_paths = sorted(dict.fromkeys([*official_paths, *reset_paths, *extra_paths]))
    return {
        "official": _collect_plan_file_diagnostics(
            official_paths,
            max_files=max_plan_days,
            evaluate_forward_returns=evaluate_forward_returns,
            stock_daily_symbol_root=stock_daily_symbol_root,
            forward_horizon_days=forward_horizon_days,
            cost_floor=cost_floor,
        ),
        "reset_archive": _collect_plan_file_diagnostics(
            reset_paths,
            max_files=max_plan_days,
            evaluate_forward_returns=evaluate_forward_returns,
            stock_daily_symbol_root=stock_daily_symbol_root,
            forward_horizon_days=forward_horizon_days,
            cost_floor=cost_floor,
        ),
        "extra": _collect_plan_file_diagnostics(
            extra_paths,
            max_files=max_plan_days,
            evaluate_forward_returns=evaluate_forward_returns,
            stock_daily_symbol_root=stock_daily_symbol_root,
            forward_horizon_days=forward_horizon_days,
            cost_floor=cost_floor,
        ),
        "combined": _collect_plan_file_diagnostics(
            combined_paths,
            max_files=max_plan_days if max_plan_days > 0 else 0,
            evaluate_forward_returns=evaluate_forward_returns,
            stock_daily_symbol_root=stock_daily_symbol_root,
            forward_horizon_days=forward_horizon_days,
            cost_floor=cost_floor,
        ),
        "inputs": {
            "include_reset_archives": bool(include_reset_archives),
            "recursive_extra_roots": bool(recursive_extra_roots),
            "extra_plan_roots": [path.as_posix() for path in extra_plan_roots],
            "evaluate_forward_returns": bool(evaluate_forward_returns),
            "stock_daily_symbol_root": stock_daily_symbol_root.as_posix(),
            "market_env_daily_facts_pointer": DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER.as_posix(),
            "forward_horizon_days": int(forward_horizon_days),
            "cost_floor": float(cost_floor),
        },
    }


def _build_readiness(default_plan_diagnostics: dict[str, Any]) -> dict[str, Any]:
    combined = _as_dict(default_plan_diagnostics.get("combined"))
    summary = _as_dict(combined.get("summary"))
    micro = _as_dict(summary.get("micro_turnover"))
    pair_count = _safe_int(micro.get("pair_count")) or 0
    gap_le_001_rate = _safe_float(micro.get("gap_le_001_rate"))
    gap_le_005_rate = _safe_float(micro.get("gap_le_005_rate"))
    forward = _as_dict(micro.get("forward_return"))
    forward_status = str(forward.get("status") or "")
    forward_median = _safe_float(forward.get("buy_minus_held_return_median"))
    cost_covered_rate = _safe_float(forward.get("cost_covered_rate"))
    status, reason = _resolve_hysteresis_readiness_status(
        pair_count=pair_count,
        gap_le_001_rate=gap_le_001_rate,
        gap_le_005_rate=gap_le_005_rate,
        forward_status=forward_status,
        forward_median=forward_median,
        cost_covered_rate=cost_covered_rate,
    )
    return {
        "trading_policy_hysteresis_review": status,
        "reason": reason,
        "default_team_micro_turnover_pair_count": pair_count,
        "default_team_gap_le_001_rate": _round_or_none(gap_le_001_rate, 4),
        "default_team_gap_le_005_rate": _round_or_none(gap_le_005_rate, 4),
        "default_team_forward_return_status": forward_status or "not_requested",
        "default_team_buy_minus_held_return_median": _round_or_none(forward_median, 6),
        "default_team_cost_covered_rate": _round_or_none(cost_covered_rate, 4),
        "formal_behavior_change_allowed": False,
        "next_action": _readiness_next_action(status),
    }


def _resolve_hysteresis_readiness_status(
    *,
    pair_count: int,
    gap_le_001_rate: float | None,
    gap_le_005_rate: float | None,
    forward_status: str,
    forward_median: float | None,
    cost_covered_rate: float | None,
) -> tuple[str, str]:
    if pair_count <= 0:
        return (
            "not_ready_no_switch_pair_evidence",
            "default_team_plan_history_has_no_paired_new_buy_and_reduce_sell_samples",
        )
    if forward_status == "ready" and ((forward_median or 0.0) < 0.0 or (cost_covered_rate or 0.0) < 0.5):
        return (
            "ready_for_readonly_hysteresis_shadow_design",
            "paired_samples_exist_and_forward_return_cost_coverage_is_weak",
        )
    if (gap_le_001_rate or 0.0) > 0.0 or (gap_le_005_rate or 0.0) >= 0.25:
        return (
            "ready_for_readonly_hysteresis_review",
            "paired_samples_exist_and_small_score_gap_rate_is_nonzero",
        )
    return (
        "not_ready_no_small_gap_switch_evidence",
        "paired_samples_exist_but_small_score_gap_evidence_is_weak",
    )


def _readiness_next_action(status: str) -> str:
    if status == "ready_for_readonly_hysteresis_shadow_design":
        return "design_hysteresis_shadow_no_behavior_change"
    if status == "ready_for_readonly_hysteresis_review":
        return "review_cost_coverage_with_order_and_forward_return_evidence"
    return "keep_monitoring_and_do_not_change_trading_policy"


def _summarize_plan_stats(stats: dict[str, Any]) -> dict[str, Any]:
    effective_values = [float(v) for v in stats.get("effective_values") or []]
    new_buy_effective_values = [float(v) for v in stats.get("new_buy_effective_values") or []]
    effective_present = int(stats.get("effective_present_count") or 0)
    return {
        "plan_count": int(stats.get("plan_count") or 0),
        "signal_count": int(stats.get("signal_count") or 0),
        "new_buy_count": int(stats.get("new_buy_count") or 0),
        "held_other_count": int(stats.get("held_other_count") or 0),
        "reduce_sell_count": int(stats.get("reduce_sell_count") or 0),
        "effective_present_count": effective_present,
        "effective_ge_1_rate": _round_or_none(_rate(int(stats.get("effective_ge_1_count") or 0), effective_present), 4),
        "effective_ge_099_rate": _round_or_none(
            _rate(int(stats.get("effective_ge_099_count") or 0), effective_present),
            4,
        ),
        "effective_median": _round_or_none(_median(effective_values), 6),
        "effective_max": _round_or_none(max(effective_values), 6) if effective_values else None,
        "new_buy_effective_median": _round_or_none(_median(new_buy_effective_values), 6),
        "new_buy_effective_ge_099_count": sum(1 for value in new_buy_effective_values if value >= 0.99),
        "confidence_ge_1_count": int(stats.get("confidence_ge_1_count") or 0),
        "policy_entry_ge_1_count": int(stats.get("policy_entry_ge_1_count") or 0),
        "micro_turnover": _summarize_micro_turnover_stats(stats),
    }


def _summarize_micro_turnover_stats(stats: dict[str, Any]) -> dict[str, Any]:
    micro_gaps = [float(v) for v in stats.get("micro_turnover_gap_values") or []]
    micro_pair_count = int(stats.get("micro_turnover_pair_count") or 0)
    return {
        "pair_count": micro_pair_count,
        "missing_score_pair_count": int(stats.get("micro_turnover_pair_missing_score_count") or 0),
        "gap_median": _round_or_none(_median(micro_gaps), 6),
        "gap_min": _round_or_none(min(micro_gaps), 6) if micro_gaps else None,
        "gap_le_001_rate": _round_or_none(
            _rate(int(stats.get("micro_turnover_gap_le_001_count") or 0), micro_pair_count),
            4,
        ),
        "gap_le_005_rate": _round_or_none(
            _rate(int(stats.get("micro_turnover_gap_le_005_count") or 0), micro_pair_count),
            4,
        ),
        "negative_gap_rate": _round_or_none(
            _rate(int(stats.get("micro_turnover_gap_negative_count") or 0), micro_pair_count),
            4,
        ),
        "near_full_score_pair_count": int(stats.get("micro_turnover_near_full_score_pair_count") or 0),
        "cost_coverage_status": "not_evaluated_in_this_readonly_signal_diagnostic",
        "cost_coverage_reason": "requires_order_fill_and_forward_return_evidence",
        "samples_preview": list(stats.get("micro_turnover_samples") or [])[:10],
    }


def _row_score(row: dict[str, Any]) -> float | None:
    for key in ("policy_entry_score", "effective_selection_score", "selection_score", "confidence", "signal_strength"):
        value = _safe_float(row.get(key))
        if value is not None:
            return float(value)
    return None


def _collect_plan_micro_turnover_pairs(
    stats: dict[str, Any],
    *,
    new_buy_rows: list[dict[str, Any]],
    reduce_sell_rows: list[dict[str, Any]],
    source_id: str = "",
) -> None:
    if not new_buy_rows or not reduce_sell_rows:
        return
    buy_scores = sorted(
        ((_row_score(row), str(row.get("symbol") or "")) for row in new_buy_rows),
        key=lambda item: (float(item[0] if item[0] is not None else -1.0), item[1]),
        reverse=True,
    )
    held_scores = sorted(
        ((_row_score(row), str(row.get("symbol") or "")) for row in reduce_sell_rows),
        key=lambda item: (float(item[0] if item[0] is not None else 2.0), item[1]),
    )
    pair_count = min(len(buy_scores), len(held_scores))
    for idx in range(pair_count):
        buy_score, buy_symbol = buy_scores[idx]
        held_score, held_symbol = held_scores[idx]
        stats["micro_turnover_pair_count"] += 1
        if buy_score is None or held_score is None:
            stats["micro_turnover_pair_missing_score_count"] += 1
            continue
        gap = float(buy_score) - float(held_score)
        stats["micro_turnover_gap_values"].append(float(gap))
        stats["micro_turnover_gap_le_001_count"] += int(abs(gap) <= SMALL_SCORE_DELTA)
        stats["micro_turnover_gap_le_005_count"] += int(abs(gap) <= MODERATE_SCORE_DELTA)
        stats["micro_turnover_gap_negative_count"] += int(gap < 0.0)
        stats["micro_turnover_near_full_score_pair_count"] += int(
            float(buy_score) >= 0.99 or float(held_score) >= 0.99
        )
        stats["micro_turnover_samples"].append(
            {
                "source_id": str(source_id),
                "buy_symbol": str(buy_symbol),
                "held_symbol": str(held_symbol),
                "buy_score": float(buy_score),
                "held_score": float(held_score),
                "score_gap": float(gap),
            }
        )


def _load_symbol_close_series(stock_daily_symbol_root: Path, symbol: str) -> list[tuple[str, float]]:
    path = stock_daily_symbol_root / f"{str(symbol)}_stock_daily.csv"
    if not path.exists():
        return []
    rows: list[tuple[str, float]] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                day = str(row.get("trade_date") or row.get("date") or "").strip().replace("-", "")
                close = _safe_float(row.get("close"))
                if len(day) == 8 and close is not None and float(close) > 0.0:
                    rows.append((day, float(close)))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    return sorted(dict(rows).items())


def _normalize_yyyymmdd(text: str) -> str:
    return str(text or "").strip().replace("-", "")[:8]


def _forward_return_from_series(series: list[tuple[str, float]], *, as_of_yyyymmdd: str, horizon_days: int) -> float | None:
    if not series:
        return None
    start_idx: int | None = None
    as_of = _normalize_yyyymmdd(as_of_yyyymmdd)
    for idx, (day, _close) in enumerate(series):
        if str(day) > as_of:
            start_idx = idx
            break
    if start_idx is None:
        return None
    end_idx = start_idx + int(max(1, horizon_days))
    if end_idx >= len(series):
        return None
    start_close = float(series[start_idx][1])
    end_close = float(series[end_idx][1])
    if start_close <= 0.0:
        return None
    return float(end_close / start_close - 1.0)


def _evaluate_micro_turnover_forward_returns(
    *,
    samples: list[dict[str, Any]],
    stock_daily_symbol_root: Path,
    horizon_days: int,
    cost_floor: float,
) -> dict[str, Any]:
    cache: dict[str, list[tuple[str, float]]] = {}
    excess_returns: list[float] = []
    evaluated_rows: list[dict[str, float]] = []
    covered_count = 0
    missing_count = 0
    for sample in samples:
        day = _normalize_yyyymmdd(str(sample.get("source_id") or ""))
        buy_symbol = str(sample.get("buy_symbol") or "").strip()
        held_symbol = str(sample.get("held_symbol") or "").strip()
        if len(day) != 8 or not buy_symbol or not held_symbol:
            missing_count += 1
            continue
        if buy_symbol not in cache:
            cache[buy_symbol] = _load_symbol_close_series(stock_daily_symbol_root, buy_symbol)
        if held_symbol not in cache:
            cache[held_symbol] = _load_symbol_close_series(stock_daily_symbol_root, held_symbol)
        buy_ret = _forward_return_from_series(cache.get(buy_symbol, []), as_of_yyyymmdd=day, horizon_days=horizon_days)
        held_ret = _forward_return_from_series(cache.get(held_symbol, []), as_of_yyyymmdd=day, horizon_days=horizon_days)
        if buy_ret is None or held_ret is None:
            missing_count += 1
            continue
        excess = float(buy_ret) - float(held_ret)
        excess_returns.append(excess)
        score_gap = _safe_float(sample.get("score_gap"))
        evaluated_rows.append(
            {
                "score_gap": float(score_gap if score_gap is not None else 0.0),
                "excess_return": float(excess),
            }
        )
        covered_count += int(excess > float(cost_floor))
    evaluated_count = len(excess_returns)
    return {
        "status": "ready" if evaluated_count > 0 else "missing_forward_return_samples",
        "horizon_days": int(horizon_days),
        "cost_floor": float(cost_floor),
        "evaluated_pair_count": int(evaluated_count),
        "missing_pair_count": int(missing_count),
        "buy_minus_held_return_median": _round_or_none(_median(excess_returns), 6),
        "buy_minus_held_return_mean": _round_or_none(float(sum(excess_returns) / evaluated_count), 6)
        if evaluated_count > 0
        else None,
        "cost_covered_rate": _round_or_none(_rate(covered_count, evaluated_count), 4),
        "hysteresis_shadow_candidates": _build_hysteresis_shadow_candidates(
            evaluated_rows=evaluated_rows,
            cost_floor=float(cost_floor),
        ),
        "readiness": (
            "cost_coverage_evidence_available"
            if evaluated_count > 0
            else "cost_coverage_evidence_missing"
        ),
    }


def _build_hysteresis_shadow_candidates(
    *,
    evaluated_rows: list[dict[str, float]],
    cost_floor: float,
) -> list[dict[str, Any]]:
    total = len(evaluated_rows)
    if total <= 0:
        return []
    bad_total = sum(1 for row in evaluated_rows if float(row.get("excess_return") or 0.0) <= float(cost_floor))
    good_total = int(total - bad_total)
    out: list[dict[str, Any]] = []
    for threshold in (0.01, 0.03, 0.05, 0.10):
        blocked = [row for row in evaluated_rows if float(row.get("score_gap") or 0.0) < float(threshold)]
        blocked_bad = sum(1 for row in blocked if float(row.get("excess_return") or 0.0) <= float(cost_floor))
        blocked_good = int(len(blocked) - blocked_bad)
        out.append(
            {
                "swap_delta_min": float(threshold),
                "blocked_pair_count": int(len(blocked)),
                "blocked_pair_rate": _round_or_none(_rate(len(blocked), total), 4),
                "blocked_bad_switch_count": int(blocked_bad),
                "blocked_good_switch_count": int(blocked_good),
                "bad_switch_capture_rate": _round_or_none(_rate(blocked_bad, bad_total), 4),
                "good_switch_block_rate": _round_or_none(_rate(blocked_good, good_total), 4),
                "formal_behavior_change_allowed": False,
            }
        )
    return out


def _build_report_inputs(
    *,
    snapshot_root: Path,
    plan_root: Path,
    extra_plan_roots: list[Path] | None,
    include_reset_archives: bool,
    recursive_extra_roots: bool,
    evaluate_forward_returns: bool,
    stock_daily_symbol_root: Path,
    forward_horizon_days: int,
    score_return_horizons: list[int] | None,
    min_score_return_calibration_samples: int,
    cost_floor: float,
    max_snapshots: int,
    max_plan_days: int,
) -> dict[str, Any]:
    return {
        "snapshot_root": snapshot_root.as_posix(),
        "plan_root": plan_root.as_posix(),
        "extra_plan_roots": [path.as_posix() for path in list(extra_plan_roots or [])],
        "include_reset_archives": bool(include_reset_archives),
        "recursive_extra_roots": bool(recursive_extra_roots),
        "evaluate_forward_returns": bool(evaluate_forward_returns),
        "stock_daily_symbol_root": stock_daily_symbol_root.as_posix(),
        "forward_horizon_days": int(forward_horizon_days),
        "score_return_horizons": [int(horizon) for horizon in list(score_return_horizons or [])],
        "min_score_return_calibration_samples": int(min_score_return_calibration_samples),
        "cost_floor": float(cost_floor),
        "max_snapshots": int(max_snapshots),
        "max_plan_days": int(max_plan_days),
    }


def _build_report_interpretation() -> dict[str, Any]:
    return {
        "raw_scores_read": "LGBM/style_fit final selector score from stock_selection snapshots",
        "effective_scores_read": "current rank_shift_v1 replayed for diagnostics only",
        "open_interval_shadow_read": "rank-only n/(n+1) shadow; diagnostics only; formal order and behavior unchanged",
        "micro_turnover_read": "same-plan buy vs reduce/sell score-gap approximation; cost coverage not evaluated here",
        "score_return_calibration_read": "readonly score to forward-return calibration; no selector registry or behavior change",
        "score_1_not_absolute_perfection": True,
        "formal_behavior_changed": False,
        "recommended_next_action": "monitor_selector_score_return_blend_v1_only",
    }


def _build_report_forbidden_reads() -> list[str]:
    return [
        "do_not_read_as_selector_adopt_evidence",
        "do_not_read_as_order_or_position_change",
        "do_not_read_as_rl_reward_observation_action_training_label_change",
    ]


def _build_report_payload(
    *,
    inputs: dict[str, Any],
    snapshot_diagnostics: dict[str, Any],
    plan_signal_diagnostics: dict[str, Any],
    default_plan_diagnostics: dict[str, Any],
    score_return_calibration: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "diagnostics_only": True,
        "no_behavior_change": True,
        "inputs": inputs,
        "snapshot_score_diagnostics": snapshot_diagnostics,
        "plan_signal_diagnostics": plan_signal_diagnostics,
        "default_plan_diagnostics": default_plan_diagnostics,
        "selector_score_return_calibration": score_return_calibration,
        "formal_score_change_review": _build_formal_score_change_review(score_return_calibration),
        "trading_plan_candidate_diff_precheck": _build_trading_plan_candidate_diff_precheck(
            score_return_calibration,
            plan_root=Path(str(inputs.get("plan_root") or "")),
        ),
        "readiness": _build_readiness(default_plan_diagnostics),
        "interpretation": _build_report_interpretation(),
        "forbidden_reads": _build_report_forbidden_reads(),
    }


def build_report(
    *,
    snapshot_root: Path,
    plan_root: Path,
    extra_plan_roots: list[Path] | None = None,
    include_reset_archives: bool = False,
    recursive_extra_roots: bool = False,
    evaluate_forward_returns: bool = False,
    stock_daily_symbol_root: Path = DEFAULT_STOCK_DAILY_SYMBOL_ROOT,
    forward_horizon_days: int = 5,
    score_return_horizons: list[int] | None = None,
    min_score_return_calibration_samples: int = 2000,
    cost_floor: float = 0.002,
    max_snapshots: int,
    max_plan_days: int,
) -> dict[str, Any]:
    snapshot_diagnostics = _collect_snapshot_diagnostics(snapshot_root, max_snapshots=max_snapshots)
    plan_signal_diagnostics = _collect_plan_signal_diagnostics(plan_root, max_plan_days=max_plan_days)
    default_plan_diagnostics = _collect_default_plan_diagnostics(
        plan_root=plan_root,
        extra_plan_roots=list(extra_plan_roots or []),
        include_reset_archives=bool(include_reset_archives),
        recursive_extra_roots=bool(recursive_extra_roots),
        max_plan_days=max_plan_days,
        evaluate_forward_returns=bool(evaluate_forward_returns),
        stock_daily_symbol_root=stock_daily_symbol_root,
        forward_horizon_days=int(forward_horizon_days),
        cost_floor=float(cost_floor),
    )
    score_return_calibration = (
        _collect_score_return_calibration_diagnostics(
            snapshot_root=snapshot_root,
            stock_daily_symbol_root=stock_daily_symbol_root,
            market_env_daily_facts_pointer=DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER,
            max_snapshots=max_snapshots,
            horizons=list(score_return_horizons or []),
            min_score_return_calibration_samples=int(min_score_return_calibration_samples),
        )
        if score_return_horizons
        else {"status": "not_requested"}
    )
    inputs = _build_report_inputs(
        snapshot_root=snapshot_root,
        plan_root=plan_root,
        extra_plan_roots=extra_plan_roots,
        include_reset_archives=include_reset_archives,
        recursive_extra_roots=recursive_extra_roots,
        evaluate_forward_returns=evaluate_forward_returns,
        stock_daily_symbol_root=stock_daily_symbol_root,
        forward_horizon_days=forward_horizon_days,
        score_return_horizons=score_return_horizons,
        min_score_return_calibration_samples=min_score_return_calibration_samples,
        cost_floor=cost_floor,
        max_snapshots=max_snapshots,
        max_plan_days=max_plan_days,
    )
    return _build_report_payload(
        inputs=inputs,
        snapshot_diagnostics=snapshot_diagnostics,
        plan_signal_diagnostics=plan_signal_diagnostics,
        default_plan_diagnostics=default_plan_diagnostics,
        score_return_calibration=score_return_calibration,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读诊断选股分数顶部饱和和 effective_scores 满分风险")
    parser.add_argument("--snapshot-root", default=str(DEFAULT_SNAPSHOT_ROOT), help="选股快照目录")
    parser.add_argument("--plan-root", default=str(DEFAULT_PLAN_ROOT), help="交易计划目录")
    parser.add_argument("--extra-plan-root", action="append", default=[], help="额外交易计划根目录，可重复传入")
    parser.add_argument("--include-reset-archives", action="store_true", help="读取 runtime_data/reset_archives/*/reports__trader_plans")
    parser.add_argument(
        "--recursive-extra-plan-roots",
        action="store_true",
        help="额外根目录使用递归查找 legacy/replay official historical 计划文件",
    )
    parser.add_argument("--evaluate-forward-returns", action="store_true", help="只读评估配对换手后买入相对卖出持有的未来收益")
    parser.add_argument("--evaluate-score-returns", action="store_true", help="只读评估 selector 分数与隔日/多日未来收益分层")
    parser.add_argument("--stock-daily-symbol-root", default=str(DEFAULT_STOCK_DAILY_SYMBOL_ROOT), help="stock_daily symbol CSV 根目录")
    parser.add_argument("--forward-horizon-days", type=int, default=5, help="forward return 交易日 horizon")
    parser.add_argument("--score-return-horizons", default="1,5,10,20", help="selector 分数标定 horizon，逗号分隔")
    parser.add_argument(
        "--min-score-return-calibration-samples",
        type=int,
        default=2000,
        help="滚动 score-return 校准输出前要求的历史候选样本数",
    )
    parser.add_argument("--cost-floor", type=float, default=0.002, help="只读成本覆盖门槛")
    parser.add_argument("--max-snapshots", type=int, default=80, help="最多读取最近 N 个选股快照；<=0 表示全量")
    parser.add_argument("--max-plan-days", type=int, default=60, help="最多读取最近 N 个计划日期；<=0 表示全量")
    parser.add_argument(
        "--write-isolated-candidate-plan-diff",
        action="store_true",
        help="显式生成 score-return 候选快照副本、隔离候选计划和 bounded diff；禁止写正式计划根",
    )
    parser.add_argument("--candidate-plan-horizon", type=int, default=5, help="隔离候选计划使用的 score-return horizon")
    parser.add_argument(
        "--candidate-plan-sample-days",
        type=int,
        default=1,
        help="隔离候选计划 diff 最近 N 个可用历史日期抽样；1 保持原单日行为",
    )
    parser.add_argument(
        "--candidate-plan-score-policy",
        default="expected_score",
        choices=[
            "expected_score",
            "expected_score_raw_rank_tiebreak",
            "expected_score_raw_score_blend",
        ],
        help=(
            "隔离候选计划分数写入策略；默认纯 expected_score，"
            "可显式测试 raw rank tie-break 或保守 raw score blend"
        ),
    )
    parser.add_argument(
        "--candidate-plan-raw-score-blend-weight",
        type=float,
        default=RAW_SCORE_BLEND_WEIGHT,
        help="raw_score_blend 中 score-return overlay 权重；仅在 expected_score_raw_score_blend 策略下生效",
    )
    parser.add_argument(
        "--candidate-plan-output-root",
        default=str(DEFAULT_CANDIDATE_PLAN_DIFF_OUTPUT_ROOT),
        help="隔离候选计划 diff 输出根目录",
    )
    parser.add_argument("--output", default="", help="可选输出 JSON 路径；默认只打印摘要，不写文件")
    parser.add_argument("--json", action="store_true", help="打印完整 JSON")
    return parser.parse_args(argv)


def _build_summary_lines(payload: dict[str, Any]) -> list[str]:
    lines = [
        f"build_selection_score_saturation_diagnostics {payload.get('status')}",
        "diagnostics_only true",
    ]
    snapshot = _as_dict(payload.get("snapshot_score_diagnostics"))
    plan = _as_dict(payload.get("plan_signal_diagnostics"))
    default_plan = _as_dict(payload.get("default_plan_diagnostics"))
    readiness = _as_dict(payload.get("readiness"))
    lines.append(f"snapshot_files_considered {snapshot.get('file_count_considered')}")
    lines.append(f"plan_files_considered {plan.get('file_count_considered')}")
    default_combined = _as_dict(default_plan.get("combined"))
    default_summary = _as_dict(default_combined.get("summary"))
    default_micro = _as_dict(default_summary.get("micro_turnover"))
    lines.append(
        "default_plan "
        f"files={default_combined.get('plan_file_count_considered')} "
        f"signals={default_summary.get('signal_count')} "
        f"new_buy={default_summary.get('new_buy_count')} "
        f"reduce_sell={default_summary.get('reduce_sell_count')} "
        f"micro_pairs={default_micro.get('pair_count')} "
        f"micro_gap_median={default_micro.get('gap_median')} "
        f"readiness={readiness.get('trading_policy_hysteresis_review')}"
    )
    forward = _as_dict(default_micro.get("forward_return"))
    if forward:
        lines.append(
            "default_plan_forward "
            f"status={forward.get('status')} "
            f"evaluated_pairs={forward.get('evaluated_pair_count')} "
            f"excess_median={forward.get('buy_minus_held_return_median')} "
            f"cost_covered_rate={forward.get('cost_covered_rate')}"
        )
    calibration = (
        payload.get("selector_score_return_calibration")
        if isinstance(payload.get("selector_score_return_calibration"), dict)
        else {}
    )
    if calibration and calibration.get("status") != "not_requested":
        lines.append(
            "selector_score_return_calibration "
            f"status={calibration.get('status')} "
            f"evaluated={calibration.get('evaluated_candidate_return_count')} "
            f"missing={calibration.get('missing_forward_return_count')}"
        )
    for trader in TRADERS:
        snap = _as_dict(_as_dict(snapshot.get("by_trader")).get(trader))
        sig = _as_dict(_as_dict(plan.get("by_trader")).get(trader))
        micro = _as_dict(sig.get("micro_turnover"))
        lines.append(
            "snapshot "
            f"{trader} "
            f"count={snap.get('snapshot_count')} "
            f"raw_top1_ge_1_rate={snap.get('raw_top1_ge_1_rate')} "
            f"top1_top2_gap_le_001_rate={snap.get('top1_top2_gap_le_001_rate')} "
            f"top10_min_gap_median={snap.get('top10_min_gap_median')} "
            f"effective_top1_ge_1_rate={snap.get('effective_top1_ge_1_rate')} "
            f"shadow_open_interval_top1_ge_1_rate={snap.get('shadow_open_interval_top1_ge_1_rate')} "
            f"shadow_order_mismatch_rate={snap.get('shadow_open_interval_order_mismatch_rate')}"
        )
        lines.append(
            "plan_signal "
            f"{trader} "
            f"signals={sig.get('signal_count')} "
            f"effective_ge_1_rate={sig.get('effective_ge_1_rate')} "
            f"effective_median={sig.get('effective_median')} "
            f"new_buy_effective_median={sig.get('new_buy_effective_median')} "
            f"micro_pairs={micro.get('pair_count')} "
            f"micro_gap_median={micro.get('gap_median')} "
            f"micro_gap_le_001_rate={micro.get('gap_le_001_rate')}"
        )
    lines.append("不改 selector registry、RL latest/history/manifest、订单、仓位或正式计划。")
    return lines


def _print_summary(payload: dict[str, Any]) -> None:
    for line in _build_summary_lines(payload):
        print(line)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_report(
        snapshot_root=Path(args.snapshot_root),
        plan_root=Path(args.plan_root),
        extra_plan_roots=[Path(raw) for raw in list(args.extra_plan_root or [])],
        include_reset_archives=bool(args.include_reset_archives),
        recursive_extra_roots=bool(args.recursive_extra_plan_roots),
        evaluate_forward_returns=bool(args.evaluate_forward_returns),
        stock_daily_symbol_root=Path(args.stock_daily_symbol_root),
        forward_horizon_days=int(args.forward_horizon_days),
        score_return_horizons=(
            _parse_horizons(str(args.score_return_horizons))
            if bool(args.evaluate_score_returns)
            else None
        ),
        min_score_return_calibration_samples=int(args.min_score_return_calibration_samples),
        cost_floor=float(args.cost_floor),
        max_snapshots=int(args.max_snapshots),
        max_plan_days=int(args.max_plan_days),
    )
    if bool(args.write_isolated_candidate_plan_diff):
        sample_days = int(args.candidate_plan_sample_days)
        if sample_days > 1:
            payload["isolated_candidate_plan_diff_samples"] = _run_isolated_candidate_plan_diff_samples(
                payload,
                snapshot_root=Path(args.snapshot_root),
                baseline_plan_root=Path(args.plan_root),
                output_root=Path(args.candidate_plan_output_root),
                horizon_days=int(args.candidate_plan_horizon),
                sample_days=sample_days,
                score_policy=str(args.candidate_plan_score_policy),
                raw_score_blend_weight=float(args.candidate_plan_raw_score_blend_weight),
            )
            by_sample = payload["isolated_candidate_plan_diff_samples"].get("by_sample")
            latest_sample = None
            if isinstance(by_sample, dict) and by_sample:
                latest_sample = by_sample[sorted(by_sample)[-1]]
            payload["isolated_candidate_plan_diff"] = (
                latest_sample
                if isinstance(latest_sample, dict)
                else {
                    "status": "not_available_from_samples",
                    "formal_use_allowed": False,
                }
            )
        else:
            payload["isolated_candidate_plan_diff"] = _run_isolated_candidate_plan_diff(
                payload,
                snapshot_root=Path(args.snapshot_root),
                baseline_plan_root=Path(args.plan_root),
                output_root=Path(args.candidate_plan_output_root),
                horizon_days=int(args.candidate_plan_horizon),
                score_policy=str(args.candidate_plan_score_policy),
                raw_score_blend_weight=float(args.candidate_plan_raw_score_blend_weight),
            )
    else:
        payload["isolated_candidate_plan_diff"] = {
            "status": "not_requested",
            "formal_use_allowed": False,
        }
    output = str(args.output or "").strip()
    if output:
        output_path = Path(output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        payload["output_path"] = output_path.as_posix()
    if bool(args.json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_summary(payload)
        if output:
            print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
