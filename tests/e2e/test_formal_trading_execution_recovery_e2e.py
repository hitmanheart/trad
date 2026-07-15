"""
文件路径：tests/e2e/test_formal_trading_execution_recovery_e2e.py
文件名：test_formal_trading_execution_recovery_e2e.py
文件职责：以隔离目录验证正式计划契约到 paper 执行、回执、账本、快照与重复请求恢复的单日闭环。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from zcore.execution.i_order import OrderStatus
from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingVenue
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.jobs.data_update_scheduler.task_request_inbox import (
    TaskRequestPaths,
    process_task_request_inbox,
    submit_task_request,
)
from zservices.trading.contracts.trading_plan_contracts import TradingPlanArtifact
from zservices.trading.trading_plan_offline_evaluation_service import _append_paper_trade_fills_to_account_ledger


class _Scheduler:
    def __init__(self) -> None:
        self.created: list[str] = []

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: dict[str, object] | None = None,
        **_kwargs: object,
    ) -> str:
        _ = (task_type, priority, depends_on, metadata)
        task_id = f"task_{len(self.created) + 1}"
        self.created.append(task_id)
        return task_id

    def _create_daily_workflow(self, *, as_of_date: str | None = None, workflow_id: str | None = None) -> str:
        _ = (as_of_date, workflow_id)
        return self.create_task(DataUpdateTaskType.STOCK_PRICE)


def test_formal_plan_to_execution_ledger_snapshot_closes_single_day_loop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan_path = tmp_path / "reports" / "trader_plans" / "2026-01-02" / "trading_plan_final.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan = {
        "plan_metadata": {"as_of_date": "2026-01-02", "trader_type": "default", "generator_id": "e2e"},
        "trading_plan": {
            "status": "ok",
            "orders": [{"symbol": "000001.SZ", "action": "buy", "quantity": 300, "price": 10.0, "fees": 0.0}],
            "total_value": 1_500.0,
        },
        "signals": [{"symbol": "000001.SZ", "target_position": 0.2, "owner_trader": "stable", "seat_id": "stable"}],
    }
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    assert TradingPlanArtifact.from_dict(plan).validate_minimal() == []

    paths = TaskRequestPaths(base_dir=tmp_path / "task_requests")
    scheduler = _Scheduler()
    request = submit_task_request(
        request_type="weekly_governance_review",
        payload={"plan_path": str(plan_path)},
        source="formal-e2e",
        request_id="formal-e2e-request",
        paths=paths,
    )
    assert process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)["accepted"] == 1
    submit_task_request(
        request_type="weekly_governance_review",
        payload={"plan_path": str(plan_path)},
        source="formal-e2e",
        request_id=str(request["request_id"]),
        paths=paths,
    )
    assert process_task_request_inbox(scheduler=scheduler, paths=paths, dedupe_ttl_seconds=0)["skipped"] == 1
    assert scheduler.created == ["task_1"]

    venue = PaperTradingVenue(name="formal-e2e", config={"initial_capital": 1_500.0})
    venue.set_time(pd.Timestamp("2026-01-02T09:30:00").to_pydatetime())
    buy = PaperTradingOrder("000001.SZ", 300, 10.0, "limit", "buy", venue.now, order_id="buy-1")
    buy_status = venue.get_order_status(venue.send_order(buy))
    assert buy_status is not None
    assert buy_status.status == OrderStatus.PARTIALLY_FILLED
    assert buy.executed_quantity == 100.0
    rejected_sell = PaperTradingOrder("000001.SZ", 100, 10.0, "limit", "sell", venue.now, order_id="sell-t1")
    rejected_status = venue.get_order_status(venue.send_order(rejected_sell))
    assert rejected_status is not None
    assert rejected_status.status == OrderStatus.REJECTED
    assert rejected_sell.tags["rejection_reason"] == "T+1 rule violation: shares bought today cannot be sold today"

    venue.set_time(pd.Timestamp("2026-01-03T09:30:00").to_pydatetime())
    sell = PaperTradingOrder("000001.SZ", 100, 10.0, "limit", "sell", venue.now, order_id="sell-1")
    sell_status = venue.get_order_status(venue.send_order(sell))
    assert sell_status is not None
    assert sell_status.status == OrderStatus.FILLED

    ledger_paths = AccountLedgerPaths(base_dir=tmp_path / "accounting")
    ledger = AccountLedger(paths=ledger_paths)
    ledger.append_event({"event_id": "deposit", "event_time": "2026-01-01T09:00:00", "type": "deposit", "payload": {"amount": 100_000.0}})
    trade_history = [
        {"asset_id": t.order.asset_id, "executed_quantity": t.executed_quantity, "executed_price": t.executed_price, "execution_time": t.execution_time.isoformat(), "fees": t.fees, "action": t.order.side}
        for t in venue.trades
    ]
    owners = {"2026-01-02": {"000001.SZ": {"owner_trader": "stable", "seat_id": "stable"}}, "2026-01-03": {"000001.SZ": {"owner_trader": "stable", "seat_id": "stable"}}}
    first = _append_paper_trade_fills_to_account_ledger(trade_history=trade_history, owner_snapshots_by_date=owners, trader_type="default", epoch={"epoch_id": "e2e"}, ledger_paths=ledger_paths, source_scope="official_team_plan", source_plan_root="reports/trader_plans", source_plan_identity="formal-e2e-plan")
    duplicate = _append_paper_trade_fills_to_account_ledger(trade_history=trade_history, owner_snapshots_by_date=owners, trader_type="default", epoch={"epoch_id": "e2e"}, ledger_paths=ledger_paths, source_scope="official_team_plan", source_plan_root="reports/trader_plans", source_plan_identity="formal-e2e-plan")
    assert first["appended"] == 2
    assert duplicate["appended"] == 0

    class _DataManager:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as data_manager_module

    monkeypatch.setattr(data_manager_module, "get_unified_data_manager", lambda: _DataManager())
    account = AccountSnapshotService(ledger=ledger, snapshot_paths=AccountSnapshotPaths(base_dir=ledger_paths.base_dir), timezone="Asia/Shanghai")
    assert account.try_build_account_config(as_of_date="2026-01-03") is not None
    snapshot = json.loads((ledger_paths.base_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snapshot["status"] == "ok"
    assert snapshot["positions"] == {}
