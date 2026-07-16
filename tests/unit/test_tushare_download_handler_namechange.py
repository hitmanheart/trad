"""
文件路径：tests/unit/test_tushare_download_handler_namechange.py
文件名：test_tushare_download_handler_namechange.py
文件职责：验证名称变更历史下载会分页拉取全量并去重，避免历史 ST 状态训练数据截断。
"""

from __future__ import annotations

import pandas as pd

from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


class _FakePro:
    def query(self, api_name: str, **kwargs: object) -> pd.DataFrame:
        assert api_name == "namechange"
        offset = int(kwargs.get("offset") or 0)
        if offset == 0:
            return pd.DataFrame(
                {
                    "ts_code": [f"{index:06d}.SZ" for index in range(10_000)],
                    "name": ["A"] * 10_000,
                    "start_date": ["20200101"] * 10_000,
                }
            )
        if offset == 10_000:
            return pd.DataFrame(
                [
                    {"ts_code": "000000.SZ", "name": "A", "start_date": "20200101"},
                    {"ts_code": "010000.SZ", "name": "B", "start_date": "20200101"},
                ]
            )
        return pd.DataFrame()


class _FakeLoader:
    pro = _FakePro()
    _wait_rate_limit = None


def test_namechange_download_paginates_and_deduplicates(monkeypatch) -> None:
    handler = object.__new__(TushareDownloadHandler)
    handler.tushare_loader = _FakeLoader()
    monkeypatch.setattr(handler, "_call_with_retries", lambda **kwargs: kwargs["call"]())

    out = handler._download_stock_namechange()

    assert out is not None
    assert len(out) == 10_001
    assert set(out["ts_code"].tolist()) >= {"000000.SZ", "010000.SZ"}
