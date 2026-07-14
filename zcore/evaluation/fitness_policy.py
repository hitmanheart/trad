"""
Path: zcore/evaluation/fitness_policy.py
Purpose: Trading fitness policy (B-line). Convert evidence metrics into a single
score plus an explainable breakdown for UI/governance (monitoring-only by default).

Design constraints:
- Inputs must come from evidence metrics (A-line), not from synthetic/random fallbacks.
- No I/O, no network, no persistence; pure computation only.
- This is a scoring policy (for ranking/compare), not a trading rule engine.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import cast

from share.contracts.unified_evaluator_schema import PerformanceMetrics

JsonDict = dict[str, object]


def _safe_float(x: object) -> float | None:
    try:
        if x is None:
            return None
        if not isinstance(x, (str, bytes, bytearray, int, float)):
            return None
        v = float(x)
        if not math.isfinite(v):
            return None
        return v
    except (TypeError, ValueError):
        return None


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _required_mapping_fields(cfg: FitnessPolicyConfig) -> tuple[str, ...]:
    weighted_fields = (
        ("total_return", cfg.w_total_return),
        ("sharpe_ratio", cfg.w_sharpe_ratio),
        ("max_drawdown", cfg.w_max_drawdown_abs),
        ("win_rate", cfg.w_win_rate),
        ("profit_factor", cfg.w_log_profit_factor),
        ("volatility", cfg.w_volatility),
    )
    return tuple(field_name for field_name, weight in weighted_fields if float(weight) != 0.0)


@dataclass(frozen=True)
class FitnessPolicyConfig:
    """Versioned scoring config (rollback-friendly)."""

    policy_version_id: str = "fitness_v1"

    # Linear contributions. Score can be negative; it is used for ranking/compare.
    w_total_return: float = 1.0
    w_sharpe_ratio: float = 0.5
    w_max_drawdown_abs: float = 1.0
    w_win_rate: float = 0.2
    w_log_profit_factor: float = 0.1
    w_volatility: float = 0.0  # default: do not double-penalize risk

    # Data-quality multiplier in [0, 1]. When enabled, weak evidence is down-weighted.
    use_data_quality_multiplier: bool = True


@dataclass(frozen=True)
class FitnessScoreResult:
    status: str  # ok / no_data / error
    score: float
    raw_score: float
    policy_version_id: str
    breakdown: JsonDict = field(default_factory=dict)
    reason: str = ""


def compute_trading_fitness(
    metrics: PerformanceMetrics | Mapping[str, object] | None,
    *,
    data_quality: Mapping[str, object] | None = None,
    policy: FitnessPolicyConfig | None = None,
) -> FitnessScoreResult:
    """Compute a unified trading fitness score.

    Notes:
    - Some legacy paths represent max_drawdown as a negative number (dd.min()).
      We normalize via abs() for scoring purposes.
    - Missing fields are tracked in breakdown.missing_fields; missing values are treated
      as 0.0 to keep monitoring-only scoring stable.
    """

    cfg = policy or FitnessPolicyConfig()

    if metrics is None:
        return FitnessScoreResult(
            status="no_data",
            score=0.0,
            raw_score=0.0,
            policy_version_id=cfg.policy_version_id,
            breakdown={},
            reason="missing_metrics",
        )

    if isinstance(metrics, PerformanceMetrics):
        total_return = _safe_float(metrics.total_return)
        sharpe = _safe_float(metrics.sharpe_ratio)
        max_dd_abs = _safe_float(abs(float(metrics.max_drawdown)))
        win_rate = _safe_float(metrics.win_rate)
        profit_factor = _safe_float(metrics.profit_factor)
        vol = _safe_float(metrics.volatility)
    else:
        required_fields = _required_mapping_fields(cfg)
        missing_required_fields = [
            field_name
            for field_name in required_fields
            if field_name not in metrics or _safe_float(metrics.get(field_name)) is None
        ]
        if missing_required_fields:
            return FitnessScoreResult(
                status="no_data",
                score=0.0,
                raw_score=0.0,
                policy_version_id=cfg.policy_version_id,
                breakdown={"missing_fields": missing_required_fields},
                reason="missing_required_metrics",
            )
        total_return = _safe_float(metrics.get("total_return"))
        sharpe = _safe_float(metrics.get("sharpe_ratio"))
        max_dd_value = cast(str | bytes | bytearray | int | float, metrics.get("max_drawdown"))
        max_dd_abs = _safe_float(abs(float(max_dd_value)))
        win_rate = _safe_float(metrics.get("win_rate"))
        profit_factor = _safe_float(metrics.get("profit_factor"))
        vol = _safe_float(metrics.get("volatility"))

    # Minimal required: at least one of these fields must exist.
    if total_return is None and sharpe is None and max_dd_abs is None:
        return FitnessScoreResult(
            status="no_data",
            score=0.0,
            raw_score=0.0,
            policy_version_id=cfg.policy_version_id,
            breakdown={},
            reason="insufficient_metrics_fields",
        )

    missing: list[str] = []
    if total_return is None:
        total_return = 0.0
        missing.append("total_return")
    if sharpe is None:
        sharpe = 0.0
        missing.append("sharpe_ratio")
    if max_dd_abs is None:
        max_dd_abs = 0.0
        missing.append("max_drawdown")
    if win_rate is None:
        win_rate = 0.0
        missing.append("win_rate")
    if profit_factor is None:
        profit_factor = 0.0
        missing.append("profit_factor")
    if vol is None:
        vol = 0.0
        missing.append("volatility")

    c_return = cfg.w_total_return * float(total_return)
    c_sharpe = cfg.w_sharpe_ratio * float(sharpe)
    c_drawdown = -cfg.w_max_drawdown_abs * float(max_dd_abs)
    c_win_rate = cfg.w_win_rate * float(win_rate)
    c_profit_factor = cfg.w_log_profit_factor * float(
        math.log1p(max(0.0, float(profit_factor)))
    )
    c_vol = -cfg.w_volatility * float(vol)

    raw = float(c_return + c_sharpe + c_drawdown + c_win_rate + c_profit_factor + c_vol)

    dq = data_quality or {}
    dq_score = _safe_float(dq.get("data_quality_score"))
    if dq_score is None:
        dq_score = 1.0
    dq_score = _clamp(float(dq_score), 0.0, 1.0)

    universe_drop_ratio = _safe_float(dq.get("universe_drop_ratio"))
    if universe_drop_ratio is None:
        universe_drop_ratio = 0.0
    universe_drop_ratio = _clamp(float(universe_drop_ratio), 0.0, 1.0)

    quality_multiplier = 1.0
    if cfg.use_data_quality_multiplier:
        quality_multiplier = float(dq_score) * float(1.0 - universe_drop_ratio)

    score = float(raw * quality_multiplier)

    breakdown: JsonDict = {
        "components": {
            "total_return": c_return,
            "sharpe_ratio": c_sharpe,
            "max_drawdown_abs": c_drawdown,
            "win_rate": c_win_rate,
            "log_profit_factor": c_profit_factor,
            "volatility": c_vol,
        },
        "inputs": {
            "total_return": float(total_return),
            "sharpe_ratio": float(sharpe),
            "max_drawdown_abs": float(max_dd_abs),
            "win_rate": float(win_rate),
            "profit_factor": float(profit_factor),
            "volatility": float(vol),
        },
        "data_quality": {
            "data_quality_score": float(dq_score),
            "universe_drop_ratio": float(universe_drop_ratio),
            "quality_multiplier": float(quality_multiplier),
        },
        "missing_fields": missing,
    }

    return FitnessScoreResult(
        status="ok",
        score=score,
        raw_score=raw,
        policy_version_id=cfg.policy_version_id,
        breakdown=breakdown,
        reason="ok",
    )


__all__ = ["FitnessPolicyConfig", "FitnessScoreResult", "compute_trading_fitness"]
