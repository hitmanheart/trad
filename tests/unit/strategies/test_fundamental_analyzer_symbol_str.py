from __future__ import annotations

import pandas as pd


def test_fundamental_analyzer_get_fundamental_data_accepts_str_symbol() -> None:
    """TradingEnv 历史实现会把 symbols 当作 str 传入；这里确保不会被当成字符序列循环。"""
    from strategies.fundamental_analyzer import FundamentalAnalyzer

    fa = FundamentalAnalyzer(config={"cluster_num": 2})
    df = fa.get_fundamental_data("000001")
    assert isinstance(df, pd.DataFrame)


def test_fundamental_analyzer_get_fundamental_data_accepts_list_symbols() -> None:
    from strategies.fundamental_analyzer import FundamentalAnalyzer

    fa = FundamentalAnalyzer(config={"cluster_num": 2})
    df = fa.get_fundamental_data(["000001", "000002"])
    assert isinstance(df, pd.DataFrame)
