"""
文件路径：tests/unit/zservices/trading/test_formal_daily_execution_service.py
文件名：test_formal_daily_execution_service.py
文件职责：验证正式单日执行的计划身份冲突和 paper 正式账本隔离护栏。
"""

from __future__ import annotations

import hashlib
import json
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


def test_execution_slot_is_complete_only_with_matching_receipt(tmp_path: Path) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading.formal_daily_execution_service import (
        _has_completed_execution_receipt,
    )

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path))
    ledger.append_event(
        {
            "event_id": "receipt",
            "event_time": "2026-08-12T09:30:00+08:00",
            "type": "execution_receipt",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-1",
                "source_plan_date": "2026-08-11",
                "source_execution_date": "2026-08-12",
                "source_plan_path": "reports/trader_plans/2026-08-11/trading_plan_final.json",
                "source_plan_sha256": "plan-hash",
                "execution_semantics": "named_seat_t1_open_v1",
                "order_count": 0,
                "fill_count": 0,
                "rejected_count": 0,
            },
        }
    )

    assert _has_completed_execution_receipt(
        ledger=ledger,
        epoch_id="epoch-1",
        plan_date="2026-08-11",
        execution_date="2026-08-12",
        plan_sha256="plan-hash",
    )
    assert not _has_completed_execution_receipt(
        ledger=ledger,
        epoch_id="epoch-1",
        plan_date="2026-08-11",
        execution_date="2026-08-12",
        plan_sha256="rewritten-plan-hash",
    )


def _write_account_ahead_execution_fixture(tmp_path: Path) -> tuple[Path, str]:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "epoch-1",
                "reset_at": "2026-08-01",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps({"status": "ok", "as_of_date": "2026-08-12"}),
        encoding="utf-8",
    )
    plan_path = (
        tmp_path
        / "reports"
        / "trader_plans"
        / "2026-08-10"
        / "trading_plan_final.json"
    )
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "as_of_date": "2026-08-10",
                    "cost_model": {
                        "model_id": "cn_a_stock_v0",
                        "commission": 0.0,
                        "slippage": 0.0,
                    },
                },
                "trading_plan": {"orders": []},
            }
        ),
        encoding="utf-8",
    )
    return plan_path, hashlib.sha256(plan_path.read_bytes()).hexdigest()


def test_execute_formal_plan_blocks_account_ahead_without_matching_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

    monkeypatch.chdir(tmp_path)
    _write_account_ahead_execution_fixture(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service._resolve_previous_trading_day",
        lambda _day: "2026-08-10",
    )

    with pytest.raises(
        RuntimeError,
        match="formal_daily_execution_account_ahead_without_receipt",
    ):
        execute_formal_plan_for_date(execution_date="2026-08-11")


def test_execute_formal_plan_skips_account_ahead_with_matching_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.accounting.account_ledger import AccountLedger
    from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

    monkeypatch.chdir(tmp_path)
    plan_path, plan_sha256 = _write_account_ahead_execution_fixture(tmp_path)
    AccountLedger().append_event(
        {
            "event_id": "receipt",
            "event_time": "2026-08-11T09:30:00+08:00",
            "type": "execution_receipt",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-1",
                "source_plan_date": "2026-08-10",
                "source_execution_date": "2026-08-11",
                "source_plan_path": plan_path.relative_to(tmp_path).as_posix(),
                "source_plan_sha256": plan_sha256,
                "execution_semantics": "named_seat_t1_open_v1",
                "order_count": 0,
                "fill_count": 0,
                "rejected_count": 0,
            },
        }
    )
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service._resolve_previous_trading_day",
        lambda _day: "2026-08-10",
    )

    result = execute_formal_plan_for_date(execution_date="2026-08-11")

    assert result == {
        "status": "skipped",
        "reason": "formal_execution_slot_already_completed",
        "plan_date": "2026-08-10",
        "execution_date": "2026-08-11",
        "latest_account_date": "2026-08-12",
    }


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


@pytest.mark.parametrize(("symbol", "quantity", "valid"), [
    ("688001.SH", 100, False), ("688001.SH", 199, False),
    ("688001.SH", 200, True), ("688001.SH", 201, True),
    ("688001.SH", 200.5, False), ("000001.SZ", 100, True), ("000001.SZ", 201, False),
])
def test_formal_validator_symbol_buy_quantity_rule(symbol: str, quantity: float, valid: bool) -> None:
    from zservices.trading.formal_daily_execution_service import _validate_formal_orders

    plan = {"plan_metadata": {"as_of_date": "2026-01-05"}, "trading_plan": {"orders": [{
        "symbol": symbol, "action": "buy", "quantity": quantity,
        "owner_trader": "stable", "seat_id": "stable",
    }]}}
    if valid:
        assert _validate_formal_orders(plan=plan, plan_date="2026-01-05")[0]["quantity"] == quantity
    else:
        with pytest.raises(ValueError, match="buy_lot_invalid"):
            _validate_formal_orders(plan=plan, plan_date="2026-01-05")


