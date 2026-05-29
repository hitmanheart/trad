"""
文件路径：tests/unit/test_tushare_download_handler_index_minute_30m.py
文件名：test_tushare_download_handler_index_minute_30m.py
文件职责：验证 TushareDownloadHandler 的指数30分钟 idx_mins 专项下载入口。
"""

from __future__ import annotations

from typing import Any, cast

import pandas as pd
import pytest

from share.types import DataType
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


class _DummyPro:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def idx_mins(self, **kwargs: str) -> pd.DataFrame:
        self.calls.append(kwargs)
        return pd.DataFrame(
            [
                {
                    "ts_code": kwargs["ts_code"],
                    "trade_time": "2026-05-20 10:00:00",
                    "close": 100.0,
                }
            ]
        )


class _DummyLoader:
    def __init__(self) -> None:
        self.pro = _DummyPro()
        self.rate_limit_retry_count = 1
        self.base_retry_delay = 1
        self.max_retry_delay = 1

    def _wait_rate_limit(self) -> None:
        return None


def test_index_minute_30m_download_uses_idx_mins_with_fixed_freq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.data.extensions.tushare_download_handler._wait_api_slot",
        lambda api_name: None,
    )

    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    loader = _DummyLoader()
    handler.tushare_loader = cast(Any, loader)

    df = handler.download(
        DataType.INDEX_MINUTE_30M,
        symbol="000300.SH",
        start_date="2026-05-20 09:00:00",
        end_date="2026-05-22 16:00:00",
    )

    assert df is not None
    assert loader.pro.calls == [
        {
            "ts_code": "000300.SH",
            "freq": "30min",
            "start_date": "2026-05-20 09:00:00",
            "end_date": "2026-05-22 16:00:00",
        }
    ]
