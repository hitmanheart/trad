# tests/zservices/trading/test_trading_plan_offline_eval_execution_diagnostics.py

from __future__ import annotations

from zservices.trading.trading_plan_offline_evaluation_service import _extract_execution_diagnostics


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def test_extract_execution_diagnostics_includes_cash_utilization_and_hints() -> None:
    # Minimal engine-like result (facts-only).
    result = {
        "portfolio_history": [
            {"date": "2026-01-01", "portfolio_value": 100.0, "cash": 100.0, "positions": {"AAA": 0.0}},
            {"date": "2026-01-02", "portfolio_value": 100.0, "cash": 80.0, "positions": {"AAA": 20.0}},
            {"date": "2026-01-03", "portfolio_value": 100.0, "cash": 70.0, "positions": {"AAA": 30.0}},
        ],
        "trade_history": [
            {"execution_time": "2026-01-02T09:30:00Z"},
        ],
        "order_history": [
            {"status": "FILLED", "tags": {}, "fee": 0.0, "slippage": 0.0, "executed_quantity": 1.0},
            {"status": "REJECTED", "tags": {"rejection_reason": "min_trade_value"}},
        ],
    }

    # Planned signals: sparse and light exposure. Without explicit seat-local
    # evidence this must not be labelled as an RL-seat light-position fact.
    signals_by_date = {
        "2026-01-01": [],
        "2026-01-02": [{"symbol": "AAA", "target_position": 0.10}],
        "2026-01-03": [],
    }

    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date=signals_by_date,
        window_end="2026-01-03",
    )

    cu = diag.get("cash_utilization")
    assert isinstance(cu, dict)
    assert cu.get("avg_cash_ratio") is not None
    assert float(cu["avg_cash_ratio"]) > 0.0

    sw = diag.get("signals_window")
    assert isinstance(sw, dict)
    assert float(sw.get("avg_sum_target_position") or 0.0) < 0.8

    orders = diag.get("orders")
    assert isinstance(orders, dict)
    assert int(orders.get("rejected") or 0) == 1

    hints = diag.get("hints")
    assert isinstance(hints, list)
    joined = "\n".join([str(x) for x in hints])
    assert "现金占比偏高" in joined or "资金使用效率偏低" in joined
    assert "计划明显轻仓/空仓" not in joined
    assert "订单拒绝" in joined


def test_extract_execution_diagnostics_uses_explicit_seat_local_exposure_for_light_position_hint() -> None:
    diag = _extract_execution_diagnostics(
        result={"portfolio_history": [{"date": "2026-01-01"}], "trade_history": [], "order_history": []},
        signals_by_date={
            "2026-01-01": [{"symbol": "AAA", "target_position": 0.05}],
        },
        seat_local_signals_by_date={
            "2026-01-01": [
                {
                    "symbol": "AAA",
                    "target_position": 0.05,
                    "rl_target_position_seat_local_after_budget": 0.20,
                }
            ]
        },
        window_end="2026-01-01",
    )

    signals_window = _require_mapping(diag["signals_window"])
    assert signals_window["avg_sum_target_position"] == 0.05
    assert signals_window["avg_sum_target_position_account_scaled"] == 0.05
    assert signals_window["avg_sum_target_position_seat_local"] == 0.20
    assert signals_window["seat_local_target_position_field"] == "rl_target_position_seat_local_after_budget"
    assert signals_window["seat_local_target_position_days"] == 1
    hints = diag["hints"]
    assert isinstance(hints, list)
    assert "席位本地目标总仓位" in "\n".join(str(item) for item in hints)


def test_extract_execution_diagnostics_can_read_policy_raw_seat_local_field() -> None:
    diag = _extract_execution_diagnostics(
        result={"portfolio_history": [{"date": "2026-01-01"}], "trade_history": [], "order_history": []},
        signals_by_date={"2026-01-01": [{"symbol": "AAA", "target_position": 0.20}]},
        seat_local_signals_by_date={
            "2026-01-01": [
                {
                    "symbol": "AAA",
                    "target_position": 0.20,
                    "rl_target_position_seat_local": 0.80,
                    "rl_target_position_seat_local_after_budget": 0.20,
                }
            ]
        },
        seat_local_target_position_field="rl_target_position_seat_local",
        window_end="2026-01-01",
    )

    signals_window = _require_mapping(diag["signals_window"])
    assert signals_window["avg_sum_target_position_seat_local"] == 0.80
    assert signals_window["seat_local_target_position_field"] == "rl_target_position_seat_local"
    assert (
        signals_window["seat_local_target_position_semantic"]
        == "policy_raw_seat_local_before_budget_sizing_arbitration_and_scheduler"
    )


def test_extract_execution_diagnostics_counts_explicit_exit_as_effective_signal() -> None:
    diag = _extract_execution_diagnostics(
        result={"portfolio_history": [], "trade_history": [], "order_history": []},
        signals_by_date={
            "2026-01-01": [{"symbol": "AAA", "target_position": 0.1, "signal_action": "buy"}],
            "2026-01-02": [{"symbol": "AAA", "target_position": 0.0, "signal_action": "sell"}],
            "2026-01-03": [{"symbol": "AAA", "target_position": 0.0, "signal_action": "hold"}],
            "2026-01-04": [],
        },
        window_end="2026-01-04",
    )

    signals_window = diag.get("signals_window")
    assert isinstance(signals_window, dict)
    assert signals_window["days_total"] == 4
    assert signals_window["days_with_any_signal"] == 2
    assert signals_window["days_with_valid_decision"] == 0
    assert signals_window["days_with_explicit_exit_signal"] == 1
    assert signals_window["avg_nonzero_count"] == 0.25


