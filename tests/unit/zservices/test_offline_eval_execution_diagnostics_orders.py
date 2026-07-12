"""
文件路径: tests/unit/zservices/test_offline_eval_execution_diagnostics_orders.py
文件名: test_offline_eval_execution_diagnostics_orders.py
主要功能/职责: 验证离线评估 execution_diagnostics 能从 order_history/trade_history 汇总"成交失败原因/成本/可交易性"事实字段（facts-only）。
"""

from __future__ import annotations

from pathlib import Path

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.trading.trading_plan_offline_evaluation_service import (
    _append_paper_trade_fills_to_account_ledger,
    _build_execution_day_owner_snapshots,
    _build_execution_day_trade_fills_from_orders,
    _extract_execution_diagnostics,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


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
    orders = _require_mapping(diag["orders"])
    assert orders["total"] == 2
    assert orders["filled"] == 1
    assert orders["rejected"] == 1
    rejection_reasons = _require_mapping(orders["rejection_reasons"])
    assert rejection_reasons["Insufficient cash"] == 1
    cost = _require_mapping(diag["cost"])
    assert cost["fees_total"] == 1.0
    assert cost["turnover"] == 100.0 * 10.0

    # Plan-derived exposure summary (helps explain profitability gate outcomes).
    signals_window = _require_mapping(diag["signals_window"])
    assert signals_window["facts_only"] is True
    assert signals_window["days_total"] == 1
    assert signals_window["days_with_any_signal"] == 1
    assert signals_window["avg_nonzero_count"] == 1.0
    assert signals_window["avg_sum_target_position"] == 0.1


def test_append_paper_trade_fills_to_account_ledger_preserves_owner_seat_and_is_idempotent(tmp_path: Path) -> None:
    base_dir = tmp_path / "runtime_data" / "accounting"
    ledger_paths = AccountLedgerPaths(base_dir=base_dir)

    trade_history = [
        {
            "asset_id": "000001.SZ",
            "executed_quantity": 100.0,
            "executed_price": 10.0,
            "execution_time": "2026-01-02T09:30:00",
            "fees": 0.12,
            "action": "buy",
        }
    ]
    owner_snapshots_by_date = {
        "2026-01-02": {
            "000001.SZ": {
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
            }
        }
    }

    first = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots_by_date,
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="official_default_plan",
        source_plan_root="reports/trader_plans",
        source_plan_identity="official_default_plan|reports/trader_plans|default|2026-01-02",
    )
    second = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots_by_date,
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="official_default_plan",
        source_plan_root="reports/trader_plans",
        source_plan_identity="official_default_plan|reports/trader_plans|default|2026-01-02",
    )

    ledger = AccountLedger(paths=ledger_paths)
    events = ledger.load_events()

    assert first["appended"] == 1
    assert first["skipped_existing"] == 0
    assert second["appended"] == 0
    assert second["skipped_existing"] == 1
    assert len(events) == 1
    payload = _require_mapping(events[0]["payload"])
    assert payload["symbol"] == "000001.SZ"
    assert payload["side"] == "buy"
    assert payload["owner_trader"] == "stable"
    assert payload["seat_id"] == "stable"
    assert payload["policy_scope"] == "seat"
    assert payload["source"] == "paper_trading_replay"
    assert payload["source_epoch_id"] == "epoch_a"
    assert payload["source_scope"] == "official_default_plan"
    assert payload["source_plan_root"] == "reports/trader_plans"
    assert payload["source_plan_identity"] == "official_default_plan|reports/trader_plans|default|2026-01-02"


def test_append_paper_trade_fills_to_account_ledger_separates_source_identities(tmp_path: Path) -> None:
    base_dir = tmp_path / "runtime_data" / "accounting"
    ledger_paths = AccountLedgerPaths(base_dir=base_dir)
    trade_history = [
        {
            "asset_id": "000001.SZ",
            "executed_quantity": 100.0,
            "executed_price": 10.0,
            "execution_time": "2026-01-02T09:30:00",
            "fees": 0.12,
            "action": "buy",
        }
    ]

    official = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date={},
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="official_default_plan",
        source_plan_root="reports/trader_plans",
        source_plan_identity="official_default_plan|reports/trader_plans|default|2026-01-02",
    )
    replay = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date={},
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="production_aligned_replay",
        source_plan_root="runtime_data/production_aligned_replay/effective_plan_root",
        source_plan_identity="production_aligned_replay|runtime_data/production_aligned_replay/effective_plan_root|default|2026-01-02",
    )

    ledger = AccountLedger(paths=ledger_paths)
    events = ledger.load_events()

    assert official["appended"] == 1
    assert replay["appended"] == 1
    assert len(events) == 2


def test_append_official_team_plan_fills_dedupes_same_physical_fill_across_windows(tmp_path: Path) -> None:
    base_dir = tmp_path / "runtime_data" / "accounting"
    ledger_paths = AccountLedgerPaths(base_dir=base_dir)
    trade_history = [
        {
            "asset_id": "000001.SZ",
            "executed_quantity": 100.0,
            "executed_price": 10.0,
            "execution_time": "2026-01-02T09:30:00",
            "fees": 0.12,
            "action": "buy",
        }
    ]
    owner_snapshots_by_date = {
        "2026-01-02": {
            "000001.SZ": {
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
            }
        }
    }

    first = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots_by_date,
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="official_team_plan",
        source_plan_root="/app/reports/trader_plans",
        source_plan_identity="official_team_plan|/app/reports/trader_plans|default|2026-01-02",
    )
    second = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots_by_date,
        trader_type="default",
        epoch={"epoch_id": "epoch_a"},
        ledger_paths=ledger_paths,
        source_scope="official_team_plan",
        source_plan_root="/app/reports/trader_plans",
        source_plan_identity="official_team_plan|/app/reports/trader_plans|default|2026-01-03",
    )

    ledger = AccountLedger(paths=ledger_paths)
    events = ledger.load_events()

    assert first["appended"] == 1
    assert second["appended"] == 0
    assert second["skipped_existing"] == 1
    assert len(events) == 1
    payload = _require_mapping(events[0]["payload"])
    assert payload["source_scope"] == "official_team_plan"
    assert str(payload["source_plan_identity"]).endswith("|default|2026-01-02")
    assert payload["source"] == "official_order_based_replay"


def test_build_execution_day_trade_fills_and_owner_snapshots_use_next_day_execution_contract() -> None:
    execution_meta_by_date = {
        "2026-01-03": {
            "plan_day": "2026-01-02",
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.5,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            ],
            "orders": [
                {
                    "symbol": "AAA",
                    "action": "buy",
                    "quantity": 100,
                    "price": 10.0,
                    "transaction_cost_estimate": 0.12,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            ],
        }
    }

    fills = _build_execution_day_trade_fills_from_orders(execution_meta_by_date=execution_meta_by_date)
    owners = _build_execution_day_owner_snapshots(execution_meta_by_date=execution_meta_by_date)

    assert len(fills) == 1
    assert fills[0]["execution_time"] == "2026-01-03T09:30:00"
    assert fills[0]["asset_id"] == "AAA"
    assert fills[0]["executed_quantity"] == 100.0
    assert fills[0]["fees"] == 0.12
    owners_by_day = _require_mapping(owners["2026-01-03"])
    owner = _require_mapping(owners_by_day["AAA"])
    assert owner["owner_trader"] == "stable"
    assert owner["seat_id"] == "stable"
