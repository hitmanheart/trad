from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, strategies as st

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
    _apply_fill_to_seat_cash,
    _build_seat_holdings_from_events,
    _events_in_time_order,
)
from zservices.trading.trading_plan_offline_evaluation_service import _append_paper_trade_fills_to_account_ledger


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_number(value: object) -> int | float:
    assert isinstance(value, (int, float))
    return value


def _named_seat_fill_event(*, source_index: int, symbol: str) -> dict[str, object]:
    return {
        "event_id": f"named_seat_2026-07-06_opportunistic_{source_index}_{symbol}_buy",
        "event_time": "2026-07-06T09:30:00+08:00",
        "type": "fill",
        "payload": {
            "symbol": symbol,
            "side": "buy",
            "quantity": 100.0,
            "price": 10.0,
            "fees_total": 1.0,
            "owner_trader": "opportunistic",
            "seat_id": "opportunistic",
        },
    }


def test_same_time_named_seat_events_preserve_ledger_append_order() -> None:
    events = [
        _named_seat_fill_event(source_index=9, symbol="002674.SZ"),
        _named_seat_fill_event(source_index=10, symbol="000938.SZ"),
        _named_seat_fill_event(source_index=11, symbol="000100.SZ"),
    ]

    ordered = _events_in_time_order(events)
    event_ids = [str(row.get("event_id") or "") for row in ordered]

    assert [event_id.rsplit("_", 3)[1] for event_id in event_ids] == ["9", "10", "11"]


def test_non_named_seat_same_time_events_preserve_ledger_append_order() -> None:
    events = [
        {"event_id": "z-fill", "event_time": "2026-07-06T09:30:00+08:00", "type": "fill", "payload": {}},
        {"event_id": "a-fill", "event_time": "2026-07-06T09:30:00+08:00", "type": "fill", "payload": {}},
    ]

    assert [row.get("event_id") for row in _events_in_time_order(events)] == ["z-fill", "a-fill"]


