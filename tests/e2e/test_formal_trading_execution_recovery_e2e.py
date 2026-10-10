"""
文件路径：tests/e2e/test_formal_trading_execution_recovery_e2e.py
文件名：test_formal_trading_execution_recovery_e2e.py
文件职责：以隔离目录验证前日 final 计划经正式单日入口幂等写账并生成当日账户快照。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger
from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_formal_plan_to_execution_ledger_snapshot_closes_single_day_loop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_epoch.json",
        {"epoch_id": "e2e", "reset_at": "2026-01-01", "initial_capital": 100_000.0},
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "accounting"
        / "account_snapshot_history"
        / "2026-01-02_account_snapshot.json",
        {
            "status": "ok",
            "as_of_date": "2026-01-02",
            "cash": 100_000.0,
            "positions": {},
            "seat_cash_by_id": {"stable": 100_000.0},
            "seat_positions_by_id": {"stable": {}},
        },
    )
    _write_json(
        tmp_path / "reports" / "trader_plans" / "2026-01-02" / "trading_plan_final.json",
        {
            "plan_metadata": {
                "as_of_date": "2026-01-02",
                "trader_type": "default",
                "cost_model": {"model_id": "cn_a_stock_v0", "commission": 0.0, "slippage": 0.0},
            },
            "trading_plan": {
                "status": "ok",
                "orders": [
                    {
                        "symbol": "000001.SZ",
                        "action": "buy",
                        "quantity": 100,
                        "price": 10.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                    }
                ],
            },
        },
    )

    class _Calendar:
        def get_trading_days(self, _start: str, _end: str) -> object:
            return type("TradingDays", (), {"trading_days": ["2026-01-02", "2026-01-05"]})()

    class _DataManager:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame(
                {
                    "open": [10.0],
                    "high": [10.0],
                    "low": [10.0],
                    "close": [10.0],
                    "pre_close": [10.0],
                    "volume": [100_000.0],
                },
                index=pd.to_datetime(["2026-01-05"]),
            )

    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service.get_calendar_service",
        lambda: _Calendar(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: [],
    )
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )

    first = execute_formal_plan_for_date(execution_date="2026-01-05")
    duplicate = execute_formal_plan_for_date(execution_date="2026-01-05")

    events = AccountLedger().load_events()
    assert first["status"] == "ok"
    assert first["fill_count"] == 1
    assert duplicate["status"] == "ok"
    # 正式账本同时记录成交事实和单日执行回执；两者均由同一计划哈希幂等约束。
    assert len(events) == 2
    assert {str(event.get("type") or "") for event in events} == {"fill", "execution_receipt"}
    payload = events[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["source_scope"] == "official_team_plan"
    assert payload["source_plan_date"] == "2026-01-02"
    assert payload["source_execution_date"] == "2026-01-05"
    assert payload["source_plan_sha256"] == first["plan_sha256"]

    snapshot = json.loads(
        (
            tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json"
        ).read_text(encoding="utf-8")
    )
    assert snapshot["status"] == "ok"
    assert snapshot["as_of_date"] == "2026-01-05"
    assert snapshot["positions"]["000001.SZ"]["shares"] == 100.0
