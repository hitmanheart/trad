"""
文件路径：tests/unit/test_tushare_download_handler_macro.py
文件名：test_tushare_download_handler_macro.py
主要功能：验证宏观数据（macro）下载逻辑的“真能力”与落盘契约列结构（不走外网）。
"""

from __future__ import annotations

import sys
import types

import pandas as pd
import pytest

from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


def test_download_macro_normalizes_latest_month_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: stub akshare.macro_china_cpi to avoid network and stabilize schema.
    fake_ak = types.SimpleNamespace(
        macro_china_cpi=lambda: pd.DataFrame(
            [
                {
                    "月份": "2025年11月份",
                    "全国-当月": 100.7,
                    "全国-同比增长": 0.7,
                    "全国-环比增长": -0.1,
                    "全国-累计": 100.0,
                    " 城市-当月": 100.7,  # note the leading space (real-world quirk)
                    "城市-同比增长": 0.7,
                    "城市-环比增长": -0.1,
                    "城市-累计": 100.0,
                    "农村-当月": 100.4,
                    "农村-同比增长": 0.4,
                    "农村-环比增长": 0.0,
                    "农村-累计": 99.7,
                },
                {
                    "月份": "2025年12月份",
                    "全国-当月": 100.8,
                    "全国-同比增长": 0.8,
                    "全国-环比增长": 0.2,
                    "全国-累计": 100.0,
                    " 城市-当月": 100.9,
                    "城市-同比增长": 0.9,
                    "城市-环比增长": 0.2,
                    "城市-累计": 100.1,
                    "农村-当月": 100.6,
                    "农村-同比增长": 0.6,
                    "农村-环比增长": 0.2,
                    "农村-累计": 99.8,
                },
            ]
        )
    )
    monkeypatch.setitem(sys.modules, "akshare", fake_ak)

    # Act
    df = TushareDownloadHandler._download_macro()

    # Assert: 1-row snapshot with stable SSOT columns.
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    assert df.loc[0, "month"] == "202512"
    assert set(df.columns) == {
        "month",
        "nt_val",
        "nt_yoy",
        "nt_mom",
        "nt_accu",
        "town_val",
        "town_yoy",
        "town_mom",
        "town_accu",
        "cnt_val",
        "cnt_yoy",
        "cnt_mom",
        "cnt_accu",
    }
