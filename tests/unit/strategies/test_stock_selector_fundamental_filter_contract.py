"""
文件路径：tests/unit/strategies/test_stock_selector_fundamental_filter_contract.py
文件名：test_stock_selector_fundamental_filter_contract.py
文件职责：验证 StockSelector 在退役 FundamentalAnalyzer 后，仍能基于本地 daily_basic 输出稳定的基本面筛选结果契约。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from strategies.stock_selector import StockSelector


def _float_value(value: object) -> float:
    assert isinstance(value, str | int | float)
    return float(value)


def _dict_value(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _write_daily_basic_snapshot(base: Path, *, as_of_yyyymmdd: str, rows: list[dict[str, object]]) -> None:
    p = (
        base
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "fundamental"
        / "daily"
    )
    p.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(p / f"{as_of_yyyymmdd}_fundamental.csv", index=False)


def test_fundamental_filter_uses_local_daily_basic_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20260331",
        rows=[
            {
                "ts_code": "000001.SZ",
                "pe": 10.0,
                "pb": 1.2,
                "ps": 2.5,
                "dv_ttm": 3.0,
            }
        ],
    )

    selector = StockSelector({})
    selector.set_as_of_date("2026-03-31")

    out = selector._fundamental_filter(
        "000001.SZ",
        min_score=0.0,
        min_rating="D",
        trace_id="unit",
    )

    assert out is not None
    assert out["data_mode"] == "daily_basic"
    assert out["symbol"] == "000001.SZ"
    assert _float_value(out["comprehensive_score"]) > 0.0
    assert out["rating"] in {"A+", "A", "B", "C", "D"}
    assert out["recommendation"] in {"强烈推荐", "推荐", "谨慎推荐", "观望", "不推荐"}
    assert _dict_value(out["advanced_valuation"])["dividend_yield"] == 0.03
    assert out["raw_daily_basic"] == {
        "pe": 10.0,
        "pb": 1.2,
        "ps": 2.5,
        "dv_ttm": 3.0,
    }


def test_stock_selector_now_runs_daily_basic_only_fundamental_mode() -> None:
    selector = StockSelector({})

    assert selector._uses_daily_basic_fundamental_only() is True
    assert not hasattr(selector, "fundamental_analyzer")
