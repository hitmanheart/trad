"""
文件路径：zservices/trading/trader_universe_policy.py
文件名：trader_universe_policy.py
主要功能/职责：为 Layer-1 CandidateGeneration 提供按 trader_type 的候选池排序策略（只使用真实数据；缺字段显式降级）。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite, log1p

import pandas as pd

JsonDict = dict[str, object]

_CANDIDATE_GENERATION_FORBIDDEN_STRUCTURE_FIELDS = frozenset(
    {
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    }
)


@dataclass(frozen=True)
class TraderUniversePolicyDecision:
    trader_type: str
    score_field: str
    used_fields: list[str]
    role_contract_version: str
    role_identity: str
    divergence_seed_fields: list[str]
    degraded: bool
    degrade_reason: str


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if not isinstance(value, (str, int, float)):
            return None
        parsed = float(value)
        return parsed if isfinite(parsed) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _require_columns(df: pd.DataFrame, cols: list[str]) -> tuple[bool, list[str]]:
    missing = [c for c in cols if c not in df.columns]
    return (len(missing) == 0), missing


def _is_log_scaled_feature(col: str) -> bool:
    key = str(col or "").strip().lower()
    return key in {"avg_amount_60d", "float_mv_billion", "float_mv_wan"} or "amount" in key or "float_mv" in key


def _coerce_numeric_series(df: pd.DataFrame, col: str) -> pd.Series | None:
    if str(col) not in df.columns:
        return None
    return pd.to_numeric(df[str(col)], errors="coerce")


def _apply_contextual_zero_weight_gates(
    *,
    scored: pd.DataFrame,
    weights: dict[str, float],
    cfg: Mapping[str, object],
    degrade_reasons: list[str],
) -> dict[str, pd.Series]:
    """Apply lightweight per-row gates that can zero out specific policy weights.

    Current scope:
    - facts-only local row context
    - no second scoring engine
    - only supports zeroing selected weights when all gate conditions are met
    """
    gates = cfg.get("contextual_zero_weight_gates")
    if not isinstance(gates, list) or not gates:
        return {}

    out: dict[str, pd.Series] = {}
    base_index = scored.index

    for gate_idx, gate in enumerate(gates):
        if not isinstance(gate, dict):
            degrade_reasons.append(f"context_gate_invalid:{gate_idx}")
            continue
        target_fields = [
            str(x).strip()
            for x in list(gate.get("target_weight_fields") or [])
            if str(x).strip()
        ]
        if not target_fields:
            degrade_reasons.append(f"context_gate_missing_targets:{gate_idx}")
            continue

        conditions = gate.get("conditions")
        if not isinstance(conditions, list) or not conditions:
            degrade_reasons.append(f"context_gate_missing_conditions:{gate_idx}")
            continue

        mask = pd.Series(True, index=base_index, dtype=bool)
        gate_ok = True
        for cond_idx, cond in enumerate(conditions):
            if not isinstance(cond, dict):
                degrade_reasons.append(f"context_gate_invalid_condition:{gate_idx}:{cond_idx}")
                gate_ok = False
                break
            field = str(cond.get("field") or "").strip()
            op = str(cond.get("op") or "").strip()
            value = _safe_float(cond.get("value"))
            if not field or op not in {">=", "<=", ">", "<"} or value is None:
                degrade_reasons.append(f"context_gate_bad_condition_spec:{gate_idx}:{cond_idx}")
                gate_ok = False
                break
            series = _coerce_numeric_series(scored, field)
            if series is None:
                degrade_reasons.append(f"context_gate_missing_column:{field}")
                gate_ok = False
                break
            if op == ">=":
                cond_mask = series >= float(value)
            elif op == "<=":
                cond_mask = series <= float(value)
            elif op == ">":
                cond_mask = series > float(value)
            else:
                cond_mask = series < float(value)
            mask = mask & cond_mask.fillna(False)

        if not gate_ok:
            continue

        if not bool(mask.any()):
            continue

        for field in target_fields:
            if field not in weights:
                degrade_reasons.append(f"context_gate_target_not_in_weights:{field}")
                continue
            series_mask = out.get(field)
            if series_mask is None:
                series_mask = pd.Series(False, index=base_index, dtype=bool)
            out[field] = series_mask | mask
    return out


def _weight_component(series: pd.Series | None, *, col: str, weight: float) -> pd.Series | None:
    if series is None or float(weight or 0.0) == 0.0:
        return None
    work = series.fillna(0.0)
    if _is_log_scaled_feature(col):
        work = work.clip(lower=0.0).map(log1p)
    return float(weight) * work


def _role_contract_fields_for_trader(trader_type: str) -> tuple[str, str, list[str]]:
    tt = str(trader_type or "").strip().lower()
    if tt == "stable":
        return (
            "stable_incumbent_v1",
            "稳健主线：偏容量、偏流动性、偏低波动，服务长期可续训主线",
            [
                "float_mv_billion",
                "avg_amount_60d",
                "volatility_20d(negative_bias)",
                "return_20d(mild_positive)",
            ],
        )
    if tt == "trend":
        return (
            "trend_continuation_v2",
            "趋势延续：偏中期收益延续、惩罚过热波动，服务顺势赚钱主线",
            [
                "return_20d",
                "avg_amount_60d",
                "volatility_20d(controlled)",
            ],
        )
    if tt == "opportunistic":
        return (
            "controlled_offensive_v2",
            "受控进攻：偏高赔率弹性与高流动性，奖励正向爆发、惩罚持续下跌硬冲",
            [
                "volatility_20d",
                "avg_amount_60d",
                "return_20d(asymmetric_positive_preference_v2)",
            ],
        )
    if tt == "explorer":
        return (
            "explorer_repair_v1",
            "结构修复：偏流动性充足、波动可交易、收益从弱转稳的修复机会，避免最高位追涨与深跌接刀",
            [
                "avg_amount_60d",
                "volatility_20d",
                "return_20d(repair_zone_preference)",
            ],
        )
    return (
        "unknown_role_contract_v1",
        f"{tt or 'unknown'} trader role contract not explicitly registered",
        ["avg_amount_60d"],
    )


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

    score = 1.8 * ret + 0.35 * log1p(max(avg_amt, 0.0))
    if vol is not None:
        score -= 0.35 * max(vol, 0.0)
    return float(score)


def _score_row_opportunistic(row: pd.Series) -> float | None:
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    vol = _safe_float(row.get("volatility_20d"))
    ret = _safe_float(row.get("return_20d"))

    if avg_amt is None or vol is None:
        return None

    score = 0.95 * max(vol, 0.0) + 0.35 * log1p(max(avg_amt, 0.0))
    if ret is not None:
        score += 0.75 * max(ret, 0.0)
        score -= 0.35 * max(-ret, 0.0)
    return float(score)


def _score_row_explorer(row: pd.Series) -> float | None:
    avg_amt = _safe_float(row.get("avg_amount_60d"))
    vol = _safe_float(row.get("volatility_20d"))
    ret = _safe_float(row.get("return_20d"))

    if avg_amt is None:
        return None

    score = 0.32 * log1p(max(avg_amt, 0.0))
    if vol is not None:
        score += 0.35 * max(vol, 0.0)
    if ret is not None:
        score += 0.45 * max(ret, 0.0)
        score -= 0.15 * max(-ret, 0.0)
        score -= 1.10 * max(ret - 0.12, 0.0)
        score -= 1.25 * max(-ret - 0.10, 0.0)
    return float(score)


def rank_universe_for_trader(
    df: pd.DataFrame,
    *,
    trader_type: str,
    policy_config: Mapping[str, object] | None = None,
) -> tuple[pd.DataFrame, TraderUniversePolicyDecision]:
    """Rank candidate universe by trader_type (no randomness, no fake data)."""

    tt = str(trader_type).lower()
    work = df

    if work.empty:
        return work, TraderUniversePolicyDecision(
            trader_type=tt,
            score_field="",
            used_fields=[],
            role_contract_version=_role_contract_fields_for_trader(tt)[0],
            role_identity=_role_contract_fields_for_trader(tt)[1],
            divergence_seed_fields=_role_contract_fields_for_trader(tt)[2],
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
            role_contract_version=_role_contract_fields_for_trader(tt)[0],
            role_identity=_role_contract_fields_for_trader(tt)[1],
            divergence_seed_fields=_role_contract_fields_for_trader(tt)[2],
            degraded=True,
            degrade_reason=f"missing required columns: {missing}",
        )

    cfg: JsonDict = dict(policy_config) if isinstance(policy_config, Mapping) else {}
    role_contract_version, role_identity, divergence_seed_fields = _role_contract_fields_for_trader(tt)

    # 人类友好别名：允许用“万元”口径配置流动性阈值，避免业务侧被底层 amount 单位困扰。
    # - 约定：min_avg_amount_60d 是“元”；min_avg_amount_60d_wan 是“万元”。
    # - 若两者同时存在，以 min_avg_amount_60d 为准（更低层/更明确）。
    if cfg.get("min_avg_amount_60d") is None and cfg.get("min_avg_amount_60d_wan") is not None:
        min_avg_amount_wan = _safe_float(cfg.get("min_avg_amount_60d_wan"))
        if min_avg_amount_wan is not None:
            cfg = dict(cfg)
            cfg["min_avg_amount_60d"] = min_avg_amount_wan * 10_000.0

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
        weights = {"avg_amount_60d": 0.30, "return_20d": -0.25, "volatility_20d": 0.60}
        score_field = "policy_score_explorer"

    degrade_reasons: list[str] = []
    user_weights = cfg.get("policy_weights")
    if isinstance(user_weights, dict):
        for k, v in user_weights.items():
            key = str(k)
            if key in _CANDIDATE_GENERATION_FORBIDDEN_STRUCTURE_FIELDS:
                degrade_reasons.append(f"unsupported_policy_weight:{key}")
                continue
            try:
                weights[key] = float(v)
            except (TypeError, ValueError, OverflowError):
                continue

    configured_weight_fields = [
        str(k)
        for k, w in weights.items()
        if isinstance(w, (int, float)) and float(w) != 0.0
    ]

    # 阈值过滤（可选）：缺字段则忽略并记录 degrade_reason
    thresholds: list[tuple[str, str, float]] = []
    for key, op in (
        ("min_avg_amount_60d", ">="),
        ("min_float_mv_billion", ">="),
        ("min_return_20d", ">="),
        ("max_volatility_20d", "<="),
    ):
        val = cfg.get(key)
        val_float = _safe_float(val)
        if val_float is None:
            continue
        thresholds.append((key, op, val_float))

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
        threshold_series = pd.to_numeric(filtered[col], errors="coerce")
        if op == ">=":
            filtered = filtered[threshold_series >= val]
        else:
            filtered = filtered[threshold_series <= val]

    if filtered.empty and thresholds:
        # 阈值把所有股票都过滤掉时，不返回空结果，回退到未过滤版本（避免“看起来正确但什么都没有”的误导）
        degrade_reasons.append("thresholds_filtered_all_rows")
        filtered = work

    scored = filtered.copy()
    contextual_zero_masks = _apply_contextual_zero_weight_gates(
        scored=scored,
        weights=weights,
        cfg=cfg,
        degrade_reasons=degrade_reasons,
    )

    score = pd.Series(0.0, index=scored.index, dtype=float)
    actual_used_fields: list[str] = []
    series_by_col: dict[str, pd.Series] = {}
    for col in configured_weight_fields:
        weight = float(weights.get(col, 0.0) or 0.0)
        series = _coerce_numeric_series(scored, col)
        if series is None:
            degrade_reasons.append(f"missing_column_for_weight:{col}")
            continue
        series_by_col[col] = series
        zero_mask = contextual_zero_masks.get(str(col))
        if zero_mask is not None:
            component = _weight_component(series, col=col, weight=weight)
            if component is None:
                continue
            component = component.mask(zero_mask, 0.0)
        else:
            component = _weight_component(series, col=col, weight=weight)
        if component is None:
            continue
        score = score + component
        if bool(series.notna().any()):
            actual_used_fields.append(str(col))

    ret = series_by_col.get("return_20d")
    if ret is not None and tt == "opportunistic":
        positive_ret = ret.fillna(0.0).clip(lower=0.0)
        negative_ret_abs = (-ret.fillna(0.0)).clip(lower=0.0)
        score = score + 0.55 * positive_ret - 0.95 * negative_ret_abs
    if ret is not None and tt == "explorer":
        positive_ret = ret.fillna(0.0).clip(lower=0.0)
        negative_ret_abs = (-ret.fillna(0.0)).clip(lower=0.0)
        score = score + 0.55 * negative_ret_abs - 0.15 * positive_ret

    scored["_policy_score"] = pd.to_numeric(score, errors="coerce")

    degrade_reason = "; ".join([r for r in degrade_reasons if r])
    # A policy can still produce a numeric score after silently losing part of
    # its configured inputs. Surface that partial loss to callers; only the
    # all-NaN branch below changes the fallback ranking behavior.
    degraded = bool(degrade_reasons) or bool(scored["_policy_score"].isna().all())
    if degraded:
        if bool(scored["_policy_score"].isna().all()):
            if degrade_reason:
                degrade_reason = f"{degrade_reason}; policy_score_all_nan"
            else:
                degrade_reason = "policy_score_all_nan"
            scored["_policy_score"] = pd.to_numeric(scored["avg_amount_60d"], errors="coerce")
            score_field = "avg_amount_60d"
            actual_used_fields = ["avg_amount_60d"]

    scored = scored.sort_values(
        by=["_policy_score", "symbol"],
        ascending=[False, True],
    )
    return scored, TraderUniversePolicyDecision(
        trader_type=tt,
        score_field=score_field,
        used_fields=sorted(dict.fromkeys(actual_used_fields)),
        role_contract_version=role_contract_version,
        role_identity=role_identity,
        divergence_seed_fields=divergence_seed_fields,
        degraded=degraded,
        degrade_reason=degrade_reason,
    )


__all__ = ["TraderUniversePolicyDecision", "rank_universe_for_trader"]
