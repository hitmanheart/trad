from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
    _aggregate_positions_from_seats,
    _apply_fill_to_seat_cash,
    _build_seat_holdings_from_events,
    _build_unified_seats,
    _events_in_time_order,
    _events_sha256,
)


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
@settings(suppress_health_check=[HealthCheck.too_slow])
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


def test_seat_holdings_reject_same_day_sell_even_when_total_shares_are_sufficient() -> None:
    events = [
        {
            "event_id": "same-day-buy",
            "event_time": "2026-01-03T10:00:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        },
        {
            "event_id": "same-day-sell",
            "event_time": "2026-01-03T14:00:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "sell",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.0,
                "owner_trader": "stable",
                "seat_id": "stable",
            },
        },
    ]

    with pytest.raises(ValueError, match="seat_t1_oversell_fill:000001.SZ:stable"):
        _build_seat_holdings_from_events(events=events, as_of_date=date(2026, 1, 3))


def test_unified_seats_are_canonical_source_for_total_positions_and_ordering() -> None:
    holdings = {
        "BBB.SZ": [
            {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 20.0,
                "purchase_lots": [{"buy_date": "2026-01-02", "quantity": 100.0, "cost_price": 20.0}],
            }
        ],
        "AAA.SZ": [
            {
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 200.0,
                "sellable_shares": 0.0,
                "locked_shares_today": 200.0,
                "avg_cost": 10.0,
                "purchase_lots": [{"buy_date": "2026-01-03", "quantity": 200.0, "cost_price": 10.0}],
            }
        ],
    }

    seats = _build_unified_seats(
        seat_cash_by_id={"stable": 47_998.0, "trend": 50_000.0},
        holdings_by_symbol=holdings,
        prices={"AAA.SZ": 11.0, "BBB.SZ": 21.0},
    )
    stable = _require_object(seats["stable"])
    stable_positions = _require_object(stable["positions"])
    assert list(stable_positions) == ["BBB.SZ", "AAA.SZ"]

    totals = _aggregate_positions_from_seats(seats)
    assert totals["AAA.SZ"]["shares"] == 200.0
    assert totals["AAA.SZ"]["sellable_shares"] == 0.0
    assert totals["AAA.SZ"]["market_value"] == 2200.0
    assert totals["BBB.SZ"]["shares"] == 100.0


@given(
    starting_cash=st.integers(min_value=0, max_value=200_000),
    quantity=st.integers(min_value=1, max_value=2_000),
    price_cents=st.integers(min_value=100, max_value=20_000),
    buy_fee_cents=st.integers(min_value=0, max_value=10_000),
    sell_fee_cents=st.integers(min_value=0, max_value=10_000),
)
@settings(suppress_health_check=[HealthCheck.too_slow])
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
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    assert account_config["timezone"] == "Asia/Shanghai"
    assert account_config["positions_schema_version"] == "account_positions_v1"
    assert account_config["account_snapshot"]["account_valuation_semantics"] == (
        "local_close_as_of_date_inclusive_v1"
    )
    positions = _require_object(account_config["positions"])
    aaa_position = _require_object(positions["AAA"])
    assert aaa_position["shares"] == 100.0
    risk_inputs = _require_object(account_config["risk_inputs"])
    assert _require_number(risk_inputs["current_portfolio_value"]) > 0.0
    assert "seat_ledger" not in account_config
    assert "intraday_peak_portfolio_value" not in risk_inputs
    assert "day_start_portfolio_value" not in risk_inputs

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["positions"]["AAA"]["shares"] == 100.0
    assert float(snap_last["current_portfolio_value"]) > 0.0
    assert "intraday_peak_portfolio_value" not in snap_last
    assert "day_start_portfolio_value" not in snap_last
    seats = snap_last["seats"]
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        assert trader_type in seats
    assert seats["stable"]["positions"]["AAA"]["shares_total"] == 100.0
    assert "legacy_unassigned" not in seats


