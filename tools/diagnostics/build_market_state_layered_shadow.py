#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_market_state_layered_shadow.py
文件名：build_market_state_layered_shadow.py
文件职责：生成 MarketStateLayeredShadow v0 的 P0 no-write 分层市场状态样例，只读复用现有 MarketEnv / breadth / SectorEnv facts。
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_INDEX_SYMBOLS = ["000300.SH", "000905.SH", "000001.SH", "000852.SH"]
DEFAULT_WINDOWS = [3, 7, 10, 20, 60, 120, 252]
SCORE_RESONANCE_EMA_SPANS = [3, 5, 7, 10, 20]
SCORE_RESONANCE_COMPOSITE_WEIGHTS = {
    "raw": 0.4,
    "ema_3d": 0.3,
    "ema_5d": 0.3,
}
FORMAL_TREND_SCORE_THRESHOLD = 0.15
FORBIDDEN_USES = [
    "formal_market_env_label",
    "market_env_training_target",
    "rl_observation",
    "rl_reward",
    "rl_action",
    "rl_label",
    "rl_serving",
    "trading_plan_generation",
    "orders",
    "positions",
    "team_gate",
    "selector_registry",
    "capital_behavior",
]


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"status": "missing", "path": str(path).replace("\\", "/")}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"status": "invalid_json", "path": str(path).replace("\\", "/"), "reason": str(exc)}


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_market_frames(pointer_path: Path, index_symbols: list[str]) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    pointer = _load_json(pointer_path)
    frames: dict[str, pd.DataFrame] = {}
    files = pointer.get("files_by_index_symbol") if isinstance(pointer.get("files_by_index_symbol"), dict) else {}
    diagnostics: dict[str, Any] = {
        "pointer_path": str(pointer_path).replace("\\", "/"),
        "pointer_status": pointer.get("status"),
        "model_version_id": pointer.get("model_version_id"),
        "model_feature_profile": pointer.get("model_feature_profile"),
        "model_feature_count": pointer.get("model_feature_count"),
        "as_of_date": pointer.get("as_of_date"),
        "symbols": {},
    }
    for symbol in index_symbols:
        item = files.get(symbol) if isinstance(files.get(symbol), dict) else {}
        csv_path = Path(str(item.get("path") or ""))
        if not csv_path.exists():
            diagnostics["symbols"][symbol] = {
                "status": "missing_csv",
                "path": str(csv_path).replace("\\", "/"),
            }
            continue
        frame = pd.read_csv(csv_path)
        if "trade_date" not in frame.columns:
            diagnostics["symbols"][symbol] = {"status": "missing_trade_date", "path": str(csv_path)}
            continue
        frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
        frame = frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)
        frames[symbol] = frame
        diagnostics["symbols"][symbol] = {
            "status": "ready",
            "path": str(csv_path).replace("\\", "/"),
            "row_count": int(len(frame)),
            "trade_date_min": str(frame["trade_date"].min().date()) if len(frame) else None,
            "trade_date_max": str(frame["trade_date"].max().date()) if len(frame) else None,
        }
    return frames, diagnostics


def _parse_distribution(row: pd.Series) -> dict[str, float]:
    raw = row.get("market_env_probability_distribution_json")
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return {str(k): float(v) for k, v in payload.items() if _safe_float(v) is not None}


def _window_slice(frame: pd.DataFrame, as_of: pd.Timestamp, window: int) -> pd.DataFrame:
    eligible = frame[frame["trade_date"] <= as_of]
    return eligible.tail(int(window))


def _label_from_return(ret: float | None, up: float, down: float) -> str:
    if ret is None:
        return "unknown"
    if ret >= up:
        return "upward"
    if ret <= down:
        return "downward"
    return "sideways"


def _trend_signal(*, rsi_delta: float | None, rally_delta: float | None, rsi_thr: float, rally_thr: float) -> float:
    votes: list[float] = []
    if rsi_delta is not None:
        if rsi_delta >= rsi_thr:
            votes.append(1.0)
        elif rsi_delta <= -rsi_thr:
            votes.append(-1.0)
        else:
            votes.append(0.0)
    if rally_delta is not None:
        if rally_delta >= rally_thr:
            votes.append(1.0)
        elif rally_delta <= -rally_thr:
            votes.append(-1.0)
        else:
            votes.append(0.0)
    return float(sum(votes) / max(len(votes), 1)) if votes else 0.0


def _direction_from_score(score: float) -> str:
    if score >= 0.35:
        return "upward"
    if score <= -0.35:
        return "downward"
    return "sideways"


def _formal_direction_from_raw_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= FORMAL_TREND_SCORE_THRESHOLD:
        return "upward"
    if score <= -FORMAL_TREND_SCORE_THRESHOLD:
        return "downward"
    return "sideways"


