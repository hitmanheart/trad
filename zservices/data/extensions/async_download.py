"""异步下载扩展

添加异步下载能力.
"""

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Protocol, TypedDict

from share.types import DataType
from zinfra.logging import get_logger
from zservices.data.core.download_types import DownloadResult, DownloadStatus

JsonDict = dict[str, object]

_CORE_DATA_TYPE_LOCKS_GUARD = threading.Lock()
_CORE_DATA_TYPE_LOCKS: dict[tuple[int, str], threading.Lock] = {}


class _CoreDownloader(Protocol):
    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        *,
        check_cancelled: Callable[[], None] | None = None,
        **params: object,
    ) -> DownloadResult: ...


class _BatchDownloadResult(TypedDict):
    completed: list[str]
    failed: list[str]


def _core_data_type_lock(core_downloader: _CoreDownloader, data_type: DataType) -> threading.Lock:
    """Return the process-local lock for one core instance and metadata type."""
    lock_key = (id(core_downloader), data_type.value)
    with _CORE_DATA_TYPE_LOCKS_GUARD:
        return _CORE_DATA_TYPE_LOCKS.setdefault(lock_key, threading.Lock())


def _download_with_data_type_lock(
    core_downloader: _CoreDownloader,
    data_type: DataType,
    symbols: list[str],
    date_range: tuple[datetime, datetime] | None,
    params: JsonDict,
) -> DownloadResult:
    """Serialize same-type writes while preserving cross-type worker parallelism."""
    params = params.copy()
    check_cancelled = params.pop("check_cancelled", None)
    if check_cancelled is not None and not callable(check_cancelled):
        raise TypeError("check_cancelled must be callable")
    with _core_data_type_lock(core_downloader, data_type):
        return core_downloader.download_data(
            data_type,
            symbols,
            date_range,
            check_cancelled=check_cancelled,
            **params,
        )


def _int_param(params: JsonDict, key: str, default: int) -> int:
    value = params.get(key)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


@dataclass
class DownloadRequest:
    """下载请求"""
    data_type: DataType
    symbols: list[str]
    date_range: tuple[datetime, datetime] | None = None
    params: JsonDict = field(default_factory=dict)


@dataclass
class AsyncDownloadResult(DownloadResult):
    """异步下载结果"""
    concurrency_level: int = 1
    batch_size: int = 1


