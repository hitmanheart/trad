"""
文件路径：tests/unit/zservices/test_phase0_position_sizing_and_rebalance_scheduler.py
文件名：test_phase0_position_sizing_and_rebalance_scheduler.py
文件职责：
- 验证 Phase 0 的两个纯算法模块：
  - PositionSizer（kelly_cap_only：波动率 cap）
  - RebalanceScheduler（static_urgency_v1：分批推进）

注意（测试语义优先）：
- 这些测试只验证确定性与契约字段，不验证"是否更赚钱"。赚钱需 offline_eval 统一口径评估。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import pytest


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _required_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _required_dict_rows(value: object) -> list[dict[str, object]]:
    rows = _required_list(value)
    assert all(isinstance(row, dict) for row in rows)
    return [row for row in rows if isinstance(row, dict)]


def _required_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


class _DummyCfg:
    def __init__(
        self,
        *,
        max_position_size: float = 0.1,
        target_gross_exposure: float = 1.0,
        position_sizing_candidate_behavior_allowed_override: bool = False,
    ) -> None:
        self.max_position_size = float(max_position_size)
        self.target_gross_exposure = float(target_gross_exposure)
        self.position_sizing_candidate_behavior_allowed_override = bool(
            position_sizing_candidate_behavior_allowed_override
        )


def _cfg(
    *,
    max_position_size: float = 0.1,
    target_gross_exposure: float = 1.0,
    position_sizing_candidate_behavior_allowed_override: bool = False,
) -> _DummyCfg:
    return _DummyCfg(
        max_position_size=max_position_size,
        target_gross_exposure=target_gross_exposure,
        position_sizing_candidate_behavior_allowed_override=position_sizing_candidate_behavior_allowed_override,
    )


def test_governed_inverse_vol_blocks_when_volatility_evidence_missing() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_inverse_vol_governance import (
        _apply_inverse_vol_governance_to_signals,
    )

    signals: dict[str, dict[str, object]] = {
        "AAA": {"target_position": 0.20},
        "BBB": {"target_position": 0.10},
    }
    out, diag = _apply_inverse_vol_governance_to_signals(
        signals=signals,
        vol_evidence={
            "status": "success",
            "annualized_volatility_by_symbol": {"AAA": 0.20},
        },
        cfg=_cfg(max_position_size=0.30, target_gross_exposure=1.0),
        cap=1.0,
    )

    assert out == {}
    assert diag["status"] == "blocked"
    assert diag["reason"] == "inverse_vol_evidence_missing_no_synthetic_weights"
    assert diag["vol_mode"] == "blocked_missing_volatility"
    assert diag["missing_vol_symbols"] == ["BBB"]
    assert diag["weights_by_symbol"] == {}
    assert diag["final_target_position_by_symbol"] == {}


def test_position_sizer_off_is_noop() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {"000001.SZ": {"target_position": 0.1}}
    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence=None,
        mode_requested="off",
        apply_mode_requested="enforce",
    )
    assert out == signals
    assert diag["status"] == "disabled"
    assert diag["mode_effective"] == "off"


def test_position_sizer_bayes_does_not_implicitly_read_retired_global_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_position_sizing as module,
    )

    legacy_calibration = tmp_path / "score_return_calibration_last.json"
    legacy_posterior = tmp_path / "position_sizing_posterior_last.json"
    legacy_calibration.write_text('{"diagnostics":{"ready_for_governed_enforce":true}}', encoding="utf-8")
    legacy_posterior.write_text('{"governed":{"diagnostics":{"ready_for_governed_enforce":true}}}', encoding="utf-8")

    signals: dict[str, dict[str, object]] = {"AAA": {"target_position": 0.1}}
    out, diag = module._apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=_cfg(max_position_size=0.1, position_sizing_candidate_behavior_allowed_override=True),
        signals=signals,
        vol_evidence=None,
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
    )

    assert out == signals
    assert diag["status"] in {"degraded", "blocked"}
    assert _required_dict(diag["bayes_gate"])["reason"] == "missing_score_return_calibration"


def test_position_sizer_kelly_cap_only_caps_high_vol_when_enforce() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {
        "AAA": {"target_position": 0.1},
        "BBB": {"target_position": 0.1},
    }
    vol_evidence: dict[str, object] = {
        "status": "success",
        "annualized_volatility_by_symbol": {"AAA": 0.2, "BBB": 0.4},  # median=0.3
    }
    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="kelly_cap_only",
        apply_mode_requested="enforce",
    )
    # AAA vol below median -> multiplier clipped to 1.0 -> no cap beyond cfg.max_position_size
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.1) < 1e-9
    # BBB vol above median -> cap to 0.1*(0.3/0.4)=0.075
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.075) < 1e-9
    assert diag["status"] == "success"
    assert diag["apply_mode_effective"] == "enforce"
    assert "BBB" in _required_dict(diag["per_symbol"])


def test_position_sizer_reads_learning_intent_successor_candidate_as_diagnostics_only() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.2)
    signals = {
        "AAA": {
            "target_position": 0.10,
            "local_intended_target_position_before_position_sizing": 0.20,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "local_action_intent_before_h3_team_gate_orders": "increase",
            "learning_intent_successor_candidate_readonly_sample": {
                "status": "readonly_candidate_sample_not_released",
                "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                "release_allowed_now": False,
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "release_allowed_now": False,
                "used_for_behavior": False,
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
            "reward": 1.23,
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "rl_label_kept",
        },
    }
    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.3}},
        mode_requested="kelly_cap_only",
        apply_mode_requested="enforce",
    )

    out_aaa = _required_dict(out["AAA"])
    signal_aaa = signals["AAA"]
    assert abs(_required_float(out_aaa["target_position"]) - 0.10) < 1e-9
    assert out_aaa["local_intended_target_position_before_position_sizing"] == signal_aaa["local_intended_target_position_before_position_sizing"]
    assert out_aaa["local_urgency_before_rebalance_scheduler"] == signal_aaa["local_urgency_before_rebalance_scheduler"]
    assert out_aaa["local_action_intent_before_h3_team_gate_orders"] == signal_aaa["local_action_intent_before_h3_team_gate_orders"]
    assert "trader_intended_target_position" not in out_aaa
    assert "urgency" not in out_aaa
    assert "trader_local_action_intent" not in out_aaa
    assert out_aaa["reward"] == signal_aaa["reward"]
    assert out_aaa["observation"] == signal_aaa["observation"]
    assert out_aaa["action_space"] == signal_aaa["action_space"]
    assert out_aaa["training_label"] == signal_aaa["training_label"]
    diag_aaa = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    trace = _required_dict(diag_aaa["learning_intent_successor_candidate_readonly_trace"])
    assert trace["status"] == "readable_not_released"
    assert trace["consumer"] == "position_sizing"
    assert trace["candidate_sample_complete"] is True
    assert trace["candidate_local_intended_target_position_before_position_sizing"] == 0.20
    assert trace["used_for_behavior"] is False
    assert trace["release_allowed_now"] is False
    shadow_trace = _required_dict(diag_aaa["learning_intent_independent_producer_shadow_trace"])
    assert shadow_trace["status"] == "readable_shadow_not_released"
    assert shadow_trace["consumer"] == "position_sizing"
    assert shadow_trace["candidate_local_intended_target_position_before_position_sizing"] == 0.16
    assert shadow_trace["current_local_intended_target_position_before_position_sizing"] == 0.20
    assert shadow_trace["current_local_urgency_before_rebalance_scheduler"] == 0.8
    assert shadow_trace["used_for_behavior"] is False
    assert shadow_trace["release_allowed_now"] is False
    shadow_precheck = _required_dict(shadow_trace["behavior_release_precheck"])
    assert shadow_precheck["status"] == "blocked_shadow_diff_detected"
    assert shadow_precheck["behavior_source_switch_allowed_now"] is False
    assert abs(_required_float(shadow_precheck["target_position_delta_vs_current_local_intent"]) + 0.04) < 1e-9
    assert abs(_required_float(shadow_precheck["urgency_delta_vs_current_local_intent"]) + 0.16) < 1e-9
    assert abs(_required_float(shadow_precheck["target_position_delta_vs_current_formal_intent"]) + 0.04) < 1e-9
    assert abs(_required_float(shadow_precheck["urgency_delta_vs_current_formal_intent"]) + 0.16) < 1e-9
    assert "reward" in _required_list(shadow_precheck["must_not_change"])
    assert abs(_required_float(diag_aaa["final_target_position"]) - 0.10) < 1e-9


def test_position_sizer_learning_intent_guard_uses_policy_original_reference() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals = {
        "AAA": {
            "target_position": 0.03,
            "policy_applied": True,
            "policy_original_target_position": 0.10,
            "local_intended_target_position_before_position_sizing": 0.20,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "local_action_intent_before_h3_team_gate_orders": "increase",
            "source_traders": ["stable"],
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.3}},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "passed"
    assert guard["baseline_source"] == "policy_original_target_position"
    assert abs(_required_float(guard["baseline_target_position"]) - 0.10) < 1e-9
    assert abs(_required_float(guard["candidate_target_position_raw"]) - 0.20) < 1e-9
    assert abs(_required_float(guard["candidate_target_position_after_cap"]) - 0.10) < 1e-9
    assert diag["apply_mode_effective"] == "enforce"
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.03) < 1e-9
    assert "candidate_target_raise_retired_formal_behavior" in _required_list(row["reasons"])


def test_position_sizer_shadow_does_not_change_targets_but_emits_diagnostics() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {"BBB": {"target_position": 0.1}}
    vol_evidence: dict[str, object] = {
        "status": "success",
        "annualized_volatility_by_symbol": {"BBB": 0.4},
    }
    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="kelly_cap_only",
        apply_mode_requested="shadow",
    )
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.1) < 1e-9
    assert diag["apply_mode_effective"] == "shadow"
    assert "BBB" in _required_dict(diag["per_symbol"])


def test_position_sizer_auto_policy_from_future_fail_closed_to_kelly() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {"BBB": {"target_position": 0.1}}
    vol_evidence: dict[str, object] = {"status": "success", "annualized_volatility_by_symbol": {"BBB": 0.4}}
    policy: dict[str, object] = {
        "status": "ok",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": True},
        "decision": {"mode_selected": "bayes_kelly", "reason": "test"},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-02-01",  # earlier than window_end_max -> future vs as_of_date
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="auto",
        apply_mode_requested="enforce",
        mode_policy_evidence=policy,
    )
    # Fail-closed: must fall back to safe baseline without using future evidence.
    assert diag["mode_requested"] == "auto"
    assert diag["mode_effective"] == "kelly_cap_only"
    assert diag["status"] == "degraded"
    assert "auto_policy_from_future_default_kelly_cap_only" in str(diag.get("reason") or "")
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.1) < 1e-9


def test_position_sizer_auto_policy_stale_fail_closed_to_kelly() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {"BBB": {"target_position": 0.1}}
    vol_evidence: dict[str, object] = {"status": "success", "annualized_volatility_by_symbol": {"BBB": 0.4}}
    policy: dict[str, object] = {
        "status": "ok",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": True},
        "decision": {"mode_selected": "kelly_cap_only", "reason": "test"},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-04-01",  # age_days=30 > max_age_days
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="auto",
        apply_mode_requested="enforce",
        mode_policy_evidence=policy,
    )
    assert diag["mode_effective"] == "kelly_cap_only"
    assert diag["status"] == "degraded"
    assert "auto_policy_stale_default_kelly_cap_only" in str(diag.get("reason") or "")
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.1) < 1e-9


def test_position_sizer_auto_policy_not_ready_fail_closed_to_kelly() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(max_position_size=0.1)
    signals: dict[str, dict[str, object]] = {"BBB": {"target_position": 0.1}}
    vol_evidence: dict[str, object] = {"status": "success", "annualized_volatility_by_symbol": {"BBB": 0.4}}
    policy: dict[str, object] = {
        "status": "partial_error",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": False},
        "decision": {"mode_selected": "bayes_kelly", "reason": "test"},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="auto",
        apply_mode_requested="enforce",
        mode_policy_evidence=policy,
    )
    assert diag["mode_effective"] == "kelly_cap_only"
    assert diag["status"] == "degraded"
    assert "auto_policy_not_ready_default_kelly_cap_only" in str(diag.get("reason") or "")
    auto_res = _required_dict(diag.get("auto_mode_resolution"))
    assert auto_res.get("status") == "degraded"
    assert auto_res.get("selected_mode_by_policy") == "bayes_kelly"
    assert auto_res.get("selected_mode_applied") == "kelly_cap_only"
    assert auto_res.get("policy_ready_for_governed_enforce") is False
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.1) < 1e-9


def test_position_sizer_auto_policy_ready_applies_bayes_kelly_without_touching_rl_fields() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(
        max_position_size=0.4,
        position_sizing_candidate_behavior_allowed_override=True,
    )
    signals: dict[str, dict[str, object]] = {
        "AAA": {
            "target_position": 0.10,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
            "reward": 1.23,
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "rl_label_kept",
        }
    }
    vol_evidence: dict[str, object] = {"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.3}}
    policy: dict[str, object] = {
        "status": "ok",
        "inputs": {"max_age_days": 21},
        "evidence": {"window_end_max": "2026-03-02"},
        "diagnostics": {"ready_for_governed_enforce": True},
        "decision": {"mode_selected": "bayes_kelly", "reason": "manual_authorized_small_scope"},
    }
    calibration: dict[str, object] = {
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
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }
    posterior: dict[str, object] = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}},
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="auto",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
        mode_policy_evidence=policy,
    )

    assert diag["mode_requested"] == "auto"
    assert diag["mode_effective"] == "bayes_kelly"
    assert diag["apply_mode_effective"] == "enforce"
    auto_res = _required_dict(diag.get("auto_mode_resolution"))
    assert auto_res.get("status") == "success"
    assert auto_res.get("selected_mode_by_policy") == "bayes_kelly"
    assert auto_res.get("selected_mode_applied") == "bayes_kelly"
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.10) < 1e-9
    assert out_aaa["reward"] == signals["AAA"]["reward"]
    assert out_aaa["observation"] == signals["AAA"]["observation"]
    assert out_aaa["action_space"] == signals["AAA"]["action_space"]
    assert out_aaa["training_label"] == signals["AAA"]["training_label"]


def test_position_sizer_bayes_gate_exposes_calibration_shortage_reason() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    cfg = _cfg(
        max_position_size=0.1,
        position_sizing_candidate_behavior_allowed_override=True,
    )
    signals: dict[str, dict[str, object]] = {"BBB": {"target_position": 0.08, "trader_weights": {"trend": 1.0}}}
    vol_evidence: dict[str, object] = {"status": "success", "annualized_volatility_by_symbol": {"BBB": 0.2}}
    calibration: dict[str, object] = {
        "diagnostics": {
            "status": "insufficient_calibration_data",
            "reason": "too_few_total_samples",
            "ready_for_governed_enforce": False,
            "n_samples_total": 191,
            "samples_by_horizon": {"5": 112, "20": 79, "60": 0},
            "skipped": {"missing_score": 182},
        }
    }
    posterior: dict[str, object] = {
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
        "governed": {"window_end_latest": "2026-04-03"},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-04-04",
        cfg=cfg,
        signals=signals,
        vol_evidence=vol_evidence,
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )
    assert diag["mode_effective"] == "kelly_cap_only"
    assert diag["status"] == "degraded"
    assert "insufficient_calibration_data:too_few_total_samples" in str(diag.get("reason") or "")
    bayes_gate = _required_dict(diag.get("bayes_gate"))
    assert bayes_gate.get("status") == "degraded"
    assert bayes_gate.get("selected_mode") == "bayes_kelly"
    assert "insufficient_calibration_data:too_few_total_samples" in str(bayes_gate.get("reason") or "")
    cal_gate = _required_dict(bayes_gate.get("calibration"))
    assert cal_gate.get("status") == "insufficient_calibration_data"
    assert cal_gate.get("reason") == "too_few_total_samples"
    assert cal_gate.get("ready_for_governed_enforce") is False
    assert cal_gate.get("samples_by_horizon") == {"5": 112, "20": 79, "60": 0}
    assert _required_dict(cal_gate.get("skipped"))["missing_score"] == 182
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.08) < 1e-9


def test_rebalance_scheduler_enforce_moves_towards_target_with_fraction() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    # Use team keys to pass scope guard.
    signals: dict[str, dict[str, object]] = {
        "AAA": {
            "target_position": 0.10,
            "policy_entry_score": 0.8,
            "team_score": 1.0,
            "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
            "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
            "strength_explanation_source": "effective_scores_rank_based",
            "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
            "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
        },
        "BBB": {"target_position": 0.00, "team_score": 1.0},
    }
    current = {"AAA": 0.00, "BBB": 0.10}
    out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol=current,
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )
    # AAA: buy/increase, urgency=0.8 from formal policy_entry_score, move=0.4 -> 0.04
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.04) < 1e-9
    # BBB: sell/decrease, urgency=0.5, move=0.25 -> 0.075
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.075) < 1e-9
    assert diag["status"] == "success"
    assert diag["apply_mode_effective"] == "enforce"
    diag_aaa = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert diag_aaa["target_position_source"] == "upstream_final_target_position"
    assert diag_aaa["local_urgency_source"] == "static_urgency_v1_baseline"
    assert diag_aaa["policy_entry_strength_read_source"] == "policy_entry_score"
    strength_contract = _required_dict(diag_aaa["strength_explanation_contract"])
    assert strength_contract["consumer"] == (
        "rebalance_scheduler_policy_entry_fallback"
    )
    assert strength_contract["status"] == (
        "owner_source_contract_read_ready"
    )
    assert abs(_required_float(diag_aaa["desired_delta_position"]) - 0.10) < 1e-9
    assert abs(_required_float(diag_aaa["desired_delta"]) - _required_float(diag_aaa["desired_delta_position"])) < 1e-9




def test_rebalance_scheduler_enforce_bypasses_fraction_for_explicit_sell() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    signals = {
        "BBB": {"target_position": 0.00, "team_score": 1.0, "signal_action": "sell"},
    }
    current = {"BBB": 0.10}
    out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol=current,
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )
    assert abs(_required_float(_required_dict(out["BBB"])["target_position"]) - 0.0) < 1e-12
    assert diag["status"] == "success"
    assert diag["apply_mode_effective"] == "enforce"
    diag_bbb = _required_dict(_required_dict(diag["per_symbol"])["BBB"])
    assert str(diag_bbb["local_urgency_source"] or "") == "explicit_sell_bypass"
    assert abs(_required_float(diag_bbb["scheduled_target_today"]) - 0.0) < 1e-12


def test_rebalance_scheduler_blocks_buy_when_policy_entry_score_missing() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    signals: dict[str, dict[str, object]] = {
        "AAA": {
            "target_position": 0.10,
            "confidence": 0.8,
            "team_score": 1.0,
        },
    }

    out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.0) < 1e-12
    assert row["local_urgency_source"] == "policy_entry_score_missing_blocked"
    assert row["policy_entry_strength_read_source"] == "policy_entry_score_missing_blocked"
    assert row["blocked_reasons"] == ["policy_entry_score_missing_blocked"]
    assert "policy_entry_score_missing_blocked" in _required_list(diag["degradation_events"])


def test_trading_plan_contract_accepts_rebalance_scheduler_canonical_fields() -> None:
    from zservices.trading.contracts import TradingPlanArtifact
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    signals: dict[str, dict[str, object]] = {
        "AAA": {"target_position": 0.10, "policy_entry_score": 1.0, "team_score": 1.0},
    }
    _out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="static_urgency_v1",
        apply_mode_requested="shadow",
        max_trade_fraction_per_day=0.5,
    )

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [{"symbol": "AAA", "target_position": 0.10}],
            "diagnostics": {"rebalance_scheduler": diag},
        }
    )

    assert artifact.validate_minimal() == []


def test_trading_plan_contract_requires_training_reference_when_learning_fields_present() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "stable",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                }
            ],
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_learning_fields_missing_training_reference:0" in issues


def test_trading_plan_contract_accepts_learning_fields_with_training_evidence() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "stable",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "training_run_id": "rl_stable_shadow_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_001/manifest.json",
                    "training_evidence": {
                        "ready_for_learned_fields": False,
                        "blocked_reasons": ["shadow_only"],
                    },
                }
            ],
        }
    )

    assert artifact.validate_minimal() == []


def test_trading_plan_contract_accepts_phase25_and_learned_fields_team_summaries() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [{"symbol": "AAA", "target_position": 0.10}],
            "diagnostics": {
                "learned_fields_team_summary": {
                    "facts_only": True,
                    "traders_total": 2,
                    "traders_with_hook": 2,
                    "traders_with_learning_fields_emitted": 1,
                    "by_trader": {
                        "stable": {
                            "hook_present": True,
                            "learning_fields_emitted_symbol_count": 1,
                            "local_intended_target_position_before_position_sizing_count": 1,
                            "local_urgency_before_rebalance_scheduler_count": 1,
                            "training_reference_count": 1,
                            "training_evidence_ready_count": 1,
                            "shadow_symbol_count": 1,
                            "technical_feature_snapshot_count": 1,
                            "sector_feature_snapshot_count": 1,
                            "sector_feature_snapshot_missing_count": 0,
                            "d1_sector_moneyflow_snapshot_count": 1,
                            "d1_sector_moneyflow_snapshot_missing_count": 0,
                            "d1_cyq_feature_snapshot_count": 1,
                            "d1_cyq_feature_snapshot_missing_count": 0,
                            "d1_observation_context_ready_count": 1,
                        }
                    },
                },
                "phase25_verify_summary": {
                    "facts_only": True,
                    "training_sufficiency_summary": {"status": "ok"},
                    "shadow_verify_summary": {"status": "ok"},
                    "offline_eval_verify_summary": {"status": "minimum_only"},
                    "promotion_verify_summary": {"status": "report_missing"},
                    "business_readout": {
                        "headline": "P2.5 当前先卡在训练充分性证据",
                        "claim_boundary": "当前只是最小验证闭环",
                        "next_focus": "继续补 opportunistic 训练证据",
                    },
                },
            },
        }
    )

    assert artifact.validate_minimal() == []



def test_trading_plan_contract_flags_incomplete_phase25_and_team_summary_schema() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {"orders": [], "status": "ok"},
            "signals": [{"symbol": "AAA", "target_position": 0.10}],
            "diagnostics": {
                "learned_fields_team_summary": {
                    "facts_only": True,
                    "traders_total": 1,
                    "by_trader": {"stable": {"hook_present": True}},
                },
                "phase25_verify_summary": {
                    "facts_only": True,
                    "training_sufficiency_summary": {"status": "ok"},
                    "shadow_verify_summary": {"status": "ok"},
                    "offline_eval_verify_summary": {"status": "ok"},
                    "promotion_verify_summary": {"status": "ok"},
                    "business_readout": {"headline": "only-headline"},
                },
            },
        }
    )

    issues = artifact.validate_minimal()
    assert "learned_fields_team_summary_missing:traders_with_hook" in issues
    assert "learned_fields_team_summary_missing:traders_with_learning_fields_emitted" in issues
    assert "learned_fields_team_summary_row_missing:stable:learning_fields_emitted_symbol_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:technical_feature_snapshot_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:sector_feature_snapshot_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:sector_feature_snapshot_missing_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_sector_moneyflow_snapshot_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_sector_moneyflow_snapshot_missing_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_cyq_feature_snapshot_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_cyq_feature_snapshot_missing_count" in issues
    assert "learned_fields_team_summary_row_missing:stable:d1_observation_context_ready_count" in issues
    assert "phase25_verify_summary_business_readout_missing:claim_boundary" in issues
    assert "phase25_verify_summary_business_readout_missing:next_focus" in issues


def test_trading_plan_contract_accepts_seat_ownership_fields() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "buy",
                        "value": 10000.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "policy_scope": "seat",
                    }
                ],
                "status": "ok",
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "supporting_traders": ["trend"],
                }
            ],
            "diagnostics": {
                "seat_ownership_summary": {
                    "owned_symbols": ["AAA"],
                    "shared_symbols": [],
                    "legacy_unassigned_symbols": [],
                    "owner_assignment_method": "team_contribution_max",
                }
            },
        }
    )

    assert artifact.validate_minimal() == []



def test_trading_plan_contract_flags_incomplete_seat_ownership_fields() -> None:
    from zservices.trading.contracts import TradingPlanArtifact

    artifact = TradingPlanArtifact.from_dict(
        {
            "plan_metadata": {
                "as_of_date": "2026-03-02",
                "trader_type": "default",
                "generator_id": "unit-test",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "AAA",
                        "action": "sell",
                        "value": 5000.0,
                        "owner_trader": "stable",
                        "policy_scope": "global",
                    }
                ],
                "status": "ok",
            },
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.10,
                    "owner_trader": "stable",
                    "supporting_traders": "trend",
                }
            ],
            "diagnostics": {
                "seat_ownership_summary": {
                    "owned_symbols": ["AAA"],
                    "shared_symbols": [],
                }
            },
        }
    )

    issues = artifact.validate_minimal()
    assert "signals_missing:seat_id:0" in issues
    assert "signals_invalid:supporting_traders:0" in issues
    assert "orders_missing:seat_id:0" in issues
    assert "orders_missing:override_reason:0" in issues
    assert "seat_ownership_summary_missing:legacy_unassigned_symbols" in issues
    assert "seat_ownership_summary_missing:owner_assignment_method" in issues



def test_rebalance_scheduler_dispatcher_retired_learned_mode_is_unsupported() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals: dict[str, dict[str, object]] = {
        "AAA": {"target_position": 0.10, "policy_entry_score": 1.0, "team_score": 1.0},
    }
    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="learned_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )
    assert out == signals
    assert diag["status"] == "degraded"
    assert diag["reason"] == "unsupported_mode:learned_urgency_v1"
    assert diag["mode_effective"] == "off"
    assert diag["apply_mode_effective"] == "shadow"


def test_position_sizing_learning_intent_successor_keeps_baseline_target_and_keeps_legacy_fields() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.20,
            "local_intended_target_position_before_position_sizing": 0.20,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "local_action_intent_before_h3_team_gate_orders": "increase",
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "release_allowed_now": False,
                "used_for_behavior": False,
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.17,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    assert diag["status"] == "success"
    assert diag["mode_effective"] == "learning_intent_successor_v1"
    assert diag["apply_mode_effective"] == "enforce"
    formal_boundary = _required_dict(diag.get("formal_boundary"))
    assert (formal_boundary.get("target_owner_effective") or "") == "upstream_target_position"
    assert (formal_boundary.get("behavior_scope_effective") or "") == (
        "cap_shrink_fail_closed_only"
    )
    assert formal_boundary.get("successor_target_candidate_used_for_behavior") is False
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.20) < 1e-9
    assert abs(_required_float(out_aaa["local_intended_target_position_before_position_sizing"]) - 0.20) < 1e-9
    assert "trader_intended_target_position" not in out_aaa
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["behavior_source"] == "learning_intent_successor_v1"
    assert row["formal_target_owner_effective"] == "upstream_target_position"
    assert row["formal_behavior_scope_effective"] == "cap_shrink_fail_closed_only"
    assert row["learning_intent_successor_target_position"] == 0.17
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "passed"
    assert guard["max_single_target_delta"] == 0.05
    assert "candidate_target_reduce_retired_formal_behavior" in _required_list(row["reasons"])
    assert out_aaa["learning_intent_governed_apply_allowed"] is True
    assert "reward" in _required_list(row["protected_fields_unchanged"])


def test_position_sizing_learning_intent_successor_allows_five_pct_delta_but_keeps_baseline_target() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.20,
            "local_intended_target_position_before_position_sizing": 0.20,
            "reward": {"kept": True},
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "kept",
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.24,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "passed"
    assert guard["max_single_target_delta"] == 0.05
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.20) < 1e-9
    assert out_aaa["learning_intent_governed_apply_allowed"] is True
    assert "candidate_target_raise_retired_formal_behavior" in _required_list(row["reasons"])
    assert out_aaa["reward"] == signals["AAA"]["reward"]
    assert out_aaa["observation"] == signals["AAA"]["observation"]
    assert out_aaa["action_space"] == signals["AAA"]["action_space"]
    assert out_aaa["training_label"] == signals["AAA"]["training_label"]


def test_position_sizing_learning_intent_successor_no_longer_chains_bayes_kelly_overlay() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.15,
            "local_intended_target_position_before_position_sizing": 0.15,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
            "reward": 1.23,
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "rl_label_kept",
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.17,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }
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
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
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
            "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}},
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence={"status": "success", "annualized_volatility_by_symbol": {"AAA": 0.30}},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert diag["mode_effective"] == "learning_intent_successor_v1"
    assert diag["cap_method"] == "baseline_target_cap_only_successor_target_diagnostic_only"
    assert _required_dict(diag["bayes_kelly_overlay"])["status"] == "not_used"
    formal_boundary = _required_dict(diag.get("formal_boundary"))
    assert (formal_boundary.get("target_owner_effective") or "") == "upstream_target_position"
    assert formal_boundary.get("posterior_scale_up_retired") is True
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.15) < 1e-9
    assert out_aaa["reward"] == signals["AAA"]["reward"]
    assert out_aaa["observation"] == signals["AAA"]["observation"]
    assert out_aaa["action_space"] == signals["AAA"]["action_space"]
    assert out_aaa["training_label"] == signals["AAA"]["training_label"]
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert "candidate_target_raise_retired_formal_behavior" in _required_list(row["reasons"])


def _write_index_daily(path: Path, closes: Sequence[float], *, start_day: str = "2026-01-01") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount"]
    cur = date.fromisoformat(start_day)
    for i, close in enumerate(closes, start=1):
        d = cur + timedelta(days=i - 1)
        close_value = float(close) * 30.0
        lines.append(
            f"399006.SZ,{d.isoformat()},{close_value:.4f},{close_value:.4f},{close_value:.4f},"
            f"{close_value:.4f},{close_value:.4f},0,0,1,1"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_position_sizing_market_regime_overlay_caps_short_risk_to_20pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    # 10日跌超3%，最近3日不涨：触发短期风险 20%。
    closes = [100] * 60 + [100, 96, 95, 94, 94, 94, 94, 94, 94, 94]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_daily(tmp_path / f"{symbol}_daily.csv", closes)
    signals = {
        "AAA": {
            "target_position": 0.30,
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.25,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    assert diag["status"] == "success"
    assert diag["mode_effective"] == "market_regime_position_overlay_v1"
    overlay = _required_dict(diag["market_regime_position_overlay_v1"])
    assert overlay["bucket"] == "short_risk"
    assert overlay["market_index_risk_facts_schema_version"] == "market_index_risk_facts_v1"
    assert overlay["market_index_risk_facts_no_behavior_change"] is True
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.20) < 1e-9
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["market_regime_position_cap_4_state"] == 0.20
    assert "market_regime_position_cap" not in row
    assert "market_regime_position_bucket" not in row
    assert "cap_by_market_regime_position_overlay_v1" in _required_list(row["reasons"])
    assert _required_dict(diag["bayes_kelly_overlay"])["research_compare_only"] is True


def test_position_sizing_market_regime_overlay_caps_extreme_risk_to_15pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    closes = [100.0] * 35 + [90.0] * 20 + [84.0] * 10
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_daily(tmp_path / f"{symbol}_daily.csv", closes)
    signals = {
        "AAA": {
            "target_position": 0.30,
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.25,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-07",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    assert _required_dict(diag["market_regime_position_overlay_v1"])["bucket"] == "extreme_risk"
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.15) < 1e-9


def test_position_sizing_market_regime_overlay_formal_4state_strong_allows_30pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    closes = [100 + i for i in range(70)]
    _write_index_daily(tmp_path / "399006.SZ_daily.csv", closes)
    _write_index_daily(tmp_path / "000300.SH_daily.csv", closes)
    _write_index_daily(tmp_path / "000001.SH_daily.csv", closes)
    signals = {
        "AAA": {
            "target_position": 0.20,
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.25,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    assert _required_dict(diag["market_regime_position_overlay_v1"])["bucket"] == "strong"
    cap_read = _required_dict(diag["position_cap_4_state_read"])
    assert cap_read["bucket_4_state"] == "strong"
    assert cap_read["used_for_behavior"] is True
    assert cap_read["cap_if_promoted"] == 0.30
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.20) < 1e-9
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert "market_regime_position_bucket" not in row
    assert "market_regime_position_cap" not in row
    assert row["market_regime_position_bucket_4_state"] == "strong"
    assert row["market_regime_position_cap_4_state"] == 0.30
    assert row["market_regime_position_cap_4_state_used_for_behavior"] is True
    assert out_aaa["market_regime_position_bucket_4_state"] == "strong"
    assert out_aaa["market_regime_position_cap_4_state"] == 0.30
    assert out_aaa["market_regime_position_cap_4_state_used_for_behavior"] is True
    assert out_aaa["position_sizing_behavior_chain"] == "baseline_target_then_market_regime_position_overlay_v1"


def test_position_sizing_market_regime_overlay_4state_candidate_preserves_compat_normal_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    compat_normal = [100.0] * 60 + [100.0, 99.5, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0]
    broad_weak = [100.0] * 60 + [100.0, 96.0, 95.0, 94.0, 94.0, 94.0, 94.0, 94.0, 94.0, 94.0]
    _write_index_daily(tmp_path / "399006.SZ_daily.csv", compat_normal)
    _write_index_daily(tmp_path / "000300.SH_daily.csv", broad_weak)
    _write_index_daily(tmp_path / "000001.SH_daily.csv", broad_weak)
    signals = {
        "AAA": {
            "target_position": 0.20,
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.25,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=TradingPlanGenerationConfig(
            max_position_size=0.30,
            position_sizing_candidate_behavior_allowed_override=True,
        ),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_4state_candidate_v1",
        apply_mode_requested="enforce",
    )

    assert diag["mode_effective"] == "market_regime_position_overlay_4state_candidate_v1"
    assert _required_dict(diag["market_regime_position_overlay_v1"])["bucket"] == "normal"
    cap_read = _required_dict(diag["position_cap_4_state_read"])
    assert cap_read["bucket_4_state"] == "normal"
    assert cap_read["used_for_behavior"] is True
    assert cap_read["cap_if_promoted"] == 0.30
    candidate = _required_dict(diag["position_cap_4_state_candidate"])
    assert candidate["used_for_behavior"] is True
    assert candidate["cap_if_promoted"] == 0.30
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.20) < 1e-9
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert "market_regime_position_bucket" not in row
    assert "market_regime_position_cap" not in row
    assert row["market_regime_position_bucket_4_state"] == "normal"
    assert row["market_regime_position_cap_4_state"] == 0.30
    assert row["market_regime_position_cap_4_state_used_for_behavior"] is True
    assert "cap_by_market_regime_position_overlay_4state_candidate_v1" not in _required_list(row["reasons"])
    assert out_aaa["position_sizing_behavior_chain"] == (
        "baseline_target_then_market_regime_position_overlay_4state_candidate_v1"
    )


def test_position_sizing_market_regime_overlay_ssot_default_enforces_with_constructed_signals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import (
        try_build_trading_plan_generation_config_from_ssot,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_position_sizing as m,
    )
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_generate import (
        _get_runtime_trading_plan_generation_config,
    )

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    closes = [100 + i for i in range(70)]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_daily(tmp_path / f"{symbol}_daily.csv", closes)
    cfg = try_build_trading_plan_generation_config_from_ssot()
    signals = {
        "AAA": {
            "target_position": 0.30,
            "learning_intent_independent_producer_shadow_sample": {
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.30,
                    "local_urgency_before_rebalance_scheduler": 0.70,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        }
    }

    mode_requested = _get_runtime_trading_plan_generation_config(
        "position_sizing.mode_requested", "kelly_cap_only", cfg
    )
    apply_mode_requested = _get_runtime_trading_plan_generation_config(
        "position_sizing.apply_mode_requested", "shadow", cfg
    )
    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-12",
        cfg=cfg,
        signals=signals,
        vol_evidence=None,
        mode_requested=str(mode_requested),
        apply_mode_requested=str(apply_mode_requested),
    )

    assert mode_requested == "market_regime_position_overlay_v1"
    assert apply_mode_requested == "enforce"
    assert diag["status"] == "success"
    assert diag["mode_effective"] == "market_regime_position_overlay_v1"
    assert diag["apply_mode_effective"] == "enforce"
    assert _required_dict(diag["constraints"])["max_position_size"] == 0.30
    assert _required_dict(diag["market_regime_position_overlay_v1"])["bucket"] == "strong"
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["market_regime_position_cap_4_state"] == 0.30
    assert "market_regime_position_cap" not in row
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.30) < 1e-9


def test_position_sizing_market_regime_overlay_missing_index_degrades_shadow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    signals: dict[str, dict[str, object]] = {"AAA": {"target_position": 0.30}}

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-01-21",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    assert out == signals
    assert diag["status"] == "degraded"
    assert diag["apply_mode_effective"] == "shadow"
    assert diag["reason"] == "market_regime_index_daily_missing_or_empty"


def test_position_sizing_market_regime_overlay_missing_multi_index_degrades_shadow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_position_sizing as m

    monkeypatch.setattr(m, "INDEX_DAILY_DIR", tmp_path)
    _write_index_daily(tmp_path / "399006.SZ_daily.csv", [100.0 + idx for idx in range(80)])
    signals: dict[str, dict[str, object]] = {"AAA": {"target_position": 0.30}}

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-30",
        cfg=TradingPlanGenerationConfig(max_position_size=0.30),
        signals=signals,
        vol_evidence=None,
        mode_requested="market_regime_position_overlay_v1",
        apply_mode_requested="enforce",
    )

    assert out == signals
    assert diag["status"] == "degraded"
    assert diag["apply_mode_effective"] == "shadow"
    assert diag["reason"] == "insufficient_multi_index_history"
    cap_read = _required_dict(diag["position_cap_4_state_read"])
    assert cap_read["status"] == "blocked_multi_index_unavailable"
    assert cap_read["bucket_4_state"] == "unknown"
    assert cap_read["cap_if_promoted"] is None
    assert cap_read["used_for_behavior"] is False
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["market_regime_position_cap_4_state"] is None
    assert row["market_regime_position_cap_4_state_used_for_behavior"] is False


def test_position_sizing_learning_intent_successor_guard_blocks_large_target_delta() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.20,
            "local_intended_target_position_before_position_sizing": 0.20,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.31,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "blocked"
    assert guard["apply_allowed"] is False
    assert "single_target_delta_exceeds_guard" in _required_list(guard["blocked_reasons"])
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.20) < 1e-9
    assert out_aaa["learning_intent_governed_apply_allowed"] is False
    assert out_aaa["learning_intent_governed_apply_guard_status"] == "blocked"
    assert "learning_intent_behavior_source" not in out_aaa


def test_position_sizing_learning_intent_successor_relaxes_scoped_new_buy_entry_zero_target() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.0,
            "current_position": 0.0,
            "policy_original_target_position": 0.30,
            "local_intended_target_position_before_position_sizing": 0.0,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.23,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "passed"
    assert guard["apply_allowed"] is True
    assert guard["scoped_new_buy_entry_relaxation_applied"] is True
    assert row["scoped_new_buy_entry_guard_relaxation_applied"] is True
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.0) < 1e-9
    assert out_aaa["learning_intent_governed_apply_allowed"] is True
    assert "learning_intent_behavior_source" not in out_aaa


def test_position_sizing_learning_intent_successor_keeps_block_for_weak_scoped_new_buy_entry() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.0,
            "current_position": 0.0,
            "policy_original_target_position": 0.30,
            "local_intended_target_position_before_position_sizing": 0.0,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.11,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "blocked"
    assert guard["apply_allowed"] is False
    assert guard.get("scoped_new_buy_entry_relaxation_applied") is not True
    assert row["scoped_new_buy_entry_guard_relaxation_applied"] is False
    assert "single_target_delta_exceeds_guard" in _required_list(guard["blocked_reasons"])
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.0) < 1e-9


def test_position_sizing_learning_intent_successor_does_not_relax_reduce_path() -> None:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    signals = {
        "AAA": {
            "target_position": 0.0,
            "current_position": 0.0,
            "policy_original_target_position": 0.30,
            "local_intended_target_position_before_position_sizing": 0.0,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.23,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_action_intent_before_h3_team_gate_orders": "reduce",
                },
            },
        },
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=TradingPlanGenerationConfig(max_position_size=0.40),
        signals=signals,
        vol_evidence=None,
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
    )

    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    guard = _required_dict(row["learning_intent_governed_apply_guard"])
    assert guard["status"] == "blocked"
    assert guard["apply_allowed"] is False
    assert row["scoped_new_buy_entry_guard_relaxation_applied"] is False
    assert "single_target_delta_exceeds_guard" in _required_list(guard["blocked_reasons"])
    assert abs(_required_float(_required_dict(out["AAA"])["target_position"]) - 0.0) < 1e-9


def test_rebalance_scheduler_learning_intent_successor_enforce_uses_candidate_urgency() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            "target_position": 0.16,
            "local_intended_target_position_before_position_sizing": 0.16,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "policy_entry_score": 0.1,
            "team_score": 1.0,
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "release_allowed_now": False,
                "used_for_behavior": False,
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "local_urgency_before_rebalance_scheduler": 0.64,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }
    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        candidate_behavior_allowed=True,
        max_trade_fraction_per_day=0.5,
    )

    assert diag["status"] == "success"
    assert diag["mode_effective"] == "learning_intent_successor_v1"
    assert diag["apply_mode_effective"] == "enforce"
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["local_urgency_source"] == "learning_intent_successor_v1"
    assert row["target_position_source"] == "upstream_final_target_position"
    assert abs(_required_float(row["intended_delta_position"]) - 0.16) < 1e-9
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.0512) < 1e-9
    assert abs(_required_float(out_aaa["local_urgency_before_rebalance_scheduler"]) - 0.64) < 1e-9
    assert out_aaa["local_urgency_source"] == "learning_intent_successor_v1"
    assert out_aaa["local_action_intent_source"] == "learning_intent_successor_v1"
    assert "urgency" not in out_aaa
    assert "trader_local_action_intent" not in out_aaa


def test_rebalance_scheduler_learning_intent_successor_uses_urgency_when_target_guard_blocked() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            # PositionSizing has already kept the safe upstream target after target guard blocking.
            "target_position": 0.20,
            "local_intended_target_position_before_position_sizing": 0.20,
            "local_urgency_before_rebalance_scheduler": 0.8,
            "team_score": 1.0,
            "learning_intent_governed_apply_allowed": False,
            "learning_intent_governed_apply_guard_status": "blocked",
            "learning_intent_independent_producer_shadow_sample": {
                "status": "independent_producer_shadow_sample_not_released",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "candidate_sample_complete": True,
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": 0.31,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                },
            },
        },
    }

    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        candidate_behavior_allowed=True,
        max_trade_fraction_per_day=0.5,
    )

    assert diag["status"] == "success"
    assert diag["reason"] == "ok_urgency_only_after_target_guard_blocked"
    assert diag["apply_mode_effective"] == "enforce"
    assert "learning_intent_target_guard_blocked_urgency_only" in _required_list(diag["degradation_events"])
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["local_urgency_source"] == "learning_intent_successor_v1"
    assert row["final_target_position"] == 0.20
    assert row["learning_intent_successor_target_position"] == 0.31
    out_aaa = _required_dict(out["AAA"])
    assert abs(_required_float(out_aaa["target_position"]) - 0.09) < 1e-9
    assert out_aaa["local_urgency_source"] == "learning_intent_successor_v1"


def test_rebalance_scheduler_intent_adapter_contract_is_candidate_only() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        build_learning_intent_independent_producer_shadow_sample,
        build_rebalance_scheduler_intent_adapter_candidate_contract,
        build_rebalance_scheduler_intent_adapter_candidate_readonly_sample,
    )

    contract = build_rebalance_scheduler_intent_adapter_candidate_contract()

    assert contract["contract_id"] == "rebalance_scheduler_intent_adapter_candidate_v1"
    assert contract["status"] == "superseded_by_learning_intent_independent_producer_shadow_v1"
    assert contract["release_allowed_now"] is True
    assert contract["current_owner_remains"] == "learning_intent_independent_producer_shadow_v1"
    independent_gap = _required_dict(contract["independent_producer_gap_review"])
    assert independent_gap["status"] == "independent_producer_available_behavior_source_released"
    assert independent_gap["candidate_is_independent_producer"] is True
    assert independent_gap["current_candidate_source"] == "pre_rl_prediction_context_without_current_rl_intent_fields"
    assert independent_gap["release_decision"] == (
        "release_behavior_source_for_position_sizing_and_rebalance_scheduler_use_local_fields_stop_legacy_fallback"
    )
    source_plan = _required_dict(contract["minimal_independent_producer_source_plan"])
    assert source_plan["status"] == "behavior_source_successor_released_for_position_sizing_and_rebalance_scheduler"
    assert source_plan["recommended_source"] == (
        "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only"
    )
    assert source_plan["shadow_sample_builder"] == "build_learning_intent_independent_producer_shadow_sample"
    assert "training_manifest_path" in _required_list(source_plan["allowed_inputs"])
    assert "trader_intended_target_position" in _required_list(source_plan["forbidden_inputs"])
    assert "orders" in _required_list(source_plan["forbidden_inputs"])
    assert source_plan["release_allowed_now"] is True
    assert "local_intended_target_position_before_position_sizing" in _required_list(contract["candidate_may_consume_current_fields"])
    assert "trader_intended_target_position" in _required_list(contract["legacy_fields_unsupported_for_formal_readout"])
    assert "position_sizing_final_target_position" in _required_list(contract["forbidden_replacement_sources"])
    assert "scheduled_target_today" in _required_list(contract["forbidden_replacement_sources"])
    assert "reward" in _required_list(contract["protected_fields_unchanged_until_separate_signout"])
    assert "observation" in _required_list(contract["protected_fields_unchanged_until_separate_signout"])
    assert "position_sizing" in _required_list(contract["required_same_change_consumer_migration"])
    assert "learned_fields_team_summary" in _required_list(contract["required_same_change_consumer_migration"])
    plan = _required_dict(contract["consumer_migration_plan"])
    position_sizing_plan = _required_dict(plan["position_sizing"])
    rebalance_plan = _required_dict(plan["rebalance_scheduler"])
    assert position_sizing_plan["release_required_read"] == (
        "candidate_local_intended_target_position_before_position_sizing"
    )
    assert "position_sizing_final_target_position" in _required_list(position_sizing_plan["must_not_read_from"])
    assert rebalance_plan["release_required_read"] == (
        "candidate_local_intended_target_position_and_local_urgency_before_scheduler"
    )
    assert "scheduled_target_today" in _required_list(rebalance_plan["must_not_read_from"])
    assert "policy_entry_score" in _required_list(_required_dict(plan["policy_entry_context"])["must_not_read_from"])
    assert "h3_final_held_decision" in _required_list(_required_dict(plan["held_action_evidence"])["must_not_read_from"])
    assert "formal_team_weight" in _required_list(_required_dict(plan["learned_fields_team_summary"])["must_not_read_from"])
    assert _required_dict(plan["held_action_shadow_training_samples"])["migration_action_before_release"] == (
        "replace_context_source_only_reward_observation_action_space_training_label_unchanged"
    )
    assert "orders_or_positions" in _required_list(_required_dict(plan["trading_plan_brief_and_review_case_pack"])["must_not_read_from"])
    assert contract["safe_action_now"] == "keep_rl_outputs_do_not_delete_or_rename"

    sample = build_rebalance_scheduler_intent_adapter_candidate_readonly_sample(
        signal={
            "local_intended_target_position_before_position_sizing": 0.18,
            "local_urgency_before_rebalance_scheduler": 0.72,
            "local_action_intent_before_h3_team_gate_orders": "increase",
            "target_position": 0.21,
            "policy_entry_score": 0.91,
            "scheduled_target_today": 0.20,
            "desired_delta_position": 0.04,
            "reward": 1.0,
            "observation": {"kept": True},
            "action_space": ["hold", "buy"],
            "training_label": "kept",
        }
    )
    assert sample["status"] == "local_learning_intent_sample_readout"
    assert sample["release_allowed_now"] is True
    assert sample["candidate_sample_complete"] is True
    outputs = _required_dict(sample["candidate_outputs"])
    assert outputs["local_intended_target_position_before_position_sizing"] == 0.18
    assert outputs["local_urgency_before_rebalance_scheduler"] == 0.72
    assert outputs["local_action_intent_before_h3_team_gate_orders"] == "increase"
    assert "local_intended_target_position_before_position_sizing" in _required_list(sample["source_fields_used"])
    source_fields_used = _required_list(sample["source_fields_used"])
    assert "local_urgency_before_rebalance_scheduler" in source_fields_used
    assert "trader_intended_target_position" not in source_fields_used
    assert "urgency" not in source_fields_used
    forbidden_sources_not_used = _required_list(sample["forbidden_sources_not_used"])
    assert "policy_entry_score" in forbidden_sources_not_used
    assert "scheduled_target_today" in forbidden_sources_not_used
    assert "reward" in _required_list(sample["protected_fields_unchanged"])
    assert sample["safe_action_now"] == "keep_rl_outputs_do_not_delete_or_rename"

    independent_sample = build_learning_intent_independent_producer_shadow_sample(
        source={
            "training_manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "training_run_id": "demo",
            "technical_feature_snapshot": {"trend_strength_0_1": 0.64},
            "portfolio_context_seat_state_snapshot_readonly": {"current_position": 0.10},
            "pre_rl_prediction_context": {"model_target_position": 0.16},
        }
    )
    assert independent_sample["status"] == "independent_producer_shadow_sample_not_released"
    assert independent_sample["candidate_sample_complete"] is True
    assert independent_sample["release_allowed_now"] is False
    assert independent_sample["used_for_behavior"] is False
    independent_outputs = _required_dict(independent_sample["candidate_outputs"])
    assert independent_outputs["local_intended_target_position_before_position_sizing"] == 0.16
    assert independent_outputs["local_urgency_before_rebalance_scheduler"] == 0.64
    assert independent_outputs["local_action_intent_before_h3_team_gate_orders"] == "increase"
    assert "training_manifest_path" in _required_list(independent_sample["allowed_sources_used"])
    assert independent_sample["forbidden_sources_used"] == []
    assert independent_sample["forbidden_sources_present"] == []
    assert independent_sample["trader_style_profile_applied"] is False


def test_learning_intent_independent_producer_applies_trader_style_profile() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        build_learning_intent_independent_producer_shadow_sample,
    )

    outputs_by_trader: dict[str, dict[str, object]] = {}
    for trader_type in ["stable", "trend", "opportunistic", "explorer"]:
        sample = build_learning_intent_independent_producer_shadow_sample(
            source={
                "owner_trader": trader_type,
                "seat_id": trader_type,
                "trader_type": trader_type,
                "technical_feature_snapshot": {"trend_strength_0_1": 0.64},
                "portfolio_context_seat_state_snapshot_readonly": {"current_position": 0.10},
                "pre_rl_prediction_context": {"model_target_position": 0.16},
            }
        )
        assert sample["candidate_sample_complete"] is True
        assert sample["trader_style_profile_applied"] is True
        assert sample["trader_style_profile_effective_scope"] == "urgency_shadow_only"
        assert sample["trader_style_target_profile_retired"] is True
        assert sample["trader_style_target_profile_applied"] is False
        assert sample["trader_style_urgency_profile_applied"] is True
        assert _required_dict(sample["trader_style_profile"])["trader_type"] == trader_type
        assert sample["trader_style_profile_source"] == "owner_trader"
        assert sample["forbidden_sources_used"] == []
        outputs_by_trader[trader_type] = _required_dict(sample["candidate_outputs"])

    assert outputs_by_trader["stable"]["local_intended_target_position_before_position_sizing"] == 0.16
    assert outputs_by_trader["stable"]["local_urgency_before_rebalance_scheduler"] == 0.544
    assert outputs_by_trader["trend"]["local_intended_target_position_before_position_sizing"] == 0.16
    assert outputs_by_trader["trend"]["local_urgency_before_rebalance_scheduler"] == 0.672
    assert outputs_by_trader["opportunistic"]["local_intended_target_position_before_position_sizing"] == 0.16
    assert outputs_by_trader["opportunistic"]["local_urgency_before_rebalance_scheduler"] == 0.704
    assert outputs_by_trader["explorer"]["local_intended_target_position_before_position_sizing"] == 0.16
    assert outputs_by_trader["explorer"]["local_urgency_before_rebalance_scheduler"] == 0.576
    assert all(
        outputs["local_action_intent_before_h3_team_gate_orders"] == "increase"
        for outputs in outputs_by_trader.values()
    )


def test_rebalance_scheduler_not_team_plan_is_disabled() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        _apply_rebalance_scheduler_static_urgency_v1,
    )

    # No team_score/score_by_trader -> treated as non-team plan.
    signals: dict[str, dict[str, object]] = {"AAA": {"target_position": 0.10, "policy_entry_score": 1.0}}
    out, diag = _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.00},
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=0.5,
    )
    assert out == signals
    assert diag["status"] == "disabled"
    assert diag["reason"] == "not_team_plan_signals"


def test_rebalance_scheduler_successor_reduce_signal_without_local_intent_degrades() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            "target_position": 0.03,
            "signal_action": "reduce",
            "policy_entry_score": 0.6,
            "team_score": 1.0,
        },
    }
    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.10},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        candidate_behavior_allowed=True,
        max_trade_fraction_per_day=0.5,
    )

    assert out == signals
    assert diag["status"] == "blocked"
    assert diag["mode_effective"] == "learning_intent_successor_v1"
    assert diag["apply_mode_effective"] == "shadow"
    assert "missing_learning_intent_successor_urgency" in _required_list(diag["degradation_events"])
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["target_position_source"] == "upstream_final_target_position"
    assert "legacy_trader_intended_target_position" not in row
    assert row["intended_delta_position"] is None


def test_rebalance_scheduler_successor_sell_to_zero_without_local_intent_degrades() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_rebalance_scheduler import (
        apply_rebalance_scheduler,
    )

    signals = {
        "AAA": {
            "target_position": 0.0,
            "signal_action": "sell",
            "policy_entry_score": 0.9,
            "team_score": 1.0,
        },
    }
    out, diag = apply_rebalance_scheduler(
        as_of_date="2026-03-02",
        signals=signals,
        current_position_by_symbol={"AAA": 0.10},
        mode_requested="learning_intent_successor_v1",
        apply_mode_requested="enforce",
        candidate_behavior_allowed=True,
        max_trade_fraction_per_day=0.5,
    )

    assert out == signals
    assert diag["status"] == "blocked"
    assert diag["mode_effective"] == "learning_intent_successor_v1"
    assert diag["apply_mode_effective"] == "shadow"
    assert "missing_learning_intent_successor_urgency" in _required_list(diag["degradation_events"])
    row = _required_dict(_required_dict(diag["per_symbol"])["AAA"])
    assert row["target_position_source"] == "upstream_final_target_position"
    assert "legacy_trader_intended_target_position" not in row
    assert row["intended_delta_position"] is None
