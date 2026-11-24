"""
文件路径：tests/unit/zservices/data/test_async_download_type_boundaries.py
文件名：test_async_download_type_boundaries.py
主要功能/职责：验证异步下载扩展的 params/batch result 类型边界，不触发真实下载。
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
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
        date_range: tuple[datetime, datetime] | None = None,
        *,
        check_cancelled: Callable[[], None] | None = None,
        **params: object,
    ) -> DownloadResult:
        if check_cancelled is not None:
            check_cancelled()
        self.calls.append((data_type, symbols, date_range, params))
        failed = [symbol for symbol in symbols if symbol.endswith(".FAIL")]
        return DownloadResult(
            status=DownloadStatus.FAILED if failed else DownloadStatus.COMPLETED,
            data_type=data_type.value,
            total_symbols=len(symbols),
            completed_symbols=len(symbols) - len(failed),
            failed_symbols=failed,
        )


class _BlockingCoreDownloader:
    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self.release = threading.Event()
        self.first_call_started = threading.Event()
        self.two_calls_started = threading.Event()
        self.calls = 0
        self.active_by_type: dict[DataType, int] = {}
        self.max_active_by_type: dict[DataType, int] = {}
        self.active_total = 0
        self.max_active_total = 0

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        **params: object,
    ) -> DownloadResult:
        del date_range, params
        with self._state_lock:
            self.calls += 1
            self.active_total += 1
            self.active_by_type[data_type] = self.active_by_type.get(data_type, 0) + 1
            self.max_active_total = max(self.max_active_total, self.active_total)
            self.max_active_by_type[data_type] = max(
                self.max_active_by_type.get(data_type, 0),
                self.active_by_type[data_type],
            )
            self.first_call_started.set()
            if self.calls >= 2:
                self.two_calls_started.set()

        self.release.wait(timeout=2.0)

        with self._state_lock:
            self.active_total -= 1
            self.active_by_type[data_type] -= 1

        return DownloadResult(
            status=DownloadStatus.COMPLETED,
            data_type=data_type.value,
            total_symbols=len(symbols),
            completed_symbols=len(symbols),
        )


class _FailOnceCoreDownloader:
    def __init__(self) -> None:
        self._calls_lock = threading.Lock()
        self.calls = 0

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        **params: object,
    ) -> DownloadResult:
        del date_range, params
        with self._calls_lock:
            self.calls += 1
            call_number = self.calls
        if call_number == 1:
            raise RuntimeError("expected fake-core failure")
        return DownloadResult(
            status=DownloadStatus.COMPLETED,
            data_type=data_type.value,
            total_symbols=len(symbols),
            completed_symbols=len(symbols),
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


@pytest.mark.asyncio
async def test_batch_download_returns_failed_result_for_conflicting_core_key() -> None:
    core = _FakeCoreDownloader()
    extension = AsyncDownloadExtension(core)
    request = DownloadRequest(
        data_type=DataType.STOCK,
        symbols=["000001.SZ"],
        params={"date_range": None},
    )

    results = await extension.batch_download([request])

    assert results[0].status == DownloadStatus.FAILED
    assert results[0].failed_symbols == ["000001.SZ"]
    assert core.calls == []


@pytest.mark.asyncio
async def test_async_download_serializes_same_data_type_for_one_core() -> None:
    core = _BlockingCoreDownloader()
    extension = AsyncDownloadExtension(core)
    task = asyncio.create_task(
        extension.async_download(
            DataType.STOCK,
            ["000001.SZ", "000002.SZ"],
            max_concurrent=2,
            batch_size=1,
        )
    )

    assert await asyncio.to_thread(core.first_call_started.wait, 1.0)
    await asyncio.sleep(0.05)
    assert core.calls == 1
    core.release.set()

    result = await task

    assert result.status == DownloadStatus.COMPLETED
    assert core.calls == 2
    assert core.max_active_by_type[DataType.STOCK] == 1


@pytest.mark.asyncio
async def test_async_download_releases_same_type_lock_after_core_failure() -> None:
    core = _FailOnceCoreDownloader()
    extension = AsyncDownloadExtension(core)

    result = await extension.async_download(
        DataType.STOCK,
        ["000001.SZ", "000002.SZ"],
        max_concurrent=2,
        batch_size=1,
    )

    assert result.status == DownloadStatus.FAILED
    assert result.completed_symbols == 1
    assert len(result.failed_symbols) == 1
    assert core.calls == 2


@pytest.mark.asyncio
async def test_batch_download_keeps_different_data_types_concurrent() -> None:
    core = _BlockingCoreDownloader()
    extension = AsyncDownloadExtension(core)
    task = asyncio.create_task(
        extension.batch_download(
            [
                DownloadRequest(DataType.STOCK, ["000001.SZ"]),
                DownloadRequest(DataType.INDEX_DAILY, ["000001.SH"]),
            ],
            max_concurrent=2,
        )
    )

    assert await asyncio.to_thread(core.two_calls_started.wait, 1.0)
    assert core.max_active_total == 2
    core.release.set()

    results = await task

    assert [result.status for result in results] == [
        DownloadStatus.COMPLETED,
        DownloadStatus.COMPLETED,
    ]