def test_historical_snapshot_valuation_excludes_next_day_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adding future local bars must not change the target day's account value."""
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    paths = AccountSnapshotPaths(base_dir=base_dir)
    ledger.append_event({
        "event_id": "deposit", "event_time": "2026-08-24T09:00:00",
        "type": "deposit", "payload": {"amount": 10000.0},
    })
    ledger.append_event({
        "event_id": "buy", "event_time": "2026-08-25T09:30:00",
        "type": "fill", "payload": {
            "symbol": "002050.SZ", "side": "buy", "quantity": 100.0,
            "price": 35.48, "fees_total": 0.4258,
            "owner_trader": "stable", "seat_id": "stable",
        },
    })
    bars = pd.DataFrame({
        "date": pd.to_datetime(["2026-08-24", "2026-08-25"]),
        "close": [35.71, 35.95],
    })
    requested_end_dates: list[str] = []

    class _InclusiveLocalDM:
        def get_stock_data(
            self, symbol: str, start_date: str, end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            requested_end_dates.append(end_date)
            return bars.loc[
                (bars["date"] >= pd.Timestamp(start_date))
                & (bars["date"] <= pd.Timestamp(end_date))
            ].set_index("date")

    import zinfra.persistence.unified_data_manager as udm

    def _unexpected_remote_manager() -> object:
        raise AssertionError("account snapshot must not use the default remote-capable manager")

    monkeypatch.setattr(udm, "get_unified_data_manager", _unexpected_remote_manager)
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _InclusiveLocalDM())
    svc = AccountSnapshotService(ledger=ledger, snapshot_paths=paths)
    first = svc._try_build_snapshot(as_of_date="2026-08-25")
    bars = pd.concat([
        bars, pd.DataFrame({"date": pd.to_datetime(["2026-08-26"]), "close": [36.14]}),
    ], ignore_index=True)
    second = svc._try_build_snapshot(as_of_date="2026-08-25")

    assert first["status"] == second["status"] == "ok"
    assert _require_object(second["evidence"])["prices_used"] == {"002050.SZ": 35.95}
    assert first["current_portfolio_value"] == second["current_portfolio_value"]
    assert first["cash"] == second["cash"]
    assert first["positions"] == second["positions"]
    assert requested_end_dates == ["2026-08-25", "2026-08-25"]
    assert not paths.snapshot_last_path.exists()