def _raw_trend_score(row: pd.Series) -> float | None:
    rsi = _safe_float(row.get("rsi"))
    macd = _safe_float(row.get("macd"))
    bollinger_position = _safe_float(row.get("bollinger_position"))
    volume_trend = _safe_float(row.get("volume_trend"))
    if rsi is None and macd is None and bollinger_position is None and volume_trend is None:
        return None
    components = [
        float(max(min(((rsi if rsi is not None else 50.0) - 50.0) / 25.0, 1.0), -1.0)),
        float(math.tanh((macd if macd is not None else 0.0) * 4.0)),
        float(math.tanh((bollinger_position if bollinger_position is not None else 0.0) * 4.0)),
        float(math.tanh((volume_trend if volume_trend is not None else 0.0) * 2.0)) * 0.5,
    ]
    return float(sum(components) / max(len(components), 1))


def _build_trend_resonance_shadow(window_rows: dict[str, Any]) -> dict[str, Any]:
    signal_specs = {
        "3": {"weight": 0.15, "rsi_thr": 3.0, "rally_thr": 0.01},
        "7": {"weight": 0.20, "rsi_thr": 3.0, "rally_thr": 0.01},
        "10": {"weight": 0.20, "rsi_thr": 5.0, "rally_thr": 0.015},
        "20": {"weight": 0.25, "rsi_thr": 5.0, "rally_thr": 0.02},
        "60": {"weight": 0.20, "rsi_thr": 8.0, "rally_thr": 0.03},
    }
    rows: dict[str, Any] = {}
    weighted_score = 0.0
    weight_sum = 0.0
    for window, spec in signal_specs.items():
        row = window_rows.get(window) if isinstance(window_rows.get(window), dict) else {}
        signal = _trend_signal(
            rsi_delta=_safe_float(row.get("rsi_delta")),
            rally_delta=_safe_float(row.get("rally_from_60d_low_delta")),
            rsi_thr=float(spec["rsi_thr"]),
            rally_thr=float(spec["rally_thr"]),
        )
        weight = float(spec["weight"])
        weighted_score += signal * weight
        weight_sum += weight
        rows[window] = {
            "signal": signal,
            "weight": weight,
            "rsi_delta": row.get("rsi_delta"),
            "rally_from_60d_low_delta": row.get("rally_from_60d_low_delta"),
        }
    score = float(weighted_score / max(weight_sum, 1e-9))
    return {
        "status": "shadow_only",
        "direction": _direction_from_score(score),
        "score": score,
        "component_signals": rows,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _build_score_resonance_for_symbol(
    symbol: str,
    frame: pd.DataFrame,
    as_of_dates: list[pd.Timestamp],
) -> dict[str, dict[str, Any]]:
    if not as_of_dates:
        return {}
    max_as_of = max(as_of_dates)
    min_warmup = min(as_of_dates) - pd.Timedelta(days=max(SCORE_RESONANCE_EMA_SPANS) * 4)
    working = frame[(frame["trade_date"] >= min_warmup) & (frame["trade_date"] <= max_as_of)].copy()
    if working.empty:
        return {}
    working["raw_trend_score_shadow"] = working.apply(_raw_trend_score, axis=1)
    for span in SCORE_RESONANCE_EMA_SPANS:
        working[f"raw_score_ema_{span}d_shadow"] = working["raw_trend_score_shadow"].ewm(
            span=span,
            adjust=False,
            min_periods=1,
        ).mean()

    rows_by_date: dict[str, dict[str, Any]] = {}
    for as_of in as_of_dates:
        part = working[working["trade_date"] <= as_of].tail(1)
        if part.empty:
            continue
        row = part.iloc[0]
        raw_score = _safe_float(row.get("raw_trend_score_shadow"))
        formal_direction = str(row.get("market_trend_direction") or _formal_direction_from_raw_score(raw_score))
        ema_scores = {
            str(span): _safe_float(row.get(f"raw_score_ema_{span}d_shadow"))
            for span in SCORE_RESONANCE_EMA_SPANS
        }
        smoothed_score = _safe_float(row.get("raw_score_ema_10d_shadow"))
        smoothed_direction = _formal_direction_from_raw_score(smoothed_score)
        ema_3d = _safe_float(row.get("raw_score_ema_3d_shadow"))
        ema_5d = _safe_float(row.get("raw_score_ema_5d_shadow"))
        candidate_score = None
        if raw_score is not None and ema_3d is not None and ema_5d is not None:
            candidate_score = (
                SCORE_RESONANCE_COMPOSITE_WEIGHTS["ema_3d"] * ema_3d
                + SCORE_RESONANCE_COMPOSITE_WEIGHTS["ema_5d"] * ema_5d
                + SCORE_RESONANCE_COMPOSITE_WEIGHTS["raw"] * raw_score
            )
        candidate_direction = _formal_direction_from_raw_score(candidate_score)
        rows_by_date[str(as_of.date())] = {
            "index_symbol": symbol,
            "raw_score": raw_score,
            "formal_market_trend_direction": formal_direction,
            "score_smoothed_direction": smoothed_direction,
            "score_smoothed_score": smoothed_score,
            "score_smoothed_candidate_direction": candidate_direction,
            "score_smoothed_candidate_score": candidate_score,
            "score_smoothed_candidate_weights": SCORE_RESONANCE_COMPOSITE_WEIGHTS,
            "ema_scores": ema_scores,
            "threshold": FORMAL_TREND_SCORE_THRESHOLD,
            "decision_ema_span": 10,
            "formal_consumers": [],
            "must_not_read_as": FORBIDDEN_USES,
        }
    return rows_by_date


def _summarize_symbol(symbol: str, frame: pd.DataFrame, as_of: pd.Timestamp, windows: list[int]) -> dict[str, Any]:
    recent = frame[frame["trade_date"] <= as_of].tail(max(windows))
    latest = recent.tail(1).iloc[0]
    distribution = _parse_distribution(latest)
    ranked = sorted(distribution.items(), key=lambda item: item[1], reverse=True)
    top1 = ranked[0] if ranked else ("unknown", None)
    top2_prob = ranked[1][1] if len(ranked) > 1 else None
    top2_margin = None if top1[1] is None or top2_prob is None else top1[1] - top2_prob
    confidence = _safe_float(latest.get("market_env_confidence"))
    drawdown_60 = _safe_float(latest.get("drawdown_from_60d_high"))
    rally_60 = _safe_float(latest.get("rally_from_60d_low"))
    trend_strength = _safe_float(latest.get("market_trend_strength"))
    volatility = str(latest.get("market_volatility_state") or "unknown")
    trend_direction = str(latest.get("market_trend_direction") or "unknown")
    latest_date = str(latest["trade_date"].date())

    window_rows: dict[str, Any] = {}
    for window in windows:
        part = _window_slice(frame, as_of, window)
        first_rsi = _safe_float(part.iloc[0].get("rsi")) if len(part) else None
        last_rsi = _safe_float(part.iloc[-1].get("rsi")) if len(part) else None
        first_rally = _safe_float(part.iloc[0].get("rally_from_60d_low")) if len(part) else None
        last_rally = _safe_float(part.iloc[-1].get("rally_from_60d_low")) if len(part) else None
        rsi_delta = None if first_rsi is None or last_rsi is None else last_rsi - first_rsi
        rally_delta = None if first_rally is None or last_rally is None else last_rally - first_rally
        labels = [str(x) for x in part.get("market_environment", pd.Series(dtype=str)).dropna().tolist()]
        window_rows[str(window)] = {
            "row_count": int(len(part)),
            "dominant_probability_top1_label": Counter(labels).most_common(1)[0][0] if labels else "unknown",
            "probability_top1_label_distribution": dict(Counter(labels)),
            "rsi_delta": rsi_delta,
            "rally_from_60d_low_delta": rally_delta,
            "trend_direction_last": trend_direction,
            "volatility_state_last": volatility,
        }
    trend_resonance_shadow = _build_trend_resonance_shadow(window_rows)

    long_120 = window_rows.get("120", {})
    long_252 = window_rows.get("252", {})
    recent_7 = window_rows.get("7", {})
    recent_20 = window_rows.get("20", {})
    long_bias = _label_from_return(
        _safe_float(long_252.get("rally_from_60d_low_delta"))
        if int(long_252.get("row_count") or 0) >= 120
        else _safe_float(long_120.get("rally_from_60d_low_delta")),
        0.05,
        -0.05,
    )
    recent_tempo = _label_from_return(_safe_float(recent_7.get("rsi_delta")), 3.0, -3.0)
    medium_structure = _label_from_return(_safe_float(recent_20.get("rally_from_60d_low_delta")), 0.02, -0.02)
    if drawdown_60 is not None and drawdown_60 > -0.03:
        location = "near_60d_high"
    elif rally_60 is not None and rally_60 < 0.03:
        location = "near_60d_low"
    elif drawdown_60 is not None and drawdown_60 < -0.12:
        location = "deep_drawdown"
    elif rally_60 is not None and rally_60 > 0.08:
        location = "repairing_from_low"
    else:
        location = "middle_position"
    uncertainty_reasons = []
    if confidence is None or confidence < 0.35:
        uncertainty_reasons.append("low_confidence")
    if top2_margin is None or top2_margin < 0.08:
        uncertainty_reasons.append("flat_probability_distribution")
    if trend_direction in {"unknown", "sideways"}:
        uncertainty_reasons.append("trend_direction_unclear")

    return {
        "index_symbol": symbol,
        "as_of_date": latest_date,
        "long_term_background": long_bias,
        "medium_structure": medium_structure,
        "recent_tempo": recent_tempo,
        "location": location,
        "volatility_state": volatility,
        "trend_direction": trend_direction,
        "trend_strength": trend_strength,
        "trend_resonance_shadow": trend_resonance_shadow,
        "probability_top1_label": top1[0],
        "probability_top1_probability": top1[1],
        "probability_top2_margin": top2_margin,
        "market_env_confidence": confidence,
        "uncertainty_reasons": uncertainty_reasons,
        "windows": window_rows,
    }


def _consensus(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    values = [str(row.get(key) or "unknown") for row in rows]
    counts = dict(Counter(values))
    top = Counter(values).most_common(1)[0] if values else ("unknown", 0)
    return {
        "axis": key,
        "top_value": top[0],
        "top_count": int(top[1]),
        "index_count": len(values),
        "agreement_rate": (float(top[1]) / float(len(values))) if values else None,
        "distribution": counts,
        "is_3_of_4_or_better": bool(len(values) >= 4 and top[1] >= 3),
    }


def _nested_consensus(rows: list[dict[str, Any]], parent: str, key: str) -> dict[str, Any]:
    values = []
    for row in rows:
        payload = row.get(parent) if isinstance(row.get(parent), dict) else {}
        values.append(str(payload.get(key) or "unknown"))
    counts = dict(Counter(values))
    top = Counter(values).most_common(1)[0] if values else ("unknown", 0)
    return {
        "axis": f"{parent}.{key}",
        "top_value": top[0],
        "top_count": int(top[1]),
        "index_count": len(values),
        "agreement_rate": (float(top[1]) / float(len(values))) if values else None,
        "distribution": counts,
        "is_3_of_4_or_better": bool(len(values) >= 4 and top[1] >= 3),
    }


def _count_flips(values: list[str]) -> int:
    cleaned = [str(value or "unknown") for value in values if str(value or "unknown") != "unknown"]
    if not cleaned:
        return 0
    return sum(1 for prev, cur in zip(cleaned, cleaned[1:], strict=False) if prev != cur)


def _flip_rate(values: list[str]) -> float | None:
    cleaned = [str(value or "unknown") for value in values if str(value or "unknown") != "unknown"]
    if len(cleaned) <= 1:
        return None
    return float(_count_flips(cleaned)) / float(len(cleaned) - 1)


def _consensus_top_value(sample: dict[str, Any], axis: str) -> str:
    consensus = sample.get("multi_index_consensus") if isinstance(sample.get("multi_index_consensus"), dict) else {}
    row = consensus.get(axis) if isinstance(consensus.get(axis), dict) else {}
    return str(row.get("top_value") or "unknown")


def _consensus_is_3_of_4(sample: dict[str, Any], axis: str) -> bool:
    consensus = sample.get("multi_index_consensus") if isinstance(sample.get("multi_index_consensus"), dict) else {}
    row = consensus.get(axis) if isinstance(consensus.get(axis), dict) else {}
    return bool(row.get("is_3_of_4_or_better"))


def _safe_rate(numerator: int, denominator: int) -> float | None:
    return (float(numerator) / float(denominator)) if denominator else None


def _build_p1_metric_draft_review(samples: list[dict[str, Any]]) -> dict[str, Any]:
    km_values = [_consensus_top_value(sample, "probability_top1_label") for sample in samples]
    layered_values = [_consensus_top_value(sample, "recent_tempo") for sample in samples]
    formal_trend_values = []
    for sample in samples:
        review = sample.get("trend_resonance_shadow_review") if isinstance(sample.get("trend_resonance_shadow_review"), dict) else {}
        formal = (
            review.get("formal_market_trend_direction_consensus")
            if isinstance(review.get("formal_market_trend_direction_consensus"), dict)
            else {}
        )
        formal_trend_values.append(str(formal.get("top_value") or "unknown"))

    turn_points = [
        idx
        for idx, (previous, current) in enumerate(zip(formal_trend_values, formal_trend_values[1:], strict=False), start=1)
        if previous != "unknown" and current != "unknown" and previous != current
    ]
    km_turn_explained = 0
    layered_turn_explained = 0
    for idx in turn_points:
        km_changed = km_values[idx] != km_values[idx - 1]
        layered_changed = layered_values[idx] != layered_values[idx - 1]
        uncertainty = samples[idx].get("uncertainty") if isinstance(samples[idx].get("uncertainty"), dict) else {}
        uncertainty_flagged = bool(uncertainty.get("low_confidence_or_flat_probability"))
        if km_changed:
            km_turn_explained += 1
        if layered_changed or uncertainty_flagged:
            layered_turn_explained += 1

    layered_axes = ["long_term_background", "recent_tempo", "location"]
    km_consensus_count = sum(1 for sample in samples if _consensus_is_3_of_4(sample, "probability_top1_label"))
    layered_consensus_observations = sum(
        1
        for sample in samples
        for axis in layered_axes
        if _consensus_is_3_of_4(sample, axis)
    )
    layered_consensus_total = len(samples) * len(layered_axes)

    km_jump_rate = _flip_rate(km_values)
    layered_jump_rate = _flip_rate(layered_values)
    km_turn_rate = _safe_rate(km_turn_explained, len(turn_points))
    layered_turn_rate = _safe_rate(layered_turn_explained, len(turn_points))
    km_consensus_rate = _safe_rate(km_consensus_count, len(samples))
    layered_consensus_rate = _safe_rate(layered_consensus_observations, layered_consensus_total)
    metric_rows = [
        {
            "metric": "jump_rate",
            "baseline_km_top1_value": km_jump_rate,
            "layered_candidate_value": layered_jump_rate,
            "winner": (
                "layered"
                if layered_jump_rate is not None and km_jump_rate is not None and layered_jump_rate < km_jump_rate
                else "baseline_or_tie"
            ),
            "proxy_read": "lower_is_better_recent_tempo_vs_probability_top1_label",
        },
        {
            "metric": "turn_explanation",
            "baseline_km_top1_value": km_turn_rate,
            "layered_candidate_value": layered_turn_rate,
            "turn_point_count": len(turn_points),
            "winner": (
                "layered"
                if layered_turn_rate is not None and km_turn_rate is not None and layered_turn_rate > km_turn_rate
                else "baseline_or_tie"
            ),
            "proxy_read": "higher_is_better_formal_trend_flip_explained_by_recent_tempo_change_or_uncertainty",
        },
        {
            "metric": "multi_index_consensus",
            "baseline_km_top1_value": km_consensus_rate,
            "layered_candidate_value": layered_consensus_rate,
            "winner": (
                "layered"
                if layered_consensus_rate is not None
                and km_consensus_rate is not None
                and layered_consensus_rate > km_consensus_rate
                else "baseline_or_tie"
            ),
            "proxy_read": "higher_is_better_mean_3_of_4_rate_across_long_recent_location_axes",
        },
    ]
    layered_win_count = sum(1 for row in metric_rows if row.get("winner") == "layered")
    return {
        "status": "shadow_only",
        "review_version": "market_state_layered_shadow_p1_metric_draft_v0",
        "sample_count": len(samples),
        "metric_scope": "p1_precheck_proxy_not_formal_acceptance",
        "baseline": "km_probability_top1_label_consensus",
        "layered_candidate": "long_term_background_recent_tempo_location_uncertainty_proxy",
        "metric_rows": metric_rows,
        "layered_win_count": layered_win_count,
        "required_win_count_for_p1": 2,
        "read": "p1_can_continue_to_formal_metric_design" if layered_win_count >= 2 else "p1_stop_or_revise_before_more_fields",
        "facts_only": True,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _breadth_alignment(direction: str, breadth_crosscheck: dict[str, Any]) -> dict[str, Any]:
    stock_direction = str(breadth_crosscheck.get("stock_direction") or "unknown")
    sector_direction = str(breadth_crosscheck.get("sector_direction") or "unknown")
    signal = str(breadth_crosscheck.get("signal") or "UNKNOWN")
    expected = "up" if direction == "upward" else ("down" if direction == "downward" else "flat")
    if direction == "sideways":
        aligned = signal in {"YELLOW", "DIVERGENT"} or stock_direction == "flat"
    else:
        aligned = stock_direction == expected or sector_direction == expected
    return {
        "status": "ready" if stock_direction != "unknown" or sector_direction != "unknown" else "missing",
        "direction": direction,
        "crosscheck_signal": signal,
        "stock_direction": stock_direction,
        "sector_direction": sector_direction,
        "breadth_aligned": bool(aligned),
        "read": "confirmed_by_breadth" if aligned else "not_confirmed_by_breadth",
        "facts_only": True,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _build_trend_resonance_sample_review(
    *,
    index_rows: list[dict[str, Any]],
    breadth_crosscheck: dict[str, Any],
) -> dict[str, Any]:
    formal = _consensus(index_rows, "trend_direction")
    resonance = _nested_consensus(index_rows, "trend_resonance_shadow", "direction")
    return {
        "status": "shadow_only",
        "formal_market_trend_direction_consensus": formal,
        "resonance_trend_direction_consensus": resonance,
        "direction_changed_vs_formal": formal.get("top_value") != resonance.get("top_value"),
        "breadth_alignment": _breadth_alignment(str(resonance.get("top_value") or "unknown"), breadth_crosscheck),
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _build_score_resonance_sample_review(
    *,
    score_rows: list[dict[str, Any]],
    breadth_crosscheck: dict[str, Any],
) -> dict[str, Any]:
    formal = _consensus(score_rows, "formal_market_trend_direction")
    smoothed = _consensus(score_rows, "score_smoothed_direction")
    candidate = _consensus(score_rows, "score_smoothed_candidate_direction")
    return {
        "status": "shadow_only",
        "review_version": "market_trend_score_resonance_shadow_sample_v0",
        "formal_market_trend_direction_consensus": formal,
        "score_smoothed_trend_direction_consensus": smoothed,
        "score_smoothed_candidate_trend_direction_consensus": candidate,
        "direction_changed_vs_formal": formal.get("top_value") != smoothed.get("top_value"),
        "score_smoothed_candidate_direction_changed_vs_formal": formal.get("top_value") != candidate.get("top_value"),
        "breadth_alignment": _breadth_alignment(str(smoothed.get("top_value") or "unknown"), breadth_crosscheck),
        "score_smoothed_candidate_breadth_alignment": _breadth_alignment(
            str(candidate.get("top_value") or "unknown"),
            breadth_crosscheck,
        ),
        "score_rows": score_rows,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _build_trend_resonance_shadow_review(samples: list[dict[str, Any]]) -> dict[str, Any]:
    formal_values: list[str] = []
    resonance_values: list[str] = []
    breadth_aligned_count = 0
    ready_count = 0
    changed_count = 0
    for sample in samples:
        review = sample.get("trend_resonance_shadow_review") if isinstance(sample.get("trend_resonance_shadow_review"), dict) else {}
        formal = review.get("formal_market_trend_direction_consensus") if isinstance(review.get("formal_market_trend_direction_consensus"), dict) else {}
        resonance = review.get("resonance_trend_direction_consensus") if isinstance(review.get("resonance_trend_direction_consensus"), dict) else {}
        alignment = review.get("breadth_alignment") if isinstance(review.get("breadth_alignment"), dict) else {}
        formal_values.append(str(formal.get("top_value") or "unknown"))
        resonance_values.append(str(resonance.get("top_value") or "unknown"))
        if bool(review.get("direction_changed_vs_formal")):
            changed_count += 1
        if str(alignment.get("status") or "") == "ready":
            ready_count += 1
            if bool(alignment.get("breadth_aligned")):
                breadth_aligned_count += 1
    return {
        "status": "shadow_only",
        "review_version": "market_trend_resonance_shadow_review_v0",
        "sample_count": len(samples),
        "formal_consensus_flip_count": _count_flips(formal_values),
        "resonance_consensus_flip_count": _count_flips(resonance_values),
        "direction_changed_sample_count": changed_count,
        "breadth_aligned_rate": (float(breadth_aligned_count) / float(ready_count)) if ready_count else None,
        "read": (
            "resonance_less_or_equal_flip"
            if _count_flips(resonance_values) <= _count_flips(formal_values)
            else "resonance_more_flip_needs_stop"
        ),
        "facts_only": True,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def _build_score_resonance_shadow_review(samples: list[dict[str, Any]]) -> dict[str, Any]:
    formal_values: list[str] = []
    smoothed_values: list[str] = []
    candidate_values: list[str] = []
    breadth_aligned_count = 0
    candidate_breadth_aligned_count = 0
    ready_count = 0
    candidate_ready_count = 0
    changed_count = 0
    candidate_changed_count = 0
    latest_filter_read = "not_evaluated"
    latest_candidate_filter_read = "not_evaluated"
    for sample in samples:
        review = sample.get("score_resonance_shadow_review") if isinstance(sample.get("score_resonance_shadow_review"), dict) else {}
        formal = review.get("formal_market_trend_direction_consensus") if isinstance(review.get("formal_market_trend_direction_consensus"), dict) else {}
        smoothed = review.get("score_smoothed_trend_direction_consensus") if isinstance(review.get("score_smoothed_trend_direction_consensus"), dict) else {}
        candidate = (
            review.get("score_smoothed_candidate_trend_direction_consensus")
            if isinstance(review.get("score_smoothed_candidate_trend_direction_consensus"), dict)
            else {}
        )
        alignment = review.get("breadth_alignment") if isinstance(review.get("breadth_alignment"), dict) else {}
        candidate_alignment = (
            review.get("score_smoothed_candidate_breadth_alignment")
            if isinstance(review.get("score_smoothed_candidate_breadth_alignment"), dict)
            else {}
        )
        formal_values.append(str(formal.get("top_value") or "unknown"))
        smoothed_values.append(str(smoothed.get("top_value") or "unknown"))
        candidate_values.append(str(candidate.get("top_value") or "unknown"))
        if bool(review.get("direction_changed_vs_formal")):
            changed_count += 1
        if bool(review.get("score_smoothed_candidate_direction_changed_vs_formal")):
            candidate_changed_count += 1
        if str(alignment.get("status") or "") == "ready":
            ready_count += 1
            if bool(alignment.get("breadth_aligned")):
                breadth_aligned_count += 1
        if str(candidate_alignment.get("status") or "") == "ready":
            candidate_ready_count += 1
            if bool(candidate_alignment.get("breadth_aligned")):
                candidate_breadth_aligned_count += 1
        latest_filter_read = str(alignment.get("read") or latest_filter_read)
        latest_candidate_filter_read = str(candidate_alignment.get("read") or latest_candidate_filter_read)

    formal_flip_count = _count_flips(formal_values)
    smoothed_flip_count = _count_flips(smoothed_values)
    candidate_flip_count = _count_flips(candidate_values)
    if smoothed_flip_count < formal_flip_count:
        read = "score_smoothed_less_flip_candidate_observed"
    elif smoothed_flip_count == formal_flip_count:
        read = "score_smoothed_equal_flip_observe_only"
    else:
        read = "score_smoothed_not_better_stop"
    if candidate_flip_count <= 2:
        candidate_read = "score_smoothed_candidate_flip_le_2_observed"
    else:
        candidate_read = "score_smoothed_candidate_flip_gt_2_stop"
    return {
        "status": "shadow_only",
        "review_version": "market_trend_score_resonance_shadow_review_v0",
        "score_source": "market_env_judge_service._analyze_trend_raw_score_shadow_copy",
        "ema_spans": SCORE_RESONANCE_EMA_SPANS,
        "decision_ema_span": 10,
        "score_smoothed_candidate_formula": "0.3*ema_3d + 0.3*ema_5d + 0.4*raw_score",
        "score_smoothed_candidate_weights": SCORE_RESONANCE_COMPOSITE_WEIGHTS,
        "score_smoothed_candidate_success_flip_threshold": 2,
        "threshold": FORMAL_TREND_SCORE_THRESHOLD,
        "sample_count": len(samples),
        "formal_consensus_flip_count": formal_flip_count,
        "score_smoothed_consensus_flip_count": smoothed_flip_count,
        "score_smoothed_candidate_consensus_flip_count": candidate_flip_count,
        "direction_changed_sample_count": changed_count,
        "score_smoothed_candidate_direction_changed_sample_count": candidate_changed_count,
        "breadth_aligned_rate": (float(breadth_aligned_count) / float(ready_count)) if ready_count else None,
        "score_smoothed_candidate_breadth_aligned_rate": (
            float(candidate_breadth_aligned_count) / float(candidate_ready_count)
        )
        if candidate_ready_count
        else None,
        "market_state_crosscheck_filter_read": (
            latest_filter_read
            if smoothed_flip_count < formal_flip_count
            else "not_applied_until_score_smoothed_less_flip"
        ),
        "score_smoothed_candidate_market_state_crosscheck_filter_read": (
            latest_candidate_filter_read
            if candidate_flip_count <= 2
            else "not_applied_until_score_smoothed_candidate_flip_le_2"
        ),
        "score_smoothed_candidate_read": candidate_read,
        "read": read,
        "facts_only": True,
        "formal_consumers": [],
        "must_not_read_as": FORBIDDEN_USES,
    }


def build_market_state_layered_shadow(
    *,
    pointer_path: str | Path = "runtime_data/market_env_daily_facts_last.json",
    breadth_path: str | Path = "runtime_data/market_breadth_daily_last.json",
    sector_validation_path: str | Path = "runtime_data/sector_env_validation_last.json",
    index_symbols: list[str] | None = None,
    windows: list[int] | None = None,
    sample_days: int = 15,
    output_root: str | Path = "runtime_data/tmp/market_state_layered_shadow",
    write: bool = True,
) -> dict[str, Any]:
    symbols = index_symbols or DEFAULT_INDEX_SYMBOLS
    active_windows = windows or DEFAULT_WINDOWS
    frames, market_diag = _load_market_frames(Path(pointer_path), symbols)
    breadth = _load_json(Path(breadth_path))
    sector = _load_json(Path(sector_validation_path))
    common_dates = None
    for frame in frames.values():
        dates = set(frame["trade_date"].dt.normalize().tolist())
        common_dates = dates if common_dates is None else common_dates & dates
    ordered_dates = sorted(common_dates or [])
    sample_dates = ordered_dates[-int(sample_days) :]
    score_resonance_by_symbol = {
        symbol: _build_score_resonance_for_symbol(symbol, frame, sample_dates)
        for symbol, frame in frames.items()
    }
    samples: list[dict[str, Any]] = []
    for as_of in sample_dates:
        index_rows = [_summarize_symbol(symbol, frame, as_of, active_windows) for symbol, frame in frames.items()]
        as_of_key = str(as_of.date())
        score_rows = [
            by_date[as_of_key]
            for by_date in score_resonance_by_symbol.values()
            if as_of_key in by_date
        ]
        long_term = _consensus(index_rows, "long_term_background")
        recent = _consensus(index_rows, "recent_tempo")
        top1 = _consensus(index_rows, "probability_top1_label")
        location = _consensus(index_rows, "location")
        uncertainty_count = sum(1 for row in index_rows if row.get("uncertainty_reasons"))
        breadth_crosscheck = breadth.get("market_state_crosscheck") if isinstance(breadth.get("market_state_crosscheck"), dict) else {}
        sector_summary = sector.get("summary") if isinstance(sector.get("summary"), dict) else {}
        trend_resonance_review = _build_trend_resonance_sample_review(
            index_rows=index_rows,
            breadth_crosscheck=breadth_crosscheck,
        )
        score_resonance_review = _build_score_resonance_sample_review(
            score_rows=score_rows,
            breadth_crosscheck=breadth_crosscheck,
        )
        samples.append(
            {
                "as_of_date": str(as_of.date()),
                "index_rows": index_rows,
                "multi_index_consensus": {
                    "long_term_background": long_term,
                    "recent_tempo": recent,
                    "probability_top1_label": top1,
                    "location": location,
                    "trend_resonance_shadow": trend_resonance_review.get("resonance_trend_direction_consensus"),
                    "divergence_flag": bool(
                        (long_term.get("agreement_rate") or 0.0) < 0.75
                        or (recent.get("agreement_rate") or 0.0) < 0.75
                        or (top1.get("agreement_rate") or 0.0) < 0.75
                    ),
                },
                "breadth_confirmation": {
                    "status": breadth.get("status"),
                    "as_of_date": breadth.get("as_of_date"),
                    "breadth": breadth.get("breadth"),
                    "breadth_3d_avg": breadth.get("breadth_3d_avg"),
                    "breadth_7d_avg": breadth.get("breadth_7d_avg"),
                    "crosscheck_signal": breadth_crosscheck.get("signal"),
                    "index_direction": breadth_crosscheck.get("index_direction"),
                    "sector_direction": breadth_crosscheck.get("sector_direction"),
                    "stock_direction": breadth_crosscheck.get("stock_direction"),
                },
                "sector_confirmation": {
                    "status": sector.get("status"),
                    "claim_boundary": sector_summary.get("claim_boundary"),
                    "ready_for_governed_reference": sector_summary.get("ready_for_governed_reference"),
                    "member_snapshot_proxy_window_used": sector_summary.get("member_snapshot_proxy_window_used"),
                },
                "trend_resonance_shadow_review": trend_resonance_review,
                "score_resonance_shadow_review": score_resonance_review,
                "uncertainty": {
                    "uncertain_index_count": int(uncertainty_count),
                    "index_count": len(index_rows),
                    "low_confidence_or_flat_probability": uncertainty_count > 0,
                    "risk_read": (
                        "signals_split_or_low_confidence"
                        if uncertainty_count or top1.get("agreement_rate") != 1.0
                        else "signals_aligned"
                    ),
                },
                "human_read": (
                    f"长期底色偏{long_term.get('top_value')}，近期节奏偏{recent.get('top_value')}，"
                    f"KM 概率 Top1 多数为{top1.get('top_value')}；"
                    f"广度信号 {breadth_crosscheck.get('signal') or 'unknown'}，"
                    f"不确定指数 {uncertainty_count}/{len(index_rows)}。"
                ),
            }
        )
    payload: dict[str, Any] = {
        "schema_version": "market_state_layered_shadow_v0",
        "status": "ready" if samples else "no_samples",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "facts_only": True,
        "formal_consumers": [],
        "formal_latest_written": False,
        "formal_history_written": False,
        "active_pointer_updated": False,
        "inputs": {
            "market_env_daily_facts_pointer_path": str(pointer_path).replace("\\", "/"),
            "market_breadth_daily_path": str(breadth_path).replace("\\", "/"),
            "sector_env_validation_path": str(sector_validation_path).replace("\\", "/"),
            "index_symbols": symbols,
            "windows": active_windows,
            "sample_days": sample_days,
        },
        "market_env_input_diagnostics": market_diag,
        "samples": samples,
        "latest_sample": samples[-1] if samples else None,
        "trend_resonance_shadow_review": _build_trend_resonance_shadow_review(samples),
        "score_resonance_shadow_review": _build_score_resonance_shadow_review(samples),
        "p1_metric_draft_review": _build_p1_metric_draft_review(samples),
        "must_not_read_as": FORBIDDEN_USES,
    }
    if write:
        root = Path(output_root)
        root.mkdir(parents=True, exist_ok=True)
        last_path = root / "market_state_layered_shadow_last.json"
        payload["artifacts"] = {"last": str(last_path).replace("\\", "/")}
        last_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        payload["artifacts"] = {}
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pointer-path", default="runtime_data/market_env_daily_facts_last.json")
    parser.add_argument("--breadth-path", default="runtime_data/market_breadth_daily_last.json")
    parser.add_argument("--sector-validation-path", default="runtime_data/sector_env_validation_last.json")
    parser.add_argument("--index-symbols", nargs="+", default=DEFAULT_INDEX_SYMBOLS)
    parser.add_argument("--windows", nargs="+", type=int, default=DEFAULT_WINDOWS)
    parser.add_argument("--sample-days", type=int, default=15)
    parser.add_argument("--output-root", default="runtime_data/tmp/market_state_layered_shadow")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    payload = build_market_state_layered_shadow(
        pointer_path=args.pointer_path,
        breadth_path=args.breadth_path,
        sector_validation_path=args.sector_validation_path,
        index_symbols=list(args.index_symbols),
        windows=[int(x) for x in args.windows],
        sample_days=int(args.sample_days),
        output_root=args.output_root,
        write=not bool(args.no_write),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
