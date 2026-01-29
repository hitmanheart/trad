"""
文件路径: tests/unit/zservices/test_offline_eval_execution_diagnostics_orders.py
文件名: test_offline_eval_execution_diagnostics_orders.py
主要功能/职责: 验证离线评估 execution_diagnostics 能从 order_history/trade_history 汇总“成交失败原因/成本/可交易性”事实字段（facts-only）。
"""

from __future__ import annotations

from zservices.trading.trading_plan_offline_evaluation_service import _extract_execution_diagnostics


def test_execution_diagnostics_includes_orders_summary_and_cost() -> None:
    result = {
        "portfolio_history": [{"date": "2020-01-01"}, {"date": "2020-01-02"}],
        "trade_history": [
            {
                "asset_id": "000001.SZ",
                "executed_quantity": 100.0,
                "executed_price": 10.0,
                "execution_time": "2020-01-02T09:30:00",
                "fees": 1.0,
                "slippage": 0.01,
                "action": "buy",
            }
        ],
        "order_history": [
            {
                "order_id": "o1",
                "asset_id": "000001.SZ",
                "quantity": 100.0,
                "limit_price": 10.0,
                "side": "buy",
                "timestamp": "2020-01-02T09:30:00",
                "status": "FILLED",
                "tags": {},
                "fee": 1.0,
                "executed_price": 10.0,
                "executed_quantity": 100.0,
            },
            {
                "order_id": "o2",
                "asset_id": "000002.SZ",
                "quantity": 100.0,
                "limit_price": 11.0,
                "side": "buy",
                "timestamp": "2020-01-02T09:30:00",
                "status": "REJECTED",
                "tags": {"rejection_reason": "Insufficient cash"},
                "fee": 0.0,
                "executed_price": 0.0,
                "executed_quantity": 0.0,
            },
        ],
    }
    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date={"2020-01-02": [{"symbol": "000001.SZ", "target_position": 0.1}]},
        window_end="2020-01-02",
    )

    assert diag["facts_only"] is True
    assert diag["orders"]["total"] == 2
    assert diag["orders"]["filled"] == 1
    assert diag["orders"]["rejected"] == 1
    assert diag["orders"]["rejection_reasons"]["Insufficient cash"] == 1
    assert diag["cost"]["fees_total"] == 1.0
    assert diag["cost"]["turnover"] == 100.0 * 10.0

    # Plan-derived exposure summary (helps explain profitability gate outcomes).
    assert diag["signals_window"]["facts_only"] is True
    assert diag["signals_window"]["days_total"] == 1
    assert diag["signals_window"]["days_with_any_signal"] == 1
    assert diag["signals_window"]["avg_nonzero_count"] == 1.0
    assert diag["signals_window"]["avg_sum_target_position"] == 0.1