@pytest.mark.parametrize("prices", [{"AAA": 10.2}, {}, {"OTHER": 10.2}, {"AAA": float("nan")}, {"AAA": float("inf")}, {"AAA": 0.0}, {"AAA": -1.0}, {"AAA": True}])
def test_explicit_valuation_prices_never_fall_back_to_live(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prices: dict[str, float],
) -> None:
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=tmp_path))
    paths = AccountSnapshotPaths(base_dir=tmp_path)
    ledger.append_event({"event_id": "deposit", "event_time": "2026-01-05T09:00:00",
        "type": "deposit", "payload": {"amount": 10000.0}})
    ledger.append_event({"event_id": "buy", "event_time": "2026-01-06T09:30:00",
        "type": "fill", "payload": {"symbol": "AAA", "side": "buy", "quantity": 100.0,
            "price": 10.0, "fees_total": 1.0, "owner_trader": "stable", "seat_id": "stable"}})

    def forbidden_live_read() -> object:
        raise AssertionError("explicit prices must never fall back to live")

    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", forbidden_live_read)
    service = AccountSnapshotService(ledger=ledger, snapshot_paths=paths)
    before = (tmp_path / "account_events.jsonl").read_bytes()
    config = service.try_build_account_config(as_of_date="2026-01-06", valuation_prices_by_symbol=prices)
    if prices == {"AAA": 10.2}:
        assert config is not None
        persisted = json.loads(paths.snapshot_history_path(as_of_date="2026-01-06").read_text(encoding="utf-8"))
        assert persisted["evidence"]["prices_used"] == prices
        assert persisted["current_portfolio_value"] == pytest.approx(10019.0)
        assert service.try_build_account_config(as_of_date="2026-01-06", valuation_prices_by_symbol=prices) == config
    else:
        assert config is None
        assert not paths.snapshot_last_path.exists()
        assert not paths.snapshot_history_path(as_of_date="2026-01-06").exists()
    assert (tmp_path / "account_events.jsonl").read_bytes() == before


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
            "payload": {
                "symbol": "AAA", "side": "buy", "quantity": 100.0, "price": 10.0,
                "owner_trader": "stable", "seat_id": "stable",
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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert account_config is None
    assert not snapshot_paths.snapshot_last_path.exists()
    assert not snapshot_paths.snapshot_history_path(as_of_date="2025-01-03").exists()


def test_daily_risk_baselines_use_prior_same_epoch_closes_without_intraday_peak(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )

    snapshot_paths.snapshot_history_dir.mkdir(parents=True, exist_ok=True)
    snapshot_paths.snapshot_history_path(as_of_date="2025-01-01").write_text(
        json.dumps({"status": "ok", "as_of_date": "2025-01-01", "epoch_id": "epoch-a", "current_portfolio_value": 300500.0}),
        encoding="utf-8",
    )
    snapshot_paths.snapshot_history_path(as_of_date="2025-01-02").write_text(
        json.dumps({"status": "ok", "as_of_date": "2025-01-02", "epoch_id": "epoch-a", "current_portfolio_value": 301000.0}),
        encoding="utf-8",
    )
    (base_dir / "account_epoch.json").write_text(
        json.dumps({"epoch_id": "epoch-a", "reset_at": "2025-01-01", "initial_capital": 100000.0}),
        encoding="utf-8",
    )

    last_close["v"] = 9.0
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    snap = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert float(snap["day_start_portfolio_value"]) == pytest.approx(301000.0)
    assert float(snap["peak_portfolio_value"]) == pytest.approx(301000.0)
    assert "intraday_peak_portfolio_value" not in snap
    risk_inputs = _require_object(account_config["risk_inputs"])
    assert float(risk_inputs["day_start_portfolio_value"]) == pytest.approx(301000.0)
    assert "intraday_peak_portfolio_value" not in risk_inputs


def test_daily_risk_baselines_ignore_other_epoch_and_future_snapshots(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    paths = AccountSnapshotPaths(base_dir=base_dir)
    paths.snapshot_history_dir.mkdir(parents=True, exist_ok=True)
    paths.snapshot_history_path(as_of_date="2025-01-02").write_text(
        json.dumps(
            {
                "status": "ok",
                "as_of_date": "2025-01-02",
                "epoch_id": "old-epoch",
                "current_portfolio_value": 999999.0,
            }
        ),
        encoding="utf-8",
    )
    paths.snapshot_history_path(as_of_date="2025-01-04").write_text(
        json.dumps(
            {
                "status": "ok",
                "as_of_date": "2025-01-04",
                "epoch_id": "epoch-a",
                "current_portfolio_value": 888888.0,
            }
        ),
        encoding="utf-8",
    )
    svc = AccountSnapshotService(snapshot_paths=paths, timezone="Asia/Shanghai")

    day_start, peak = svc._resolve_daily_risk_baselines(
        as_of_day=date(2025, 1, 3),
        current_value=100000.0,
        reset_day=date(2025, 1, 1),
        epoch_id="epoch-a",
        initial_capital=100000.0,
    )

    assert day_start is None
    assert peak == pytest.approx(100000.0)


def test_daily_risk_baseline_uses_epoch_capital_only_on_reset_day(tmp_path: Path) -> None:
    paths = AccountSnapshotPaths(base_dir=tmp_path / "accounting")
    svc = AccountSnapshotService(snapshot_paths=paths, timezone="Asia/Shanghai")

    reset_day_start, reset_peak = svc._resolve_daily_risk_baselines(
        as_of_day=date(2025, 1, 1),
        current_value=100000.0,
        reset_day=date(2025, 1, 1),
        epoch_id="epoch-a",
        initial_capital=100000.0,
    )
    later_day_start, later_peak = svc._resolve_daily_risk_baselines(
        as_of_day=date(2025, 1, 2),
        current_value=100000.0,
        reset_day=date(2025, 1, 1),
        epoch_id="epoch-a",
        initial_capital=100000.0,
    )

    assert reset_day_start == pytest.approx(100000.0)
    assert reset_peak == pytest.approx(100000.0)
    assert later_day_start is None
    assert later_peak == pytest.approx(100000.0)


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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", _raise)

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
    assert not snapshot_paths.snapshot_last_path.exists()
    assert not snapshot_paths.snapshot_history_path(as_of_date="2025-01-03").exists()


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
    assert not snapshot_paths.snapshot_last_path.exists()
    assert not snapshot_paths.snapshot_history_path(as_of_date="2025-01-03").exists()


def test_snapshot_ignores_pre_reset_events_and_rejects_wrong_epoch_official_event(
    tmp_path: Path,
) -> None:
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "epoch-current",
                "reset_at": "2026-08-12",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=accounting_dir))
    ledger.append_event(
        {
            "event_id": "old-deposit",
            "event_time": "2026-08-11T10:00:00+08:00",
            "type": "deposit",
            "payload": {"amount": 1000.0},
        }
    )
    service = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
    )

    clean = service._try_build_snapshot(as_of_date="2026-08-12")
    assert clean["status"] == "ok"
    assert clean["cash"] == pytest.approx(200000.0)
    assert clean["source_event_count"] == 0

    ledger.append_event(
        {
            "event_id": "wrong-epoch-receipt",
            "event_time": "2026-08-12T09:30:00+08:00",
            "type": "execution_receipt",
            "payload": {
                "source_scope": "official_team_plan",
                "source_epoch_id": "epoch-old",
                "source_plan_date": "2026-08-11",
                "source_execution_date": "2026-08-12",
                "source_plan_path": "reports/trader_plans/2026-08-11/trading_plan_final.json",
                "source_plan_sha256": "hash",
                "execution_semantics": "named_seat_t1_open_v1",
                "order_count": 0,
                "fill_count": 0,
                "rejected_count": 0,
            },
        }
    )

    failed = service._try_build_snapshot(as_of_date="2026-08-12")
    assert failed["status"] == "error"
    assert "official_event_epoch_mismatch" in failed["reasons"]


