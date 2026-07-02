"""
文件路径：zcore/position_sizing/bayes_posterior.py
文件名：bayes_posterior.py
文件职责：
- Phase 1.5：提供"贝叶斯后验（posterior）"的确定性更新与摘要计算（facts-only 上层负责取数）。

设计约束（来自 DESIGN.md / PROJECT_CONTRACTS）：
- 必须 deterministic（同输入同输出），不得依赖随机数；
- 只做纯计算（不读写文件、不访问网络），便于单元测试与回放复现；
- 输出必须可解释：给出样本量、胜率后验、优势(edge)的均值/不确定性下界等。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import erf, sqrt
from typing import Any


def _try_float(v: object) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except (ValueError, OverflowError):
            return None
    return None


def _valid_floats(values: Iterable[object]) -> list[float]:
    out: list[float] = []
    for value in values:
        parsed = _try_float(value)
        if parsed is not None:
            out.append(parsed)
    return out


def _mean(xs: list[float]) -> float | None:
    if not xs:
        return None
    return float(sum(xs)) / float(len(xs))


def _variance(xs: list[float]) -> float | None:
    # Sample variance (ddof=1) to avoid under-estimating uncertainty.
    if len(xs) < 2:
        return None
    m = _mean(xs)
    if m is None:
        return None
    s2 = sum((float(x) - float(m)) ** 2 for x in xs) / float(len(xs) - 1)
    return float(s2)


def _stdev(xs: list[float]) -> float | None:
    v = _variance(xs)
    if v is None:
        return None
    if v < 0:
        return None
    return sqrt(float(v))


def _normal_cdf(z: float) -> float:
    # Standard normal CDF approximation via erf (no scipy dependency).
    return 0.5 * (1.0 + erf(float(z) / sqrt(2.0)))


@dataclass(frozen=True)
class BayesPosteriorConfig:
    # Shrinkage prior for edge mean: treat as prior_n pseudo-observations at prior_mean.
    prior_mean: float = 0.0
    prior_n: float = 3.0

    # Win-rate (P(win)) prior: Beta(alpha0, beta0).
    alpha0: float = 1.0
    beta0: float = 1.0

    # One-sided "conservative lower bound" multiplier for mean edge (mean - z * SE).
    # z=1.28 ~ 90% one-sided; z=1.0 ~ ~84% one-sided. Keep it simple & conservative.
    z_lcb: float = 1.28


def compute_win_posterior(*, wins: int, losses: int, cfg: BayesPosteriorConfig) -> dict[str, Any]:
    w = int(max(0, int(wins)))
    losses_count = int(max(0, int(losses)))
    a = float(cfg.alpha0) + float(w)
    b = float(cfg.beta0) + float(losses_count)
    mean = float(a / (a + b)) if (a + b) > 0 else 0.5
    return {
        "alpha": float(a),
        "beta": float(b),
        "mean": float(mean),
        "wins": int(w),
        "losses": int(losses_count),
    }


def compute_edge_posterior(*, edges: Iterable[float], cfg: BayesPosteriorConfig) -> dict[str, Any]:
    xs = _valid_floats(edges)
    n = int(len(xs))
    m = _mean(xs)
    sd = _stdev(xs)

    # Shrunk mean: (prior_n * prior_mean + n * mean) / (prior_n + n)
    prior_n = float(max(0.0, float(cfg.prior_n)))
    prior_mean = float(cfg.prior_mean)
    if m is None:
        m_shrunk = None
    else:
        denom = prior_n + float(n)
        m_shrunk = float((prior_n * prior_mean + float(n) * float(m)) / denom) if denom > 0 else float(m)

    se = None
    if sd is not None and n > 0:
        se = float(sd / (float(n) ** 0.5))

    lcb = None
    if m_shrunk is not None and se is not None:
        lcb = float(m_shrunk - float(cfg.z_lcb) * float(se))

    # A lightweight "prob(edge>0)" approximation using Normal(mean, se).
    # This is for explanation only; not treated as a strict statistical guarantee.
    prob_edge_positive = None
    if m_shrunk is not None and se is not None and se > 0:
        prob_edge_positive = float(1.0 - _normal_cdf((0.0 - float(m_shrunk)) / float(se)))
    elif m_shrunk is not None and se == 0:
        prob_edge_positive = 1.0 if float(m_shrunk) > 0 else 0.0

    return {
        "n": int(n),
        "mean_raw": float(m) if m is not None else None,
        "mean_shrunk": float(m_shrunk) if m_shrunk is not None else None,
        "stdev": float(sd) if sd is not None else None,
        "se": float(se) if se is not None else None,
        "lcb": float(lcb) if lcb is not None else None,
        "prob_edge_positive_approx": float(prob_edge_positive) if prob_edge_positive is not None else None,
        "cfg": {
            "prior_mean": float(cfg.prior_mean),
            "prior_n": float(cfg.prior_n),
            "z_lcb": float(cfg.z_lcb),
        },
    }


def shrink_factor_from_edge_lcb(*, edge_lcb: float | None, target_edge: float = 0.02) -> float:
    """
    Map conservative edge estimate into a shrink factor in [0.1, 1.0].

    人话：如果"保守下界"仍然不错，就更敢给仓位；如果下界<=0，就明显收缩仓位防止亏钱。
    """
    if edge_lcb is None:
        # Missing evidence -> be conservative but do not kill tradability (A-share 100-lot rounding).
        return 0.70
    te = float(abs(target_edge)) if float(target_edge) != 0 else 0.02
    lcb = float(edge_lcb)
    if lcb <= -float(te):
        # Strongly negative conservative edge -> shrink hard (but keep a tradeable floor).
        # This is the "fail-closed" behavior: avoid increasing exposure when evidence says it's losing.
        return 0.70
    if lcb <= 0.0:
        # Mildly negative LCB: do NOT punish as harshly as "strongly negative".
        #
        # 人话：LCB 只是在 0 附近小幅为负时，直接一刀切 0.70 会过度保守，容易在趋势行情里少赚。
        # 这里把 (-target_edge, 0] 平滑映射到 [0.70, 0.85]，让策略"稍微保守"而不是"长期 7 折仓位"。
        x = float(max(0.0, min(1.0, (lcb + float(te)) / float(te))))  # lcb=-te => 0; lcb=0 => 1
        return float(0.70 + 0.15 * x)
    # Positive but below target: apply a *milder* shrink than the "non-positive" case.
    #
    # 人话：不是只要没到 target_edge 就一刀切 0.70，
    # 而是"稍微保守一点"，避免长期把仓位压太低导致少赚。
    #
    # Range: [0.85, 1.0] for (0, target_edge); and 1.0 when >= target_edge.
    x = float(max(0.0, min(1.0, float(edge_lcb) / float(te))))
    return float(0.85 + 0.15 * x)


def scale_factor_from_edge_lcb(
    *,
    edge_lcb: float | None,
    target_edge: float = 0.02,
    boost_max: float = 1.05,
    boost_start_multiple: float = 2.0,
) -> float:
    """
    Map conservative edge estimate into a position scale factor.

    - shrink part: use shrink_factor_from_edge_lcb (<=1.0)
    - boost part (optional): when evidence is *strongly* positive, allow a tiny boost (>1.0),
      still capped by kelly_cap in the consumer.

    人话：证据很差就少买（防亏）；证据非常强时可以"稍微多买一点"，争取更赚钱，但幅度要小且有上限。
    """
    base = float(shrink_factor_from_edge_lcb(edge_lcb=edge_lcb, target_edge=target_edge))
    if edge_lcb is None:
        return float(base)
    te = float(abs(target_edge)) if float(target_edge) != 0 else 0.02
    start = float(max(0.0, float(boost_start_multiple))) * float(te)
    if start > 0 and float(edge_lcb) >= start:
        # Keep it simple and bounded (high cost-effective, low risk).
        return float(max(0.0, min(float(boost_max), float(base) * float(boost_max))))
    return float(base)


__all__ = [
    "BayesPosteriorConfig",
    "compute_edge_posterior",
    "compute_win_posterior",
    "shrink_factor_from_edge_lcb",
    "scale_factor_from_edge_lcb",
]
