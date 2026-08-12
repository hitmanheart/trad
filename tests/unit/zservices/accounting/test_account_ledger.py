"""
文件路径：tests/unit/zservices/accounting/test_account_ledger.py
文件名：test_account_ledger.py
文件职责：验证正式账户 JSONL 账本的幂等与跨进程互斥写入。
"""

from __future__ import annotations

import multiprocessing
from pathlib import Path

import pytest

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths


def _deposit_event(*, event_id: str, amount: float = 100.0) -> dict[str, object]:
    return {
        "event_id": event_id,
        "event_time": "2026-07-15T09:00:00",
        "type": "deposit",
        "payload": {"amount": amount},
    }


def _append_deposit(base_dir: str, event_id: str) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=Path(base_dir)))
    ledger.append_event(_deposit_event(event_id=event_id))


def test_append_event_is_idempotent_and_rejects_conflicting_event_id(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    ledger.append_event(_deposit_event(event_id="deposit-1"))
    ledger.append_event(_deposit_event(event_id="deposit-1"))

    assert [event["event_id"] for event in ledger.load_events()] == ["deposit-1"]

    with pytest.raises(ValueError, match="event_id collision"):
        ledger.append_event(_deposit_event(event_id="deposit-1", amount=200.0))


def test_append_event_serializes_concurrent_process_writes(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    context = multiprocessing.get_context()
    processes = [
        context.Process(target=_append_deposit, args=(str(base_dir), f"deposit-{index}"))
        for index in range(8)
    ]

    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=10)

    assert [process.exitcode for process in processes] == [0] * len(processes)
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    assert {str(event["event_id"]) for event in ledger.load_events()} == {f"deposit-{index}" for index in range(8)}


@pytest.mark.parametrize("amount", [float("nan"), float("inf"), 0.0, -1.0])
def test_cash_event_rejects_non_finite_or_non_positive_amount(tmp_path: Path, amount: float) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    with pytest.raises(ValueError, match="finite and > 0"):
        ledger.append_event(_deposit_event(event_id="bad", amount=amount))


def test_execution_batch_rejects_conflicting_slot_without_partial_append(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    base_payload = {
        "source_scope": "official_team_plan",
        "source_epoch_id": "epoch-1",
        "source_plan_date": "2026-08-10",
        "source_execution_date": "2026-08-11",
        "source_plan_path": "reports/trader_plans/2026-08-10/trading_plan_final.json",
        "execution_semantics": "t_plus_1_open",
        "order_count": 0,
        "fill_count": 0,
        "rejected_count": 0,
    }
    ledger.append_event(
        {
            "event_id": "receipt-1",
            "event_time": "2026-08-11T09:30:00+08:00",
            "type": "execution_receipt",
            "payload": {**base_payload, "source_plan_sha256": "hash-1"},
        }
    )
    conflicting = {
        "event_id": "receipt-2",
        "event_time": "2026-08-11T09:30:00+08:00",
        "type": "execution_receipt",
        "payload": {**base_payload, "source_plan_sha256": "hash-2"},
    }
    with pytest.raises(RuntimeError, match="plan_hash_conflict"):
        ledger.append_events_atomically([conflicting, _deposit_event(event_id="must-not-append")])
    assert [event["event_id"] for event in ledger.load_events()] == ["receipt-1"]
