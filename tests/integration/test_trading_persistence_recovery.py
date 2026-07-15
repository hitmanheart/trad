"""
文件路径：tests/integration/test_trading_persistence_recovery.py
文件名：test_trading_persistence_recovery.py
文件职责：以隔离本地持久化验证 scheduler request 收件恢复、成交去重与账户快照单调更新。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.jobs.data_update_scheduler.task_request_inbox import (
    TaskRequestPaths,
    process_task_request_inbox,
    submit_task_request,
    try_read_task_request_receipt,
)
from zservices.trading.trading_plan_offline_evaluation_service import _append_paper_trade_fills_to_account_ledger


class _Scheduler:
    def __init__(self) -> None:
        self.created: list[dict[str, object]] = []
        self.fail_next = False

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: dict[str, object] | None = None,
        **_kwargs: object,
    ) -> str:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("transient_scheduler_failure")
        task_id = f"task_{len(self.created) + 1}"
        self.created.append(
            {
                "task_id": task_id,
                "task_type": task_type.value,
                "priority": priority.value,
                "depends_on": list(depends_on or []),
                "metadata": dict(metadata or {}),
            }
        )
        return task_id

    def _create_daily_workflow(self, *, as_of_date: str | None = None, workflow_id: str | None = None) -> str:
        _ = (as_of_date, workflow_id)
        return self.create_task(DataUpdateTaskType.STOCK_PRICE)


def test_task_request_inbox_recovers_claim_and_requires_new_request_after_failure(tmp_path: Path) -> None:
    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _Scheduler()

    first = submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="integration-test",
        request_id="request-first",
        paths=paths,
    )
    first_summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        dedupe_ttl_seconds=0,
    )
    assert first_summary["accepted"] == 1
    assert len(scheduler.created) == 1

    # A duplicate request id is terminal once its receipt exists; it must not create a second task.
    submit_task_request(
        request_type="weekly_governance_review",
        payload={},
        source="integration-test",
        request_id=str(first["request_id"]),
        paths=paths,
    )
    duplicate_summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        dedupe_ttl_seconds=0,
    )
    assert duplicate_summary["skipped"] == 1
    assert len(scheduler.created) == 1

    stale = submit_task_request(
        request_type="weekly_governance_review",
        payload={"run_scope": "stale-claim"},
        source="integration-test",
        request_id="request-stale",
        paths=paths,
    )
    inbox_path = paths.inbox_dir / f"{stale['request_id']}.json"
    claim_path = paths.processing_dir / inbox_path.name
    inbox_path.replace(claim_path)
    stale_at = time.time() - 121
    os.utime(claim_path, (stale_at, stale_at))

    recovered_summary = process_task_request_inbox(
        scheduler=scheduler,
        paths=paths,
        dedupe_ttl_seconds=0,
        claim_ttl_seconds=120,
    )
    assert recovered_summary["recovered_claims"] == 1
    assert recovered_summary["accepted"] == 1
    assert len(scheduler.created) == 2

    scheduler.fail_next = True
    failed = submit_task_request(
        request_type="weekly_governance_review",
        payload={"run_scope": "retry"},
        source="integration-test",
        request_id="request-failed",
        paths=paths,
    )
    failed_summary = process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
    failed_receipt = try_read_task_request_receipt(request_id=str(failed["request_id"]), paths=paths)
    assert failed_summary["rejected"] == 1
    assert failed_receipt is not None
    assert failed_receipt["status"] == "rejected"

    retry = submit_task_request(
        request_type="weekly_governance_review",
        payload={"run_scope": "retry"},
        source="integration-test",
        request_id="request-retry",
        paths=paths,
    )
    retry_summary = process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)
    retry_receipt = try_read_task_request_receipt(request_id=str(retry["request_id"]), paths=paths)
    assert retry_summary["accepted"] == 1
    assert retry_receipt is not None
    assert retry_receipt["status"] == "accepted"
    assert len(scheduler.created) == 3


def test_ledger_fill_deduplication_and_snapshot_last_are_monotonic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    accounting_dir = tmp_path / "accounting"
    ledger_paths = AccountLedgerPaths(base_dir=accounting_dir)
    ledger = AccountLedger(paths=ledger_paths)
    ledger.append_event(
        {
            "event_id": "deposit-1",
            "event_time": "2026-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100_000.0},
        }
    )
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
    owner_snapshots = {
        "2026-01-02": {
            "000001.SZ": {"owner_trader": "stable", "seat_id": "stable", "policy_scope": "seat"}
        }
    }
    first = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots,
        trader_type="default",
        epoch={"epoch_id": "integration-epoch"},
        ledger_paths=ledger_paths,
        source_scope="official_team_plan",
        source_plan_root="reports/trader_plans",
        source_plan_identity="official_team_plan|reports/trader_plans|default|2026-01-02",
    )
    duplicate = _append_paper_trade_fills_to_account_ledger(
        trade_history=trade_history,
        owner_snapshots_by_date=owner_snapshots,
        trader_type="default",
        epoch={"epoch_id": "integration-epoch"},
        ledger_paths=ledger_paths,
        source_scope="official_team_plan",
        source_plan_root="reports/trader_plans",
        source_plan_identity="official_team_plan|reports/trader_plans|default|2026-01-02",
    )
    assert first["appended"] == 1
    assert duplicate["appended"] == 0
    assert duplicate["skipped_existing"] == 1
    assert len(ledger.load_events()) == 2

    class _DeterministicDataManager:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as data_manager_module

    monkeypatch.setattr(data_manager_module, "get_unified_data_manager", lambda: _DeterministicDataManager())
    snapshot_paths = AccountSnapshotPaths(base_dir=accounting_dir)
    snapshots = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    current = snapshots.try_build_account_config(as_of_date="2026-01-02")
    assert current is not None
    snapshot = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snapshot["as_of_date"] == "2026-01-02"
    assert snapshot["positions"]["000001.SZ"]["shares"] == 100.0

    _ = snapshots.try_build_account_config(as_of_date="2026-01-01")
    latest_after_old_request = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert latest_after_old_request["as_of_date"] == "2026-01-02"
