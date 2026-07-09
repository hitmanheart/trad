"""
文件路径：share/utils/market_env_gating_adapter.py
文件名：market_env_gating_adapter.py
文件职责：
- 将 MarketEnvJudge 输出的 probability_distribution（11类）薄适配为 MoE GatingNetwork 所需的 state_probabilities（4维）；
- 仅做维度/字段适配，不引入新的业务判断规则（避免脑裂）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def coerce_state_probabilities_4(market_env: Mapping[str, object] | None) -> list[float]:
    """Return 4-dim state_probabilities for gating: [trending, choppy, volatile, stable].

    Input sources (best-effort):
    - market_env["state_probabilities"]: list[4] or dict[str,float]
    - market_env["probability_distribution"]: dict[str,float] (MarketEnvironment.value -> prob)

    Facts-only:
    - If parsing fails -> uniform [0.25]*4
    - No downloading / no model inference.
    """
    if not isinstance(market_env, Mapping):
        return [0.25, 0.25, 0.25, 0.25]

    raw = market_env.get("state_probabilities")
    if isinstance(raw, list) and len(raw) == 4:
        out: list[float] = []
        ok = True
        for x in raw:
            try:
                out.append(float(x))
            except (TypeError, ValueError, OverflowError):
                ok = False
                break
        if ok:
            return out

    # dict-form state_probabilities / probability_distribution -> aggregate
    dist: Mapping[object, object] | None = None
    if isinstance(raw, Mapping):
        dist = raw
    else:
        raw_dist = market_env.get("probability_distribution")
        if isinstance(raw_dist, Mapping):
            dist = raw_dist

    if not isinstance(dist, Mapping) or not dist:
        return [0.25, 0.25, 0.25, 0.25]

    trending_keys = {"bull_market", "bear_market", "trend_up", "trend_down"}
    choppy_keys = {"range_bound", "calm_sideways"}
    volatile_keys = {"volatile_sideways", "high_volatility", "volatile"}
    stable_keys = {"low_volatility", "neutral", "unknown", "stable"}

    sums = {"trending": 0.0, "choppy": 0.0, "volatile": 0.0, "stable": 0.0}
    for k, v in dist.items():
        key = str(getattr(k, "value", k))
        prob = _safe_float(v)
        if prob is None:
            continue

        if key in trending_keys:
            sums["trending"] += prob
        elif key in volatile_keys:
            sums["volatile"] += prob
        elif key in choppy_keys:
            sums["choppy"] += prob
        elif key in stable_keys:
            sums["stable"] += prob
        else:
            # 未知环境：保守放入 stable（避免信息丢失导致全落空）
            sums["stable"] += prob

    total = sums["trending"] + sums["choppy"] + sums["volatile"] + sums["stable"]
    if total <= 0.0:
        return [0.25, 0.25, 0.25, 0.25]
    return [
        float(sums["trending"] / total),
        float(sums["choppy"] / total),
        float(sums["volatile"] / total),
        float(sums["stable"] / total),
    ]


__all__ = ["coerce_state_probabilities_4"]