@given(
    prior_lots=st.integers(min_value=0, max_value=20),
    today_lots=st.integers(min_value=0, max_value=20),
    prior_price_cents=st.integers(min_value=100, max_value=20_000),
    today_price_cents=st.integers(min_value=100, max_value=20_000),
)
def test_seat_holdings_preserve_t1_lot_partition(
    prior_lots: int,
    today_lots: int,
    prior_price_cents: int,
    today_price_cents: int,
) -> None:
    """账户快照的席位持仓必须把可卖与当日锁定仓位完整且互斥地分开。"""
    events: list[dict[str, object]] = []
    if prior_lots:
        events.append(
            {
                "event_id": "prior-buy",
                "event_time": "2026-01-02T10:00:00",
                "type": "fill",
                "payload": {
                    "symbol": "000001.SZ",
                    "side": "buy",
                    "quantity": float(prior_lots * 100),
                    "price": float(prior_price_cents) / 100.0,
                    "fees_total": 0.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            }
        )
    if today_lots:
        events.append(
            {
                "event_id": "today-buy",
                "event_time": "2026-01-03T10:00:00",
                "type": "fill",
                "payload": {
                    "symbol": "000001.SZ",
                    "side": "buy",
                    "quantity": float(today_lots * 100),
                    "price": float(today_price_cents) / 100.0,
                    "fees_total": 0.0,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                },
            }
        )

    holdings, missing_fees = _build_seat_holdings_from_events(
        events=events,
        as_of_date=date(2026, 1, 3),
    )

    assert missing_fees == []
    if prior_lots + today_lots == 0:
        assert holdings == {}
        return
    row = holdings["000001.SZ"][0]
    expected_sellable = float(prior_lots * 100)
    expected_locked = float(today_lots * 100)
    assert row["sellable_shares"] == pytest.approx(expected_sellable)
    assert row["locked_shares_today"] == pytest.approx(expected_locked)
    assert row["shares_total"] == pytest.approx(expected_sellable + expected_locked)


@given(
    starting_cash=st.integers(min_value=0, max_value=200_000),
    quantity=st.integers(min_value=1, max_value=2_000),
    price_cents=st.integers(min_value=100, max_value=20_000),
    buy_fee_cents=st.integers(min_value=0, max_value=10_000),
    sell_fee_cents=st.integers(min_value=0, max_value=10_000),
)
def test_seat_cash_round_trip_loses_only_declared_fees(
    starting_cash: int,
    quantity: int,
    price_cents: int,
    buy_fee_cents: int,
    sell_fee_cents: int,
) -> None:
    """相同价格的买卖往返不得凭空改变资金，净变化只能是双边费用。"""
    seat_cash = {"stable": float(starting_cash)}
    price = float(price_cents) / 100.0
    buy_fee = float(buy_fee_cents) / 100.0
    sell_fee = float(sell_fee_cents) / 100.0

    _apply_fill_to_seat_cash(
        seat_cash,
        owner_trader="stable",
        side="buy",
        quantity=float(quantity),
        price=price,
        fees_total=buy_fee,
    )
    _apply_fill_to_seat_cash(
        seat_cash,
        owner_trader="stable",
        side="sell",
        quantity=float(quantity),
        price=price,
        fees_total=sell_fee,
    )

    assert seat_cash["stable"] == pytest.approx(float(starting_cash) - buy_fee - sell_fee)


def test_build_account_config_from_manual_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    assert account_config["timezone"] == "Asia/Shanghai"
    assert account_config["positions_schema_version"] == "account_positions_v1"
    positions = _require_object(account_config["positions"])
    aaa_position = _require_object(positions["AAA"])
    assert aaa_position["shares"] == 100.0
    risk_inputs = _require_object(account_config["risk_inputs"])
    assert _require_number(risk_inputs["current_portfolio_value"]) > 0.0
    seat_ledger_raw = account_config.get("seat_ledger")
    seat_ledger = seat_ledger_raw if isinstance(seat_ledger_raw, dict) else {}
    seat_summary_raw = seat_ledger.get("summary")
    seat_summary = seat_summary_raw if isinstance(seat_summary_raw, dict) else {}
    assert str(seat_ledger.get("path") or "").endswith("seat_ledger_last.json")
    assert seat_summary.get("legacy_unassigned_symbols") == ["AAA"]
    assert seat_summary.get("shared_symbols") == []
    assert (
        _require_number(risk_inputs["intraday_peak_portfolio_value"])
        >= _require_number(risk_inputs["current_portfolio_value"])
    )

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["positions"]["AAA"]["shares"] == 100.0
    assert float(snap_last["current_portfolio_value"]) > 0.0
    assert float(snap_last["intraday_peak_portfolio_value"]) >= float(snap_last["current_portfolio_value"])
    seat_ledger_last = json.loads((base_dir / "seat_ledger_last.json").read_text(encoding="utf-8"))
    seats = seat_ledger_last["seats"]
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        assert trader_type in seats
        assert seats[trader_type]["positions"] == {}
    assert seats["legacy_unassigned"]["positions"]["AAA"]["shares_total"] == 100.0


def test_missing_fees_is_fail_fast_no_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    # Missing fees_total on purpose (fail-fast).
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {"symbol": "AAA", "side": "buy", "quantity": 100.0, "price": 10.0},
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert account_config is None

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "missing_fees_total" in (snap_last.get("reasons") or [])


def test_intraday_peak_is_monotonic_and_day_start_is_stable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )

    last_close = {"v": 10.0}

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([float(last_close["v"])], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )

    # First run fixes day_start and initializes intraday_peak.
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap1 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    day_start_1 = float(snap1["day_start_portfolio_value"])
    peak_day_1 = float(snap1["intraday_peak_portfolio_value"])

    # Second run: price up -> intraday_peak increases, day_start stays.
    last_close["v"] = 12.0
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap2 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert float(snap2["day_start_portfolio_value"]) == pytest.approx(day_start_1)
    assert float(snap2["intraday_peak_portfolio_value"]) >= peak_day_1

    # Third run: price down from day peak -> intraday_peak remains, day_start stays.
    peak_day_2 = float(snap2["intraday_peak_portfolio_value"])
    last_close["v"] = 11.0
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap3 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert float(snap3["day_start_portfolio_value"]) == pytest.approx(day_start_1)
    assert float(snap3["intraday_peak_portfolio_value"]) == pytest.approx(peak_day_2)


