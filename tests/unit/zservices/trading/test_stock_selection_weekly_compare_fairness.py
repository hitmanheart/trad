"""
文件路径：tests/unit/zservices/trading/test_stock_selection_weekly_compare_fairness.py
文件名：test_stock_selection_weekly_compare_fairness.py
文件职责：验证周对照公平性门禁与 compare_scope 生成逻辑，避免旧模型/坏环境误导主链评审。
"""

from __future__ import annotations


def test_build_compare_scope_by_trader_marks_deep_and_signal_modes() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _build_compare_scope_by_trader

    summary = {
        "trader": {
            "stable": {
                "signal_sl": {"weeks": 20},
                "signal_lgbm": {"weeks": 20},
                "deep_sl": {"weeks": 18},
                "deep_lgbm": {"weeks": 18},
            },
            "trend": {
                "signal_sl": {"weeks": 20},
                "signal_lgbm": {"weeks": 20},
                "deep_sl": {"weeks": 0},
                "deep_lgbm": {"weeks": 0},
            },
            "explorer": {
                "signal_sl": {"weeks": 6},
                "signal_lgbm": {"weeks": 6},
            },
        }
    }
    out = _build_compare_scope_by_trader(summary, min_weeks=10)
    assert str((out.get("stable") or {}).get("scope") or "") == "deep-backtest"
    assert str((out.get("trend") or {}).get("scope") or "") == "signal-only"
    assert str((out.get("explorer") or {}).get("scope") or "") == "insufficient-evidence"


def test_build_compare_fairness_gate_blocks_stale_or_failed_training() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _build_compare_fairness_gate

    gate = _build_compare_fairness_gate(
        lgbm_manifest={"as_of_date": "2026-02-11", "timestamp": "2026-02-15T09:45:52"},
        latest_training_entry={
            "timestamp": "2026-03-22T09:16:51",
            "as_of_date": "2026-03-22",
            "lgbm_ranker": {
                "success": False,
                "error": "lightgbm_unavailable:No module named 'lightgbm'",
            },
        },
        compare_end_date="2026-03-22",
    )
    assert bool(gate.get("blocked")) is True
    assert "latest_scheduled_lgbm_training_failed" in list(gate.get("blocked_reasons") or [])
    assert "lgbm_model_stale_vs_latest_training" in list(gate.get("blocked_reasons") or [])
    assert int(gate.get("lgbm_model_stale_days") or 0) == 39
