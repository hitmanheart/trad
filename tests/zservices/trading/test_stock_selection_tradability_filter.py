from __future__ import annotations

import pandas as pd
import pytest

from zservices.trading.stock_selection_service import (
    build_stock_selection_request,
    coerce_market_snapshot_df,
    filter_universe_tradable_as_of_snapshot,
    run_stock_selection,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


class _DummySelector:
    def __init__(self, *, lgbm_ranker_runtime_adapters: object | None = None) -> None:
        self.lgbm_ranker_runtime_adapters = lgbm_ranker_runtime_adapters
        self.stock_pool: list[str] = []
        self.as_of_date = ""
        self.selection_history: list[dict[str, object]] = []

    def set_stock_pool(self, stock_pool: list[str]) -> None:
        self.stock_pool = list(stock_pool)

    def set_as_of_date(self, as_of_date: str) -> None:
        self.as_of_date = str(as_of_date)

    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str]:
        self.selection_history.append(
            {
                "selections": list(self.stock_pool[:1]),
                "scores": [0.7] if self.stock_pool else [],
                "diagnostics": {"trader_type": str(trader_type)},
            }
        )
        return list(self.stock_pool[:1])

    def get_last_selection_payload(self) -> dict[str, object] | None:
        return self.selection_history[-1] if self.selection_history else None


class _FullRankSelector(_DummySelector):
    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str]:
        _ = market_data
        self.selection_history.append(
            {
                "selections": ["AAA", "BBB", "CCC"],
                "scores": [0.9, 0.4, 0.1],
                "diagnostics": {"mode": "lgbm_ranker", "candidate_count": 3, "trader_type": trader_type},
            }
        )
        return ["AAA", "BBB", "CCC"]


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
    assert _require_int(diag["excluded_total"]) == 3
    by_reason = _require_mapping(diag["excluded_by_reason"])
    assert _require_int(by_reason["missing_bar_as_of"]) == 1
    assert _require_int(by_reason["non_positive_volume"]) == 1
    assert _require_int(by_reason["non_positive_price"]) == 1


def test_run_stock_selection_installs_lgbm_ranker_runtime_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import lgbm_ranker_runtime_adapters

    installed = object()
    monkeypatch.setattr(
        lgbm_ranker_runtime_adapters,
        "create_zservices_lgbm_ranker_runtime_adapters",
        lambda: installed,
    )
    selector = _DummySelector()
    req = build_stock_selection_request(
        trader_type="stable",
        as_of_date="2026-01-26",
        universe=["AAA"],
    )

    result = run_stock_selection(
        selector,
        req,
        pd.DataFrame([{"symbol": "AAA", "volume": 100.0, "close": 10.0}]).set_index("symbol"),
    )

    assert selector.lgbm_ranker_runtime_adapters is installed
    assert selector.as_of_date == "2026-01-26"
    assert result.selected_symbols == ["AAA"]
    assert result.scores == [0.7]
    assert result.ranked_symbols == ["AAA"]
    assert result.ranked_scores == [0.7]


def test_run_stock_selection_preserves_complete_selector_rank() -> None:
    selector = _FullRankSelector()
    req = build_stock_selection_request(
        trader_type="stable",
        as_of_date="2026-01-26",
        universe=["AAA", "BBB", "CCC"],
    )

    result = run_stock_selection(
        selector,
        req,
        pd.DataFrame(
            [
                {"symbol": "AAA", "volume": 100.0, "close": 10.0},
                {"symbol": "BBB", "volume": 100.0, "close": 10.0},
                {"symbol": "CCC", "volume": 100.0, "close": 10.0},
            ]
        ).set_index("symbol"),
    )

    assert result.selected_symbols == ["AAA", "BBB", "CCC"]
    assert result.scores == [0.9, 0.4, 0.1]
    assert result.ranked_symbols == ["AAA", "BBB", "CCC"]
    assert result.ranked_scores == [0.9, 0.4, 0.1]


def test_run_stock_selection_keeps_existing_lgbm_ranker_runtime_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import lgbm_ranker_runtime_adapters

    existing = object()

    def _unexpected_factory() -> object:
        raise AssertionError("adapter factory should not be called when selector already has adapters")

    monkeypatch.setattr(
        lgbm_ranker_runtime_adapters,
        "create_zservices_lgbm_ranker_runtime_adapters",
        _unexpected_factory,
    )
    selector = _DummySelector(lgbm_ranker_runtime_adapters=existing)
    req = build_stock_selection_request(
        trader_type="stable",
        as_of_date="2026-01-26",
        universe=["AAA"],
    )

    run_stock_selection(
        selector,
        req,
        pd.DataFrame([{"symbol": "AAA", "volume": 100.0, "close": 10.0}]).set_index("symbol"),
    )

    assert selector.lgbm_ranker_runtime_adapters is existing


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
    by_reason = _require_mapping(diag["excluded_by_reason"])
    assert _require_int(by_reason["limit_up_block_buy"]) == 1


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
    by_reason = _require_mapping(diag["excluded_by_reason"])
    assert _require_int(by_reason["stale_bar_date"]) == 1