@pytest.mark.parametrize("quantity_version,quantity", [("", 100), ("a_share_buy_star_min200_step1_v1", 201)])
def test_formal_durable_receipt_restores_original_quantity_identity_without_reexecution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quantity_version: str, quantity: int,
) -> None:
    from types import SimpleNamespace

    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading import formal_daily_execution_service as svc

    monkeypatch.chdir(tmp_path)
    plan_path, _ = _write_account_ahead_execution_fixture(tmp_path)
    plan = json.loads(plan_path.read_text())
    order = {"symbol": "688001.SH", "action": "buy", "quantity": quantity,
             "owner_trader": "stable", "seat_id": "stable"}
    plan["trading_plan"]["orders"] = [order]
    plan_path.write_text(json.dumps(plan))
    plan_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    market = svc._normalise_execution_market_snapshot({
        "schema_version": "named_seat_execution_market_snapshot_v1",
        "plan_date": "2026-08-10", "execution_date": "2026-08-11",
        "daily_by_symbol": {"688001.SH": {"open": 10, "high": 11, "low": 9,
                                          "close": 10, "previous_close": 10, "volume": 10000}},
        "limits": {}, "suspended_symbols": [],
        "calendar": {"trading_days": ["2026-08-10", "2026-08-11"]},
    }, required_symbols=["688001.SH"], plan_date="2026-08-10", execution_date="2026-08-11")
    identity = svc._build_execution_input_identity(
        market_snapshot=market, parsed_orders=[{**order, "side": "buy", "source_index": 0}],
        plan_date="2026-08-10", execution_date="2026-08-11", commission=0, slippage=0,
        buy_quantity_contract_version=quantity_version,
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "ledger"))
    ledger.append_event({"event_id": "receipt", "event_time": "2026-08-11T09:30:00+08:00",
                         "type": "execution_receipt", "payload": {
        "source_scope": "official_team_plan", "source_epoch_id": "epoch-1",
        "source_plan_date": "2026-08-10", "source_execution_date": "2026-08-11",
        "source_plan_sha256": plan_sha, "source_plan_path": plan_path.as_posix(),
        "execution_semantics": svc.NAMED_SEAT_EXECUTION_SEMANTICS,
        "execution_input_identity": identity, "execution_market_snapshot": market,
        "order_count": 1, "fill_count": 0, "rejected_count": 1,
    }})
    monkeypatch.setattr(svc, "AccountLedger", lambda: ledger)
    monkeypatch.setattr(svc, "_resolve_previous_trading_day", lambda day: "2026-08-10")
    monkeypatch.setattr(svc.AccountSnapshotPaths, "default", lambda: SimpleNamespace(
        snapshot_last_path=tmp_path / "absent-last", snapshot_history_path=lambda **kw: tmp_path / "absent-history",
    ))
    snapshot_service = SimpleNamespace(
        ensure_history_snapshot_current=lambda **kw: {"status": "ok", "seat_cash_by_id": {}, "positions": {}},
        validate_snapshot_provenance=lambda **kw: None,
        try_build_account_config=lambda **kw: {"restored": True},
    )
    monkeypatch.setattr(svc, "get_account_snapshot_service", lambda: snapshot_service)
    monkeypatch.setattr(svc, "execute_named_seat_orders_at_open", lambda **kw: pytest.fail("must restore, never execute"))
    before = ledger.load_events()
    for _ in range(2):
        result = svc.execute_formal_plan_for_date(execution_date="2026-08-11")
        assert result["status"] == "ok"
        assert result["account_config"] == {"restored": True}
    assert ledger.load_events() == before


def test_formal_execution_cost_model_is_plan_bound_and_fail_closed() -> None:
    from zservices.trading.formal_daily_execution_service import _resolve_cost_model

    assert _resolve_cost_model(
        {"plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": 0.0003, "slippage": 0.0001}}}
    ) == (0.0003, 0.0001)
    with pytest.raises(ValueError, match="cost_model_id_missing"):
        _resolve_cost_model({"plan_metadata": {"cost_model": {"commission": 0.0, "slippage": 0.0}}})
    with pytest.raises(ValueError, match="cost_model_values_invalid"):
        _resolve_cost_model({"plan_metadata": {"cost_model": {"model_id": "cn_a_stock_v0", "commission": -1.0, "slippage": 0.0}}})


@pytest.mark.parametrize(
    "cost_model",
    [
        {"commission": 0.0, "slippage": 0.0},
        {"model_id": "cn_a_stock_v0", "commission": float("nan"), "slippage": 0.0},
        {"model_id": "cn_a_stock_v0", "commission": -0.1, "slippage": 0.0},
    ],
)
def test_execute_formal_plan_rejects_invalid_cost_before_writing_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cost_model: dict[str, object],
) -> None:
    from zservices.accounting.account_ledger import AccountLedger
    from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date

    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "epoch-1",
                "reset_at": "2026-08-01",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-08-10"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "as_of_date": "2026-08-10",
                    "cost_model": cost_model,
                },
                "trading_plan": {"orders": []},
            },
            allow_nan=True,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service._resolve_previous_trading_day",
        lambda _day: "2026-08-10",
    )

    with pytest.raises(ValueError, match="formal_daily_execution_cost_model"):
        execute_formal_plan_for_date(execution_date="2026-08-11")

    assert AccountLedger().load_events() == []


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


def test_earlier_fill_prefix_does_not_complete_formal_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
    from zservices.trading.formal_daily_execution_service import _assert_no_earlier_unexecuted_formal_plan

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports/trader_plans/2026-08-10"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    ledger.append_event({
        "event_id": "partial-fill", "event_time": "2026-08-11T09:30:00+08:00", "type": "fill",
        "payload": {
            "symbol": "000001.SZ", "side": "buy", "quantity": 100, "price": 10.0,
            "owner_trader": "stable", "seat_id": "stable", "source_scope": "official_team_plan",
            "source_epoch_id": "epoch-1", "source_plan_date": "2026-08-10",
            "source_execution_date": "2026-08-11", "source_plan_path": (plan_dir / "trading_plan_final.json").as_posix(),
            "source_plan_sha256": "source-hash",
        },
    })
    with pytest.raises(RuntimeError, match="earlier_slot_missing:2026-08-10"):
        _assert_no_earlier_unexecuted_formal_plan(
            ledger=ledger, epoch_id="epoch-1", reset_at="2026-08-01", current_plan_date="2026-08-12",
        )
