"""
文件路径：tests/unit/test_tushare_download_handler_ths_sector.py
文件职责：
- Contract/能力测试：TushareDownloadHandler 对 THS_*（板块）三类数据的下载入口是否可用（不走外网）。
"""

from __future__ import annotations

from typing import cast

import pandas as pd

from share.types import DataType
from trad_data.sources.tushare.tushare_loader import TushareLoader
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


class _FakePro:
    def __init__(self):
        self.cyq_calls = 0
        self.cyq_trade_date_calls = 0
        self.cyq_trade_date_empty_once = False
        self.daily_basic_calls = 0
        self.margin_calls = 0
        self.moneyflow_ind_calls = 0
        self.moneyflow_cnt_calls = 0

    def ths_index(self, *, exchange: str = "A"):
        assert exchange == "A"
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "name": "概念A", "count": 2, "exchange": "A", "list_date": "20200101", "type": "N"},
                {"ts_code": "885002.TI", "name": "行业B", "count": 1, "exchange": "A", "list_date": "20200101", "type": "I"},
            ]
        )

    def ths_member(self, *, ts_code: str):
        if ts_code == "885001.TI":
            return pd.DataFrame(
                [
                    {"ts_code": ts_code, "con_code": "000001.SZ", "con_name": "平安银行", "is_new": "Y"},
                    {"ts_code": ts_code, "con_code": "000002.SZ", "con_name": "万科A", "is_new": "Y"},
                ]
            )
        if ts_code == "885002.TI":
            return pd.DataFrame(
                [
                    {"ts_code": ts_code, "con_code": "000001.SZ", "con_name": "平安银行", "is_new": "Y"},
                ]
            )
        return pd.DataFrame()

    def ths_daily(self, *, trade_date: str):
        assert trade_date == "20260228"
        return pd.DataFrame(
            [
                {
                    "ts_code": "885001.TI",
                    "trade_date": trade_date,
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.5,
                    "pre_close": 100.0,
                    "avg_price": 100.2,
                    "change": 0.5,
                    "pct_change": 0.5,
                    "vol": 12345.0,
                    "turnover_rate": 1.2,
                    "total_mv": 1.0e9,
                    "float_mv": 8.0e8,
                }
            ]
        )

    def cyq_perf(self, *, ts_code: str | None = None, start_date: str | None = None, end_date: str | None = None, trade_date: str | None = None):
        if trade_date is not None:
            assert ts_code is None
            assert trade_date == "20260615"
            self.cyq_trade_date_calls += 1
            if self.cyq_trade_date_empty_once and self.cyq_trade_date_calls == 1:
                return pd.DataFrame()
            return pd.DataFrame(
                [
                    {
                        "ts_code": "000001.SZ",
                        "trade_date": trade_date,
                        "cost_50pct": 11.2,
                        "winner_rate": 22.5,
                    }
                ]
            )

        assert ts_code == "000001.SZ"
        assert start_date == "20240101"
        assert end_date == "20240201"
        self.cyq_calls += 1
        if self.cyq_calls == 1:
            raise RuntimeError("抱歉，您每分钟最多访问该接口400次")
        return pd.DataFrame(
            [
                {
                    "ts_code": ts_code,
                    "trade_date": "20240201",
                    "cost_50pct": 11.2,
                    "winner_rate": 22.5,
                }
            ]
        )

    def daily_basic(self, *, ts_code: str, start_date: str, end_date: str):
        assert ts_code == "000001.SZ"
        assert start_date == "20240101"
        assert end_date == "20240201"
        self.daily_basic_calls += 1
        return pd.DataFrame(
            [
                {
                    "ts_code": ts_code,
                    "trade_date": "20240201",
                    "turnover_rate": 1.2,
                }
            ]
        )

    def margin_detail(self, *, trade_date: str):
        assert trade_date == "20260407"
        self.margin_calls += 1
        if self.margin_calls == 1:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {
                    "trade_date": trade_date,
                    "ts_code": "000001.SZ",
                    "rzye": 1000.0,
                    "rqye": 200.0,
                    "rzmre": 88.0,
                    "rqyl": 11.0,
                    "rzche": 33.0,
                    "rqchl": 5.0,
                    "rqmcl": 7.0,
                    "rzrqye": 1200.0,
                }
            ]
        )

    def moneyflow_ind_ths(self, *, trade_date: str):
        self.moneyflow_ind_calls += 1
        if self.moneyflow_ind_calls == 1:
            return pd.DataFrame()
        return pd.DataFrame([{"trade_date": trade_date, "ts_code": "885001.TI"}])

    def moneyflow_cnt_ths(self, *, trade_date: str):
        self.moneyflow_cnt_calls += 1
        if self.moneyflow_cnt_calls == 1:
            return pd.DataFrame()
        return pd.DataFrame([{"trade_date": trade_date, "ts_code": "885002.TI"}])


class _FakeLoader:
    def __init__(self):
        self.pro = _FakePro()
        self.rate_limit_retry_count = 2
        self.base_retry_delay = 0.01
        self.max_retry_delay = 0.02
        self.wait_calls = 0

    def _wait_rate_limit(self):
        self.wait_calls += 1
        return None


def _as_tushare_loader(loader: _FakeLoader) -> TushareLoader:
    return cast(TushareLoader, loader)


