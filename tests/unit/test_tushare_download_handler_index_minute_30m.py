"""
文件路径：tests/unit/test_tushare_download_handler_index_minute_30m.py
文件名：test_tushare_download_handler_index_minute_30m.py
文件职责：验证 TushareDownloadHandler 不再触发已退役的指数30分钟 idx_mins 接口。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from share.types import DataType
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


class _DummyPro:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def idx_mins(self, **kwargs: str) -> None:
        self.calls.append(kwargs)
        raise AssertionError("idx_mins must not be called after INDEX_MINUTE_30M retirement")


class _DummyLoader:
    def __init__(self) -> None:
        self.pro = _DummyPro()
        self.rate_limit_retry_count = 1
        self.base_retry_delay = 1
        self.max_retry_delay = 1

    def _wait_rate_limit(self) -> None:
        return None


def test_index_minute_30m_download_is_retired_before_idx_mins_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.data.extensions.tushare_download_handler._wait_api_slot",
        lambda api_name: None,
    )

    handler = TushareDownloadHandler.__new__(TushareDownloadHandler)
    loader = _DummyLoader()
    handler.tushare_loader = cast(Any, loader)

    with pytest.raises(RuntimeError, match="index_minute_30m_retired"):
        handler.download(
            DataType.INDEX_MINUTE_30M,
            symbol="000300.SH",
            start_date="2026-05-20 09:00:00",
            end_date="2026-05-22 16:00:00",
        )

    assert loader.pro.calls == []
