"""
文件路径：tests/tools/test_accounting_health_check.py
文件名：test_accounting_health_check.py
文件职责：验证 accounting_health_check 能只读发现账户初始化资金丢失、持仓估值不自洽和正式成交重复入账。
"""

from __future__ import annotations

import json
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from tools.checks.accounting_health_check import build_accounting_health_report


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def test_accounting_health_report_passes_for_consistent_epoch_snapshot(tmp_path: Path) -> None:
    accounting = tmp_path / "runtime_data" / "accounting"
    _write_json(
        accounting / "account_epoch.json",
        {"reset_at": "2026-01-01", "initial_capital": 200000.0, "epoch_id": "epoch_a"},
    )
    _write_json(
        accounting / "account_snapshot_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-01-02",
            "cash": 150000.0,
                "current_portfolio_value": 200000.0,
                "seat_cash_by_id": {
                    trader_type: 37500.0 for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
                },
            "positions": {"AAA": {"shares": 100.0}},
            "evidence": {
                "prices_used": {"AAA": 500.0},
                "account_epoch_initial_capital_seed": {"initial_capital": 200000.0},
            },
        },
    )
    _append_jsonl(
        accounting / "account_events.jsonl",
        [
            {
                "event_id": "e1",
                "event_time": "2026-01-02T09:30:00",
                "type": "fill",
                "payload": {
                    "source_scope": "official_team_plan",
                    "source_epoch_id": "epoch_a",
                    "symbol": "AAA",
                    "side": "buy",
                    "quantity": 100.0,
                    "price": 500.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            }
        ],
    )
    _write_json(
        accounting / "seat_ledger_last.json",
        {
            "schema_version": 1,
            "as_of_date": "2026-01-02",
            "status": "ok",
            "seats": {
                trader_type: {
                    "cash": 0.0,
                    "reserved_cash": 0.0,
                    "deployable_cash": 0.0,
                    "positions": {},
                }
                for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            },
            "symbol_ownership": {},
        },
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "ok"
    assert report["failures"] == []


def test_accounting_health_report_flags_broken_accounting(tmp_path: Path) -> None:
    accounting = tmp_path / "runtime_data" / "accounting"
    _write_json(
        accounting / "account_epoch.json",
        {"reset_at": "2026-01-01", "initial_capital": 200000.0, "epoch_id": "epoch_a"},
    )
    _write_json(
        accounting / "account_snapshot_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-01-02",
            "cash": -10.0,
            "current_portfolio_value": 100.0,
            "positions": {"AAA": {"shares": 10.0}},
            "evidence": {"prices_used": {"AAA": 5.0}},
        },
    )
    event = {
        "event_time": "2026-01-02T09:30:00",
        "type": "fill",
        "payload": {
            "source_scope": "official_team_plan",
            "source_epoch_id": "epoch_a",
            "symbol": "AAA",
            "side": "buy",
            "quantity": 10.0,
            "price": 5.0,
            "owner_trader": "stable",
            "seat_id": "stable",
        },
    }
    _append_jsonl(
        accounting / "account_events.jsonl",
        [dict(event, event_id="e1"), dict(event, event_id="e2")],
    )
    _write_json(
        accounting / "seat_ledger_last.json",
        {
            "schema_version": 1,
            "as_of_date": "2026-01-02",
            "status": "ok",
            "seats": {
                "stable": {"cash": 0.0, "reserved_cash": 0.0, "deployable_cash": 0.0, "positions": {}},
                "trend": {"cash": 0.0, "reserved_cash": 0.0, "deployable_cash": 0.0, "positions": {}},
                "opportunistic": {"cash": 0.0, "reserved_cash": 0.0, "deployable_cash": 0.0, "positions": {}},
            },
            "symbol_ownership": {},
        },
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "cash_negative" in report["failures"]
    assert "holding_value_mismatch" in report["failures"]
    assert "account_epoch_initial_capital_seed_missing" in report["failures"]
    assert "account_snapshot_seat_cash_by_id_missing" in report["failures"]
    assert "duplicate_official_physical_fills" in report["failures"]
    assert "seat_ledger_formal_named_seats_missing:explorer" in report["failures"]


def test_accounting_health_report_flags_official_fill_oversell(tmp_path: Path) -> None:
    accounting = tmp_path / "runtime_data" / "accounting"
    _write_json(
        accounting / "account_epoch.json",
        {"reset_at": "2026-01-01", "initial_capital": 200000.0, "epoch_id": "epoch_a"},
    )
    _write_json(
        accounting / "account_snapshot_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-01-03",
            "cash": 200100.0,
            "current_portfolio_value": 200100.0,
            "seat_cash_by_id": {
                trader_type: 45000.0 for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            },
            "positions": {},
            "evidence": {
                "prices_used": {},
                "account_epoch_initial_capital_seed": {"initial_capital": 200000.0},
            },
        },
    )
    _append_jsonl(
        accounting / "account_events.jsonl",
        [
            {
                "event_id": "buy1",
                "event_time": "2026-01-02T09:30:00",
                "type": "fill",
                "payload": {
                    "source_scope": "official_team_plan",
                    "source_epoch_id": "epoch_a",
                    "source_plan_identity": "official_team_plan|/app/reports/trader_plans|default|2026-01-01",
                    "symbol": "AAA",
                    "side": "buy",
                    "quantity": 100.0,
                    "price": 10.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            },
            {
                "event_id": "sell1",
                "event_time": "2026-01-03T09:30:00",
                "type": "fill",
                "payload": {
                    "source_scope": "official_team_plan",
                    "source_epoch_id": "epoch_a",
                    "source_plan_identity": "official_team_plan|/app/reports/trader_plans|default|2026-01-02",
                    "symbol": "AAA",
                    "side": "sell",
                    "quantity": 200.0,
                    "price": 10.5,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            },
        ],
    )
    _write_json(
        accounting / "seat_ledger_last.json",
        {
            "schema_version": 1,
            "as_of_date": "2026-01-03",
            "status": "ok",
            "seats": {
                trader_type: {
                    "cash": 0.0,
                    "reserved_cash": 0.0,
                    "deployable_cash": 0.0,
                    "positions": {},
                }
                for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            },
            "symbol_ownership": {},
        },
    )

    report = build_accounting_health_report(tmp_path)

    assert report["status"] == "fail"
    assert "official_fill_oversell_detected" in report["failures"]
    assert report["summary"]["official_fill_oversell_count"] == 1
    assert report["oversells"][0]["symbol"] == "AAA"
