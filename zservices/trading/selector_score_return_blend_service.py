"""
文件路径：zservices/trading/selector_score_return_blend_service.py
文件名：selector_score_return_blend_service.py
文件职责：
- 提供 formal selector 的 score-return blend 共享实现；
- 供 scheduler 与隔离 research replay 使用同一校准、排序和 fail-fast 语义。
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

from share.utils.runtime_parse_utils import _TRADER_CANONICAL

JsonDict = dict[str, object]

SCORE_RETURN_BLEND_VERSION = "selector_score_return_blend_v1"
SCORE_RETURN_BLEND_SOURCE_SCORE = "rolling_score_return_expected_score"
SCORE_RETURN_BLEND_WEIGHT = 0.05
SCORE_RETURN_BLEND_HORIZON_DAYS = 5
SCORE_RETURN_BLEND_MIN_SAMPLES = 2000
SCORE_RETURN_BLEND_BUCKET_COUNT = 10
SCORE_RETURN_BLEND_FAIL_FAST_PREFIX = "score_return_blend_unavailable_for_complete_snapshot"


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _normalize_yyyymmdd(value: object) -> str:
    return str(value or "").strip().replace("-", "")[:8]


def _stock_daily_symbol_root() -> Path:
    return Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "symbol"


def _load_close_series(symbol: str, stock_daily_symbol_root: Path) -> list[tuple[str, float]]:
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
                if len(day) == 8 and close is not None and close > 0.0:
                    rows.append((day, float(close)))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    return sorted(dict(rows).items())


def _forward_return(
    series: list[tuple[str, float]],
    *,
    as_of_yyyymmdd: str,
    horizon_days: int,
    label_cutoff_yyyymmdd: str | None = None,
) -> float | None:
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
    if label_cutoff_yyyymmdd and str(series[end_idx][0]) > _normalize_yyyymmdd(label_cutoff_yyyymmdd):
        return None
    start_close = float(series[start_idx][1])
    end_close = float(series[end_idx][1])
    if start_close <= 0.0:
        return None
    return float(end_close / start_close - 1.0)


def _expected_bucket_map(
    rows: list[dict[str, float]],
    *,
    bucket_count: int = SCORE_RETURN_BLEND_BUCKET_COUNT,
) -> list[dict[str, float]]:
    valid = [
        row
        for row in rows
        if _safe_float(row.get("raw_score")) is not None
        and _safe_float(row.get("return")) is not None
    ]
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


def _expected_score(raw_score: float, bucket_map: list[dict[str, float]]) -> float | None:
    if not bucket_map:
        return None
    for bucket in bucket_map:
        if float(bucket["score_min"]) <= float(raw_score) <= float(bucket["score_max"]):
            return float(bucket["expected_return"])
    if raw_score > max(float(bucket["score_max"]) for bucket in bucket_map):
        return float(bucket_map[0]["expected_return"])
    return float(bucket_map[-1]["expected_return"])


def build_calibration_rows(
    *,
    snapshot_root: Path,
    stock_daily_symbol_root: Path,
    as_of_date: str,
    horizon_days: int = SCORE_RETURN_BLEND_HORIZON_DAYS,
) -> dict[str, list[dict[str, float]]]:
    """Build point-in-time calibration rows from snapshots strictly before as_of_date."""
    as_of_yyyymmdd = _normalize_yyyymmdd(as_of_date)
    out: dict[str, list[dict[str, float]]] = {trader: [] for trader in _TRADER_CANONICAL}
    close_cache: dict[str, list[tuple[str, float]]] = {}
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        snapshot_day = _normalize_yyyymmdd(path.name.split("_stock_selection_by_trader.json")[0])
        if len(snapshot_day) != 8 or snapshot_day >= as_of_yyyymmdd:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        by_trader = payload.get("stock_selection_by_trader") if isinstance(payload, dict) else {}
        if not isinstance(by_trader, Mapping):
            continue
        for trader in _TRADER_CANONICAL:
            trader_payload = by_trader.get(trader)
            if not isinstance(trader_payload, Mapping):
                continue
            symbols = trader_payload.get("selected_symbols")
            scores = trader_payload.get("scores")
            if not isinstance(symbols, list) or not isinstance(scores, list):
                continue
            for symbol_obj, score_obj in zip(symbols, scores, strict=False):
                symbol = str(symbol_obj or "").strip()
                raw_score = _safe_float(score_obj)
                if not symbol or raw_score is None:
                    continue
                if symbol not in close_cache:
                    close_cache[symbol] = _load_close_series(symbol, stock_daily_symbol_root)
                forward_return = _forward_return(
                    close_cache.get(symbol, []),
                    as_of_yyyymmdd=snapshot_day,
                    horizon_days=int(horizon_days),
                    label_cutoff_yyyymmdd=as_of_yyyymmdd,
                )
                if forward_return is not None:
                    out[str(trader)].append({"raw_score": float(raw_score), "return": float(forward_return)})
    return out


def apply_score_return_blend_to_by_trader(
    by_trader: JsonDict,
    *,
    calibration_snapshot_root: Path,
    as_of_date: str,
    requested_trader_types: list[str],
    update_latest: bool,
    latest_policy: Mapping[str, object] | None = None,
    stock_daily_symbol_root: Path | None = None,
    weight: float = SCORE_RETURN_BLEND_WEIGHT,
    min_samples: int = SCORE_RETURN_BLEND_MIN_SAMPLES,
    horizon_days: int = SCORE_RETURN_BLEND_HORIZON_DAYS,
) -> JsonDict:
    summary_by_trader: dict[str, JsonDict] = {}
    summary: JsonDict = {
        "version": SCORE_RETURN_BLEND_VERSION,
        "source_score": SCORE_RETURN_BLEND_SOURCE_SCORE,
        "weight": float(weight),
        "horizon_days": int(horizon_days),
        "min_samples": int(min_samples),
        "status": "skipped_partial_snapshot" if not update_latest else "skipped",
        "latest_policy": dict(latest_policy or {}),
        "by_trader": summary_by_trader,
    }
    if not update_latest:
        return summary

    calibration_rows = build_calibration_rows(
        snapshot_root=calibration_snapshot_root,
        stock_daily_symbol_root=stock_daily_symbol_root or _stock_daily_symbol_root(),
        as_of_date=str(as_of_date),
        horizon_days=int(horizon_days),
    )
    payload_by_trader = {
        str(trader).lower().strip(): (trader, payload)
        for trader, payload in list(by_trader.items())
        if str(trader).strip()
    }
    candidate_updates: dict[str, JsonDict] = {}
    for trader in _TRADER_CANONICAL:
        trader_key = str(trader).lower().strip()
        trader_item = payload_by_trader.get(trader_key)
        if trader_item is None:
            summary_by_trader[trader_key] = {"status": "skipped_missing_trader_payload"}
            continue
        original_key, payload = trader_item
        if not isinstance(payload, dict):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_payload"}
            continue
        symbols = [str(x) for x in (payload.get("selected_symbols") or []) if str(x)]
        scores_obj = payload.get("scores")
        if not symbols or not isinstance(scores_obj, list):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_payload"}
            continue
        raw_scores: list[float] = []
        for score_obj in scores_obj[: len(symbols)]:
            score = _safe_float(score_obj)
            if score is None:
                raw_scores = []
                break
            raw_scores.append(float(score))
        if len(raw_scores) != len(symbols):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_scores"}
            continue

        rows = calibration_rows.get(trader_key) or []
        if len(rows) < int(min_samples):
            summary_by_trader[trader_key] = {
                "status": "skipped_insufficient_calibration_samples",
                "sample_count": int(len(rows)),
            }
            continue
        bucket_map = _expected_bucket_map(rows)
        expected_by_symbol: dict[str, float] = {}
        for symbol, raw_score in zip(symbols, raw_scores, strict=True):
            expected = _expected_score(float(raw_score), bucket_map)
            if expected is not None:
                expected_by_symbol[str(symbol)] = float(expected)
        if not expected_by_symbol:
            summary_by_trader[trader_key] = {
                "status": "skipped_no_expected_scores",
                "sample_count": int(len(rows)),
            }
            continue
        expected_values = list(expected_by_symbol.values())
        exp_min = min(expected_values)
        exp_max = max(expected_values)
        blended_rows: list[tuple[str, float, float | None]] = []
        for symbol, raw_score in zip(symbols, raw_scores, strict=True):
            expected = expected_by_symbol.get(str(symbol))
            normalized_expected = (
                0.5
                if expected is None or abs(float(exp_max) - float(exp_min)) <= 1e-12
                else (float(expected) - float(exp_min)) / (float(exp_max) - float(exp_min))
            )
            blended = ((1.0 - float(weight)) * float(raw_score)) + (float(weight) * float(normalized_expected))
            blended_rows.append((str(symbol), float(blended), expected))
        blended_rows.sort(key=lambda item: (item[1], item[0]), reverse=True)
        new_symbols = [symbol for symbol, _blended, _expected in blended_rows]
        new_scores = [float(blended) for _symbol, blended, _expected in blended_rows]
        order_mismatch_count = sum(
            1 for idx, symbol in enumerate(symbols) if idx >= len(new_symbols) or str(new_symbols[idx]) != str(symbol)
        )
        diagnostics = _dict_or_empty(payload.get("diagnostics"))
        diagnostics["score_return_blend"] = {
            "status": "applied",
            "version": SCORE_RETURN_BLEND_VERSION,
            "source_score": SCORE_RETURN_BLEND_SOURCE_SCORE,
            "weight": float(weight),
            "horizon_days": int(horizon_days),
            "sample_count": int(len(rows)),
            "bucket_count": int(len(bucket_map)),
            "order_mismatch_count": int(order_mismatch_count),
            "calibrated_symbol_count": int(len(expected_by_symbol)),
            "formal_scores_replaced": True,
        }
        summary_by_trader[trader_key] = _dict_or_empty(diagnostics.get("score_return_blend"))
        candidate_updates[str(original_key)] = {
            "selected_symbols": new_symbols,
            "scores": new_scores,
            "diagnostics": diagnostics,
        }

    expected_traders = {str(trader).lower().strip() for trader in _TRADER_CANONICAL}
    applied_traders = {
        trader
        for trader, trader_summary in summary_by_trader.items()
        if trader_summary.get("status") == "applied"
    }
    if applied_traders != expected_traders:
        summary["status"] = "skipped_not_all_traders_applied"
        summary["applied_trader_count"] = int(len(applied_traders))
        summary["required_trader_count"] = int(len(expected_traders))
        trader_statuses = ",".join(
            f"{trader}:{summary_by_trader.get(trader, {}).get('status', 'missing')}"
            for trader in sorted(expected_traders)
        )
        raise RuntimeError(
            f"{SCORE_RETURN_BLEND_FAIL_FAST_PREFIX}:"
            f" applied={len(applied_traders)}/{len(expected_traders)}"
            f" trader_statuses={trader_statuses}"
        )

    for original_key, update in candidate_updates.items():
        payload = by_trader.get(original_key)
        if not isinstance(payload, dict):
            continue
        payload["selected_symbols"] = update["selected_symbols"]
        payload["scores"] = update["scores"]
        payload["score_schema_version"] = SCORE_RETURN_BLEND_VERSION
        payload["diagnostics"] = update["diagnostics"]

    summary["status"] = "applied"
    summary["applied_trader_count"] = int(len(applied_traders))
    summary["required_trader_count"] = int(len(expected_traders))
    return summary