def test_snapshot_materialization_recovers_when_history_write_succeeds_but_latest_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.accounting.account_snapshot_service as snapshot_module

    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "epoch-current",
                "reset_at": "2026-08-12",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    ledger.append_event(
        {
            "event_id": "cash-event",
            "event_time": "2026-08-12T10:00:00+08:00",
            "type": "deposit",
            "payload": {"amount": 1000.0},
        }
    )
    paths = AccountSnapshotPaths(base_dir=base_dir)
    service = AccountSnapshotService(ledger=ledger, snapshot_paths=paths)
    real_write = snapshot_module._write_json_atomic
    writes = 0

    def _fail_second_write(path: Path, payload: object) -> None:
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("simulated latest write interruption")
        real_write(path, payload)

    monkeypatch.setattr(snapshot_module, "_write_json_atomic", _fail_second_write)
    with pytest.raises(OSError, match="simulated latest write interruption"):
        service.try_build_account_config(as_of_date="2026-08-12")

    history_path = paths.snapshot_history_path(as_of_date="2026-08-12")
    assert history_path.exists()
    assert not paths.snapshot_last_path.exists()
    assert len(ledger.load_events()) == 1

    monkeypatch.setattr(snapshot_module, "_write_json_atomic", real_write)
    account_config = service.try_build_account_config(as_of_date="2026-08-12")
    assert isinstance(account_config, dict)
    history = json.loads(history_path.read_text(encoding="utf-8"))
    latest = json.loads(paths.snapshot_last_path.read_text(encoding="utf-8"))
    for key in ("epoch_id", "source_event_count", "source_events_sha256"):
        assert latest[key] == history[key]
    assert len(ledger.load_events()) == 1


