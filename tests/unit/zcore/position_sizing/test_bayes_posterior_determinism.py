"""
文件路径：tests/unit/zcore/position_sizing/test_bayes_posterior_determinism.py
文件名：test_bayes_posterior_determinism.py
文件职责：
- Phase 1.5：验证 Bayes posterior 更新是确定性的（同样本集 -> 同输出）。
"""

from __future__ import annotations

from typing import get_type_hints


def test_bayes_posterior_public_readouts_use_json_dict() -> None:
    from zcore.position_sizing.bayes_posterior import (
        JsonDict,
        compute_edge_posterior,
        compute_win_posterior,
    )

    assert get_type_hints(compute_edge_posterior)["return"] == JsonDict
    assert get_type_hints(compute_win_posterior)["return"] == JsonDict


def test_edge_posterior_deterministic_wrt_sample_order() -> None:
    from zcore.position_sizing.bayes_posterior import BayesPosteriorConfig, compute_edge_posterior

    cfg = BayesPosteriorConfig(prior_mean=0.0, prior_n=3.0, z_lcb=1.28)
    xs1 = [0.05, -0.01, 0.02, 0.00, 0.03]
    xs2 = list(reversed(xs1))

    p1 = compute_edge_posterior(edges=xs1, cfg=cfg)
    p2 = compute_edge_posterior(edges=xs2, cfg=cfg)

    assert p1 == p2


def test_win_posterior_deterministic() -> None:
    from zcore.position_sizing.bayes_posterior import BayesPosteriorConfig, compute_win_posterior

    cfg = BayesPosteriorConfig(alpha0=1.0, beta0=1.0)
    p = compute_win_posterior(wins=7, losses=3, cfg=cfg)
    mean = p["mean"]
    assert isinstance(mean, float)
    assert mean == (1.0 + 7.0) / (1.0 + 1.0 + 7.0 + 3.0)


def test_shrink_factor_has_tradeable_floor() -> None:
    from zcore.position_sizing.bayes_posterior import shrink_factor_from_edge_lcb

    # Missing/negative evidence should not shrink into near-zero target positions
    # (A-share 100-lot rounding would otherwise lead to 0 trades).
    assert abs(shrink_factor_from_edge_lcb(edge_lcb=None, target_edge=0.02) - 0.70) < 1e-12
    # Mildly negative LCB should be less harsh than the "strongly negative" case.
    s = float(shrink_factor_from_edge_lcb(edge_lcb=-0.01, target_edge=0.02))
    assert 0.70 < s < 0.85


def test_shrink_factor_positive_edge_is_milder_than_nonpositive() -> None:
    from zcore.position_sizing.bayes_posterior import shrink_factor_from_edge_lcb

    # Edge just above 0 should not be punished as harshly as "missing/negative".
    s = float(shrink_factor_from_edge_lcb(edge_lcb=1e-6, target_edge=0.02))
    assert 0.85 <= s <= 1.0
