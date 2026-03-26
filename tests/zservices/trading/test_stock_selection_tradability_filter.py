from __future__ import annotations

import pandas as pd

from zservices.trading.stock_selection_service import (
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
)


def test_filter_universe_tradable_as_of_snapshot_excludes_missing_and_non_tradable() -> None:
    df = pd.DataFrame(
        [
            {"symbol": "AAA", "volume": 100.0, "close": 10.0},
            {"symbol": "BBB", "volume": 0.0, "close": 10.0},
            {"symbol": "CCC", "volume": 50.0, "close": 0.0},
        ]
    ).set_index("symbol")
    snap = coerce_market_snapshot_df(df)

    kept, diag = filter_universe_tradable_as_of_snapshot(
        as_of_date="2026-01-26",
        universe=["AAA", "BBB", "CCC", "DDD"],
        market_snapshot=snap,
    )

    assert kept == ["AAA"]
    assert diag["status"] == "success"
    assert int(diag["excluded_total"]) == 3
    by_reason = diag.get("excluded_by_reason") or {}
    assert int(by_reason.get("missing_bar_as_of") or 0) == 1
    assert int(by_reason.get("non_positive_volume") or 0) == 1
    assert int(by_reason.get("non_positive_price") or 0) == 1


def test_filter_universe_tradable_as_of_snapshot_excludes_limit_up_for_buy() -> None:
    # Use open price as tradability check for buy side.
    df = pd.DataFrame(
        [
            {"symbol": "AAA", "volume": 100.0, "close": 10.0, "open": 11.0},
            {"symbol": "BBB", "volume": 100.0, "close": 10.0, "open": 10.5},
        ]
    ).set_index("symbol")
    snap = coerce_market_snapshot_df(df)

    kept, diag = filter_universe_tradable_as_of_snapshot(
        as_of_date="2026-01-26",
        universe=["AAA", "BBB"],
        market_snapshot=snap,
        stk_limit={"AAA": {"up_limit": 11.0, "down_limit": 9.0}, "BBB": {"up_limit": 11.0, "down_limit": 9.0}},
        side="buy",
        price_field="open",
    )

    assert kept == ["BBB"]
    assert diag["status"] == "success"
    by_reason = diag.get("excluded_by_reason") or {}
    assert int(by_reason.get("limit_up_block_buy") or 0) == 1


def test_filter_universe_tradable_as_of_snapshot_skips_on_missing_columns() -> None:
    df = pd.DataFrame([{"symbol": "AAA", "close": 10.0}]).set_index("symbol")
    snap = coerce_market_snapshot_df(df)

    kept, diag = filter_universe_tradable_as_of_snapshot(
        as_of_date="2026-01-26",
        universe=["AAA", "BBB"],
        market_snapshot=snap,
    )

    assert kept == ["AAA", "BBB"]
    assert diag["status"] == "skipped"
    assert "missing_columns" in str(diag.get("reason") or "")


def test_filter_universe_tradable_as_of_snapshot_excludes_stale_bar_date() -> None:
    # Market snapshot built from per-symbol DataFrames should include bar_date derived from index.
    # If bar_date != as_of_date, the symbol is not tradable on as_of_date (stale bar).
    idx_ok = pd.to_datetime(["2026-01-25", "2026-01-26"])
    idx_stale = pd.to_datetime(["2026-01-22", "2026-01-23"])

    market_data = {
        "AAA": pd.DataFrame([{"volume": 100.0, "close": 10.0}, {"volume": 120.0, "close": 11.0}], index=idx_ok),
        "BBB": pd.DataFrame([{"volume": 100.0, "close": 10.0}, {"volume": 120.0, "close": 11.0}], index=idx_stale),
    }
    snap = coerce_market_snapshot_df(market_data)

    kept, diag = filter_universe_tradable_as_of_snapshot(
        as_of_date="2026-01-26",
        universe=["AAA", "BBB"],
        market_snapshot=snap,
    )

    assert kept == ["AAA"]
    assert diag["status"] == "success"
    by_reason = diag.get("excluded_by_reason") or {}
    assert int(by_reason.get("stale_bar_date") or 0) == 1
