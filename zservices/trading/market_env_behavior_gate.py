"""文件路径：zservices/trading/market_env_behavior_gate.py
文件名：market_env_behavior_gate.py
文件职责：集中判断 MarketEnv 证据是否允许影响正式交易行为。
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping

from share.contracts.market_env_contracts import build_market_env_axis_probability_read

MIN_BEHAVIOR_CONFIDENCE = 0.65
MIN_BEHAVIOR_TOP2_MARGIN = 0.10
JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _safe_float(value: object) -> float | None:
    try:
        if value in {None, ""}:
            return None
        if not isinstance(value, (str, int, float)):
            return None
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return float(out)


def _parse_probability_distribution(value: object) -> dict[str, float]:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in raw.items():
        val = _safe_float(item)
        if val is None:
            continue
        out[str(key)] = float(max(0.0, min(1.0, val)))
    return out


def evaluate_market_env_behavior_gate(evidence: Mapping[str, object] | None) -> JsonDict:
    payload = _json_dict(evidence)
    status = str(payload.get("status") or "").strip().lower()
    confidence = _safe_float(
        payload.get("probability_combined_confidence")
        or payload.get("market_env_axis_combined_confidence")
        or payload.get("confidence")
        or payload.get("market_env_confidence")
    )
    distribution = _parse_probability_distribution(
        payload.get("probability_distribution")
        or payload.get("market_env_probability_distribution")
        or payload.get("market_env_probability_distribution_json")
    )
    top2_margin: float | None = None
    axis_read: JsonDict = {}
    if distribution:
        axis_read = _json_dict(build_market_env_axis_probability_read(distribution))
        confidence = _safe_float(axis_read.get("probability_combined_confidence"))
        top2_margin = _safe_float(axis_read.get("probability_combined_margin"))
    else:
        top2_margin = _safe_float(
            payload.get("probability_combined_margin")
            or payload.get("market_env_axis_combined_margin")
            or payload.get("probability_top2_margin")
            or payload.get("market_env_probability_top2_margin")
        )

    out: JsonDict = {
        "allowed": True,
        "reason": "ok",
        "status": status or "unknown",
        "confidence": confidence,
        "probability_top2_margin": top2_margin,
        "probability_top2_margin_scope": (
            "direction_volatility_axis_combined"
            if axis_read
            else str(payload.get("confidence_semantics") or "direction_volatility_axis_combined")
        ),
        "probability_axis_read": {
            "direction_top1": axis_read.get("probability_direction_top1"),
            "direction_confidence": axis_read.get("probability_direction_confidence"),
            "direction_top2_margin": axis_read.get("probability_direction_top2_margin"),
            "volatility_top1": axis_read.get("probability_volatility_top1"),
            "volatility_confidence": axis_read.get("probability_volatility_confidence"),
            "volatility_top2_margin": axis_read.get("probability_volatility_top2_margin"),
            "combined_state": axis_read.get("probability_combined_state"),
            "combined_confidence": axis_read.get("probability_combined_confidence"),
            "combined_margin": axis_read.get("probability_combined_margin"),
            "axis_uncertain": axis_read.get("probability_axis_uncertain"),
        } if axis_read else {},
        "min_confidence": float(MIN_BEHAVIOR_CONFIDENCE),
        "min_probability_top2_margin": float(MIN_BEHAVIOR_TOP2_MARGIN),
        "mode": "behavior_gate",
        "no_behavior_change": True,
    }
    if status and status != "success":
        out["allowed"] = False
        out["reason"] = f"market_env_status_not_success:{status}"
        return out
    if confidence is not None and confidence < float(MIN_BEHAVIOR_CONFIDENCE):
        out["allowed"] = False
        out["reason"] = "market_env_low_confidence_noop"
        return out
    if top2_margin is not None and top2_margin < float(MIN_BEHAVIOR_TOP2_MARGIN):
        out["allowed"] = False
        out["reason"] = "market_env_flat_probability_noop"
        return out
    if confidence is None and top2_margin is None:
        out["reason"] = "gate_fields_missing_allow_compat"
    return out


def is_market_env_behavior_allowed(evidence: Mapping[str, object] | None) -> bool:
    return bool(evaluate_market_env_behavior_gate(evidence).get("allowed"))