def test_extract_execution_diagnostics_counts_final_order_action_without_relabeling_raw_hold() -> None:
    diag = _extract_execution_diagnostics(
        result={"portfolio_history": [], "trade_history": [], "order_history": []},
        signals_by_date={
            "2026-01-01": [{"symbol": "AAA", "target_position": 0.0, "signal_action": "hold"}],
            "2026-01-02": [],
        },
        formal_action_days_by_date={"2026-01-01": True},
        window_end="2026-01-02",
    )

    signals_window = diag.get("signals_window")
    assert isinstance(signals_window, dict)
    assert signals_window["days_with_any_signal"] == 1
    assert signals_window["days_with_valid_decision"] == 0
    assert signals_window["days_with_explicit_exit_signal"] == 0
    assert signals_window["days_with_final_order_action"] == 1


def test_extract_execution_diagnostics_counts_ready_all_hold_as_valid_decision() -> None:
    diag = _extract_execution_diagnostics(
        result={"portfolio_history": [], "trade_history": [], "order_history": []},
        signals_by_date={"2026-01-01": [], "2026-01-02": []},
        valid_decision_days_by_date={"2026-01-01": True, "2026-01-02": True},
        window_end="2026-01-02",
    )

    signals_window = diag.get("signals_window")
    assert isinstance(signals_window, dict)
    assert signals_window["days_with_any_signal"] == 0
    assert signals_window["days_with_non_hold_action"] == 0
    assert signals_window["days_with_valid_decision"] == 2


def test_extract_execution_diagnostics_surfaces_lifecycle_and_adjustment_facts() -> None:
    result = {
        "portfolio_history": [
            {"date": "2026-01-01", "portfolio_value": 100.0, "cash": 100.0},
        ],
        "trade_history": [],
        "order_history": [],
        "engine_facts": {
            "adjustment": {
                "status": "partial",
                "method": "adj_factor_forward_adjustment",
                "applied_count": 1,
                "missing_count": 1,
                "invalid_count": 0,
                "missing_symbols_sample": ["000002.SZ"],
            },
            "delisting": {
                "status": "ok",
                "affected_count": 1,
                "affected_symbols_sample": ["000003.SZ"],
                "unknown_count": 0,
            },
            "delisting_valuation": {
                "status": "applied",
                "event_count": 1,
                "affected_count": 1,
                "affected_symbols_sample": ["000003.SZ"],
                "impact_value_total": 1234.5,
            },
        },
    }

    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date={"2026-01-01": []},
        window_end="2026-01-01",
    )

    data_quality = diag.get("data_quality")
    assert isinstance(data_quality, dict)
    adjustment = data_quality.get("adjustment")
    assert isinstance(adjustment, dict)
    assert adjustment.get("missing_count") == 1
    delisting = data_quality.get("delisting")
    assert isinstance(delisting, dict)
    assert delisting.get("affected_count") == 1
    delisting_valuation = data_quality.get("delisting_valuation")
    assert isinstance(delisting_valuation, dict)
    assert delisting_valuation.get("event_count") == 1

    validity = diag.get("backtest_validity")
    assert isinstance(validity, dict)
    assert validity.get("is_qualified") is False
    assert validity.get("review_status") == "requires_manual_review"
    assert validity.get("manual_review_required") is True
    assert "delisting_or_inactive_symbol_present" in list(validity.get("reasons") or [])
    assert "adj_factor_incomplete" in list(validity.get("reasons") or [])
    assert validity.get("delisting_affected_count") == 1
    assert validity.get("delisting_affected_symbols_sample") == ["000003.SZ"]
    assert "delisting_zero_valuation_applied" in list(validity.get("reasons") or [])
    assert validity.get("delisting_zero_valuation_event_count") == 1
    assert validity.get("delisting_zero_valuation_symbols_sample") == ["000003.SZ"]
    assert validity.get("delisting_zero_valuation_impact_value_total") == 1234.5
    assert validity.get("adj_factor_missing_count") == 1
    assert validity.get("adj_factor_missing_symbols_sample") == ["000002.SZ"]

    hints = diag.get("hints")
    assert isinstance(hints, list)
    joined = "\n".join(str(x) for x in hints)
    assert "退市/非上市状态风险" in joined
    assert "退市持仓保守估值" in joined
    assert "复权因子不完整" in joined


def test_extract_execution_diagnostics_keeps_adj_factor_gap_as_non_blocking_fact() -> None:
    result = {
        "portfolio_history": [
            {"date": "2026-01-01", "portfolio_value": 100.0, "cash": 100.0},
        ],
        "trade_history": [],
        "order_history": [],
        "engine_facts": {
            "adjustment": {
                "status": "partial",
                "missing_count": 1,
                "invalid_count": 0,
                "missing_symbols_sample": ["000002.SZ"],
            },
            "delisting": {
                "status": "ok",
                "affected_count": 0,
                "affected_symbols_sample": [],
            },
        },
    }

    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date={"2026-01-01": []},
        window_end="2026-01-01",
    )

    validity = diag.get("backtest_validity")
    assert isinstance(validity, dict)
    assert validity.get("is_qualified") is True
    assert validity.get("review_status") == "ok"
    assert validity.get("manual_review_required") is False
    assert list(validity.get("reasons") or []) == ["adj_factor_incomplete"]
