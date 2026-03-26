"""
文件路径：tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py
文件名：test_position_sizing_posterior_stale_guard.py
文件职责：
- Phase 1.5：回归保护：当 posterior/calibration 证据对 as_of_date 过期时，bayes_kelly 必须显式降级，
  不得继续影响当日目标仓位（避免用旧证据害你亏钱）。
"""

from __future__ import annotations

from typing import Any


class _Cfg:
    max_position_size = 0.4
    target_gross_exposure = 1.0


def _vol_evidence() -> dict[str, Any]:
    return {
        "status": "success",
        "lookback_days": 60,
        "annualized_volatility_by_symbol": {"AAA.SZ": 0.3},
    }


def test_bayes_kelly_degrades_when_posterior_stale_vs_as_of_date() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    # as_of_date is "today" in this test; posterior is far in the past -> should stale.
    as_of = "2026-03-03"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "20": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-01-01",  # stale vs as_of
            "posteriors": {
                "trend": {"20": {"edge": {"lcb": 0.03}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.3,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "degraded"
    assert str(diag.get("mode_effective")) == "kelly_cap_only"
    assert "stale_posterior_by_as_of_date" in str(diag.get("reason") or "")

    ps = (diag.get("per_symbol") or {}).get("AAA.SZ") or {}
    assert ps.get("posterior_shrink") is None

    # Still deterministic cap behavior (kelly_cap_only path): should not amplify.
    assert float(out["AAA.SZ"]["target_position"]) <= 0.3 + 1e-12


def test_bayes_kelly_bucket_p10_can_shrink_without_claiming_low_posterior() -> None:
    """
    人话：当“分桶里最差的 10% 情况（p10）”显示可能亏钱时，应允许 bayes_kelly 少买一点，
    且 diagnostics 里要明确写“是分桶导致的收缩”，不能误写成“posterior 低”。
    """
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    as_of = "2026-03-02"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {
                "trend": {"60": {"edge": {"lcb": 0.03}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.3,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "success"
    assert str(diag.get("mode_effective")) == "bayes_kelly"

    ps = (diag.get("per_symbol") or {}).get("AAA.SZ") or {}
    assert abs(float(ps.get("posterior_shrink") or 0.0) - 1.0) < 1e-9
    assert abs(float(ps.get("bucket_shrink") or 0.0) - 0.70) < 1e-9
    assert "shrink_by_low_bucket_p10" in (ps.get("reasons") or [])
    assert "shrink_by_low_posterior" not in (ps.get("reasons") or [])

    # bucket_shrink=0.70 should apply to base target.
    assert abs(float(out["AAA.SZ"]["target_position"]) - 0.21) < 1e-9


def test_bayes_kelly_can_boost_a_bit_when_posterior_is_strongly_positive() -> None:
    """
    人话：当后验证据非常强（LCB 远大于 target_edge）时，允许“轻微加仓”来争取更赚钱；
    但仍必须受 kelly_cap 限制，避免无限放大风险。
    """
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    as_of = "2026-03-02"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            # p10>0 => bucket 不触发 shrink
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {
                # lcb >= 2*target_edge(0.02) => should boost
                "trend": {"60": {"edge": {"lcb": 0.06}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.10,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "success"
    assert str(diag.get("mode_effective")) == "bayes_kelly"
    ps = (diag.get("per_symbol") or {}).get("AAA.SZ") or {}
    assert abs(float(ps.get("posterior_scale") or 0.0) - 1.05) < 1e-9
    assert abs(float(ps.get("posterior_shrink") or 0.0) - 1.0) < 1e-9
    assert "boost_by_high_posterior" in (ps.get("reasons") or [])

    # base 0.10 -> boosted to 0.105 (cap is 0.4 so no cap binding here)
    assert abs(float(out["AAA.SZ"]["target_position"]) - 0.105) < 1e-9
