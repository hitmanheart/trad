"""
文件路径：tests/unit/zservices/test_exit_policy_diagnostics.py
文件名：test_exit_policy_diagnostics.py
文件职责：ExitPolicy（Phase 1）diagnostics-only 的轻量单测（不跑回测、不触网）。
"""

from __future__ import annotations

import json
from pathlib import Path


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _write_calibration(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "schema_id": "score_return_calibration_v1",
        "window_end": "2026-02-01",
        "diagnostics": {
            "status": "success",
            "reason": "ok",
            "ready_for_governed_enforce": True,
            "n_windows": 8,
            "n_samples_total": 999,
            "samples_by_horizon": {"5": 999},
        },
        "results": {
            "default": {
                "5": {
                    "bucket_edges": [0.0, 0.2, 0.8, 1.0],
                    "overall": {"n_samples": 16},
                    "buckets": [
                        {
                            "bucket_id": "[0.00,0.20)",
                            "n_samples": 10,
                            "expected_net_return_mean": -0.01,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p50": -0.01,
                            "expected_net_return_p90": 0.02,
                            "uncertainty_std": 0.1,
                            "uncertainty_se": 0.03,
                        },
                        {
                            "bucket_id": "[0.20,0.80)",
                            "n_samples": 0,
                        },
                        {
                            "bucket_id": "[0.80,1.00]",
                            "n_samples": 6,
                            "expected_net_return_mean": 0.03,
                            "expected_net_return_p10": -0.02,
                            "expected_net_return_p50": 0.02,
                            "expected_net_return_p90": 0.08,
                            "uncertainty_std": 0.2,
                            "uncertainty_se": 0.08,
                        },
                    ],
                }
            }
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_exit_policy_diagnostics_reads_calibration_and_bucketizes(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
        generate_exit_policy_diagnostics,
    )

    cal = tmp_path / "score_return_calibration_last.json"
    _write_calibration(cal)

    out = generate_exit_policy_diagnostics(
        as_of_date="2026-03-02",
        signals={
            "AAA.SZ": {"policy_entry_score": 0.90},
            "BBB.SZ": {"confidence": 0.10},
        },
        apply_mode_requested="enforce",
        horizon_days=5,
        calibration_path=str(cal),
    )

    assert out.get("facts_only") is True
    # Diagnostics wrapper is shadow-only and must not depend on ack state.
    assert out.get("status") == "shadow"
    assert out.get("apply_mode_effective") == "shadow"
    assert out.get("calibration_window_end") == "2026-02-01"
    assert out.get("ready_for_governed_enforce") is True

    per = out.get("per_symbol")
    assert isinstance(per, dict) and per

    a = per.get("AAA.SZ")
    assert isinstance(a, dict)
    assert a.get("bucket_id") == "[0.80,1.00]"
    assert a.get("n_samples_bucket") == 6
    assert abs(_require_float(a.get("expected_net_return_mean")) - 0.03) < 1e-12
    assert a.get("action_is_shadow_only") is True

    b = per.get("BBB.SZ")
    assert isinstance(b, dict)
    assert b.get("bucket_id") == "[0.00,0.20)"
    assert b.get("n_samples_bucket") == 10


def test_exit_policy_diagnostics_fail_closed_when_missing_calibration(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
        generate_exit_policy_diagnostics,
    )

    missing = tmp_path / "nope.json"
    out = generate_exit_policy_diagnostics(
        as_of_date="2026-03-02",
        signals={"AAA.SZ": {"policy_entry_score": 0.9}},
        apply_mode_requested="enforce",
        horizon_days=5,
        calibration_path=str(missing),
    )
    assert out.get("status") == "skipped"
    assert out.get("reason") == "missing_score_return_calibration"


def test_exit_policy_apply_enforce_when_ack_not_required(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
        apply_exit_policy_to_signals,
    )

    cal = tmp_path / "score_return_calibration_last.json"
    _write_calibration(cal)

    signals = {
        "AAA.SZ": {"target_position": 0.10, "policy_entry_score": 0.90},
        "BBB.SZ": {"target_position": 0.08, "confidence": 0.10},
    }
    sig2, diag = apply_exit_policy_to_signals(
        as_of_date="2026-03-02",
        signals=signals,
        apply_mode_requested="enforce",
        horizon_days=5,
        calibration_path=str(cal),
        require_ack=False,
    )

    assert diag.get("apply_mode_effective") == "enforce"
    assert diag.get("status") == "success"
    assert isinstance(sig2, dict) and sig2
    # Cap-down only: must not increase.
    aaa_signal = _require_json_dict(sig2["AAA.SZ"])
    bbb_signal = _require_json_dict(sig2["BBB.SZ"])
    assert _require_float(aaa_signal["target_position"]) <= 0.10
    assert _require_float(bbb_signal["target_position"]) <= 0.08
