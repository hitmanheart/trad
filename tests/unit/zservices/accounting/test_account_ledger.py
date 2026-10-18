"""
文件路径：tests/unit/zservices/accounting/test_account_ledger.py
文件名：test_account_ledger.py
文件职责：验证正式账户 JSONL 账本的幂等与跨进程互斥写入。
"""

from __future__ import annotations

import multiprocessing
from multiprocessing.connection import Connection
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


def _append_deposit(base_dir: str, event_id: str, result_pipe: Connection) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=Path(base_dir)))
    result_pipe.send(ledger.append_event(_deposit_event(event_id=event_id)))
    result_pipe.close()


def test_append_event_is_idempotent_and_rejects_conflicting_event_id(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    assert ledger.append_event(_deposit_event(event_id="deposit-1")) == 1
    assert ledger.append_event(_deposit_event(event_id="deposit-1")) == 0

    assert [event["event_id"] for event in ledger.load_events()] == ["deposit-1"]

    with pytest.raises(ValueError, match="event_id collision"):
        ledger.append_event(_deposit_event(event_id="deposit-1", amount=200.0))


@pytest.mark.parametrize("shared_event_id", [False, True])
def test_append_event_serializes_concurrent_process_writes(tmp_path: Path, shared_event_id: bool) -> None:
    base_dir = tmp_path / "accounting"
    context = multiprocessing.get_context()
    pipes = [context.Pipe(duplex=False) for _ in range(8)]
    event_ids = ["deposit-shared" if shared_event_id else f"deposit-{index}" for index in range(8)]
    processes = [
        context.Process(target=_append_deposit, args=(str(base_dir), event_ids[index], pipes[index][1]))
        for index in range(8)
    ]

    for process, (_receiver, sender) in zip(processes, pipes, strict=True):
        process.start()
        sender.close()
    for process in processes:
        process.join(timeout=10)

    assert [process.exitcode for process in processes] == [0] * len(processes)
    counts = []
    for receiver, _sender in pipes:
        assert receiver.poll(1.0)
        counts.append(receiver.recv())
        receiver.close()
    assert sorted(counts) == ([0] * 7 + [1] if shared_event_id else [1] * 8)
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    assert {str(event["event_id"]) for event in ledger.load_events()} == set(event_ids)


def test_append_batch_counts_only_new_unique_events_and_rejects_conflicts(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "accounting"))
    existing = _deposit_event(event_id="existing")
    first = _deposit_event(event_id="first")
    second = _deposit_event(event_id="second")
    assert ledger.append_events_atomically([]) == 0
    assert ledger.append_event(existing) == 1
    assert ledger.append_events_atomically([existing, first, first, second]) == 2
    completed = ledger.paths.events_path.read_bytes()
    assert ledger.append_events_atomically([existing, first, second]) == 0
    assert ledger.paths.events_path.read_bytes() == completed
    with pytest.raises(ValueError, match="event_id collision"):
        ledger.append_events_atomically([
            _deposit_event(event_id="must-not-append"),
            _deposit_event(event_id="first", amount=200.0),
        ])
    assert ledger.paths.events_path.read_bytes() == completed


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


def _research_execution_event(
    *,
    event_id: str = "a-receipt-1",
    event_type: str = "execution_receipt",
    plan_hash: str = "a-hash-1",
    execution_scope: str = "unified_a_account",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "source_scope": "research_track_plan",
        "source_epoch_id": "a-epoch-1",
        "source_plan_date": "2026-10-16",
        "source_execution_date": "2026-10-19",
        "source_plan_path": "ai_trading/runtime/plans/A/2026-10-16/trading_plan_final.json",
        "source_plan_sha256": plan_hash,
        "execution_scope": execution_scope,
        "execution_semantics": "t_plus_1_open",
    }
    if event_type == "execution_receipt":
        payload.update(order_count=1, fill_count=0, rejected_count=1)
    else:
        payload.update(symbol="000001.SZ", side="buy", quantity=100, price=10, fees_total=5)
    return {
        "event_id": event_id,
        "event_time": "2026-10-19T09:30:00+08:00",
        "type": event_type,
        "payload": payload,
    }


@pytest.mark.parametrize("order_count,fill_count,rejected_count", [(0, 0, 0), (1, 0, 1), (1, 1, 0), (2, 1, 1)])
def test_unified_a_receipt_roundtrips_and_is_idempotent(
    tmp_path: Path, order_count: int, fill_count: int, rejected_count: int
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    event = _research_execution_event()
    payload = event["payload"]
    assert isinstance(payload, dict)
    payload.update(order_count=order_count, fill_count=fill_count, rejected_count=rejected_count)
    assert ledger.append_event(event) == 1
    persisted = ledger.paths.events_path.read_bytes()
    assert ledger.load_events() == [event]
    assert ledger.append_event(event) == 0
    assert ledger.paths.events_path.read_bytes() == persisted


@pytest.mark.parametrize("root_kind", ["default", "explicit", "child", "relative_escape", "symlink"])
def test_unified_a_receipt_cannot_enter_resolved_formal_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root_kind: str
) -> None:
    monkeypatch.chdir(tmp_path)
    formal_root = AccountLedgerPaths.default().base_dir
    base_dir = formal_root
    if root_kind == "child":
        base_dir /= "nested"
    elif root_kind == "relative_escape":
        base_dir = tmp_path / "research" / ".." / "runtime_data" / "accounting"
    elif root_kind == "symlink":
        formal_root.mkdir(parents=True)
        base_dir = tmp_path / "research-link"
        base_dir.symlink_to(formal_root.resolve(), target_is_directory=True)
    ledger = AccountLedger() if root_kind == "default" else AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    with pytest.raises(ValueError, match="cannot enter the formal account root"):
        ledger.append_event(_research_execution_event())
    assert not ledger.paths.events_path.exists()