def test_cash_only_snapshot_does_not_require_data_manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )

    # Ensure the snapshot path is usable even when UnifiedDataManager is not.
    import zinfra.persistence.unified_data_manager as udm

    def _raise() -> None:
        raise RuntimeError("udm unavailable")

    monkeypatch.setattr(udm, "get_unified_data_manager", _raise)

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert float(snap_last["cash"]) == pytest.approx(100000.0)


def test_snapshot_is_no_data_when_all_events_are_after_as_of_date(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_future",
            "event_time": "2025-01-10T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert account_config is None

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "no_effective_events_before_as_of_date" in (snap_last.get("reasons") or [])


def test_snapshot_skips_generation_before_account_epoch_reset(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2025-01-10",
                "initial_capital": 100000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)
    svc = AccountSnapshotService(
        ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir)),
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert account_config is None

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "skip_pre_reset_snapshot_generation" in (snap_last.get("reasons") or [])
    assert snap_last["evidence"]["account_epoch_reset_at"] == "2025-01-10"


def test_event_ledger_snapshot_starts_from_account_epoch_initial_capital(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2025-01-01",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)
    ledger.append_event(
        {
            "event_id": "old_fill_before_reset",
            "event_time": "2024-12-31T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "OLD",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
            },
        }
    )
    ledger.append_event(
        {
            "event_id": "buy_after_reset",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([12.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")

    assert isinstance(account_config, dict)
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["positions"]["AAA"]["shares"] == 100.0
    assert "OLD" not in snap_last["positions"]
    assert float(snap_last["cash"]) == pytest.approx(198999.88)
    assert float(snap_last["current_portfolio_value"]) == pytest.approx(200199.88)
    seed = snap_last["evidence"]["account_epoch_initial_capital_seed"]
    assert seed["initial_capital"] == 200000.0
    assert seed["reset_at"] == "2025-01-01"
    assert snap_last["seat_cash_by_id"]["stable"] == pytest.approx(48999.88)
    assert snap_last["seat_cash_by_id"]["explorer"] == pytest.approx(50000.0)
    assert snap_last["seat_deployable_cash_by_id"]["stable"] == pytest.approx(48999.88)
    seat_ledger = json.loads((base_dir / "seat_ledger_last.json").read_text(encoding="utf-8"))
    assert seat_ledger["seats"]["stable"]["cash"] == pytest.approx(48999.88)
    assert seat_ledger["seats"]["explorer"]["cash"] == pytest.approx(50000.0)
    assert "legacy_unassigned" not in seat_ledger["seats"]


def test_event_ledger_snapshot_replays_fills_by_event_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2025-01-01",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)
    ledger.append_event(
        {
            "event_id": "sell_appended_first",
            "event_time": "2025-01-03T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "sell",
                "quantity": 40.0,
                "price": 12.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )
    ledger.append_event(
        {
            "event_id": "buy_appended_second",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([12.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")

    assert isinstance(account_config, dict)
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["positions"]["AAA"]["shares"] == pytest.approx(60.0)
    assert float(snap_last["cash"]) == pytest.approx(199479.76)
    assert float(snap_last["current_portfolio_value"]) == pytest.approx(200199.76)


def test_event_ledger_snapshot_fails_closed_on_oversell_fill(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2025-01-01",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)
    snapshot_paths.snapshot_history_dir.mkdir(parents=True, exist_ok=True)
    prior_snapshot = {
        "as_of_date": "2025-01-02",
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "reasons": [],
        "cash": 198999.88,
        "positions": {"AAA": {"shares": 100.0, "cost_price": 10.0}},
        "current_portfolio_value": 200199.88,
        "peak_portfolio_value": 200199.88,
        "day_start_portfolio_value": 200199.88,
        "intraday_peak_portfolio_value": 200199.88,
        "evidence": {"source": "test_prior_snapshot"},
        "seat_cash_by_id": {"stable": 45000.0, "trend": 45000.0, "opportunistic": 45000.0, "explorer": 45000.0},
    }
    snapshot_paths.snapshot_last_path.write_text(json.dumps(prior_snapshot), encoding="utf-8")
    snapshot_paths.snapshot_history_path(as_of_date="2025-01-02").write_text(
        json.dumps(prior_snapshot),
        encoding="utf-8",
    )
    ledger.append_event(
        {
            "event_id": "buy_100",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
            },
        }
    )
    ledger.append_event(
        {
            "event_id": "sell_150",
            "event_time": "2025-01-03T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "sell",
                "quantity": 150.0,
                "price": 12.0,
                "fees_total": 0.12,
            },
        }
    )

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")

    assert account_config is None
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "oversell_fill" in snap_last["reasons"]
    oversell_events = snap_last["evidence"]["oversell_events"]
    assert oversell_events[0]["event_id"] == "sell_150"
    assert oversell_events[0]["held_quantity_before"] == pytest.approx(100.0)


def test_build_account_config_from_manual_ledger_preserves_fill_owner_seat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "e_fill_buy_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
                "policy_scope": "seat",
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )

    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    seat_summary_raw = account_config.get("seat_ownership_summary")
    seat_summary = seat_summary_raw if isinstance(seat_summary_raw, dict) else {}
    assert seat_summary.get("owned_symbols") == ["AAA"]
    assert seat_summary.get("legacy_unassigned_symbols") == []

    snap_last_raw = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    snap_last = snap_last_raw if isinstance(snap_last_raw, dict) else {}
    positions_raw = snap_last.get("positions")
    positions = positions_raw if isinstance(positions_raw, dict) else {}
    aaa_raw = positions.get("AAA")
    aaa = aaa_raw if isinstance(aaa_raw, dict) else {}
    holdings_raw = aaa.get("seat_holdings")
    holdings = holdings_raw if isinstance(holdings_raw, list) else []
    assert len(holdings) == 1
    assert str(holdings[0].get("owner_trader") or "") == "stable"
    assert str(holdings[0].get("seat_id") or "") == "stable"
    assert float(holdings[0].get("sellable_shares") or 0.0) == 100.0
    assert float(holdings[0].get("locked_shares_today") or 0.0) == 0.0


def test_non_seed_paper_trading_snapshot_does_not_build_formal_account_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    paper_path = runtime_dir / "paper_trading_last.json"
    paper_path.parent.mkdir(parents=True, exist_ok=True)
    paper_path.write_text(
        json.dumps(
            {
                "run_id": "paper_run_1",
                "status": "ok",
                "window_end": "2025-01-03",
                "result": {
                    "portfolio_history": [
                        {
                            "date": "2025-01-03",
                            "cash": 98999.88,
                            "portfolio_value": 99999.88,
                            "positions": {"AAA": 100.0},
                        }
                    ]
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    ledger_paths = AccountLedgerPaths(base_dir=accounting_dir)
    ingest = _append_paper_trade_fills_to_account_ledger(
        trade_history=[
            {
                "asset_id": "AAA",
                "executed_quantity": 100.0,
                "executed_price": 10.0,
                "execution_time": "2025-01-02T09:30:00",
                "fees": 0.12,
                "action": "buy",
            }
        ],
        owner_snapshots_by_date={
            "2025-01-02": {
                "AAA": {
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            }
        },
        trader_type="default",
        epoch={"epoch_id": "epoch_paper_1"},
        ledger_paths=ledger_paths,
    )
    assert ingest["appended"] == 1

    svc = AccountSnapshotService(
        ledger_paths=ledger_paths,
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")

    assert account_config is None
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "missing_local_prices" in (snap_last.get("reasons") or [])


def test_paper_trading_snapshot_requires_exact_as_of_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "paper_run_1",
                "status": "ok",
                "window_end": "2025-01-03",
                "result": {
                    "portfolio_history": [
                        {
                            "date": "2025-01-03",
                            "cash": 98999.88,
                            "portfolio_value": 99999.88,
                            "positions": {"AAA": 100.0},
                        }
                    ]
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot_paths = AccountSnapshotPaths(base_dir=accounting_dir)
    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-04")

    assert account_config is None
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["as_of_date"] == "2025-01-04"
    assert snap_last["status"] == "no_data"
    assert "ledger_empty" in snap_last["reasons"]
    assert snap_last["cash"] == 0.0
    assert snap_last["positions"] == {}


def test_build_account_config_from_epoch_initial_account_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-04-17",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "trading_reset_demo_initial_account",
                "status": "ok",
                "purpose": "formal_account_epoch_initial_state",
                "reasons": [],
                "window_end": "2026-04-17",
                "result": {
                    "replay_available": False,
                    "account_source": "account_epoch_initial_state",
                    "portfolio_history": [
                        {
                            "date": "2026-04-17",
                            "cash": 200000.0,
                            "portfolio_value": 200000.0,
                            "positions": {},
                        }
                    ],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2026-04-17")

    assert isinstance(account_config, dict)
    assert account_config["cash"] == 200000.0
    assert account_config["available_cash"] == 200000.0
    assert account_config["positions"] == {}
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["evidence"]["paper_trading_status"] == "ok"
    assert snap_last["seat_cash_by_id"] == {
        "stable": 50000.0,
        "trend": 50000.0,
        "opportunistic": 50000.0,
        "explorer": 50000.0,
    }
    seat_seed = snap_last["evidence"]["formal_seat_cash_seed"]
    assert seat_seed["source"] == "account_epoch_reset_initial_capital"
    assert seat_seed["unassigned_cash"] == 0.0

    seat_ledger = json.loads((accounting_dir / "seat_ledger_last.json").read_text(encoding="utf-8"))
    seats = seat_ledger.get("seats") or {}
    assert float((seats.get("stable") or {}).get("deployable_cash") or 0.0) == 50000.0
    assert float((seats.get("trend") or {}).get("deployable_cash") or 0.0) == 50000.0
    assert float((seats.get("opportunistic") or {}).get("deployable_cash") or 0.0) == 50000.0
    assert float((seats.get("explorer") or {}).get("deployable_cash") or 0.0) == 50000.0
    assert "legacy_unassigned" not in seats


def test_epoch_cold_start_seed_expires_after_reset_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-04-17",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "trading_reset_demo_initial_account",
                "status": "ok",
                "purpose": "formal_account_epoch_initial_state",
                "reasons": [],
                "window_end": "2026-04-17",
                "result": {
                    "replay_available": False,
                    "account_source": "account_epoch_initial_state",
                    "portfolio_history": [
                        {
                            "date": "2026-04-17",
                            "cash": 200000.0,
                            "portfolio_value": 200000.0,
                            "positions": {},
                        }
                    ],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2026-04-20")

    assert account_config is None
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "account_epoch_cold_start_seed_expired" in snap_last["reasons"]


def test_formal_seat_cash_is_carried_forward_for_empty_cash_only_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-04-17",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )

    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "trading_reset_demo_initial_account",
                "status": "ok",
                "purpose": "formal_account_epoch_initial_state",
                "reasons": [],
                "window_end": "2026-04-17",
                "result": {
                    "account_source": "account_epoch_initial_state",
                    "portfolio_history": [
                        {
                            "date": "2026-04-17",
                            "cash": 200000.0,
                            "portfolio_value": 200000.0,
                            "positions": {},
                        }
                    ],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    assert isinstance(svc.try_build_account_config(as_of_date="2026-04-17"), dict)

    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "paper_replay_real_day",
                "status": "ok",
                "reasons": [],
                "window_end": "2026-04-18",
                "result": {
                    "portfolio_history": [
                        {
                            "date": "2026-04-18",
                            "cash": 200000.0,
                            "portfolio_value": 200000.0,
                            "positions": {},
                        }
                    ],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    account_config = svc.try_build_account_config(as_of_date="2026-04-18")

    assert isinstance(account_config, dict)
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["seat_cash_by_id"] == {
        "stable": 50000.0,
        "trend": 50000.0,
        "opportunistic": 50000.0,
        "explorer": 50000.0,
    }
    evidence = snap_last.get("evidence") if isinstance(snap_last.get("evidence"), dict) else {}
    carry = (
        evidence.get("carry_forward_from_latest_cash_only_snapshot")
        or evidence.get("carry_forward_from_latest_account_snapshot")
    )
    assert isinstance(carry, dict)
    assert carry["source_as_of_date"] == "2026-04-17"
    carry_meta = evidence.get("formal_seat_cash_carry_forward")
    if isinstance(carry_meta, dict):
        assert carry_meta["mode"] == "empty_cash_only_snapshot_carry_forward_v1"
    seat_ledger = json.loads((accounting_dir / "seat_ledger_last.json").read_text(encoding="utf-8"))
    seats = seat_ledger.get("seats") or {}
    assert float((seats.get("explorer") or {}).get("deployable_cash") or 0.0) == 50000.0
    assert "legacy_unassigned" not in seats


def test_account_config_can_carry_forward_latest_cash_only_snapshot_without_new_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-04-17",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )

    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "run_id": "paper_replay_real_day",
                "status": "ok",
                "reasons": [],
                "window_end": "2026-04-18",
                "result": {
                    "portfolio_history": [
                        {
                            "date": "2026-04-18",
                            "cash": 200000.0,
                            "portfolio_value": 200000.0,
                            "positions": {},
                        }
                    ],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    seed_snapshot = {
        "as_of_date": "2026-04-18",
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "reasons": [],
        "cash": 200000.0,
        "positions": {},
        "current_portfolio_value": 200000.0,
        "peak_portfolio_value": 200000.0,
        "day_start_portfolio_value": 200000.0,
        "intraday_peak_portfolio_value": 200000.0,
        "seat_cash_by_id": {
            "stable": 45000.0,
            "trend": 45000.0,
            "opportunistic": 45000.0,
            "explorer": 45000.0,
        },
        "seat_deployable_cash_by_id": {
            "stable": 45000.0,
            "trend": 45000.0,
            "opportunistic": 45000.0,
            "explorer": 45000.0,
        },
        "evidence": {
            "source": "ssot(runtime_data/paper_trading_last.json)",
            "formal_seat_cash_carry_forward": {"mode": "empty_cash_only_snapshot_carry_forward_v1"},
        },
    }
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps(seed_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (accounting_dir / "account_snapshot_history").mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_snapshot_history" / "2026-04-18_account_snapshot.json").write_text(
        json.dumps(seed_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (accounting_dir / "seat_ledger_history").mkdir(parents=True, exist_ok=True)
    (accounting_dir / "seat_ledger_last.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-04-18",
                "status": "ok",
                "seats": {
                    "stable": {"cash": 45000.0, "reserved_cash": 0.0, "deployable_cash": 45000.0, "positions": {}},
                    "trend": {"cash": 45000.0, "reserved_cash": 0.0, "deployable_cash": 45000.0, "positions": {}},
                    "opportunistic": {"cash": 45000.0, "reserved_cash": 0.0, "deployable_cash": 45000.0, "positions": {}},
                    "explorer": {"cash": 45000.0, "reserved_cash": 0.0, "deployable_cash": 45000.0, "positions": {}},
                    "legacy_unassigned": {"cash": 20000.0, "reserved_cash": 0.0, "deployable_cash": 20000.0, "positions": {}},
                },
                "symbol_ownership": {},
                "summary": {"facts_only": True, "seat_count": 5, "owned_symbols": [], "shared_symbols": [], "legacy_unassigned_symbols": [], "owner_assignment_method": "snapshot_position_rows_v1"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    account_config = svc.try_build_account_config(as_of_date="2026-04-21")

    assert isinstance(account_config, dict)
    assert account_config["as_of_date"] == "2026-04-21"
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    evidence = snap_last["evidence"]
    carry = (
        evidence.get("carry_forward_from_latest_account_snapshot")
        or evidence.get("carry_forward_from_latest_cash_only_snapshot")
    )
    assert isinstance(carry, dict)
    assert carry["source_as_of_date"] == "2026-04-18"
    assert snap_last["positions"] == {}
    assert snap_last["seat_cash_by_id"]["explorer"] == 45000.0


def test_account_config_can_carry_forward_latest_non_empty_snapshot_without_new_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )

    latest_snapshot = {
        "as_of_date": "2026-04-18",
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "reasons": [],
        "cash": 32000.0,
        "positions": {
            "600000.SH": {
                "shares": 1000.0,
                "cost_price": 12.3,
                "seat_holdings": [
                    {
                        "owner_trader": "stable",
                        "shares_total": 1000.0,
                        "sellable_shares": 1000.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 12.3,
                    }
                ],
            }
        },
        "current_portfolio_value": 44500.0,
        "peak_portfolio_value": 50000.0,
        "day_start_portfolio_value": 44500.0,
        "intraday_peak_portfolio_value": 45000.0,
        "seat_cash_by_id": {
            "stable": 8000.0,
            "trend": 10000.0,
            "opportunistic": 7000.0,
            "explorer": 7000.0,
        },
        "seat_deployable_cash_by_id": {
            "stable": 8000.0,
            "trend": 10000.0,
            "opportunistic": 7000.0,
            "explorer": 7000.0,
        },
        "evidence": {
            "source": "ssot(runtime_data/paper_trading_last.json)",
        },
        "seat_ownership_summary": {
            "facts_only": True,
            "seat_count": 5,
            "owned_symbols": ["600000.SH"],
            "shared_symbols": [],
            "legacy_unassigned_symbols": [],
            "owner_assignment_method": "snapshot_position_rows_v1",
        },
    }
    (accounting_dir / "account_snapshot_history").mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_snapshot_history" / "2026-04-18_account_snapshot.json").write_text(
        json.dumps(latest_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps(latest_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    account_config = svc.try_build_account_config(as_of_date="2026-04-21")

    assert isinstance(account_config, dict)
    assert account_config["as_of_date"] == "2026-04-21"
    positions = _require_object(account_config["positions"])
    position = _require_object(positions["600000.SH"])
    assert position["shares"] == 1000.0
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    carry = snap_last["evidence"]["carry_forward_from_latest_account_snapshot"]
    assert carry["source_as_of_date"] == "2026-04-18"
    assert snap_last["positions"]["600000.SH"]["shares"] == 1000.0


def test_account_config_repairs_rebuild_that_loses_formal_seat_cash_from_latest_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-04-17",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=accounting_dir))
    ledger.append_event(
        {
            "event_id": "buy_after_reset",
            "event_time": "2026-04-18T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "600000.SH",
                "side": "buy",
                "quantity": 1000.0,
                "price": 12.3,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        }
    )

    latest_snapshot = {
        "as_of_date": "2026-04-18",
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "reasons": [],
        "cash": 32000.0,
        "positions": {
            "600000.SH": {
                "shares": 1000.0,
                "cost_price": 12.3,
                "seat_holdings": [
                    {
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "shares_total": 1000.0,
                        "sellable_shares": 1000.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 12.3,
                    }
                ],
            }
        },
        "current_portfolio_value": 44300.0,
        "peak_portfolio_value": 50000.0,
        "day_start_portfolio_value": 44300.0,
        "intraday_peak_portfolio_value": 45000.0,
        "seat_cash_by_id": {
            "stable": 8000.0,
            "trend": 10000.0,
            "opportunistic": 7000.0,
            "explorer": 7000.0,
        },
        "seat_deployable_cash_by_id": {
            "stable": 8000.0,
            "trend": 10000.0,
            "opportunistic": 7000.0,
            "explorer": 7000.0,
        },
        "evidence": {
            "source": "ssot(runtime_data/accounting/account_events.jsonl)",
            "account_epoch_initial_capital_seed": {"initial_capital": 200000.0, "reset_at": "2026-04-17"},
        },
        "seat_ownership_summary": {
            "facts_only": True,
            "seat_count": 5,
            "owned_symbols": ["600000.SH"],
            "shared_symbols": [],
            "legacy_unassigned_symbols": [],
            "owner_assignment_method": "snapshot_position_rows_v1",
        },
    }
    (accounting_dir / "account_snapshot_history").mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_snapshot_history" / "2026-04-18_account_snapshot.json").write_text(
        json.dumps(latest_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps(latest_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    monkeypatch.setattr(
        svc,
        "_resolve_epoch_seed_for_events",
        lambda *, as_of_day: (0.0, None, {}),
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([12.5], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    account_config = svc.try_build_account_config(as_of_date="2026-04-21")

    assert isinstance(account_config, dict)
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["as_of_date"] == "2026-04-21"
    assert snap_last["seat_cash_by_id"]["explorer"] == pytest.approx(7000.0)
    repair = snap_last["evidence"]["formal_seat_cash_repair"]
    assert repair["mode"] == "reuse_latest_snapshot_when_rebuild_loses_formal_seat_cash_v1"
    carry = snap_last["evidence"]["carry_forward_from_latest_account_snapshot"]
    assert carry["source_as_of_date"] == "2026-04-18"


def test_account_config_rebalances_negative_formal_seat_cash_when_total_cash_is_still_positive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-06-18",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (accounting_dir / "account_events.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "event_id": "stable-buy-1",
                        "event_time": "2026-06-24T09:30:00",
                        "type": "fill",
                        "payload": {
                            "symbol": "002463.SZ",
                            "side": "buy",
                            "quantity": 200.0,
                            "price": 138.5577,
                            "fees_total": 3.3254,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event_id": "stable-buy-2",
                        "event_time": "2026-06-24T09:30:00",
                        "type": "fill",
                        "payload": {
                            "symbol": "600549.SH",
                            "side": "buy",
                            "quantity": 400.0,
                            "price": 84.5469,
                            "fees_total": 4.0583,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event_id": "stable-buy-3",
                        "event_time": "2026-06-24T09:30:00",
                        "type": "fill",
                        "payload": {
                            "symbol": "603019.SH",
                            "side": "buy",
                            "quantity": 400.0,
                            "price": 86.7173,
                            "fees_total": 4.1624,
                            "owner_trader": "stable",
                            "seat_id": "stable",
                        },
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (start_date, end_date, with_indicators)
            price_map = {
                "002463.SZ": 139.0,
                "600549.SH": 84.0,
                "603019.SH": 87.0,
            }
            return pd.DataFrame({"close": pd.Series([price_map.get(symbol, 1.0)], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2026-06-24")

    assert isinstance(account_config, dict)
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    seat_cash_by_id = snap_last["seat_cash_by_id"]
    assert float(seat_cash_by_id["stable"]) == pytest.approx(0.0)
    assert all(float(seat_cash_by_id[seat_id]) >= -1e-9 for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    assert float(
        sum(
            float(seat_cash_by_id[seat_id])
            for seat_id in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        )
    ) == pytest.approx(float(snap_last["cash"]))
    rebalance = snap_last["evidence"]["formal_seat_cash_rebalanced"]
    assert rebalance["mode"] == "non_negative_formal_seat_cash_rebalance_v1"
    assert rebalance["negative_seat_ids"] == ["stable"]
    assert float(rebalance["deficit_total"]) == pytest.approx(46228.7661)


def test_pre_reset_snapshot_request_does_not_overwrite_newer_snapshot_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": "2026-06-18",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    latest_snapshot = {
        "as_of_date": "2026-06-26",
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "reasons": [],
        "cash": 172285.13,
        "positions": {},
        "current_portfolio_value": 172285.13,
        "peak_portfolio_value": 200000.0,
        "day_start_portfolio_value": 172285.13,
        "intraday_peak_portfolio_value": 172285.13,
        "seat_cash_by_id": {
            "stable": 17285.13,
            "trend": 45000.0,
            "opportunistic": 45000.0,
            "explorer": 45000.0,
        },
        "seat_deployable_cash_by_id": {
            "stable": 17285.13,
            "trend": 45000.0,
            "opportunistic": 45000.0,
            "explorer": 45000.0,
        },
        "evidence": {
            "source": "ssot(runtime_data/accounting/account_events.jsonl)",
            "account_epoch_initial_capital_seed": {"initial_capital": 200000.0, "reset_at": "2026-06-18"},
        },
    }
    (accounting_dir / "account_snapshot_last.json").write_text(
        json.dumps(latest_snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )

    account_config = svc.try_build_account_config(as_of_date="2026-06-08")

    assert account_config is None
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["as_of_date"] == "2026-06-26"
    old_history = json.loads(
        (accounting_dir / "account_snapshot_history" / "2026-06-08_account_snapshot.json").read_text(encoding="utf-8")
    )
    assert old_history["status"] == "no_data"
    assert "skip_pre_reset_snapshot_generation" in (old_history.get("reasons") or [])
