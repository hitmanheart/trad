"""
文件路径：zservices/preflight/stable_env_shadow_summary.py
文件名：stable_env_shadow_summary.py
文件职责：基于市场广度与板块 resonance 只读事实生成 S3 stable env shadow 摘要，不改变交易行为。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TypedDict

SCHEMA_VERSION = "stable_env_shadow_summary_v1"


class MarketBreadthShadowSummary(TypedDict):
    crosscheck_signal: str
    risk_note: str
    index_direction: str
    sector_direction: str
    stock_direction: str
    breadth: object
    health_state: str
    source_path: str


class SectorResonanceShadowSummary(TypedDict):
    status: str
    source_path: str
    sector_heat_resonance_score: object
    legacy_state_fields_retired: bool


class StableEnvShadowSummary(TypedDict):
    schema_version: str
    status: str
    stable_env_shadow_hint: str
    market_breadth: MarketBreadthShadowSummary
    sector_resonance: SectorResonanceShadowSummary
    facts_only: bool
    no_behavior_change: bool
    formal_consumers_changed: bool
    usage_boundary: str
    forbidden_uses: list[str]


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: object) -> float | None:
    try:
        if not isinstance(value, (str, bytes, int, float)):
            return None
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _normalize_market_breadth_crosscheck(payload: Mapping[str, object] | None) -> Mapping[str, object]:
    if not isinstance(payload, dict):
        return {}
    raw_crosscheck = payload.get("market_state_crosscheck")
    if isinstance(raw_crosscheck, dict):
        return {
            "status": str(raw_crosscheck.get("status") or payload.get("status") or ""),
            "crosscheck_signal": str(raw_crosscheck.get("signal") or ""),
            "risk_note": str(raw_crosscheck.get("risk_note") or ""),
            "index_direction": str(raw_crosscheck.get("index_direction") or ""),
            "sector_direction": str(raw_crosscheck.get("sector_direction") or ""),
            "stock_direction": str(raw_crosscheck.get("stock_direction") or ""),
            "breadth": payload.get("breadth"),
            "health_state": str(payload.get("health_state") or ""),
            "source_path": str(payload.get("source_path") or ""),
            "no_behavior_change": bool(payload.get("no_behavior_change", True))
            and bool(raw_crosscheck.get("no_behavior_change", True)),
        }
    return dict(payload)


def _resolve_shadow_hint(*, market_signal: str, health_state: str, resonance_score: float | None) -> str:
    signal = str(market_signal or "").strip().upper()
    health = str(health_state or "").strip().lower()
    if signal == "GREEN" and resonance_score is not None and resonance_score > 0.0:
        return "risk_on_confirmed"
    if signal in {"DOWN", "RED"} and (resonance_score is not None and resonance_score < 0.0 or health == "weak"):
        return "risk_off_confirmed"
    if signal in {"YELLOW", "DIVERGENT"}:
        return "mixed_or_divergent"
    if resonance_score is not None and resonance_score == 0.0:
        return "neutral_or_transition"
    return "insufficient_evidence"


def build_stable_env_shadow_summary(
    *,
    market_breadth_crosscheck: Mapping[str, object] | None,
    sector_resonance_shadow: Mapping[str, object] | None,
    market_breadth_source_path: str | None = None,
    sector_resonance_source_path: str | None = None,
) -> StableEnvShadowSummary:
    """Combine S1 breadth and S2 resonance as a read-only S3 environment hint."""

    market = _normalize_market_breadth_crosscheck(market_breadth_crosscheck)
    resonance = _as_dict(sector_resonance_shadow)
    latest = _as_dict(resonance.get("latest"))
    resonance_score = _safe_float(latest.get("sector_heat_resonance_score"))
    market_signal = str(market.get("crosscheck_signal") or "")
    health_state = str(market.get("health_state") or "")
    status = "ready" if market or resonance else "missing"
    if resonance and str(resonance.get("status") or "") != "ready":
        status = "partial"

    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "stable_env_shadow_hint": _resolve_shadow_hint(
            market_signal=market_signal,
            health_state=health_state,
            resonance_score=resonance_score,
        ),
        "market_breadth": {
            "crosscheck_signal": market_signal,
            "risk_note": str(market.get("risk_note") or ""),
            "index_direction": str(market.get("index_direction") or ""),
            "sector_direction": str(market.get("sector_direction") or ""),
            "stock_direction": str(market.get("stock_direction") or ""),
            "breadth": market.get("breadth"),
            "health_state": health_state,
            "source_path": str(market_breadth_source_path or market.get("source_path") or ""),
        },
        "sector_resonance": {
            "status": str(resonance.get("status") or ""),
            "source_path": str(sector_resonance_source_path or ""),
            "sector_heat_resonance_score": latest.get("sector_heat_resonance_score"),
            "legacy_state_fields_retired": True,
        },
        "facts_only": True,
        "no_behavior_change": bool(market.get("no_behavior_change", True))
        and bool(resonance.get("no_behavior_change", True)),
        "formal_consumers_changed": False,
        "usage_boundary": "stable_env_shadow_readonly_summary_only",
        "forbidden_uses": [
            "orders",
            "positions",
            "cap_factor",
            "arbitration_weights",
            "selector_registry",
            "rl_reward_observation_action_label_serving",
        ],
    }


__all__ = ["SCHEMA_VERSION", "build_stable_env_shadow_summary"]
