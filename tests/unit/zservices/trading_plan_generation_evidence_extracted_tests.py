"""
文件路径：tests/unit/zservices/trading_plan_generation_evidence_extracted_tests.py
文件名：trading_plan_generation_evidence_extracted_tests.py
文件职责：承接 trading_plan_generation_evidence 的单票持仓行为与 held_add artifact 长测试簇，降低主测试文件体积。
"""

from __future__ import annotations

import json

from tests.unit.zservices.test_trading_plan_generation_evidence import (
    _FakeUnifiedDataManager,
    _install_held_add_flag_fake_builder,
    _patch_static_ohlcv_data_manager,
    _plan_orders,
    _signal_rows,
    _trader_action_summary,
    _trader_evidence_action_summary,
)
from tests.unit.zservices.trading_plan_generation_evidence_test_helpers import (
    _basic_trading_plan_config,
    _generate_single_trader_plan,
    _single_position_account_config,
    _single_seat_plan_inputs,
    _single_symbol_holding_plan_setup,
    _write_seat_ledger,
    _write_stock_selection_snapshot,
)


def test_stable_plan_emits_reduce_order_for_owned_holding_when_trend_softens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(30)] + [11.50, 11.52, 11.50, 11.45, 11.40, 11.36, 11.33, 11.30, 11.26, 11.22],
    )

    snapshot_path = tmp_path / "snapshot_reduce.json"
    _write_stock_selection_snapshot(snapshot_path, symbols=["000001.SZ"])

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(seat_ledger_path, shares_total=200.0, avg_cost=10.8)

    plan_inputs = _single_seat_plan_inputs(
        snapshot_path=snapshot_path,
        deployable_cash=0.0,
        approved_buying_power=0.0,
        committed_capital=10000.0,
    )
    account_config = _single_position_account_config(
        seat_ledger_path=seat_ledger_path,
        shares=200.0,
        cost_price=10.8,
    )

    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="stable",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
    )

    reduce_rows = _signal_rows(payload, "reduce")
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((200.0 * 11.22) / 10000.0)
    assert float(row.get("local_intended_target_position_before_position_sizing") or 0.0) == float(
        row.get("target_position") or 0.0
    )
    assert "trader_intended_target_position" not in row
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1
    assert int((summary.get("non_buy_reason_counts") or {}).get("held_reduce_minimal") or 0) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (
        ((trader_evidence.get("diagnostics") or {}).get("trader"))
        if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict)
        else {}
    )
    ev_summary = (
        ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    )
    assert int(ev_summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1


def test_stable_plan_emits_buy_order_for_owned_holding_when_held_add_triggers(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.06 for i in range(30)] + [11.9, 12.0, 12.05, 12.12, 12.18, 12.24, 12.30, 12.36, 12.42, 12.48],
        open_offset=-0.01,
    )

    snapshot_path = tmp_path / "snapshot_held_add.json"
    _write_stock_selection_snapshot(snapshot_path, symbols=["000001.SZ"])

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(seat_ledger_path, shares_total=50.0, avg_cost=10.8)

    plan_inputs = _single_seat_plan_inputs(
        snapshot_path=snapshot_path,
        deployable_cash=10000.0,
        approved_buying_power=5000.0,
        committed_capital=20000.0,
        reserved_cash=5000.0,
    )
    account_config = _single_position_account_config(
        seat_ledger_path=seat_ledger_path,
        shares=50.0,
        cost_price=10.8,
        available_cash=30000.0,
    )

    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="stable",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
    )

    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    buy_rows = [row for row in signals if isinstance(row, dict) and str(row.get("symbol") or "") == "000001.SZ"]
    assert buy_rows
    row = buy_rows[0]
    assert float(row.get("target_position") or 0.0) > 0.0
    assert float(row.get("local_intended_target_position_before_position_sizing") or 0.0) > 0.0
    assert "trader_intended_target_position" not in row
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert "held_add_minimal" in str(row.get("reasoning") or "")
    signal_snapshot = row.get("held_reasoning_snapshot") if isinstance(row.get("held_reasoning_snapshot"), dict) else {}
    assert str(signal_snapshot.get("reasoning_key") or "") == "held_add_minimal"
    assert float(signal_snapshot.get("target_position") or 0.0) > 0.0

    assert _plan_orders(payload, "buy")

    summary = _trader_action_summary(payload)
    assert int(summary.get("held_add_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("active_buy") or 0) >= 1
    assert int((summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_add_minimal") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int(ev_summary.get("held_add_count") or 0) >= 1
    assert int((ev_summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_add_minimal") or 0) >= 1


def test_stable_plan_keeps_holding_when_trend_still_ok_but_position_already_sufficient(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.06 for i in range(30)] + [11.9, 12.0, 12.05, 12.12, 12.18, 12.24, 12.30, 12.36, 12.42, 12.48],
        open_offset=-0.01,
    )

    snapshot_path = tmp_path / "snapshot_held_keep.json"
    _write_stock_selection_snapshot(snapshot_path, symbols=["000001.SZ"])

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(seat_ledger_path, shares_total=300.0, avg_cost=10.8)

    plan_inputs = _single_seat_plan_inputs(
        snapshot_path=snapshot_path,
        deployable_cash=0.0,
        approved_buying_power=0.0,
        committed_capital=3000.0,
    )
    account_config = _single_position_account_config(
        seat_ledger_path=seat_ledger_path,
        shares=300.0,
        cost_price=10.8,
    )

    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="stable",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
    )

    assert str((payload.get("trading_plan") or {}).get("status") or "") == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    summary = _trader_action_summary(payload)
    assert int((summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1
    assert int(summary.get("sell_signal_symbol_count") or 0) == 0
    assert int((summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_keep_minimal") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int((ev_summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1
    assert int((ev_summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_keep_minimal") or 0) >= 1


def test_trend_plan_emits_reduce_order_for_owned_holding_when_trend_softens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.04 for i in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="trend",
        snapshot_name="snapshot_trend_reduce.json",
        selected_symbols=["000001.SZ"],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    reduce_rows = _signal_rows(payload, "reduce")
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((600.0 * 11.00) / 100000.0)
    assert abs(
        float(row.get("local_intended_target_position_before_position_sizing") or 0.0)
        - float(row.get("target_position") or 0.0)
    ) < 1e-9
    assert "trader_intended_target_position" not in row
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int(ev_summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1


def test_trend_plan_emits_sell_order_for_owned_holding_when_trend_breaks_hard(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.04 for i in range(34)] + [11.10, 10.95, 10.80, 10.60, 10.40, 10.20],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="trend",
        snapshot_name="snapshot_trend_exit.json",
        selected_symbols=[],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    sell_rows = _signal_rows(payload, "sell")
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(
        sell_rows[0].get("local_intended_target_position_before_position_sizing")
        if sell_rows[0].get("local_intended_target_position_before_position_sizing") is not None
        else 1.0
    ) == 0.0
    assert "trader_intended_target_position" not in sell_rows[0]
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0) >= 1


def test_trend_plan_emits_buy_order_for_owned_holding_when_held_add_triggers(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(monkeypatch, [10.0 + i * 0.05 for i in range(40)])
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="trend",
        snapshot_name="snapshot_trend_held_add.json",
        selected_symbols=["000001.SZ"],
        deployable_cash=20000.0,
        approved_buying_power=10000.0,
        committed_capital=70000.0,
        reserved_cash=10000.0,
        account_shares=50.0,
        available_cash=30000.0,
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    buy_rows = [row for row in signals if isinstance(row, dict) and str(row.get("symbol") or "") == "000001.SZ"]
    assert buy_rows
    row = buy_rows[0]
    assert float(row.get("target_position") or 0.0) > 0.0
    assert float(row.get("local_intended_target_position_before_position_sizing") or 0.0) > 0.0
    assert "trader_intended_target_position" not in row
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert "held_add_minimal" in str(row.get("reasoning") or "")

    assert _plan_orders(payload, "buy")

    summary = _trader_action_summary(payload)
    assert int(summary.get("held_add_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("active_buy") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int(ev_summary.get("held_add_count") or 0) >= 1


def test_trend_plan_keeps_holding_when_trend_stays_strong(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(34)] + [11.58, 11.64, 11.70, 11.76, 11.82, 11.88],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="trend",
        snapshot_name="snapshot_trend_keep.json",
        selected_symbols=["000001.SZ"],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )
    assert str((payload.get("trading_plan") or {}).get("status") or "") == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    summary = _trader_action_summary(payload)
    assert int((summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int((ev_summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1


def test_opportunistic_plan_emits_reduce_order_for_owned_holding_when_short_term_edge_weakens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="opportunistic",
        snapshot_name="snapshot_opp_reduce.json",
        selected_symbols=[],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="opportunistic",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    reduce_rows = _signal_rows(payload, "reduce")
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((600.0 * 11.49) / 100000.0)
    assert abs(
        float(row.get("local_intended_target_position_before_position_sizing") or 0.0)
        - float(row.get("target_position") or 0.0)
    ) < 1e-9
    assert "trader_intended_target_position" not in row
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int(ev_summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1


def test_opportunistic_plan_emits_sell_order_for_owned_holding_when_short_term_breaks_hard(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(35)] + [11.60, 11.35, 11.05, 10.80, 10.55],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="opportunistic",
        snapshot_name="snapshot_opp_exit.json",
        selected_symbols=[],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="opportunistic",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    sell_rows = _signal_rows(payload, "sell")
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(
        sell_rows[0].get("local_intended_target_position_before_position_sizing")
        if sell_rows[0].get("local_intended_target_position_before_position_sizing") is not None
        else 1.0
    ) == 0.0
    assert "trader_intended_target_position" not in sell_rows[0]
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0) >= 1


def test_opportunistic_plan_keeps_holding_when_short_term_edge_stays_good(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(35)] + [11.95, 12.02, 12.10, 12.18, 12.26],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="opportunistic",
        snapshot_name="snapshot_opp_keep.json",
        selected_symbols=["000001.SZ"],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="opportunistic",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )
    assert str((payload.get("trading_plan") or {}).get("status") or "") == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    summary = _trader_action_summary(payload)
    assert int((summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int((ev_summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1


def test_explorer_plan_emits_reduce_order_for_owned_holding_when_anomaly_fades(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(34)] + [11.74, 11.72, 11.70, 11.69, 11.68, 11.69],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="explorer",
        snapshot_name="snapshot_explorer_reduce.json",
        selected_symbols=[],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="explorer",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    sell_rows = _signal_rows(payload, "reduce")
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 0.0) > 0.0
    assert float(
        sell_rows[0].get("local_intended_target_position_before_position_sizing")
        if sell_rows[0].get("local_intended_target_position_before_position_sizing") is not None
        else 0.0
    ) > 0.0
    assert "trader_intended_target_position" not in sell_rows[0]
    assert "held_reduce_minimal" in str(sell_rows[0].get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0) >= 1


def test_explorer_plan_emits_exit_order_for_owned_holding_when_anomaly_breaks_down(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(34)] + [11.62, 11.45, 11.20, 10.95, 10.78, 10.60],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="explorer",
        snapshot_name="snapshot_explorer_exit.json",
        selected_symbols=[],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="explorer",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )

    sell_rows = _signal_rows(payload, "sell")
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(
        sell_rows[0].get("local_intended_target_position_before_position_sizing")
        if sell_rows[0].get("local_intended_target_position_before_position_sizing") is not None
        else 1.0
    ) == 0.0
    assert "trader_intended_target_position" not in sell_rows[0]
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert int(summary.get("sell_signal_symbol_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0) >= 1


def test_explorer_plan_keeps_holding_when_anomaly_stays_alive(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(35)] + [11.96, 12.05, 12.14, 12.24, 12.35],
    )
    snapshot_path, plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="explorer",
        snapshot_name="snapshot_explorer_keep.json",
        selected_symbols=["000001.SZ"],
    )
    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="explorer",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
        as_of_date="2026-01-23",
    )
    assert str((payload.get("trading_plan") or {}).get("status") or "") == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    summary = _trader_action_summary(payload)
    assert int((summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1

    ev_summary = _trader_evidence_action_summary(payload)
    assert int((ev_summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0) >= 1


def test_explorer_plan_writes_held_add_experiment_artifact(tmp_path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    snapshot = {
        "stock_selection_by_trader": {
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_explorer.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "seats": {
                        "explorer": {
                            "owner_trader": "explorer",
                            "deployable_cash": 50000.0,
                            "approved_buying_power": 50000.0,
                            "committed_capital": 10000.0,
                            "reserved_cash": 0.0,
                        }
                    },
                },
            },
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "seats": {
                    "explorer": {
                        "positions": {
                            "000004.SZ": {
                                "owner_trader": "explorer",
                                "shares_total": 1000,
                                "sellable_shares": 1000,
                                "locked_shares_today": 0,
                                "avg_cost": 9.8,
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    account_config = {
        "seat_ledger": {"path": str(seat_ledger_path)},
        "positions": {"000004.SZ": {"shares": 1000, "cost_price": 9.8}},
        "total_value": 100000.0,
        "available_cash": 50000.0,
    }

    cfg = _basic_trading_plan_config(m)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["explorer"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = json.loads((out_dir / "trading_plan_explorer.json").read_text(encoding="utf-8"))
    experiment_path = out_dir / "trading_plan_held_add_experiment_explorer.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "explorer"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "explorer_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_explorer.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = (
        held_add_diag.get("target_position_compare_preview")
        if isinstance(held_add_diag.get("target_position_compare_preview"), list)
        else []
    )
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000004.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.0) < 1e-12
    assert float(first_compare.get("experiment_target_position") or 0.0) > 0.0
    assert float(first_compare.get("delta_target_position") or 0.0) > 0.0

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    reasoning = str(first_signal.get("reasoning") or "")
    assert "held_add_minimal(" in reasoning
    assert first_signal.get("has_position") is True
    assert float(first_signal.get("sellable_shares") or 0.0) == 1000.0

    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals == []


def test_opportunistic_plan_writes_held_add_experiment_artifact_only_when_flag_enabled(tmp_path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    _install_held_add_flag_fake_builder(
        m,
        monkeypatch,
        trader_type="opportunistic",
        symbol="000003.SZ",
        flag_name="opportunistic_held_add",
        baseline_target_position=0.09,
        experiment_target_position=0.12,
    )
    snapshot_path, base_plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="opportunistic",
        symbol="000003.SZ",
        snapshot_name="snapshot_opportunistic.json",
        selected_symbols=["000003.SZ"],
        shares_total=1000.0,
        avg_cost=9.8,
        cost_price=9.8,
        deployable_cash=50000.0,
        approved_buying_power=50000.0,
        committed_capital=9000.0,
        available_cash=50000.0,
    )

    out_dir_no_flag = tmp_path / "plans_no_flag_opp"
    _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="opportunistic",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=base_plan_inputs,
        out_dir_name="plans_no_flag_opp",
    )
    assert not (out_dir_no_flag / "trading_plan_held_add_experiment_opportunistic.json").exists()

    plan_inputs_with_flag = json.loads(json.dumps(base_plan_inputs, ensure_ascii=False))
    plan_inputs_with_flag["default"]["portfolio_context"]["experiment_flags"] = {"opportunistic_held_add": True}

    out_dir = tmp_path / "plans_with_flag_opp"
    canonical = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="opportunistic",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs_with_flag,
        out_dir_name="plans_with_flag_opp",
    )

    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals
    assert canonical_signals[0].get("action") == "hold"
    canonical_plan_inputs = canonical.get("plan_inputs") or {}
    canonical_portfolio_context = (
        ((canonical_plan_inputs.get("default") or {}).get("portfolio_context"))
        if isinstance(canonical_plan_inputs.get("default"), dict)
        else {}
    )
    assert isinstance(canonical_portfolio_context, dict)
    assert "experiment_flags" not in canonical_portfolio_context

    experiment_path = out_dir / "trading_plan_held_add_experiment_opportunistic.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "opportunistic"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "opportunistic_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_opportunistic.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = (
        held_add_diag.get("target_position_compare_preview")
        if isinstance(held_add_diag.get("target_position_compare_preview"), list)
        else []
    )
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000003.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.09) < 1e-12
    assert abs(float(first_compare.get("experiment_target_position") or 0.0) - 0.12) < 1e-12
    assert abs(float(first_compare.get("delta_target_position") or 0.0) - 0.03) < 1e-12

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    assert first_signal.get("action") == "buy"
    assert first_signal.get("seat_action_mode") == "held_add"
    exp_plan_inputs = experiment.get("plan_inputs") or {}
    exp_portfolio_context = (
        ((exp_plan_inputs.get("default") or {}).get("portfolio_context"))
        if isinstance(exp_plan_inputs.get("default"), dict)
        else {}
    )
    exp_flags = exp_portfolio_context.get("experiment_flags") if isinstance(exp_portfolio_context, dict) else {}
    assert isinstance(exp_flags, dict)
    assert exp_flags.get("opportunistic_held_add") is True


def test_trend_plan_writes_held_add_experiment_artifact_only_when_flag_enabled(tmp_path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    _install_held_add_flag_fake_builder(
        m,
        monkeypatch,
        trader_type="trend",
        symbol="000002.SZ",
        flag_name="trend_held_add",
        baseline_target_position=0.31,
        experiment_target_position=0.36,
    )
    snapshot_path, base_plan_inputs, account_config = _single_symbol_holding_plan_setup(
        tmp_path,
        trader_type="trend",
        symbol="000002.SZ",
        snapshot_name="snapshot_trend.json",
        selected_symbols=["000002.SZ"],
        shares_total=1000.0,
        avg_cost=9.8,
        cost_price=9.8,
        deployable_cash=50000.0,
        approved_buying_power=50000.0,
        committed_capital=31000.0,
        available_cash=50000.0,
    )

    out_dir_no_flag = tmp_path / "plans_no_flag"
    _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=base_plan_inputs,
        out_dir_name="plans_no_flag",
    )
    assert not (out_dir_no_flag / "trading_plan_held_add_experiment_trend.json").exists()

    plan_inputs_with_flag = json.loads(json.dumps(base_plan_inputs, ensure_ascii=False))
    plan_inputs_with_flag["default"]["portfolio_context"]["experiment_flags"] = {"trend_held_add": True}

    out_dir = tmp_path / "plans_with_flag"
    canonical = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="trend",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs_with_flag,
        out_dir_name="plans_with_flag",
    )

    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals
    assert canonical_signals[0].get("action") == "hold"
    canonical_plan_inputs = canonical.get("plan_inputs") or {}
    canonical_portfolio_context = (
        ((canonical_plan_inputs.get("default") or {}).get("portfolio_context"))
        if isinstance(canonical_plan_inputs.get("default"), dict)
        else {}
    )
    assert isinstance(canonical_portfolio_context, dict)
    assert "experiment_flags" not in canonical_portfolio_context

    experiment_path = out_dir / "trading_plan_held_add_experiment_trend.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "trend"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "trend_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_trend.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = (
        held_add_diag.get("target_position_compare_preview")
        if isinstance(held_add_diag.get("target_position_compare_preview"), list)
        else []
    )
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000002.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.31) < 1e-12
    assert abs(float(first_compare.get("experiment_target_position") or 0.0) - 0.36) < 1e-12
    assert abs(float(first_compare.get("delta_target_position") or 0.0) - 0.05) < 1e-12

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    assert first_signal.get("action") == "buy"
    assert first_signal.get("seat_action_mode") == "held_add"
    exp_plan_inputs = experiment.get("plan_inputs") or {}
    exp_portfolio_context = (
        ((exp_plan_inputs.get("default") or {}).get("portfolio_context"))
        if isinstance(exp_plan_inputs.get("default"), dict)
        else {}
    )
    exp_flags = exp_portfolio_context.get("experiment_flags") if isinstance(exp_portfolio_context, dict) else {}
    assert isinstance(exp_flags, dict)
    assert exp_flags.get("trend_held_add") is True
