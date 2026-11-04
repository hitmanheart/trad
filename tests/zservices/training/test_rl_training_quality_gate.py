"""
文件路径：tests/zservices/training/test_rl_training_quality_gate.py
文件名：test_rl_training_quality_gate.py
文件职责：验证 RL training quality gate 的最小元数据契约，避免旧 skip 空测试回流。
"""

from __future__ import annotations

from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_quality_gate_payload,
    _build_reward_decomposition_report_payload,
    _build_reward_knob_influence_audit_payload,
)


def test_quality_gate_payload_contains_current_metadata_contract() -> None:
    passed, reasons, payload = _build_quality_gate_payload(
        eval_metrics={
            "profitability_mean": 0.08,
            "win_rate_mean": 0.62,
            "positive_day_rate_mean": 0.58,
            "trade_win_rate_mean": 0.55,
        },
        min_profitability=0.01,
        min_win_rate=0.50,
    )

    assert passed is True
    assert reasons == []
    assert payload["passed"] is True
    assert payload["reasons"] == []
    assert payload["win_rate_metric_name"] == "positive_day_rate"
    assert payload["positive_day_rate_mean"] == 0.58
    assert payload["trade_win_rate_mean"] == 0.55
    assert payload["thresholds"] == {"min_profitability": 0.01, "min_win_rate": 0.5}


def test_reward_knob_audit_normalizes_aggregate_proxy_to_episode_mean() -> None:
    audit = _build_reward_knob_influence_audit_payload(
        reward_decomposition_report={
            "status": "ready",
            "cost_proxy": {
                "turnover_proxy": {"executed_total": 100, "coef": 0.00018},
                "invalid_action": {"blocked_total": 25, "coef": 0.001},
            },
        },
        eval_metrics={
            "profitability_mean": -0.02,
            "episodes": 25,
            "collected": 25,
            "episode_metrics": [{"holding_style_last_penalty": 0.0045}] * 25,
        },
        reward_params_effective={},
        algo_cfg_effective={"ent_coef": 0.024},
        utc_now_iso_fn=lambda: "2026-07-27T00:00:00Z",
    )

    influence = audit["influence_estimates"]
    assert isinstance(influence, dict)
    assert abs(float(influence["turnover_proxy_total_estimate"]) - 0.018) < 1e-12
    assert abs(float(influence["turnover_proxy_estimate"]) - 0.00072) < 1e-12
    assert abs(float(influence["invalid_action_proxy_total_estimate"]) - 0.025) < 1e-12
    assert abs(float(influence["invalid_action_proxy_estimate"]) - 0.001) < 1e-12
    normalization = influence["proxy_normalization"]
    assert isinstance(normalization, dict)
    assert normalization["unit"] == "mean_per_evaluation_episode"
    ratios = audit["relative_ratio_vs_profitability_abs"]
    assert isinstance(ratios, dict)
    assert abs(float(ratios["turnover_proxy_estimate_vs_profitability_abs"]) - 0.036) < 1e-12


def test_reward_decomposition_labels_the_effective_fee_model() -> None:
    report = _build_reward_decomposition_report_payload(
        eval_metrics={"action_diagnostics": {}, "cost_diagnostics": {}},
        reward_mode_effective="log_return_net_fee",
        state_standardization_mode_effective="window",
        turnover_penalty_coef=0.0006,
        invalid_action_penalty=0.001,
        utc_now_iso_fn=lambda: "2026-11-01T00:00:00Z",
        reward_mode_uses_rate_only_fee_reward_fn=lambda mode: mode == "log_return_net_fee",
    )

    cost_proxy = report["cost_proxy"]
    assert isinstance(cost_proxy, dict)
    fee_proxy = cost_proxy["fee_proxy"]
    assert isinstance(fee_proxy, dict)
    assert fee_proxy == {"enabled": True, "model": "broker_min5_v1"}