def test_required_snapshot_provenance_rejects_missing_current_epoch(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "accounting"
    accounting_dir.mkdir(parents=True)
    service = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    snapshot = {
        "status": "ok",
        "as_of_date": "2026-08-12",
        "epoch_id": "deleted-epoch",
        "source_event_count": 0,
        "source_events_sha256": _events_sha256([]),
    }

    assert (
        service.validate_snapshot_provenance(
            snapshot=snapshot,
            as_of_date="2026-08-12",
            require_provenance=True,
        )
        == "account_epoch_missing_or_invalid"
    )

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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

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
    assert float(snap_last["cash"]) == pytest.approx(198999.88)
    assert float(snap_last["current_portfolio_value"]) == pytest.approx(200199.88)
    seed = snap_last["evidence"]["account_epoch_initial_capital_seed"]
    assert seed["initial_capital"] == 200000.0
    assert seed["reset_at"] == "2025-01-01"
    assert snap_last["seat_cash_by_id"]["stable"] == pytest.approx(48999.88)
    assert snap_last["seat_cash_by_id"]["explorer"] == pytest.approx(50000.0)
    assert snap_last["seat_deployable_cash_by_id"]["stable"] == pytest.approx(48999.88)
    unified_seats = _require_object(snap_last["seats"])
    assert set(unified_seats) == set(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    assert sum(float(_require_object(row)["cash"]) for row in unified_seats.values()) == pytest.approx(
        snap_last["cash"]
    )
    stable_positions = _require_object(_require_object(unified_seats["stable"])["positions"])
    assert stable_positions["AAA"]["shares_total"] == pytest.approx(
        snap_last["positions"]["AAA"]["shares"]
    )
    assert snap_last["seat_position_ordering_semantics"] == "earliest_open_lot_date_then_symbol_v1"
    assert unified_seats["stable"]["cash"] == pytest.approx(48999.88)
    assert unified_seats["explorer"]["cash"] == pytest.approx(50000.0)
    assert "legacy_unassigned" not in unified_seats


def test_deposit_and_withdraw_preserve_four_seat_cash_conservation(tmp_path: Path) -> None:
    base_dir = tmp_path / "accounting"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_cash_events",
                "reset_at": "2025-01-01",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    ledger.append_event(
        {
            "event_id": "deposit_400",
            "event_time": "2025-01-02T09:00:00",
            "type": "deposit",
            "payload": {"amount": 400.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "withdraw_200",
            "event_time": "2025-01-03T09:00:00",
            "type": "withdraw",
            "payload": {"amount": 200.0},
        }
    )

    account_config = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=base_dir),
        timezone="Asia/Shanghai",
    ).try_build_account_config(as_of_date="2025-01-03")

    assert isinstance(account_config, dict)
    seats = _require_object(account_config["seats"])
    cash_by_seat = [float(_require_object(row)["cash"]) for row in seats.values()]
    assert cash_by_seat == pytest.approx([50050.0] * 4)
    assert float(account_config["cash"]) == pytest.approx(200200.0)
    assert sum(cash_by_seat) == pytest.approx(float(account_config["cash"]))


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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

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
                "owner_trader": "stable",
                "seat_id": "stable",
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
                "owner_trader": "stable",
                "seat_id": "stable",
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
    assert snap_last == prior_snapshot
    assert not snapshot_paths.snapshot_history_path(as_of_date="2025-01-03").exists()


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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )

    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    account_seats = _require_object(account_config["seats"])
    stable_positions = _require_object(_require_object(account_seats["stable"])["positions"])
    assert list(stable_positions) == ["AAA"]
    assert "legacy_unassigned" not in account_seats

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


