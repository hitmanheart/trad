"""
文件路径：tests/unit/zservices/trading/test_stock_selection_weekly_compare_recommend.py
文件名：test_stock_selection_weekly_compare_recommend.py
文件职责：验证周度对比报告的 recommendation 逻辑（多 trader 投票规则）。
"""

from __future__ import annotations


def _mk_sig(*, weeks: int = 27, turnover_exceeded: bool = False) -> dict:
    return {
        "weeks": int(weeks),
        "avg_forward_return_mean": 0.01,
        "hit_rate_mean": 0.55,
        "turnover_soft_cap_exceeded": bool(turnover_exceeded),
        "turnover_mean": 0.2,
        "turnover_soft_cap": 0.3,
    }


def _mk_deep(*, weeks: int = 24, total_return: float = 0.0, max_drawdown: float = -0.02) -> dict:
    return {"weeks": int(weeks), "total_return_compound": float(total_return), "max_drawdown": float(max_drawdown)}


def test_recommend_keeps_shadow_when_mixed_across_traders() -> None:
    # stable loss, others win -> should NOT propose_deprecate
    from zservices.trading.stock_selection_moe_weekly_compare_service import _recommend

    summary = {
        "trader": {
            "stable": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.04, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=-0.06, max_drawdown=-0.06),
            },
            "trend": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.03, max_drawdown=-0.06),
                "deep_lgbm": _mk_deep(total_return=0.10, max_drawdown=-0.03),
            },
            "opportunistic": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=-0.01, max_drawdown=-0.03),
                "deep_lgbm": _mk_deep(total_return=0.12, max_drawdown=-0.02),
            },
            "explorer": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=-0.02, max_drawdown=-0.05),
                "deep_lgbm": _mk_deep(total_return=0.08, max_drawdown=-0.03),
            },
        }
    }
    rec = _recommend(summary)
    assert rec.get("decision") == "keep_shadow"
    assert rec.get("reason") in {"mixed_results_across_traders", "turnover_exceeds_soft_cap_some_traders"}


def test_recommend_promotes_when_super_majority_wins_and_no_losses() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _recommend

    summary = {
        "trader": {
            "stable": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.02),
            },
            "trend": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.03),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.03),
            },
            "opportunistic": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.02),
            },
            "explorer": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.02),
            },
        }
    }
    rec = _recommend(summary)
    assert rec.get("decision") == "propose_promote"
    assert rec.get("reason") == "lgbm_outperforms_sl_on_multi_trader_vote"


def test_recommend_keeps_shadow_when_turnover_gate_hits_any_trader() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _recommend

    summary = {
        "trader": {
            "stable": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(turnover_exceeded=True),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.02),
            },
            "trend": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.03),
                "deep_lgbm": _mk_deep(total_return=0.03, max_drawdown=-0.03),
            },
        }
    }
    rec = _recommend(summary)
    assert rec.get("decision") == "keep_shadow"
    assert rec.get("reason") == "turnover_exceeds_soft_cap_some_traders"


def test_recommend_keeps_shadow_when_compare_fairness_gate_blocked() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _recommend

    summary = {
        "trader": {
            "stable": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=-0.03, max_drawdown=-0.04),
            },
            "trend": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.03),
                "deep_lgbm": _mk_deep(total_return=-0.04, max_drawdown=-0.05),
            },
            "opportunistic": {
                "signal_sl": _mk_sig(),
                "signal_lgbm": _mk_sig(),
                "deep_sl": _mk_deep(total_return=0.01, max_drawdown=-0.02),
                "deep_lgbm": _mk_deep(total_return=-0.05, max_drawdown=-0.03),
            },
        }
    }
    rec = _recommend(
        summary,
        fairness_gate={
            "blocked": True,
            "blocked_reasons": ["latest_scheduled_lgbm_training_failed", "lgbm_model_stale_vs_latest_training"],
        },
    )
    assert rec.get("decision") == "keep_shadow"
    assert rec.get("reason") == "compare_fairness_gate_blocked"
    assert bool(((rec.get("evidence") or {}).get("fairness_gate") or {}).get("blocked")) is True