@pytest.mark.parametrize("source_scope,execution_scope", [("unknown", "unified_a_account"), ("research_track_plan", ""), ("research_track_plan", "seat")])
def test_research_receipt_requires_known_source_and_unified_a_scope(
    tmp_path: Path, source_scope: str, execution_scope: str
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    event = _research_execution_event(execution_scope=execution_scope)
    payload = event["payload"]
    assert isinstance(payload, dict)
    payload["source_scope"] = source_scope
    if not execution_scope:
        payload.pop("execution_scope")
    with pytest.raises(ValueError, match="source_scope|execution_scope"):
        ledger.append_event(event)
    assert not ledger.paths.events_path.exists()


@pytest.mark.parametrize("missing_key", ["source_scope", "source_epoch_id", "source_plan_date", "source_execution_date", "source_plan_path", "source_plan_sha256", "execution_semantics"])
def test_research_receipt_requires_existing_execution_identity_fields(tmp_path: Path, missing_key: str) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    event = _research_execution_event()
    payload = event["payload"]
    assert isinstance(payload, dict)
    payload.pop(missing_key)
    with pytest.raises(ValueError, match=missing_key):
        ledger.append_event(event)
    assert not ledger.paths.events_path.exists()


@pytest.mark.parametrize("field,value", [("order_count", -1), ("order_count", True), ("fill_count", 0.0), ("rejected_count", "1"), ("fill_count", 1), ("order_count", 2), ("order_count", None)])
def test_research_receipt_rejects_invalid_or_non_closing_counts(
    tmp_path: Path, field: str, value: object
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    event = _research_execution_event()
    payload = event["payload"]
    assert isinstance(payload, dict)
    payload[field] = value
    with pytest.raises(ValueError, match="non-negative integer|counts must satisfy"):
        ledger.append_event(event)
    assert not ledger.paths.events_path.exists()


@pytest.mark.parametrize("existing_type,new_type", [("fill", "execution_receipt"), ("execution_receipt", "fill"), ("fill", "fill"), ("execution_receipt", "execution_receipt")])
@pytest.mark.parametrize("existing_durable", [False, True])
def test_unified_a_slot_rejects_different_final_hash_without_partial_append(
    tmp_path: Path, existing_type: str, new_type: str, existing_durable: bool
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    ledger.append_event(_deposit_event(event_id="seed"))
    existing = _research_execution_event(event_id="a-first", event_type=existing_type)
    if existing_durable:
        ledger.append_event(existing)
    before = ledger.paths.events_path.read_bytes()
    conflicting = _research_execution_event(event_id="a-conflict", event_type=new_type, plan_hash="other-final")
    batch = [conflicting, _deposit_event(event_id="must-not-append")]
    if not existing_durable:
        batch.insert(0, existing)
    with pytest.raises(RuntimeError, match="unified_a_execution_plan_hash_conflict"):
        ledger.append_events_atomically(batch)
    assert ledger.paths.events_path.read_bytes() == before


@pytest.mark.parametrize("execution_scope", ["seat", ""])
def test_legacy_research_f_r_multi_plan_fills_remain_readable_and_appendable(
    tmp_path: Path, execution_scope: str
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "F"))
    first = _research_execution_event(event_id="stable-fill", event_type="fill", execution_scope=execution_scope)
    second = _research_execution_event(event_id="trend-fill", event_type="fill", plan_hash="trend-final", execution_scope=execution_scope)
    if not execution_scope:
        for event in (first, second):
            payload = event["payload"]
            assert isinstance(payload, dict)
            payload.pop("execution_scope")
    assert ledger.append_events_atomically([first, second]) == 2
    assert [event["event_id"] for event in ledger.load_events()] == ["stable-fill", "trend-fill"]


def test_unified_a_receipt_does_not_conflict_with_seeded_formal_execution(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    research = _research_execution_event()
    payload = research["payload"]
    assert isinstance(payload, dict)
    formal = {
        **research,
        "event_id": "formal-seed-receipt",
        "payload": {**payload, "source_scope": "official_team_plan", "source_plan_sha256": "formal-final"},
    }
    assert ledger.append_events_atomically([formal, research]) == 2
    assert len(ledger.load_events()) == 2


def test_unified_a_same_final_fill_and_receipt_can_append_together(tmp_path: Path) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path / "A"))
    fill = _research_execution_event(event_id="a-fill", event_type="fill")
    receipt = _research_execution_event()
    payload = receipt["payload"]
    assert isinstance(payload, dict)
    payload.update(fill_count=1, rejected_count=0)
    assert ledger.append_events_atomically([fill, receipt]) == 2
    persisted = ledger.paths.events_path.read_bytes()
    assert ledger.append_events_atomically([fill, receipt]) == 0
    assert ledger.paths.events_path.read_bytes() == persisted
    assert len(ledger.load_events()) == 2


def test_formal_receipt_keeps_existing_default_root_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    ledger = AccountLedger()
    event = _research_execution_event()
    payload = event["payload"]
    assert isinstance(payload, dict)
    payload["source_scope"] = "official_team_plan"
    payload.pop("execution_scope")
    assert ledger.append_event(event) == 1
    assert ledger.load_events() == [event]
