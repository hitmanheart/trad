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
    policy_config: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, TraderUniversePolicyDecision]:
    """Rank candidate universe by trader_type (no randomness, no fake data)."""

    tt = str(trader_type).lower()
    base = df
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

    cfg = policy_config if isinstance(policy_config, dict) else {}

    # 默认权重（保持与旧实现的行为一致/接近；允许通过 config 覆盖）
    weights: dict[str, float] = {
        "float_mv_billion": 1.0,
        "avg_amount_60d": 0.35,
        "volatility_20d": -2.0,
        "return_20d": 0.2,
    }
    score_field = "policy_score_stable"
    if tt == "trend":
        weights = {"avg_amount_60d": 0.35, "return_20d": 1.6, "volatility_20d": 0.25}
        score_field = "policy_score_trend"
    elif tt == "opportunistic":
        weights = {"avg_amount_60d": 0.35, "volatility_20d": 1.2, "return_20d": 0.2}
        score_field = "policy_score_opportunistic"
    elif tt == "explorer":
        weights = {"avg_amount_60d": 0.25, "return_20d": 0.9, "volatility_20d": -0.15}
        score_field = "policy_score_explorer"

    user_weights = cfg.get("policy_weights")
    if isinstance(user_weights, dict):
        for k, v in user_weights.items():
            key = str(k)
            try:
                weights[key] = float(v)
            except Exception:
                continue

    used_fields = sorted([k for k, w in weights.items() if isinstance(w, (int, float)) and float(w) != 0.0])
    if "avg_amount_60d" not in used_fields:
        used_fields.insert(0, "avg_amount_60d")

    degrade_reasons: list[str] = []

    # 阈值过滤（可选）：缺字段则忽略并记录 degrade_reason
    thresholds: list[tuple[str, str, float]] = []
    for key, op in (
        ("min_avg_amount_60d", ">="),
        ("min_float_mv_billion", ">="),
        ("min_return_20d", ">="),
        ("max_volatility_20d", "<="),
    ):
        val = cfg.get(key)
        if val is None:
            continue
        try:
            thresholds.append((key, op, float(val)))
        except Exception:
            continue

    filtered = work
    for key, op, val in thresholds:
        col = (
            "avg_amount_60d"
            if key == "min_avg_amount_60d"
            else "float_mv_billion"
            if key == "min_float_mv_billion"
            else "return_20d"
            if key == "min_return_20d"
            else "volatility_20d"
        )
        if col not in filtered.columns:
            degrade_reasons.append(f"threshold_missing_column:{col}")
            continue
        series = pd.to_numeric(filtered[col], errors="coerce")
        if op == ">=":
            filtered = filtered[series >= val]
        else:
            filtered = filtered[series <= val]

    if filtered.empty and thresholds:
        # 阈值把所有股票都过滤掉时，不返回空结果，回退到未过滤版本（避免“看起来正确但什么都没有”的误导）
        degrade_reasons.append("thresholds_filtered_all_rows")
        filtered = work

    scored = filtered.copy()

    # 可用性：缺列则把对应权重置零并记录
    for col in list(weights.keys()):
        if col not in scored.columns:
            if float(weights.get(col, 0.0) or 0.0) != 0.0:
                degrade_reasons.append(f"missing_column_for_weight:{col}")
            weights[col] = 0.0

    mv = pd.to_numeric(scored.get("float_mv_billion"), errors="coerce") if "float_mv_billion" in scored.columns else None
    amt = pd.to_numeric(scored.get("avg_amount_60d"), errors="coerce")
    vol = pd.to_numeric(scored.get("volatility_20d"), errors="coerce") if "volatility_20d" in scored.columns else None
    ret = pd.to_numeric(scored.get("return_20d"), errors="coerce") if "return_20d" in scored.columns else None

    score = pd.Series(0.0, index=scored.index, dtype=float)
    if mv is not None and float(weights.get("float_mv_billion", 0.0) or 0.0) != 0.0:
        score = score + float(weights["float_mv_billion"]) * mv.fillna(0.0).clip(lower=0.0).map(log1p)
    if float(weights.get("avg_amount_60d", 0.0) or 0.0) != 0.0:
        score = score + float(weights["avg_amount_60d"]) * amt.fillna(0.0).clip(lower=0.0).map(log1p)
    if vol is not None and float(weights.get("volatility_20d", 0.0) or 0.0) != 0.0:
        score = score + float(weights["volatility_20d"]) * vol.fillna(0.0).clip(lower=0.0)
    if ret is not None and float(weights.get("return_20d", 0.0) or 0.0) != 0.0:
        score = score + float(weights["return_20d"]) * ret.fillna(0.0)

    scored["_policy_score"] = pd.to_numeric(score, errors="coerce")

    degraded = bool(scored["_policy_score"].isna().all())
    degrade_reason = "; ".join([r for r in degrade_reasons if r])
    if degraded:
        if degrade_reason:
            degrade_reason = f"{degrade_reason}; policy_score_all_nan"
        else:
            degrade_reason = "policy_score_all_nan"
        scored["_policy_score"] = pd.to_numeric(scored["avg_amount_60d"], errors="coerce")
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
