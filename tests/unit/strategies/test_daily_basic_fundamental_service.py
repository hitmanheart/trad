"""
文件路径：tests/unit/strategies/test_daily_basic_fundamental_service.py
文件名：test_daily_basic_fundamental_service.py
文件职责：保护本地 daily_basic 基本面共享服务契约。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TypeGuard

import pandas as pd

from share.utils.daily_basic_fundamental_service import LocalDailyBasicFundamentalService


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _write_daily_basic_snapshot(
    base: Path,
    *,
    as_of_yyyymmdd: str,
    rows: list[dict[str, object]],
) -> None:
    daily_dir = base / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(
        daily_dir / f"{as_of_yyyymmdd}_fundamental.csv",
        index=False,
        encoding="utf-8",
    )


def test_local_daily_basic_fundamental_service_returns_stable_contract(tmp_path: Path) -> None:
    _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20240105",
        rows=[
            {
                "ts_code": "000001.SZ",
                "trade_date": "20240105",
                "pe": 12.0,
                "pb": 1.2,
                "ps": 2.0,
                "dv_ttm": 3.0,
            }
        ],
    )

    service = LocalDailyBasicFundamentalService(
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    )
    analysis = service.get_analysis(symbol="000001.SZ", as_of_yyyymmdd="20240105")

    assert isinstance(analysis, dict)
    assert analysis["data_mode"] == "daily_basic"
    comprehensive_score = analysis["comprehensive_score"]
    assert isinstance(comprehensive_score, (int, float, str))
    assert float(comprehensive_score) > 0.0
    assert analysis["rating"] in {"A+", "A", "B", "C", "D"}
    advanced_valuation = _json_object(analysis, "advanced_valuation")
    assert advanced_valuation["dividend_yield"] == 0.03
    assert analysis["raw_daily_basic"] == {
        "pe": 12.0,
        "pb": 1.2,
        "ps": 2.0,
        "dv_ttm": 3.0,
    }
