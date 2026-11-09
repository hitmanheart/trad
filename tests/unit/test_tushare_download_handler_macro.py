"""
文件路径：tests/unit/test_tushare_download_handler_macro.py
文件名：test_tushare_download_handler_macro.py
主要功能：验证宏观数据（macro_v2）下载逻辑与落盘契约列结构（不走外网）。
"""

from __future__ import annotations

import types

import pandas as pd
import pytest

from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


def test_download_macro_v2_builds_long_fact_table(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = __import__("zservices.data.extensions.tushare_download_handler", fromlist=["pd"])

    class _FakeTimestamp(pd.Timestamp):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001
            return pd.Timestamp("2026-07-04")

    monkeypatch.setattr(mod.pd, "Timestamp", _FakeTimestamp)

    responses = {
        "cn_cpi": pd.DataFrame([{"month": "202605", "nt_yoy": 1.2, "nt_mom": -0.1, "nt_val": 100.8}]),
        "cn_ppi": pd.DataFrame([{"month": "202605", "ppi_yoy": 3.9, "ppi_mom": 0.5}]),
        "cn_m": pd.DataFrame([{"month": "202605", "m1_yoy": 5.5, "m2_yoy": 8.6, "m1_mom": 0.27, "m2_mom": 0.18}]),
        "sf_month": pd.DataFrame([{"month": "202605", "inc_month": 20293.0, "inc_cumval": 174800.0, "stk_endval": 458.81}]),
        "cn_pmi": pd.DataFrame([{"MONTH": "202605", "PMI010000": 49.5, "PMI020000": 50.2, "PMI030000": 50.7}]),
        "shibor": pd.DataFrame([{"date": "20260630", "on": 1.31, "1w": 1.42, "1m": 1.45, "3m": 1.51, "1y": 1.62}]),
    }
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_api(api_name: str, **kwargs: object) -> pd.DataFrame:
        calls.append((api_name, dict(kwargs)))
        return responses[api_name]

    pro = types.SimpleNamespace(
        cn_cpi=lambda **kwargs: fake_api("cn_cpi", **kwargs),
        cn_ppi=lambda **kwargs: fake_api("cn_ppi", **kwargs),
        cn_m=lambda **kwargs: fake_api("cn_m", **kwargs),
        sf_month=lambda **kwargs: fake_api("sf_month", **kwargs),
        cn_pmi=lambda **kwargs: fake_api("cn_pmi", **kwargs),
        shibor=lambda **kwargs: fake_api("shibor", **kwargs),
    )
    handler = object.__new__(TushareDownloadHandler)
    monkeypatch.setattr(
        handler,
        "tushare_loader",
        types.SimpleNamespace(
            pro=pro,
            rate_limit_retry_count=1,
            base_retry_delay=0,
            max_retry_delay=0,
        ),
        raising=False,
    )
    monkeypatch.setattr(handler, "_call_with_retries", lambda *, api_name, call, wait=None, log_label: call())

    # Act
    df = handler._download_macro()

    # Assert: macro_v2 long table with stable SSOT columns.
    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) == {
        "as_of_date",
        "period",
        "frequency",
        "indicator_name",
        "value",
        "unit",
        "source",
        "api_name",
        "schema_version",
        "publish_lag_policy",
    }
    assert set(df["schema_version"]) == {"macro_v2"}
    assert set(df["source"]) == {"tushare"}
    assert {"cpi_nt_yoy", "ppi_yoy", "m2_yoy", "social_financing_inc_month", "pmi_manufacturing", "shibor_3m"} <= set(
        df["indicator_name"]
    )
    assert df[df["indicator_name"] == "shibor_3m"].iloc[0]["frequency"] == "daily"
    assert df[df["indicator_name"] == "m2_yoy"].iloc[0]["frequency"] == "monthly"
    assert ("cn_cpi", {"start_m": "202501", "end_m": "202607"}) in calls
    assert ("shibor", {"start_date": "20250101", "end_date": "20260704"}) in calls


def test_macro_month_column_matching_is_case_insensitive() -> None:
    rows = TushareDownloadHandler._macro_monthly_rows(
        df=pd.DataFrame([{"MONTH": "202610", "PMI010000": 50.1}]),
        as_of_date="20261108",
        api_name="cn_pmi",
        period_col="MONTH",
        indicator_map={"PMI010000": ("pmi_manufacturing", "index")},
    )

    assert rows.to_dict(orient="records") == [
        {
            "as_of_date": "20261108",
            "period": "202610",
            "frequency": "monthly",
            "indicator_name": "pmi_manufacturing",
            "value": 50.1,
            "unit": "index",
            "source": "tushare",
            "api_name": "cn_pmi",
            "schema_version": "macro_v2",
            "publish_lag_policy": "available_as_reported",
        }
    ]