class AsyncDownloadExtension:
    """异步下载扩展

    添加异步下载能力:
    - async/await 支持
    - 并发控制
    - 批量下载

    使用示例:
        extension = AsyncDownloadExtension()

        # 异步下载
        result = await extension.async_download(
            data_type=DataType.STOCK,
            symbols=["000001.SH", "000002.SZ", ...],
            max_concurrent=10
        )

        # 批量下载
        requests = [
            DownloadRequest(DataType.STOCK, ["000001.SH"]),
            DownloadRequest(DataType.FUND_DATA, ["159001.SZ"]),
        ]
        results = await extension.batch_download(requests)
    """

    def __init__(self, core_downloader: _CoreDownloader | None = None) -> None:
        """
        Args:
            core_downloader: 核心下载器实例 (UnifiedDataDownloadCore)
        """
        self.logger = get_logger(__name__)
        self.core_downloader = core_downloader

    def set_core_downloader(self, core_downloader: _CoreDownloader) -> None:
        """设置核心下载器

        Args:
            core_downloader: 核心下载器实例
        """
        self.core_downloader = core_downloader

    async def async_download(
        self,
        data_type: DataType,
        symbols: list[str],
        max_concurrent: int = 10,
        batch_size: int = 100,
        **kwargs: object,
    ) -> AsyncDownloadResult:
        """异步下载数据

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            max_concurrent: 最大并发数
            batch_size: 批次大小
            **kwargs: 其他参数

        Returns:
            AsyncDownloadResult: 异步下载结果
        """
        if not self.core_downloader:
            raise RuntimeError("Core downloader not set. Call set_core_downloader() first.")

        start_time = datetime.now()
        completed: list[str] = []
        failed: list[str] = []

        self.logger.info(
            f"Starting async download: {data_type.value}, "
            f"{len(symbols)} symbols, max_concurrent={max_concurrent}"
        )

        try:
            # 分批处理
            batches = [
                symbols[i:i + batch_size]
                for i in range(0, len(symbols), batch_size)
            ]

            # 创建信号量限制并发
            semaphore = asyncio.Semaphore(max_concurrent)

            # 下载所有批次
            tasks = [
                self._download_batch(
                    batch, data_type, semaphore, **kwargs
                )
                for batch in batches
            ]

            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            # 汇总结果
            for result in batch_results:
                if isinstance(result, Exception):
                    self.logger.error(f"Batch failed: {result}")
                    continue
                if not isinstance(result, dict):
                    self.logger.error(f"Unexpected batch result type: {type(result)}")
                    continue

                completed.extend(result.get("completed", []))
                failed.extend(result.get("failed", []))

            duration = (datetime.now() - start_time).total_seconds()
            status = DownloadStatus.COMPLETED if not failed else DownloadStatus.FAILED

            return AsyncDownloadResult(
                status=status,
                data_type=data_type.value,
                total_symbols=len(symbols),
                completed_symbols=len(completed),
                failed_symbols=failed,
                duration_seconds=duration,
                concurrency_level=max_concurrent,
                batch_size=batch_size
            )

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            duration = (datetime.now() - start_time).total_seconds()
            self.logger.error(f"Async download failed: {e}")

            return AsyncDownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=len(symbols),
                completed_symbols=len(completed),
                failed_symbols=failed,
                duration_seconds=duration,
                error_message=str(e),
                concurrency_level=max_concurrent,
                batch_size=batch_size
            )

    async def _download_batch(
        self,
        batch: list[str],
        data_type: DataType,
        semaphore: asyncio.Semaphore,
        **kwargs: object,
    ) -> _BatchDownloadResult:
        """下载单个批次

        Args:
            batch: 股票代码批次
            data_type: 数据类型
            semaphore: 信号量控制并发
            **kwargs: 其他参数

        Returns:
            dict: 批次结果 {"completed": [...], "failed": [...]}
        """
        async with semaphore:
            if self.core_downloader is None:
                raise RuntimeError("Core downloader not set. Call set_core_downloader() first.")

            # 在线程池中运行同步下载
            loop = asyncio.get_event_loop()

            try:
                params: JsonDict = {str(key): value for key, value in kwargs.items()}
                result = await loop.run_in_executor(
                    None,
                    partial(
                        _download_with_data_type_lock,
                        self.core_downloader,
                        data_type,
                        batch,
                        None,
                        params,
                    ),
                )

                failed_symbols = getattr(result, "failed_symbols", [])
                if not isinstance(failed_symbols, list):
                    failed_symbols = []
                failed_symbol_list = [str(symbol) for symbol in failed_symbols]
                if result.status == DownloadStatus.FAILED and (
                    not failed_symbol_list or result.completed_symbols + len(failed_symbol_list) != len(batch)
                ):
                    return {"completed": [], "failed": batch}
                return {
                    "completed": [
                        symbol for symbol in batch
                        if symbol not in failed_symbol_list
                    ],
                    "failed": failed_symbol_list,
                }

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error(f"Batch download failed: {e}")
                return {
                    "completed": [],
                    "failed": batch
                }

    async def batch_download(
        self,
        download_requests: list[DownloadRequest],
        max_concurrent: int = 5,
    ) -> list[DownloadResult]:
        """批量下载多个数据类型

        Args:
            download_requests: 下载请求列表
            max_concurrent: 最大并发数

        Returns:
            list[DownloadResult]: 下载结果列表
        """
        if not self.core_downloader:
            raise RuntimeError("Core downloader not set. Call set_core_downloader() first.")

        self.logger.info(f"Starting batch download: {len(download_requests)} requests")

        # 创建信号量限制并发
        semaphore = asyncio.Semaphore(max_concurrent)

        # 下载所有请求
        tasks = [
            self._download_request(request, semaphore)
            for request in download_requests
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 处理异常
        processed_results: list[DownloadResult] = []
        for i, result in enumerate(results):
            if isinstance(result, DownloadResult):
                processed_results.append(result)
                continue

            self.logger.error(f"Request {i} failed: {result}")
            processed_results.append(
                DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=download_requests[i].data_type.value,
                    total_symbols=len(download_requests[i].symbols),
                    completed_symbols=0,
                    failed_symbols=download_requests[i].symbols,
                    error_message=str(result)
                )
            )

        return processed_results

    async def _download_request(
        self,
        request: DownloadRequest,
        semaphore: asyncio.Semaphore,
    ) -> DownloadResult:
        """下载单个请求

        Args:
            request: 下载请求
            semaphore: 信号量控制并发

        Returns:
            DownloadResult: 下载结果
        """
        async with semaphore:
            if self.core_downloader is None:
                raise RuntimeError("Core downloader not set. Call set_core_downloader() first.")

            # 在线程池中运行同步下载
            loop = asyncio.get_event_loop()

            try:
                result = await loop.run_in_executor(
                    None,
                    partial(
                        _download_with_data_type_lock,
                        self.core_downloader,
                        request.data_type,
                        request.symbols,
                        request.date_range,
                        request.params,
                    ),
                )

                return result

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                self.logger.error(f"Download request failed: {e}")
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=request.data_type.value,
                    total_symbols=len(request.symbols),
                    completed_symbols=0,
                    failed_symbols=request.symbols,
                    error_message=str(e)
                )

    async def download_with_retry(
        self,
        data_type: DataType,
        symbols: list[str],
        max_retries: int = 3,
        retry_delay: float = 1.0,
        **kwargs: object,
    ) -> AsyncDownloadResult:
        """带重试的异步下载

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            max_retries: 最大重试次数
            retry_delay: 重试延迟(秒)
            **kwargs: 其他参数

        Returns:
            AsyncDownloadResult: 下载结果
        """
        last_error = None
        retry_params: JsonDict = {str(key): value for key, value in kwargs.items()}
        max_concurrent = _int_param(retry_params, "max_concurrent", 10)
        batch_size = _int_param(retry_params, "batch_size", 100)
        passthrough_params = {
            key: value
            for key, value in retry_params.items()
            if key not in {"max_concurrent", "batch_size"}
        }

        for attempt in range(max_retries):
            try:
                result = await self.async_download(
                    data_type=data_type,
                    symbols=symbols,
                    max_concurrent=max_concurrent,
                    batch_size=batch_size,
                    **passthrough_params,
                )

                # 如果成功或部分成功,返回结果
                if result.status in [DownloadStatus.COMPLETED, DownloadStatus.FAILED]:
                    if attempt > 0:
                        self.logger.info(
                            f"Download succeeded after {attempt + 1} attempts"
                        )
                    return result

            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                last_error = e
                self.logger.warning(
                    f"Download attempt {attempt + 1}/{max_retries} failed: {e}"
                )

                if attempt < max_retries - 1:
                    await asyncio.sleep(retry_delay)

        # 所有重试都失败
        self.logger.error(f"Download failed after {max_retries} attempts")
        return AsyncDownloadResult(
            status=DownloadStatus.FAILED,
            data_type=data_type.value,
            total_symbols=len(symbols),
            completed_symbols=0,
            failed_symbols=symbols,
            error_message=f"Failed after {max_retries} retries: {last_error}",
            concurrency_level=max_concurrent,
            batch_size=batch_size,
        )
