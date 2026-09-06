"""
文件路径：tests/unit/zservices/preflight/test_ai_stock_watch_service.py
文件名：test_ai_stock_watch_service.py
文件职责：验证 research-only 关注股概率、价格线、点时性和账户互斥契约。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from zservices.preflight.ai_stock_watch_service import (
    build_ai_stock_watch_report,
    resolve_ai_stock_watch_root,
    resolve_latest_ai_stock_watch_date,
    run_ai_stock_watch_maintenance,
    run_latest_ai_stock_watch_maintenance,
)

SYMBOL = "600036.SH"


def _write_fixture(root: Path, *, row_count: int = 220, held: bool = False) -> str:
    dates = pd.bdate_range("2025-01-02", periods=row_count)
    date_text = dates.strftime("%Y-%m-%d")
    calendar = root / "trad_data" / "unified" / "trading_calendar.csv"
    calendar.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {"cal_date": dates.strftime("%Y%m%d"), "is_open": np.ones(row_count, dtype=int)}
    ).to_csv(calendar, index=False)

    x = np.arange(row_count, dtype=float)
    close = 20.0 + 0.025 * x + 1.4 * np.sin(x / 8.0) + 0.3 * np.sin(x / 2.5)
    open_price = close * (1.0 + 0.002 * np.sin(x / 3.0))
    daily = pd.DataFrame(
        {
            "trade_date": date_text,
            "symbol": SYMBOL,
            "open": open_price,
            "high": np.maximum(open_price, close) * 1.012,
            "low": np.minimum(open_price, close) * 0.988,
            "close": close,
            "pct_chg": pd.Series(close).pct_change().fillna(0.0) * 100.0,
            "volume": 1_000_000.0 + x * 100.0,
            "amount": (1_000_000.0 + x * 100.0) * close,
        }
    )
    stock_path = (
        root
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "symbol"
        / f"{SYMBOL}_stock_daily.csv"
    )
    stock_path.parent.mkdir(parents=True, exist_ok=True)
    daily.to_csv(stock_path, index=False)

    as_of_date = str(date_text[-1])
    daily_snapshot = (
        root
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "daily"
        / f"{as_of_date.replace('-', '')}_stock_daily.csv"
    )
    daily_snapshot.parent.mkdir(parents=True, exist_ok=True)
    daily.tail(1).to_csv(daily_snapshot, index=False)
    account_path = (
        root
        / "ai_trading"
        / "runtime"
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / f"{as_of_date}_account_snapshot.json"
    )
    account_path.parent.mkdir(parents=True, exist_ok=True)
    positions = {SYMBOL: {"shares": 100.0}} if held else {}
    account_path.write_text(
        json.dumps({"as_of_date": as_of_date, "positions": positions}),
        encoding="utf-8",
    )
    return as_of_date


def _build(root: Path, as_of_date: str, **kwargs: object) -> dict[str, object]:
    return build_ai_stock_watch_report(
        project_root=root,
        symbols=[SYMBOL],
        as_of_date=as_of_date,
        min_samples=10,
        commission=0.00012,
        slippage=0.0002,
        **kwargs,
    )


def test_report_exposes_all_horizons_probabilities_risk_and_price_lines(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)

    report = _build(tmp_path, as_of_date)

    assert report["status"] == "ready"
    item = report["items"][0]
    probabilities = item["historical_probabilities"]
    assert probabilities["point_in_time"] is True
    assert probabilities["alpha_evidence"] is False
    assert set(probabilities["horizons"]) == {"H1", "H5", "H10", "H20"}
    for horizon in probabilities["horizons"].values():
        assert horizon["status"] == "ready"
        assert horizon["fallback_level"] in {
            "full_state",
            "trend_location",
            "trend_only",
            "all_history",
        }
        directions = horizon["direction"]
        assert sum(row["probability_pct"] for row in directions.values()) == pytest.approx(
            100.0, abs=0.2
        )
        assert all(len(row["wilson_95_pct"]) == 2 for row in directions.values())
        for key in ("fee_after_return", "mfe", "mae", "max_drawdown"):
            assert set(horizon[key]) == {"mean", "median", "p10", "p90"}
    zones = item["price_zones"]
    assert zones["automatic_buy"] is False
    assert len(zones["observation_zone"]) == 2
    assert len(zones["trial_zone"]) == 2
    assert isinstance(zones["confirmation_line"], float)
    assert isinstance(zones["cancellation_line"], float)


def test_future_rows_do_not_change_historical_report(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)
    before = _build(tmp_path, as_of_date)
    stock_path = (
        tmp_path
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "symbol"
        / f"{SYMBOL}_stock_daily.csv"
    )
    frame = pd.read_csv(stock_path)
    future = frame.tail(3).copy()
    future["trade_date"] = ["2027-01-04", "2027-01-05", "2027-01-06"]
    with stock_path.open("a", encoding="utf-8", newline="") as stream:
        future.to_csv(stream, index=False, header=False)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    extra_calendar = pd.DataFrame(
        {"cal_date": ["20270104", "20270105", "20270106"], "is_open": [1, 1, 1]}
    )
    with calendar_path.open("a", encoding="utf-8", newline="") as stream:
        extra_calendar.to_csv(stream, index=False, header=False)

    after = _build(tmp_path, as_of_date)

    assert after == before


def test_held_symbol_is_excluded_from_watchlist(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path, held=True)

    report = _build(tmp_path, as_of_date)

    assert report["watch_symbols"] == []
    assert report["excluded_held_symbols"] == [SYMBOL]
    assert report["items"] == []


def test_verified_adverse_event_invalidates_price_zones(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)
    event_states = {
        SYMBOL: {
            "invalidated": True,
            "reason": "formal_reduction_announcement",
            "evidence_time": f"{as_of_date}T18:00:00+08:00",
            "source_url": "https://example.com/announcement",
        }
    }

    report = _build(tmp_path, as_of_date, event_states=event_states)

    zones = report["items"][0]["price_zones"]
    assert zones["zones_valid"] is False
    assert zones["current_state"] == "cancelled_by_event"
    assert zones["automatic_buy"] is False


def test_short_history_reports_each_horizon_as_insufficient(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path, row_count=61)

    report = _build(tmp_path, as_of_date)

    item = report["items"][0]
    horizons = item["historical_probabilities"]["horizons"]
    assert set(horizons) == {"H1", "H5", "H10", "H20"}
    assert all(row["status"] == "insufficient_evidence" for row in horizons.values())
    assert item["automatic_buy"] is False


def test_wrong_trading_day_and_account_date_fail_closed(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)
    with pytest.raises(ValueError, match="as_of_not_open_day"):
        _build(tmp_path, "2024-01-01")

    account = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / f"{as_of_date}_account_snapshot.json"
    )
    account.write_text(json.dumps({"as_of_date": "2024-01-01", "positions": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="account_date_mismatch"):
        _build(tmp_path, as_of_date)


def test_maintenance_persists_sources_detects_exit_and_is_idempotent(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)
    calendar = pd.read_csv(tmp_path / "trad_data" / "unified" / "trading_calendar.csv", dtype=str)
    previous_date_raw = str(calendar.iloc[-2]["cal_date"])
    previous_date = f"{previous_date_raw[:4]}-{previous_date_raw[4:6]}-{previous_date_raw[6:8]}"
    previous_account = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / f"{previous_date}_account_snapshot.json"
    )
    previous_account.write_text(
        json.dumps({"as_of_date": previous_date, "positions": {SYMBOL: {"shares": 100.0}}}),
        encoding="utf-8",
    )
    additions = [
        {"symbol": SYMBOL, "source": "manual"},
        {"symbol": SYMBOL, "source": "ai_discovery"},
    ]

    first = run_ai_stock_watch_maintenance(
        project_root=tmp_path,
        as_of_date=as_of_date,
        additions=additions,
        min_samples=10,
    )
    second = run_ai_stock_watch_maintenance(
        project_root=tmp_path,
        as_of_date=as_of_date,
        additions=additions,
        min_samples=10,
    )

    assert second == first
    assert first["status"] == "completed"
    assert first["newly_exited_symbols"] == [SYMBOL]
    store_path = tmp_path / "ai_trading" / "runtime" / "watchlist" / "watchlist.json"
    store = json.loads(store_path.read_text(encoding="utf-8"))
    assert store["entries"] == [
        {
            "first_added_as_of": as_of_date,
            "sources": ["ai_discovery", "exited", "manual"],
            "symbol": SYMBOL,
        }
    ]
    daily = tmp_path / "ai_trading" / "runtime" / "watchlist" / "daily" / as_of_date
    report = json.loads((daily / "report.json").read_text(encoding="utf-8"))
    assert report["watch_symbols"] == [SYMBOL]
    assert json.loads((daily / "receipt.json").read_text(encoding="utf-8")) == first


def test_maintenance_removes_current_holdings_and_rejects_daily_drift(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path, held=True)
    store_path = tmp_path / "ai_trading" / "runtime" / "watchlist" / "watchlist.json"
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(
            {
                "schema_version": "ai_stock_watchlist_store_v1",
                "research_only": True,
                "automatic_buy": False,
                "last_reconciled_as_of": None,
                "entries": [
                    {
                        "symbol": SYMBOL,
                        "sources": ["manual"],
                        "first_added_as_of": as_of_date,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    receipt = run_ai_stock_watch_maintenance(
        project_root=tmp_path,
        as_of_date=as_of_date,
        min_samples=10,
    )

    assert receipt["removed_held_symbols"] == [SYMBOL]
    store = json.loads(store_path.read_text(encoding="utf-8"))
    assert store["entries"] == []
    report_path = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "watchlist"
        / "daily"
        / as_of_date
        / "report.json"
    )
    report_path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="maintenance_output_conflict"):
        run_ai_stock_watch_maintenance(
            project_root=tmp_path,
            as_of_date=as_of_date,
            min_samples=10,
        )


def test_latest_maintenance_resolves_common_complete_date_without_natural_day_guess(
    tmp_path: Path,
) -> None:
    as_of_date = _write_fixture(tmp_path)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    with calendar_path.open("a", encoding="utf-8") as stream:
        stream.write("20991231,1\n")

    assert resolve_latest_ai_stock_watch_date(project_root=tmp_path) == as_of_date
    receipt = run_latest_ai_stock_watch_maintenance(project_root=tmp_path, min_samples=10)

    assert receipt["as_of_date"] == as_of_date
    assert receipt["status"] == "completed"


def test_test_watch_root_is_isolated_and_other_roots_are_rejected(tmp_path: Path) -> None:
    as_of_date = _write_fixture(tmp_path)
    account_path = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / f"{as_of_date}_account_snapshot.json"
    )
    test_watch_root = tmp_path / "ai_trading" / "test" / "case" / "watchlist"

    receipt = run_ai_stock_watch_maintenance(
        project_root=tmp_path,
        as_of_date=as_of_date,
        additions=[{"symbol": SYMBOL, "source": "manual"}],
        account_path=account_path,
        min_samples=10,
        watch_root=test_watch_root,
    )

    assert receipt["status"] == "completed"
    assert (test_watch_root / "watchlist.json").is_file()
    assert not (tmp_path / "ai_trading" / "runtime" / "watchlist" / "watchlist.json").exists()
    assert resolve_ai_stock_watch_root(
        project_root=tmp_path,
        watch_root=test_watch_root,
    ) == test_watch_root.resolve()
    with pytest.raises(ValueError, match="root_outside_allowed_roots"):
        resolve_ai_stock_watch_root(
            project_root=tmp_path,
            watch_root=tmp_path / "unscoped" / "watchlist",
        )


def test_retired_replay_watch_root_is_rejected(tmp_path: Path) -> None:
    replay_watch_root = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "replay"
        / "runs"
        / "demo_001"
        / "watchlist"
    )

    with pytest.raises(ValueError, match="root_outside_allowed_roots"):
        resolve_ai_stock_watch_root(
            project_root=tmp_path,
            watch_root=replay_watch_root,
        )

    with pytest.raises(ValueError, match="root_outside_allowed_roots"):
        resolve_ai_stock_watch_root(
            project_root=tmp_path,
            watch_root=tmp_path / "ai_trading" / "runtime" / "replay" / "watchlist",
        )
