"""
文件路径：tests/unit/test_tradability_checks.py
文件名：test_tradability_checks.py
文件职责：验证正式可交易性检查的 DataFrame 与单行事实输入保持相同语义。
"""

from __future__ import annotations

import pandas as pd
import pytest

from share.utils.tradability_checks import check_tradability_from_snapshot


def _frame_from_facts(facts: dict[str, object]) -> pd.DataFrame:
    symbol = str(facts["symbol"])
    return pd.DataFrame([{key: value for key, value in facts.items() if key != "symbol"}], index=pd.Index([symbol], name="symbol"))


@pytest.mark.parametrize(
    ("facts", "side", "suspended", "stk_limit"),
    [
        ({"symbol": "000001.SZ", "bar_date": "20260715", "close": 10.0, "volume": 1000.0}, "buy", None, None),
        ({"symbol": "000001.SZ", "bar_date": "20260714", "close": 10.0, "volume": 1000.0}, "buy", None, None),
        ({"symbol": "000001.SZ", "bar_date": "20260715", "close": 10.0, "volume": 0.0}, "buy", None, None),
        ({"symbol": "000001.SZ", "bar_date": "20260715", "close": 0.0, "volume": 1000.0}, "buy", None, None),
        ({"symbol": "000001.SZ", "bar_date": "20260715", "close": 10.0, "volume": 1000.0}, "buy", {"000001.SZ"}, None),
        (
            {"symbol": "000001.SZ", "bar_date": "20260715", "close": 10.0, "volume": 1000.0},
            "buy",
            None,
            {"000001.SZ": {"up_limit": 10.0, "down_limit": 9.0}},
        ),
        (
            {"symbol": "000001.SZ", "bar_date": "20260715", "close": 9.0, "volume": 1000.0},
            "sell",
            None,
            {"000001.SZ": {"up_limit": 10.0, "down_limit": 9.0}},
        ),
    ],
)
def test_tradability_fact_row_matches_dataframe(
    facts: dict[str, object],
    side: str,
    suspended: set[str] | None,
    stk_limit: dict[str, dict[str, float]] | None,
) -> None:
    kwargs = {
        "symbol": "000001.SZ",
        "as_of_date": "20260715",
        "suspended": suspended,
        "stk_limit": stk_limit,
        "side": side,
        "price_field": "close",
        "require_bar_date_match": True,
    }
    facts_result = check_tradability_from_snapshot(market_snapshot=facts, **kwargs)
    dataframe_result = check_tradability_from_snapshot(market_snapshot=_frame_from_facts(facts), **kwargs)

    assert facts_result == dataframe_result

