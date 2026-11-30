"""
文件路径：tests/e2e/test_formal_trading_execution_recovery_e2e.py
文件名：test_formal_trading_execution_recovery_e2e.py
文件职责：以隔离目录验证前日 final 计划经正式单日入口幂等写账并生成当日账户快照。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Barrier

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger
from zservices.accounting.account_snapshot_service import AccountSnapshotService
from zservices.trading import formal_daily_execution_service as formal_execution
from zservices.trading.formal_daily_execution_service import execute_formal_plan_for_date


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


@dataclass
class _MarketState:
    open: float = 10.0
    close: float = 11.0
    unavailable: bool = False
    read_symbols: list[str] = field(default_factory=list)


def _prepare_formal_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    quantities: tuple[int, ...] = (100,),
    unchanged_holding: bool = False,
    suspended: bool = False,
    holding_bar: str = "complete",
    starting_cash: float = 100_000.0,
    commission: float = 0.0,
) -> _MarketState:
    monkeypatch.chdir(tmp_path)
    market = _MarketState()
    positions = {"000002.SZ": {"shares": 100.0, "cost_price": 10.0}} if unchanged_holding else {}
    _write_json(
        tmp_path / "runtime_data" / "accounting" / "account_epoch.json",
        {"epoch_id": "e2e", "reset_at": "2026-01-01", "initial_capital": starting_cash},
    )
    prior_cash = starting_cash - 1_000.0 if unchanged_holding else starting_cash
    _write_json(
        tmp_path
        / "runtime_data"
        / "accounting"
        / "account_snapshot_history"
        / "2026-01-02_account_snapshot.json",
        {
            "status": "ok",
            "as_of_date": "2026-01-02",
            "cash": prior_cash,
            "positions": positions,
            "seat_cash_by_id": {"stable": prior_cash},
            "seat_positions_by_id": {"stable": positions},
        },
    )
    _write_json(
        tmp_path / "reports" / "trader_plans" / "2026-01-02" / "trading_plan_final.json",
        {
            "plan_metadata": {
                "as_of_date": "2026-01-02",
                "generated_at": "2026-01-02T18:00:00+08:00",
                "trader_type": "default",
                "cost_model": {"model_id": "cn_a_stock_v0", "commission": commission, "slippage": 0.0},
            },
            "trading_plan": {
                "status": "ok",
                "orders": [
                    {
                        "symbol": "000001.SZ",
                        "action": "buy",
                        "quantity": quantity,
                        "price": 10.0,
                        "owner_trader": "stable",
                        "seat_id": "stable",
                    } for quantity in quantities
                ],
            },
        },
    )
    if unchanged_holding:
        AccountLedger().append_events_atomically([{
            "event_id": "seed_holding_fill", "event_time": "2026-01-02T09:30:00+08:00",
            "type": "fill", "payload": {
                "symbol": "000002.SZ", "side": "buy", "quantity": 100.0, "price": 10.0,
                "fees_total": 0.0, "owner_trader": "stable", "seat_id": "stable",
                "policy_scope": "seat", "source_scope": "official_team_plan",
                "source_epoch_id": "e2e", "source_plan_date": "2026-01-01",
                "source_execution_date": "2026-01-02", "source_plan_sha256": "fixture-prior-plan",
                "source_plan_path": "reports/trader_plans/2026-01-01/trading_plan_final.json",
            },
        }])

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
            _ = (start_date, with_indicators)
            if end_date == "2026-01-05":
                market.read_symbols.append(symbol)
            if market.unavailable and end_date == "2026-01-05":
                pytest.fail("Completed/recovering formal receipt must not read live market")
            frame = pd.DataFrame(
                {
                    "open": [10.0, market.open],
                    "high": [10.0, max(market.open, market.close)],
                    "low": [10.0, 10.0],
                    "close": [10.0, market.close],
                    "pre_close": [10.0, 10.0],
                    "volume": [100_000.0, 100_000.0],
                },
                index=pd.to_datetime(["2026-01-02", "2026-01-05"]),
            )
            if symbol == "000002.SZ" and end_date == "2026-01-05":
                if holding_bar == "empty":
                    return pd.DataFrame()
                if holding_bar == "prior_only":
                    return frame.iloc[:1]
            return frame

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
        lambda _day: {"000001.SZ": {"up_limit": 12.0, "down_limit": 8.0}},
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_suspend_snapshot",
        lambda _day: (["000001.SZ"] if suspended else []) + (["000002.SZ"] if holding_bar != "complete" else []),
    )
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    return market


def _account_bytes(tmp_path: Path) -> dict[Path, bytes]:
    root = tmp_path / "runtime_data/accounting"
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _snapshot(tmp_path: Path) -> dict[str, object]:
    return json.loads((tmp_path / "runtime_data/accounting/account_snapshot_history/2026-01-05_account_snapshot.json").read_text())


@pytest.mark.parametrize("later_market", ["same", "close_changed", "open_changed", "unavailable"])
def test_formal_plan_to_execution_ledger_snapshot_closes_single_day_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, later_market: str,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch)

    first = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert market.read_symbols == ["000001.SZ"]
    before = _account_bytes(tmp_path)
    if later_market == "close_changed":
        market.close = 12.0
    elif later_market == "open_changed":
        market.open = 12.0
    market.unavailable = True
    monkeypatch.setattr(formal_execution, "execute_named_seat_orders_at_open", lambda **kwargs: pytest.fail("Completed formal slot must not execute again"))
    monkeypatch.setattr(AccountSnapshotService, "try_build_account_config", lambda *args, **kwargs: pytest.fail("Completed formal slot must not materialize again"))
    duplicate = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert _account_bytes(tmp_path) == before
    assert duplicate["account_config"] == first["account_config"]
    assert duplicate["fill_count"] == 1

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
    assert snapshot["evidence"]["prices_used"] == {"000001.SZ": 11.0}
    assert snapshot["current_portfolio_value"] == pytest.approx(100_100.0)
    receipt = next(row["payload"] for row in events if row["type"] == "execution_receipt")
    assert receipt["execution_market_snapshot"]["daily_by_symbol"]["000001.SZ"]["close"] == 11.0
    assert receipt["execution_input_identity"]["market_snapshot_digest"]


@pytest.mark.e2e
def test_formal_partial_fill_books_only_executed_shares_and_fees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The formal ledger splits the initial 6,000 across four seats.
    market = _prepare_formal_case(
        tmp_path, monkeypatch, quantities=(300,), starting_cash=6_000.0, commission=0.001,
    )

    result = execute_formal_plan_for_date(execution_date="2026-01-05")

    assert result["status"] == "ok"
    events = AccountLedger().load_events()
    fill, = [event["payload"] for event in events if event["type"] == "fill"]
    receipt, = [event["payload"] for event in events if event["type"] == "execution_receipt"]
    assert (fill["seat_id"], fill["quantity"], fill["price"], fill["fees_total"]) == ("stable", 100, 10.0, 1.0)
    assert (receipt["order_count"], receipt["fill_count"], receipt["rejected_count"]) == (1, 1, 0)
    assert fill["source_plan_sha256"] == receipt["source_plan_sha256"] == result["plan_sha256"]
    snapshot = _snapshot(tmp_path)
    assert snapshot["cash"] == pytest.approx(4_999.0)
    assert snapshot["seat_cash_by_id"]["stable"] == pytest.approx(499.0)
    assert snapshot["positions"]["000001.SZ"]["shares"] == 100.0

    before = _account_bytes(tmp_path)
    market.unavailable = True
    duplicate = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert duplicate["fill_count"] == 1
    assert _account_bytes(tmp_path) == before


def test_concurrent_formal_execution_publishes_complete_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch)
    before_append = Barrier(2, timeout=10)
    before_publish = Barrier(2, timeout=10)
    append_events = AccountLedger.append_events_atomically
    replace = Path.replace
    history_name = "2026-01-05_account_snapshot.json"

    def append_together(self: AccountLedger, events: Sequence[Mapping[str, object]]) -> int:
        before_append.wait()
        return append_events(self, events)

    def replace_together(self: Path, target: Path) -> Path:
        if target.name == history_name:
            before_publish.wait()
        return replace(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(AccountLedger, "append_events_atomically", append_together)
        patch.setattr(Path, "replace", replace_together)
        with ThreadPoolExecutor(max_workers=2) as executor:
            pending = [executor.submit(execute_formal_plan_for_date, execution_date="2026-01-05") for _ in range(2)]
            results = [future.result(timeout=30) for future in pending]

    assert [result["status"] for result in results] == ["ok", "ok"]
    assert results[0]["account_config"] == results[1]["account_config"]
    assert sorted(event["type"] for event in AccountLedger().load_events()) == ["execution_receipt", "fill"]
    published = _account_bytes(tmp_path)
    assert published[Path("account_snapshot_last.json")] == published[Path("account_snapshot_history") / history_name]
    assert all(path.suffix != ".tmp" for path in published)

    market.unavailable = True
    retry = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert retry["account_config"] == results[0]["account_config"]
    assert _account_bytes(tmp_path) == published


def _fail_snapshot_once(monkeypatch: pytest.MonkeyPatch) -> None:
    original = AccountSnapshotService.try_build_account_config

    def fail_target_only(
        self: AccountSnapshotService, *, as_of_date: str,
        valuation_prices_by_symbol: Mapping[str, float] | None = None,
    ) -> dict[str, object] | None:
        if as_of_date == "2026-01-05":
            return None
        return original(self, as_of_date=as_of_date, valuation_prices_by_symbol=valuation_prices_by_symbol)

    with monkeypatch.context() as patch:
        patch.setattr(AccountSnapshotService, "try_build_account_config", fail_target_only)
        with pytest.raises(RuntimeError, match="snapshot_materialization_failed"):
            execute_formal_plan_for_date(execution_date="2026-01-05")


@pytest.mark.parametrize("receipt_change", [
    "none", "missing_market", "invalid_market", "changed_market", "changed_plan",
    "fill_prefix", "missing_fill", "changed_fill_digest", "ambiguous",
])
def test_formal_receipt_recovers_only_original_frozen_market(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, receipt_change: str,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch)
    _fail_snapshot_once(monkeypatch)
    ledger_path = tmp_path / "runtime_data/accounting/account_events.jsonl"
    events = [json.loads(line) for line in ledger_path.read_text().splitlines()]
    if receipt_change in {"missing_market", "invalid_market", "changed_market"}:
        receipt = next(row["payload"] for row in events if row["type"] == "execution_receipt")
        if receipt_change == "missing_market":
            receipt.pop("execution_market_snapshot")
            receipt.pop("execution_input_identity", None)
        elif receipt_change == "invalid_market":
            receipt["execution_market_snapshot"] = {"schema_version": "obsolete"}
        else:
            receipt["execution_market_snapshot"]["daily_by_symbol"]["000001.SZ"]["close"] = 12.0
        ledger_path.write_text("\n".join(json.dumps(row) for row in events) + "\n")
    if receipt_change in {"fill_prefix", "missing_fill", "changed_fill_digest", "ambiguous"}:
        if receipt_change == "fill_prefix":
            events = [row for row in events if row["type"] == "fill"]
        elif receipt_change == "missing_fill":
            events = [row for row in events if row["type"] == "execution_receipt"]
        elif receipt_change == "changed_fill_digest":
            next(row["payload"] for row in events if row["type"] == "fill")["execution_input_digest"] = "changed"
        else:
            receipt_event = next(row for row in events if row["type"] == "execution_receipt")
            events.append({**receipt_event, "event_id": "duplicate-receipt"})
        ledger_path.write_text("\n".join(json.dumps(row) for row in events) + "\n")
    if receipt_change == "changed_plan":
        plan_path = tmp_path / "reports/trader_plans/2026-01-02/trading_plan_final.json"
        plan = json.loads(plan_path.read_text())
        plan["trading_plan"]["orders"][0]["quantity"] = 200
        _write_json(plan_path, plan)
    before = _account_bytes(tmp_path)
    market.unavailable = True
    monkeypatch.setattr(formal_execution, "execute_named_seat_orders_at_open", lambda **kwargs: pytest.fail("Receipt recovery must not execute again"))
    monkeypatch.setattr(formal_execution, "build_named_seat_execution_market_snapshot", lambda **kwargs: pytest.fail("Receipt recovery must not rebuild market"))
    if receipt_change != "none":
        with pytest.raises((RuntimeError, ValueError), match="(market_snapshot|market|identity|plan_hash_conflict|receipt|incomplete_slot)"):
            execute_formal_plan_for_date(execution_date="2026-01-05")
        assert _account_bytes(tmp_path) == before
        assert not (tmp_path / "runtime_data/accounting/account_snapshot_history/2026-01-05_account_snapshot.json").exists()
        return
    recovered = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert recovered["status"] == "ok"
    assert recovered["fill_count"] == 1
    assert _snapshot(tmp_path)["evidence"]["prices_used"] == {"000001.SZ": 11.0}
    assert _snapshot(tmp_path)["current_portfolio_value"] == pytest.approx(100_100.0)
    assert ledger_path.read_bytes() == before[Path("account_events.jsonl")]


@pytest.mark.parametrize("execution_case", ["unchanged_holding", "empty", "all_rejected"])
def test_formal_freeze_covers_holdings_and_nonfilled_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, execution_case: str,
) -> None:
    market = _prepare_formal_case(
        tmp_path, monkeypatch, quantities=() if execution_case == "empty" else (100,),
        unchanged_holding=execution_case == "unchanged_holding",
        suspended=execution_case == "all_rejected",
    )
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    events = AccountLedger().load_events()
    receipt = next(row["payload"] for row in events if row["type"] == "execution_receipt")
    frozen_symbols = set(receipt["execution_market_snapshot"]["daily_by_symbol"])
    expected = {"000001.SZ", "000002.SZ"} if execution_case == "unchanged_holding" else ({"000001.SZ"} if execution_case == "all_rejected" else set())
    assert frozen_symbols == expected
    assert market.read_symbols == sorted(expected)
    assert result["fill_count"] == (1 if execution_case == "unchanged_holding" else 0)
    assert result["rejected_count"] == (1 if execution_case == "all_rejected" else 0)
    if execution_case == "unchanged_holding":
        assert _snapshot(tmp_path)["evidence"]["prices_used"] == {"000001.SZ": 11.0, "000002.SZ": 11.0}
        assert _snapshot(tmp_path)["current_portfolio_value"] == pytest.approx(100_200.0)
    before = _account_bytes(tmp_path)
    market.unavailable = True
    monkeypatch.setattr(formal_execution, "execute_named_seat_orders_at_open", lambda **kwargs: pytest.fail("Nonfilled completed slot must not execute again"))
    assert execute_formal_plan_for_date(execution_date="2026-01-05")["status"] == "ok"
    assert _account_bytes(tmp_path) == before


@pytest.mark.parametrize("stamp", ["2026-01-05T01:30:00+00:00", None])
def test_nonempty_plan_without_preopen_time_only_settles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stamp: str | None,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch, unchanged_holding=True)
    path = tmp_path / "reports/trader_plans/2026-01-02/trading_plan_final.json"
    plan = json.loads(path.read_bytes())
    plan["plan_metadata"]["generated_at"] = stamp
    _write_json(path, plan)
    before = path.read_bytes()
    monkeypatch.setattr(
        formal_execution, "execute_named_seat_orders_at_open",
        lambda **kwargs: pytest.fail("A settlement-only plan must never enter matching"),
    )
    _fail_snapshot_once(monkeypatch)
    ledger = AccountLedger().load_events()
    receipt = next(row["payload"] for row in ledger if row["type"] == "execution_receipt")
    reason = "plan_not_ready_before_open" if stamp else "plan_generation_time_unavailable"
    assert receipt["settlement_only_reason"] == reason
    assert receipt["order_count"] == receipt["fill_count"] == receipt["rejected_count"] == 0
    assert set(receipt["execution_market_snapshot"]["daily_by_symbol"]) == {"000002.SZ"}
    market.unavailable = True
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert result["settlement_only_reason"] == reason
    assert _snapshot(tmp_path)["evidence"]["prices_used"] == {"000002.SZ": 11.0}
    assert AccountLedger().load_events() == ledger
    assert path.read_bytes() == before


@pytest.mark.parametrize("confirmed_suspension", [False, True])
def test_missing_order_limit_preserves_unsettled_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, confirmed_suspension: bool,
) -> None:
    _prepare_formal_case(tmp_path, monkeypatch, suspended=confirmed_suspension)
    formal_execution.get_account_snapshot_service().ensure_history_snapshot_current(as_of_date="2026-01-02")
    before = _account_bytes(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot", lambda _day: {},
    )
    if confirmed_suspension:
        result = execute_formal_plan_for_date(execution_date="2026-01-05")
        assert (result["order_count"], result["fill_count"], result["rejected_count"]) == (1, 0, 1)
        return
    with pytest.raises(
        RuntimeError, match=r"formal_daily_execution_order_limits_missing:2026-01-05:000001\.SZ",
    ):
        execute_formal_plan_for_date(execution_date="2026-01-05")
    assert _account_bytes(tmp_path) == before
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {"000001.SZ": {"up_limit": 99999.99, "down_limit": 0.0}},
    )
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert (result["order_count"], result["fill_count"], result["rejected_count"]) == (1, 1, 0)


@pytest.mark.parametrize("invalid_rows", [
    "000001.SZ,20260102,12.0,8.0\n",
    "000001.SZ,20260105,12.0,8.0\n000001.SZ,20260105,13.0,7.0\n",
])
def test_unsettled_formal_slot_ignores_wrong_date_or_duplicate_limit_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid_rows: str,
) -> None:
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.trading import named_seat_order_execution as execution

    market = _prepare_formal_case(tmp_path, monkeypatch)
    formal_execution.get_account_snapshot_service().ensure_history_snapshot_current(as_of_date="2026-01-02")
    before = _account_bytes(tmp_path)
    raw_root = tmp_path / "raw"
    limit_path = raw_root / "stock/stk_limit/daily/20260105_stk_limit.csv"
    limit_path.parent.mkdir(parents=True)
    header = "symbol,date,up_limit,down_limit\n"
    limit_path.write_text(header + invalid_rows, encoding="utf-8")
    monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(raw_root))
    monkeypatch.setattr(execution, "load_stk_limit_snapshot", loaders.load_stk_limit_snapshot)

    with pytest.raises(RuntimeError, match=r"formal_daily_execution_order_limits_missing:2026-01-05:000001\.SZ"):
        execute_formal_plan_for_date(execution_date="2026-01-05")
    assert _account_bytes(tmp_path) == before

    limit_path.write_text(header + "000001.SZ,20260105,12.0,8.0\n", encoding="utf-8")
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert (result["order_count"], result["fill_count"], result["rejected_count"]) == (1, 1, 0)
    settled = _account_bytes(tmp_path)
    limit_path.write_text(header + invalid_rows, encoding="utf-8")
    market.unavailable = True
    assert execute_formal_plan_for_date(execution_date="2026-01-05")["fill_count"] == 1
    assert _account_bytes(tmp_path) == settled


def test_legacy_formal_receipt_with_valid_snapshot_stays_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch)
    execute_formal_plan_for_date(execution_date="2026-01-05")
    path = tmp_path / "runtime_data/accounting/account_events.jsonl"
    events = [json.loads(line) for line in path.read_text().splitlines()]
    for row in events:
        for key in ("execution_input_digest", "execution_input_identity", "execution_market_snapshot"):
            row["payload"].pop(key, None)
    path.write_text("\n".join(json.dumps(row) for row in events) + "\n")
    expected = formal_execution.get_account_snapshot_service().try_build_account_config(
        as_of_date="2026-01-05", valuation_prices_by_symbol={"000001.SZ": 11.0},
    )
    before = _account_bytes(tmp_path)
    market.unavailable = True
    monkeypatch.setattr(formal_execution, "execute_named_seat_orders_at_open", lambda **kwargs: pytest.fail("Legacy complete slot must not execute"))
    monkeypatch.setattr(AccountSnapshotService, "try_build_account_config", lambda *args, **kwargs: pytest.fail("Legacy complete snapshot must not rebuild"))
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert result["account_config"] == expected
    assert _account_bytes(tmp_path) == before


@pytest.mark.parametrize("holding_bar", ["prior_only", "empty"])
def test_formal_suspended_holding_requires_real_previous_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, holding_bar: str,
) -> None:
    _prepare_formal_case(tmp_path, monkeypatch, unchanged_holding=True, holding_bar=holding_bar)
    formal_execution.get_account_snapshot_service().ensure_history_snapshot_current(as_of_date="2026-01-02")
    before = _account_bytes(tmp_path)
    if holding_bar == "empty":
        with pytest.raises((ValueError, RuntimeError), match="(frozen_valuation|valuation|previous_close)"):
            execute_formal_plan_for_date(execution_date="2026-01-05")
        assert _account_bytes(tmp_path) == before
        assert not (tmp_path / "runtime_data/accounting/account_snapshot_history/2026-01-05_account_snapshot.json").exists()
        return
    result = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert result["status"] == "ok"
    snapshot = _snapshot(tmp_path)
    assert snapshot["evidence"]["prices_used"] == {"000001.SZ": 11.0, "000002.SZ": 10.0}
    assert snapshot["current_portfolio_value"] == pytest.approx(100_100.0)


def test_formal_retry_publishes_latest_after_history_was_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    market = _prepare_formal_case(tmp_path, monkeypatch)
    accounting = tmp_path / "runtime_data/accounting"
    last = accounting / "account_snapshot_last.json"
    history = accounting / "account_snapshot_history/2026-01-05_account_snapshot.json"
    ledger = accounting / "account_events.jsonl"
    assert formal_execution.get_account_snapshot_service().try_build_account_config(as_of_date="2026-01-02") is not None
    previous_last = last.read_bytes()
    replace = Path.replace

    def fail_last(self: Path, target: Path) -> Path:
        if Path(target).resolve() == last.resolve():
            raise OSError("latest snapshot publication interrupted")
        return replace(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_last)
        with pytest.raises(OSError, match="latest snapshot publication interrupted"):
            execute_formal_plan_for_date(execution_date="2026-01-05")

    history_bytes = history.read_bytes()
    ledger_bytes = ledger.read_bytes()
    assert last.read_bytes() == previous_last
    assert sorted(event["type"] for event in AccountLedger().load_events()) == ["execution_receipt", "fill"]
    market.unavailable = True

    def unexpected_reexecution(**_kwargs: object) -> None:
        pytest.fail("Recovery must use the validated historical snapshot without rematching")

    monkeypatch.setattr(formal_execution, "execute_named_seat_orders_at_open", unexpected_reexecution)
    monkeypatch.setattr(formal_execution, "build_named_seat_execution_market_snapshot", unexpected_reexecution)
    retry = execute_formal_plan_for_date(execution_date="2026-01-05")
    assert retry["status"] == "ok"
    assert history.read_bytes() == history_bytes
    assert ledger.read_bytes() == ledger_bytes
    assert last.read_bytes() == history_bytes

    monkeypatch.setattr(Path, "replace", fail_last)
    assert execute_formal_plan_for_date(execution_date="2026-01-05")["status"] == "ok"
    assert ledger.read_bytes() == ledger_bytes
