"""
文件路径：tests/unit/zservices/data/test_async_download_type_boundaries.py
文件名：test_async_download_type_boundaries.py
主要功能/职责：验证异步下载扩展的 params/batch result 类型边界，不触发真实下载。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from share.types import DataType
from zservices.data.core.download_types import DownloadResult, DownloadStatus
from zservices.data.extensions.async_download import (
    AsyncDownloadExtension,
    DownloadRequest,
)


class _FakeCoreDownloader:
    def __init__(self) -> None:
        self.calls: list[tuple[DataType, list[str], object, dict[str, object]]] = []

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None,
        params: dict[str, object],
    ) -> DownloadResult:
        self.calls.append((data_type, symbols, date_range, params))
        failed = [symbol for symbol in symbols if symbol.endswith(".FAIL")]
        return DownloadResult(
            status=DownloadStatus.FAILED if failed else DownloadStatus.COMPLETED,
            data_type=data_type.value,
            total_symbols=len(symbols),
            completed_symbols=len(symbols) - len(failed),
            failed_symbols=failed,
        )


@pytest.mark.asyncio
async def test_async_download_collects_typed_batch_result() -> None:
    core = _FakeCoreDownloader()
    extension = AsyncDownloadExtension(core)

    result = await extension.async_download(
        DataType.STOCK,
        ["000001.SZ", "000002.FAIL"],
        batch_size=2,
        source="unit",
    )

    assert result.status == DownloadStatus.FAILED
    assert result.completed_symbols == 1
    assert result.failed_symbols == ["000002.FAIL"]
    assert core.calls[0][3] == {"source": "unit"}


@pytest.mark.asyncio
async def test_batch_download_passes_request_params() -> None:
    core = _FakeCoreDownloader()
    extension = AsyncDownloadExtension()
    extension.set_core_downloader(core)
    request = DownloadRequest(
        data_type=DataType.STOCK,
        symbols=["000001.SZ"],
        params={"force": True},
    )

    results = await extension.batch_download([request])

    assert results[0].status == DownloadStatus.COMPLETED
    assert core.calls[0][3] == {"force": True}