def test_tushare_download_handler_supports_ths_sector_types(monkeypatch) -> None:
    # Avoid real init (token/config/network).
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    # Avoid sleeps in unit test (ths_member has extra throttling).
    import zservices.data.extensions.tushare_download_handler as mod

    monkeypatch.setattr(mod.time, "sleep", lambda _x: None)

    h = TushareDownloadHandler()
    h.tushare_loader = _as_tushare_loader(_FakeLoader())

    df_index = h.download(DataType.THS_INDEX)
    assert isinstance(df_index, pd.DataFrame) and not df_index.empty
    assert set(["ts_code", "name", "type"]).issubset(set(df_index.columns))

    df_member = h.download(DataType.THS_MEMBER)
    assert isinstance(df_member, pd.DataFrame) and not df_member.empty
    assert set(["ts_code", "con_code"]).issubset(set(df_member.columns))
    assert (df_member["ts_code"] == "885001.TI").any()

    df_daily = h.download(DataType.THS_DAILY, trade_date="20260228")
    assert isinstance(df_daily, pd.DataFrame) and not df_daily.empty
    assert set(["ts_code", "trade_date", "pct_change", "vol"]).issubset(set(df_daily.columns))


def test_tushare_download_handler_cyq_perf_reuses_shared_rate_limit_and_retry(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    import zservices.data.extensions.tushare_download_handler as mod

    sleep_calls: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda x: sleep_calls.append(float(x)))

    h = TushareDownloadHandler()
    loader = _FakeLoader()
    h.tushare_loader = _as_tushare_loader(loader)

    df = h.download(
        DataType.CYQ_PERF,
        symbol="000001.SZ",
        start_date="20240101",
        end_date="20240201",
    )

    assert isinstance(df, pd.DataFrame) and not df.empty
    assert loader.wait_calls == 2
    assert loader.pro.cyq_calls == 2
    assert len(sleep_calls) >= 1
    assert any(call >= 0.01 for call in sleep_calls)


def test_tushare_download_handler_cyq_perf_supports_trade_date_snapshot(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    h = TushareDownloadHandler()
    loader = _FakeLoader()
    h.tushare_loader = _as_tushare_loader(loader)

    df = h.download(DataType.CYQ_PERF, trade_date="20260615")

    assert isinstance(df, pd.DataFrame) and not df.empty
    assert loader.wait_calls == 1
    assert loader.pro.cyq_trade_date_calls == 1
    assert df.iloc[0]["trade_date"] == "20260615"


def test_tushare_download_handler_cyq_perf_empty_snapshot_retries_then_succeeds(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    import zservices.data.extensions.tushare_download_handler as mod

    sleep_calls: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda seconds: sleep_calls.append(float(seconds)))

    h = TushareDownloadHandler()
    loader = _FakeLoader()
    loader.pro.cyq_trade_date_empty_once = True
    h.tushare_loader = _as_tushare_loader(loader)

    df = h.download(DataType.CYQ_PERF, trade_date="20260615")

    assert isinstance(df, pd.DataFrame) and not df.empty
    assert loader.pro.cyq_trade_date_calls == 2
    assert sleep_calls


def test_tushare_download_handler_daily_basic_rate_limit_is_shared_across_instances(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    import zservices.data.extensions.tushare_download_handler as mod

    mod._API_LAST_CALL_TS.clear()
    sleep_calls: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda x: sleep_calls.append(float(x)))
    monkeypatch.setattr(mod.time, "time", lambda: 100.0)

    h1 = TushareDownloadHandler()
    h2 = TushareDownloadHandler()
    loader1 = _FakeLoader()
    loader2 = _FakeLoader()
    h1.tushare_loader = _as_tushare_loader(loader1)
    h2.tushare_loader = _as_tushare_loader(loader2)

    df1 = h1.download(
        DataType.STOCK_FUNDAMENTAL,
        symbol="000001.SZ",
        start_date="20240101",
        end_date="20240201",
    )
    df2 = h2.download(
        DataType.STOCK_FUNDAMENTAL,
        symbol="000001.SZ",
        start_date="20240101",
        end_date="20240201",
    )

    assert isinstance(df1, pd.DataFrame) and not df1.empty
    assert isinstance(df2, pd.DataFrame) and not df2.empty
    assert loader1.pro.daily_basic_calls == 1
    assert loader2.pro.daily_basic_calls == 1
    assert any(call >= 0.3 for call in sleep_calls)


def test_tushare_download_handler_margin_empty_result_retries_then_succeeds(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    import zservices.data.extensions.tushare_download_handler as mod

    sleep_calls: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda x: sleep_calls.append(float(x)))

    h = TushareDownloadHandler()
    loader = _FakeLoader()
    h.tushare_loader = _as_tushare_loader(loader)

    df = h.download(DataType.MARGIN, trade_date="20260407")

    assert isinstance(df, pd.DataFrame) and not df.empty
    assert loader.pro.margin_calls == 2
    assert len(sleep_calls) >= 1


def test_tushare_download_handler_sector_moneyflow_empty_result_retries_then_succeeds(monkeypatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)

    import zservices.data.extensions.tushare_download_handler as mod

    sleep_calls: list[float] = []
    monkeypatch.setattr(mod.time, "sleep", lambda x: sleep_calls.append(float(x)))

    h = TushareDownloadHandler()
    loader = _FakeLoader()
    h.tushare_loader = _as_tushare_loader(loader)

    ind = h.download(DataType.MONEYFLOW_IND_THS, trade_date="20260407")
    cnt = h.download(DataType.MONEYFLOW_CNT_THS, trade_date="20260407")

    assert isinstance(ind, pd.DataFrame) and not ind.empty
    assert isinstance(cnt, pd.DataFrame) and not cnt.empty
    assert loader.pro.moneyflow_ind_calls == 2
    assert loader.pro.moneyflow_cnt_calls == 2
    assert len(sleep_calls) == 2