def _write_epoch(accounting_dir: Path, *, reset_at: str = "2026-04-17") -> None:
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_demo",
                "reset_at": reset_at,
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def test_snapshot_provenance_uses_injected_account_root(tmp_path: Path) -> None:
    accounting_dir = tmp_path / "research" / "accounts" / "A"
    _write_epoch(accounting_dir)
    service = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )

    account_config = service.try_build_account_config(as_of_date="2026-04-17")

    assert isinstance(account_config, dict)
    snapshot = json.loads(
        (accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8")
    )
    evidence = _require_object(snapshot["evidence"])
    expected_root = accounting_dir.as_posix()
    assert evidence["source"] == f"ssot({expected_root}/account_events.jsonl)"
    assert _require_object(evidence["account_epoch_initial_capital_seed"])["source"] == (
        f"ssot({expected_root}/account_epoch.json)"
    )
    assert _require_object(evidence["formal_seat_cash_from_events"])["source"] == (
        f"ssot({expected_root}/account_events.jsonl)"
    )
    assert account_config["source"] == f"ssot({expected_root})"


def test_paper_trading_is_ignored_without_account_epoch(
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
    AccountLedger(paths=ledger_paths).append_event(
        {
            "event_id": "formal-fill-1",
            "event_time": "2025-01-02T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "owner_trader": "stable",
                "seat_id": "stable",
                    "source_scope": "official_team_plan",
                    "source_epoch_id": "epoch_paper_1",
                    "source_plan_date": "2025-01-01",
                    "source_execution_date": "2025-01-02",
                    "source_plan_path": "reports/trader_plans/2025-01-01/trading_plan_final.json",
                    "source_plan_sha256": "paper-isolation-fixture-hash",
                },
        }
    )

    svc = AccountSnapshotService(
        ledger_paths=ledger_paths,
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")

    assert account_config is None
    assert not (accounting_dir / "account_snapshot_last.json").exists()
    assert not (accounting_dir / "account_snapshot_history" / "2025-01-03_account_snapshot.json").exists()


def test_paper_trading_alone_never_creates_formal_snapshot(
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
    assert not snapshot_paths.snapshot_last_path.exists()
    assert not snapshot_paths.snapshot_history_path(as_of_date="2025-01-04").exists()


def test_build_account_config_from_epoch_initial_account_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_epoch(accounting_dir)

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
    epoch_seed = snap_last["evidence"]["account_epoch_initial_capital_seed"]
    assert epoch_seed == {
        "source": "ssot(runtime_data/accounting/account_epoch.json)",
        "epoch_id": "trading_reset_demo",
        "reset_at": "2026-04-17",
        "initial_capital": 200000.0,
    }
    assert snap_last["seat_cash_by_id"] == {
        "stable": 50000.0,
        "trend": 50000.0,
        "opportunistic": 50000.0,
        "explorer": 50000.0,
    }
    seats = _require_object(snap_last["seats"])
    assert set(seats) == set(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    assert all(float(_require_object(seat)["cash"]) == 50000.0 for seat in seats.values())
    assert all(_require_object(_require_object(seat)["positions"]) == {} for seat in seats.values())


def test_epoch_without_events_replays_deterministically_on_later_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    accounting_dir = tmp_path / "runtime_data" / "accounting"
    _write_epoch(accounting_dir)

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    reset_config = svc.try_build_account_config(as_of_date="2026-04-17")
    account_config = svc.try_build_account_config(as_of_date="2026-04-20")

    assert isinstance(reset_config, dict)
    assert isinstance(account_config, dict)
    assert account_config["cash"] == reset_config["cash"] == 200000.0
    assert account_config["positions"] == reset_config["positions"] == {}
    snap_last = json.loads((accounting_dir / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert snap_last["as_of_date"] == "2026-04-20"
    assert snap_last["status"] == "ok"
    assert snap_last["seat_cash_by_id"] == {
        "stable": 50000.0,
        "trend": 50000.0,
        "opportunistic": 50000.0,
        "explorer": 50000.0,
    }


def test_account_config_fails_closed_when_formal_seat_cash_is_negative(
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

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger_paths=AccountLedgerPaths(base_dir=accounting_dir),
        snapshot_paths=AccountSnapshotPaths(base_dir=accounting_dir),
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2026-06-24")

    assert account_config is None
    assert not (accounting_dir / "account_snapshot_last.json").exists()
    assert not (
        accounting_dir / "account_snapshot_history" / "2026-06-24_account_snapshot.json"
    ).exists()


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
    assert snap_last == latest_snapshot
    assert not (
        accounting_dir / "account_snapshot_history" / "2026-06-08_account_snapshot.json"
    ).exists()
