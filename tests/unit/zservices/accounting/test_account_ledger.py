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
