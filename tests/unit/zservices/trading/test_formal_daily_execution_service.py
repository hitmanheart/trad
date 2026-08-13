"""
文件路径：tests/unit/zservices/trading/test_formal_daily_execution_service.py
文件名：test_formal_daily_execution_service.py
文件职责：验证正式单日执行的计划身份冲突和 paper 正式账本隔离护栏。
"""

from __future__ import annotations

from pathlib import Path

import pytest


def test_plan_identity_conflict_fails_closed(tmp_path: Path) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading.formal_daily_execution_service import _assert_plan_identity_is_unchanged

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path))
    ledger.append_event(
        {
            "event_id": "existing-fill",
            "event_time": "2026-08-11T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-1",
                "source_plan_date": "2026-08-10",
                "source_execution_date": "2026-08-11",
                "source_plan_sha256": "old-hash",
                "source_plan_path": "reports/trader_plans/2026-08-10/trading_plan_final.json",
                "owner_trader": "stable",
                "seat_id": "stable",
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
            },
        }
    )

    with pytest.raises(RuntimeError, match="formal_daily_execution_plan_hash_conflict"):
        _assert_plan_identity_is_unchanged(
            ledger=ledger,
            epoch_id="epoch-1",
            plan_date="2026-08-10",
            execution_date="2026-08-11",
            plan_sha256="new-hash",
        )


def test_legacy_official_fill_without_plan_hash_blocks_cutover(tmp_path: Path) -> None:
    from zservices.trading.formal_daily_execution_service import (
        _assert_ledger_ready_for_incremental_execution,
    )

    class _LegacyLedger:
        def load_events(self) -> list[dict[str, object]]:
            return [{
            "event_id": "legacy-fill",
            "event_time": "2026-08-11T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-1",
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
            },
        }]

    with pytest.raises(RuntimeError, match="formal_daily_execution_history_reconciliation_required"):
        _assert_ledger_ready_for_incremental_execution(ledger=_LegacyLedger())  # type: ignore[arg-type]


def test_same_plan_hash_is_valid_idempotent_retry(tmp_path: Path) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading.formal_daily_execution_service import _assert_plan_identity_is_unchanged

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path))
    ledger.append_event(
        {
            "event_id": "existing-fill",
            "event_time": "2026-08-11T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-1",
                "source_plan_date": "2026-08-10",
                "source_execution_date": "2026-08-11",
                "source_plan_sha256": "same-hash",
                "source_plan_path": "reports/trader_plans/2026-08-10/trading_plan_final.json",
                "owner_trader": "stable",
                "seat_id": "stable",
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
            },
        }
    )

    _assert_plan_identity_is_unchanged(
        ledger=ledger,
        epoch_id="epoch-1",
        plan_date="2026-08-10",
        execution_date="2026-08-11",
        plan_sha256="same-hash",
    )


def test_missing_final_plan_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

    monkeypatch.chdir(tmp_path)
    epoch_path = tmp_path / "runtime_data" / "accounting" / "account_epoch.json"
    epoch_path.parent.mkdir(parents=True, exist_ok=True)
    epoch_path.write_text(
        '{"epoch_id":"epoch-1","reset_at":"2026-06-18","initial_capital":200000}',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service._resolve_previous_trading_day",
        lambda _day: "2026-08-10",
    )

    with pytest.raises(RuntimeError, match="formal_daily_execution_final_plan_missing:2026-08-10"):
        execute_formal_plan_for_date(execution_date="2026-08-11")


def test_epoch_reset_day_skips_prior_plan_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

    monkeypatch.chdir(tmp_path)
    epoch_path = tmp_path / "runtime_data" / "accounting" / "account_epoch.json"
    epoch_path.parent.mkdir(parents=True, exist_ok=True)
    epoch_path.write_text(
        '{"epoch_id":"epoch-1","reset_at":"2026-06-18","initial_capital":200000}',
        encoding="utf-8",
    )

    result = execute_formal_plan_for_date(execution_date="2026-06-18")

    assert result["status"] == "skipped"
    assert result["reason"] == "execution_date_not_after_account_epoch"


def test_formal_order_validation_rejects_cross_seat_and_wrong_plan_date() -> None:
    from zservices.trading.formal_daily_execution_service import _validate_formal_orders

    plan = {
        "plan_metadata": {"as_of_date": "2026-08-10"},
        "trading_plan": {
            "orders": [
                {
                    "symbol": "300795.SZ",
                    "action": "buy",
                    "quantity": 200,
                    "owner_trader": "trend",
                    "seat_id": "stable",
                }
            ]
        },
    }
    with pytest.raises(ValueError, match="order_seat_invalid"):
        _validate_formal_orders(plan=plan, plan_date="2026-08-10")
    with pytest.raises(ValueError, match="plan_date_mismatch"):
        _validate_formal_orders(plan=plan, plan_date="2026-08-11")


def test_formal_execution_cost_model_is_plan_bound_and_fail_closed() -> None:
    from zservices.trading.formal_daily_execution_service import _resolve_cost_model

    assert _resolve_cost_model(
        {"plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": 0.0003, "slippage": 0.0001}}}
    ) == (0.0003, 0.0001)
    with pytest.raises(ValueError, match="cost_model_id_missing"):
        _resolve_cost_model({"plan_metadata": {"cost_model": {"commission": 0.0, "slippage": 0.0}}})
    with pytest.raises(ValueError, match="cost_model_values_invalid"):
        _resolve_cost_model({"plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": -1.0, "slippage": 0.0}}})


def test_earlier_unexecuted_formal_plan_blocks_later_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading.formal_daily_execution_service import (
        _assert_no_earlier_unexecuted_formal_plan,
    )

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-08-10"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))

    with pytest.raises(RuntimeError, match="earlier_slot_missing:2026-08-10"):
        _assert_no_earlier_unexecuted_formal_plan(
            ledger=ledger,
            epoch_id="epoch-1",
            reset_at="2026-08-01",
            current_plan_date="2026-08-11",
        )
