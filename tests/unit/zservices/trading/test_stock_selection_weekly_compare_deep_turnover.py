"""
文件路径：tests/unit/zservices/trading/test_stock_selection_weekly_compare_deep_turnover.py
文件名：test_stock_selection_weekly_compare_deep_turnover.py
文件职责：回归保护：deep backtest 汇总应携带 turnover 统计（与 signal 层一致的“周调仓等权近似”口径）。
"""

from __future__ import annotations


def test_summarize_deep_includes_turnover_and_skips_none() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _summarize

    signal_weekly = {
        "stable": {
            "sl": [{"avg_forward_return": 0.01, "hit_rate": 0.5, "turnover": {"status": "no_prev", "turnover": None}}],
            "lgbm": [{"avg_forward_return": 0.01, "hit_rate": 0.5, "turnover": {"status": "no_prev", "turnover": None}}],
            "moe": [{"avg_forward_return": 0.01, "hit_rate": 0.5, "turnover": {"status": "no_prev", "turnover": None}}],
        }
    }
    deep_bt = {
        "stable": {
            "sl": [
                {"skipped": False, "week_return": 0.01, "final_value": 101.0, "order_rejection": {}, "turnover": {"status": "no_prev", "turnover": None}},
                {"skipped": False, "week_return": 0.02, "final_value": 103.0, "order_rejection": {}, "turnover": {"status": "ok", "turnover": 0.25}},
            ],
            "lgbm": [
                {"skipped": False, "week_return": 0.01, "final_value": 101.0, "order_rejection": {}, "turnover": {"status": "no_prev", "turnover": None}},
                {"skipped": False, "week_return": 0.02, "final_value": 103.0, "order_rejection": {}, "turnover": {"status": "ok", "turnover": 0.5}},
            ],
            "moe": [],
        }
    }

    class _P:
        months = 6
        week_stride = 1
        signal_entry_delay_days = 1
        signal_horizon_trading_days = 5
        per_trader_horizon = {}
        deep_backtest_trader_types = ["stable"]

    out = _summarize(signal_weekly=signal_weekly, deep_bt=deep_bt, policy=_P())
    st = out.get("trader", {}).get("stable", {})
    d = st.get("deep_lgbm", {})
    assert d.get("weeks") == 2
    # None turnover week should be ignored: mean should equal the single valid value.
    assert abs(float(d.get("turnover_mean") or 0.0) - 0.5) < 1e-12
    assert float(d.get("turnover_soft_cap") or 0.0) == 0.30
