"""
文件路径：zservices/trading/trader_universe_policy.py
文件名：trader_universe_policy.py
主要功能/职责：为 Layer-1 CandidateGeneration 提供按 trader_type 的候选池排序策略（只使用真实数据；缺字段显式降级）。
"""

from __future__ import annotations

from dataclasses import dataclass
from math import log1p
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class TraderUniversePolicyDecision:
    trader_type: str
    score_field: str
    used_fields: list[str]
    degraded: bool
    degrade_reason: str


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _require_columns(df: pd.DataFrame, cols: list[str]) -> tuple[bool, list[str]]:
    missing = [c for c in cols if c not in df.columns]
    return (len(missing) == 0), missing


def _score_row_stable(row: pd.Series) -> float | None:
    float_mv = _safe_float(row.get("float_mv_billion"))
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    vol = _safe_float(row.get("volatility_20d"))
    ret = _safe_float(row.get("return_20d"))

    if float_mv is None or avg_amt is None:
        return None

    score = log1p(max(float_mv, 0.0)) + 0.35 * log1p(max(avg_amt, 0.0))
    if vol is not None:
        score -= 2.0 * max(vol, 0.0)
    if ret is not None:
        score += 0.2 * ret
    return float(score)


def _score_row_trend(row: pd.Series) -> float | None:
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    ret = _safe_float(row.get("return_20d"))
    vol = _safe_float(row.get("volatility_20d"))

    if avg_amt is None or ret is None:
        return None

    score = 1.6 * ret + 0.35 * log1p(max(avg_amt, 0.0))
    if vol is not None:
        score += 0.25 * max(vol, 0.0)
    return float(score)


def _score_row_opportunistic(row: pd.Series) -> float | None:
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    vol = _safe_float(row.get("volatility_20d"))
    ret = _safe_float(row.get("return_20d"))

    if avg_amt is None or vol is None:
        return None

    score = 1.2 * max(vol, 0.0) + 0.35 * log1p(max(avg_amt, 0.0))
    if ret is not None:
        score += 0.2 * ret
    return float(score)


def _score_row_explorer(row: pd.Series) -> float | None:
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    vol = _safe_float(row.get("volatility_20d"))
    ret = _safe_float(row.get("return_20d"))

    if avg_amt is None:
        return None

    score = 0.25 * log1p(max(avg_amt, 0.0))
    if ret is not None:
        score += 0.9 * ret
    if vol is not None:
        score -= 0.15 * max(vol, 0.0)
    return float(score)


def rank_universe_for_trader(
    df: pd.DataFrame,
    *,
    trader_type: str,
) -> tuple[pd.DataFrame, TraderUniversePolicyDecision]:
    """Rank candidate universe by trader_type (no randomness, no fake data)."""

    tt = str(trader_type).lower()
    work = df

    if work.empty:
        return work, TraderUniversePolicyDecision(
            trader_type=tt,
            score_field="",
            used_fields=[],
            degraded=True,
            degrade_reason="empty input",
        )

    required = ["avg_amount_60d"]
    ok, missing = _require_columns(work, required)
    if not ok:
        return work, TraderUniversePolicyDecision(
            trader_type=tt,
            score_field="",
            used_fields=[],
            degraded=True,
            degrade_reason=f"missing required columns: {missing}",
        )

    scorer = _score_row_stable
    score_field = "policy_score_stable"
    used_fields = [
        "avg_amount_60d",
        "float_mv_billion",
        "volatility_20d",
        "return_20d",
    ]

    if tt == "trend":
        scorer = _score_row_trend
        score_field = "policy_score_trend"
        used_fields = ["avg_amount_60d", "return_20d", "volatility_20d"]
    elif tt == "opportunistic":
        scorer = _score_row_opportunistic
        score_field = "policy_score_opportunistic"
        used_fields = ["avg_amount_60d", "volatility_20d", "return_20d"]
    elif tt == "explorer":
        scorer = _score_row_explorer
        score_field = "policy_score_explorer"
        used_fields = ["avg_amount_60d", "volatility_20d", "return_20d"]

    scored = work.copy()
    scored["_policy_score"] = scored.apply(scorer, axis=1)

    degraded = bool(scored["_policy_score"].isna().all())
    degrade_reason = ""
    if degraded:
        degrade_reason = (
            "policy scorer produced no scores; "
            f"required/used={used_fields}"
        )
        scored["_policy_score"] = scored["avg_amount_60d"].apply(_safe_float)
        score_field = "avg_amount_60d"
        used_fields = ["avg_amount_60d"]

    scored = scored.sort_values(
        by=["_policy_score", "symbol"],
        ascending=[False, True],
    )
    return scored, TraderUniversePolicyDecision(
        trader_type=tt,
        score_field=score_field,
        used_fields=used_fields,
        degraded=degraded,
        degrade_reason=degrade_reason,
    )


__all__ = ["TraderUniversePolicyDecision", "rank_universe_for_trader"]
