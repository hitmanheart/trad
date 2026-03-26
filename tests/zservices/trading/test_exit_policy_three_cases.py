"""
文件路径：tests/zservices/trading/test_exit_policy_three_cases.py
文件名：test_exit_policy_three_cases.py
文件职责：验证 Phase 1 ExitPolicy 的三种典型动作（keep/reduce/exit）与“证据不足必 shadow”语义。
"""

from __future__ import annotations

import json


def _write_json(path, obj) -> None:  # noqa: ANN001
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_exit_policy_three_actions_enforce_when_ready(tmp_path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
        apply_exit_policy_to_signals,
    )

    cal = {
        "schema_id": "score_return_calibration_v1",
        "window_end": "2026-02-28",
        "inputs": {"window_start": "2025-09-01", "window_ends_used": ["2026-02-28"]},
        "diagnostics": {
            "status": "success",
            "reason": "ok",
            "ready_for_governed_enforce": True,
            "n_windows": 16,
            "n_samples_total": 999,
            "samples_by_horizon": {"5": 90},
            "age_days": 3,
        },
        "results": {
            "default": {
                "5": {
                    "bucket_edges": [0.0, 0.34, 0.67, 1.0],
                    "overall": {"n_samples": 90},
                    "buckets": [
                        {
                            "bucket_id": "[0.00,0.34)",
                            "n_samples": 30,
                            "expected_net_return_mean": -0.01,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p50": -0.01,
                            "expected_net_return_p90": 0.01,
                        },
                        {
                            "bucket_id": "[0.34,0.67)",
                            "n_samples": 15,
                            "expected_net_return_mean": -0.001,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p50": -0.001,
                            "expected_net_return_p90": 0.02,
                        },
                        {
                            "bucket_id": "[0.67,1.00]",
                            "n_samples": 30,
                            "expected_net_return_mean": 0.01,
                            "expected_net_return_p10": -0.01,
                            "expected_net_return_p50": 0.01,
                            "expected_net_return_p90": 0.03,
                        },
                    ],
                }
            }
        },
    }
    p = tmp_path / "cal.json"
    _write_json(p, cal)

    signals = {
        "AAA": {"symbol": "AAA", "policy_entry_score": 0.20, "target_position": 0.10},
        "BBB": {"symbol": "BBB", "policy_entry_score": 0.50, "target_position": 0.20},
        "CCC": {"symbol": "CCC", "policy_entry_score": 0.90, "target_position": 0.30},
    }

    out, diag = apply_exit_policy_to_signals(
        as_of_date="2026-03-02",
        signals=signals,
        apply_mode_requested="enforce",
        horizon_days=5,
        calibration_path=str(p),
        require_ack=False,
        ack_item_id=None,
    )

    assert diag["apply_mode_effective"] == "enforce"
    assert out["AAA"]["target_position"] == 0.0  # exit
    assert abs(out["BBB"]["target_position"] - 0.10) < 1e-12  # reduce to 50%
    assert abs(out["CCC"]["target_position"] - 0.30) < 1e-12  # keep
    assert diag["summary"]["action_counts"]["exit"] == 1
    assert diag["summary"]["action_counts"]["reduce"] == 1
    assert diag["summary"]["action_counts"]["keep"] == 1
    assert diag["effects"]["changed_symbols_count"] == 2


def test_exit_policy_fail_closed_shadow_when_not_ready(tmp_path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
        apply_exit_policy_to_signals,
    )

    cal = {
        "window_end": "2026-02-28",
        "inputs": {"window_start": "2025-09-01", "window_ends_used": ["2026-02-28"]},
        "diagnostics": {
            "status": "insufficient_calibration_data",
            "reason": "too_few_total_samples",
            "ready_for_governed_enforce": False,
            "n_windows": 2,
            "n_samples_total": 10,
            "samples_by_horizon": {"5": 10},
        },
        "results": {"default": {"5": {"bucket_edges": [0.0, 1.0], "overall": {"n_samples": 0}, "buckets": []}}},
    }
    p = tmp_path / "cal.json"
    _write_json(p, cal)

    signals = {"AAA": {"symbol": "AAA", "policy_entry_score": 0.20, "target_position": 0.10}}
    out, diag = apply_exit_policy_to_signals(
        as_of_date="2026-03-02",
        signals=signals,
        apply_mode_requested="enforce",
        horizon_days=5,
        calibration_path=str(p),
        require_ack=False,
        ack_item_id=None,
    )

    # Must not silently "enforce" when not ready.
    assert diag["apply_mode_effective"] == "shadow"
    assert out["AAA"]["target_position"] == 0.10
    assert diag["effects"]["changed_symbols_count"] == 0
