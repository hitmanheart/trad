"""
文件路径：tests/zservices/training/test_rl_training_quality_gate.py
文件名：test_rl_training_quality_gate.py
文件职责：验证 RL training quality gate 的最小元数据契约，避免旧 skip 空测试回流。
"""

from __future__ import annotations

from zservices.training.rl_training_runtime_eval_diagnostics import _build_quality_gate_payload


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
