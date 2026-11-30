"""
文件路径：tests/unit/test_tushare_download_handler_ths_sector.py
文件职责：
- Contract/能力测试：TushareDownloadHandler 对 THS_*（板块）三类数据的下载入口是否可用（不走外网）。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest
import requests
import tushare.pro.client as sdk_client

from share.types import DataType
from tools.apply_tushare_http_status_patch import patched_client_source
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


def _isolated_sdk_query() -> Callable[..., pd.DataFrame]:
    source = Path(str(sdk_client.__file__)).read_bytes()
    namespace: dict[str, Any] = {"__name__": "_tushare_http_status_contract"}
    exec(compile(patched_client_source(source), "<isolated-tushare-client>", "exec"), namespace)
    return cast(Callable[..., pd.DataFrame], namespace["DataApi"]("test-token").query)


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


@pytest.mark.parametrize("existing_target", [False, True])
@pytest.mark.parametrize("response_kind", [
    "none", "non_frame", "missing_sector", "missing_stock", "row_without_columns",
    "wrong_sector", "null_sector", "nan_stock", "blank_stock", "exception",
    "http_403", "http_429", "http_500",
])
def test_member_malformed_response_preserves_snapshot_and_recovers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, response_kind: str, existing_target: bool,
) -> None:
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)
    monkeypatch.setattr("zservices.data.extensions.tushare_download_handler._wait_api_slot", lambda _name: None)
    handler = TushareDownloadHandler()
    loader = _FakeLoader()
    handler.tushare_loader = _as_tushare_loader(loader)
    real_member = loader.pro.ths_member

    query = _isolated_sdk_query() if response_kind.startswith("http_") else None
    http_attempts: list[int] = []

    def failed_post(url: str, **_kwargs: object) -> requests.Response:
        response = requests.Response()
        response.status_code = int(response_kind.removeprefix("http_"))
        http_attempts.append(response.status_code)
        response.url = url
        return response

    if query is not None:
        monkeypatch.setattr(requests, "post", failed_post)
        monkeypatch.setattr("zservices.data.extensions.tushare_download_handler.time.sleep", lambda _seconds: None)

    def malformed_member(*, ts_code: str) -> object:
        if ts_code == "885001.TI":
            return real_member(ts_code=ts_code)
        if query is not None:
            return query("ths_member", ts_code=ts_code)
        if response_kind == "exception":
            raise RuntimeError("injected_member_provider_failure")
        responses: dict[str, object] = {
            "none": None,
            "non_frame": {"error": "invalid_provider_response"},
            "missing_sector": pd.DataFrame({"con_code": ["000001.SZ"]}),
            "missing_stock": pd.DataFrame({"ts_code": [ts_code]}),
            "row_without_columns": pd.DataFrame(index=[0]),
            "wrong_sector": pd.DataFrame({"ts_code": ["885001.TI"], "con_code": ["000001.SZ"]}),
            "null_sector": pd.DataFrame({"ts_code": [None], "con_code": ["000001.SZ"]}),
            "nan_stock": pd.DataFrame({"ts_code": [ts_code], "con_code": [float("nan")]}),
            "blank_stock": pd.DataFrame({"ts_code": [ts_code], "con_code": ["  "]}),
        }
        return responses[response_kind]

    monkeypatch.setattr(loader.pro, "ths_member", malformed_member)

    class Metadata(MetadataManager):
        def __init__(self) -> None:
            super().__init__(metadata_root=str(tmp_path / "metadata"))
            self.updates: list[dict[str, object]] = []
            self.saves = 0

        def update_metadata(self, data_type: DataType, key: str, **kwargs: object) -> None:
            self.updates.append(dict(kwargs))
            super().update_metadata(data_type, key, **kwargs)

        def save(self, data_type: DataType, *, raise_on_error: bool = False) -> None:
            self.saves += 1
            super().save(data_type, raise_on_error=raise_on_error)

    metadata = Metadata()
    MetadataManager.update_metadata(metadata, DataType.THS_MEMBER, "20260201", record_count=1)
    MetadataManager.save(metadata, DataType.THS_MEMBER)
    metadata_path = metadata.metadata_root / "ths_member.meta.json"
    old_metadata = metadata_path.read_bytes()
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    monkeypatch.setattr(core, "data_root", tmp_path, raising=False)
    monkeypatch.setattr(core, "tushare_handler", handler, raising=False)
    monkeypatch.setattr(core, "metadata_manager", metadata, raising=False)
    target = tmp_path / core._get_global_versioned_rel_path(data_type=DataType.THS_MEMBER)
    target.parent.mkdir(parents=True)
    old_bytes = b"ts_code,con_code\n885009.TI,600000.SH\n"
    previous = target.parent / "ths_member_20260201.csv"
    previous.write_bytes(old_bytes)
    if existing_target:
        target.write_bytes(old_bytes)

    for _attempt in range(2):
        result = core.download_global_versioned(DataType.THS_MEMBER, force=True)
        assert result.status.value == "failed"
        assert "885002.TI" in str(result.error_message)
        assert previous.read_bytes() == old_bytes
        assert target.exists() is existing_target
        if existing_target:
            assert target.read_bytes() == old_bytes
        assert metadata.updates == []
        assert metadata.saves == 0
        assert metadata_path.read_bytes() == old_metadata

    if query is not None:
        assert len(http_attempts) == (4 if response_kind == "http_429" else 2)

    monkeypatch.setattr(loader.pro, "ths_member", real_member)
    recovered = core.download_global_versioned(DataType.THS_MEMBER, force=True)
    assert recovered.status.value == "completed"
    pd.testing.assert_frame_equal(
        pd.read_csv(target),
        pd.concat([real_member(ts_code="885001.TI"), real_member(ts_code="885002.TI")], ignore_index=True),
    )
    assert metadata.updates[-1]["record_count"] == 3
    assert metadata.saves == 1
    assert previous.read_bytes() == old_bytes
    persisted_metadata = MetadataManager(metadata_root=str(metadata.metadata_root))
    assert persisted_metadata.get_metadata(DataType.THS_MEMBER, "20260201") is not None
    assert metadata_path.read_bytes() != old_metadata


def test_member_zero_row_response_remains_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(TushareDownloadHandler, "initialize_tushare_loader", lambda self: None)
    monkeypatch.setattr("zservices.data.extensions.tushare_download_handler._wait_api_slot", lambda _name: None)
    handler = TushareDownloadHandler()
    loader = _FakeLoader()
    handler.tushare_loader = _as_tushare_loader(loader)
    real_member = loader.pro.ths_member

    def member_with_empty_sector(*, ts_code: str) -> pd.DataFrame:
        return real_member(ts_code=ts_code) if ts_code == "885001.TI" else pd.DataFrame()

    monkeypatch.setattr(loader.pro, "ths_member", member_with_empty_sector)
    actual = handler.download(DataType.THS_MEMBER)
    assert isinstance(actual, pd.DataFrame)
    pd.testing.assert_frame_equal(actual, real_member(ts_code="885001.TI"))


@pytest.mark.parametrize("api_name", ["daily", "trade_cal", "ths_member"])
@pytest.mark.parametrize("response_kind", ["normal", "empty", "empty_fields", "api_error"])
def test_sdk_http_success_keeps_provider_result_semantics(
    monkeypatch: pytest.MonkeyPatch, api_name: str, response_kind: str,
) -> None:
    columns = [] if response_kind == "empty_fields" else ["ts_code"]
    items = [["000001.SZ"]] if response_kind == "normal" else []
    calls: list[dict[str, object]] = []

    def post(url: str, **kwargs: object) -> requests.Response:
        calls.append({"url": url, **kwargs})
        response = requests.Response()
        response.status_code = 200
        response.url = url
        response._content = json.dumps({
            "code": 2002 if response_kind == "api_error" else 0,
            "msg": "provider_permission_denied",
            "data": {"fields": columns, "items": items},
        }).encode()
        return response

    monkeypatch.setattr(requests, "post", post)
    query = _isolated_sdk_query()
    if response_kind == "api_error":
        with pytest.raises(Exception, match="provider_permission_denied"):
            query(api_name, fields="ts_code", trade_date="20261016")
    else:
        actual = query(api_name, fields="ts_code", trade_date="20261016")
        pd.testing.assert_frame_equal(actual, pd.DataFrame(items, columns=columns))
    assert len(calls) == 1
    assert calls[0]["url"] == f"https://api.waditu.com/dataapi/{api_name}"
    assert calls[0]["timeout"] == 30
    payload = calls[0]["json"]
    assert isinstance(payload, dict)
    assert payload["api_name"] == api_name
    assert payload["fields"] == "ts_code"
    params = payload["params"]
    assert isinstance(params, dict)
    assert params["ts_type_name"] == "https://api.waditu.com/dataapi"
    assert params["trade_date"] == "20261016"


def test_sdk_http_patch_accepts_only_verified_source_and_is_idempotent() -> None:
    source = Path(str(sdk_client.__file__)).read_bytes()
    patched = patched_client_source(source)
    assert sha256(patched).hexdigest() == "297956f54ce7ecd9db3365dc0be8c315a5363accb9d3820acf633b920584bb55"
    assert patched_client_source(patched) == patched
    with pytest.raises(RuntimeError, match="Unrecognized Tushare client source"):
        patched_client_source(source + b"\n# unexpected dependency change\n")
