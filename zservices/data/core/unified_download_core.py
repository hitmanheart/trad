"""数据下载核心层

提供最基础的数据下载功能:
- 缺口分析
- 数据下载
- 数据验证
- 错误处理

不包含任务管理、断点续传等高级功能.
"""

import hashlib
import logging
import os
import re
import shutil
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NotRequired, SupportsFloat, SupportsIndex, TextIO, TypedDict, cast

import pandas as pd

from config.data_download_config import DEFAULT_INDEX_SYMBOLS
from config.path_manager import PathManager
from share.types import DataType
from share.utils.tradability_snapshot_loaders import (
    read_same_day_stock_symbols,
    require_stk_limit_snapshot,
    require_suspend_snapshot,
)
from trad_data.data_validation_utils import (
    filter_valid_index_daily_ohlcv_rows,
    sanitize_index_daily_ohlcv_frame,
)
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.base.unified_base_manager import UnifiedManager
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zinfra.persistence.unified_data_manager import get_unified_data_manager
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.data.core.cyq_perf_completeness import (
    assess_cyq_perf_frame,
    cyq_perf_completeness_error,
)
from zservices.data.core.download_types import (
    DownloadResult,
    DownloadStatus,
    GapAnalysisError,
    GapAnalysisResult,
    GapInfo,
    JsonDict,
    JsonRows,
    ValidationReport,
)
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.core.ths_daily_completeness import (
    is_ths_daily_complete,
    validate_ths_daily_frame,
)
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler
from zservices.data.gap_analysis_service import GapAnalysisService

DOWNLOAD_RESULT_REPORT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
DOWNLOAD_BEST_EFFORT_EXCEPTIONS = DOWNLOAD_RESULT_REPORT_EXCEPTIONS + (ImportError,)
DOWNLOAD_SINGLE_SYMBOL_EXCEPTIONS = DOWNLOAD_BEST_EFFORT_EXCEPTIONS
INDEX_MINUTE_30M_TIME_GRID_VERSION = "cn_a_share_index_30m_v1"
MARGIN_EXPECTED_EXCHANGES = ("SH", "SZ", "BJ")
MARGIN_BEIJING_EXCHANGE_START = "20211115"


class _DualStorageSpec(TypedDict):
    snapshot_rel_path: Callable[[str], str]
    symbol_rel_path: Callable[[str], str]
    symbol_col: str
    date_col: str
    date_value: Callable[[str], str]
    snapshot_date_col: NotRequired[str]
    prepare_symbol_rows: NotRequired[Callable[[pd.DataFrame, str], pd.DataFrame]]
    symbol_store_date_format: NotRequired[str]


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _int_or_zero(value: object) -> int:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsIndex)):
            return int(value)
        if isinstance(value, SupportsFloat):
            return int(float(value))
    except (TypeError, ValueError):
        return 0
    return 0


def _dict_or_empty(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _deduplicate_symbol_store_dates(
    frame: pd.DataFrame,
    *,
    date_col: str,
) -> pd.DataFrame:
    """Keep the last row for each normalized symbol-store date.

    Date snapshots are the source of truth for one row per symbol/date.  A
    stale symbol store or a repeated snapshot conversion must therefore be
    repaired at the conversion boundary instead of being passed downstream.
    """
    if frame.empty or date_col not in frame.columns:
        return frame
    out = frame.copy()
    raw_dates = out[date_col].astype(str).str.strip()
    parsed_dates = pd.to_datetime(raw_dates, format="mixed", errors="coerce")
    normalized_dates = parsed_dates.dt.strftime("%Y-%m-%d")
    dedupe_keys = normalized_dates.where(
        parsed_dates.notna(),
        "__raw_date__" + raw_dates,
    )
    keep_mask = ~dedupe_keys.duplicated(keep="last")
    out[date_col] = parsed_dates.dt.strftime("%Y%m%d").where(parsed_dates.notna(), raw_dates)
    return out.loc[keep_mask].reset_index(drop=True)


def _drop_replaced_symbol_store_dates(
    frame: pd.DataFrame, *, date_col: str, trade_dates: Sequence[str],
) -> pd.DataFrame:
    """Compare calendar days across stored formats, preserving unknown dates."""
    dates = pd.to_datetime(frame[date_col].astype(str), format="mixed", errors="coerce")
    replacements = pd.to_datetime(pd.Series(trade_dates), format="mixed", errors="coerce").dropna()
    return frame[~dates.dt.strftime("%Y%m%d").isin(replacements.dt.strftime("%Y%m%d"))]


class UnifiedDataDownloadCore(UnifiedManager):
    """统一数据下载核心

    提供最基础的数据下载功能,不依赖MongoDB或其他外部服务.

    核心功能:
    1. 缺口分析 - 分析数据缺失情况
    2. 数据下载 - 下载指定数据
    3. 数据验证 - 验证数据质量
    4. 错误处理 - 统一的错误处理

    设计原则:
    - 无外部依赖 (除配置和数据管理器)
    - 同步API (不使用async/await)
    - 简单直接的接口
    """

    def __init__(
        self,
        name: str | None = None,
        manager_name: str | None = None,
        config: object | None = None,
        config_manager: object | None = None,
        logger: logging.Logger | None = None,
        logger_name: str | None = None,
        auto_initialize: bool = True,
        *,
        gap_analysis_service: GapAnalysisService,
        **init_kwargs: object,
    ) -> None:
        """构造短生命周期下载 core，并接收组合根拥有的 Gap singleton。"""
        self.gap_analysis_service = gap_analysis_service
        super().__init__(
            name=name,
            manager_name=manager_name,
            config=config,
            config_manager=config_manager,
            logger=logger,
            logger_name=logger_name,
            auto_initialize=auto_initialize,
            **init_kwargs,
        )

    def _initialize_impl(self, **kwargs) -> None:
        """初始化核心下载器"""
        # logger 由基类 UnifiedManager 提供，不需要重新赋值

        # 添加 config_manager 属性（指向 _config）
        self.config_manager = self._config

        # 核心组件
        self.stock_pool_manager = StockPoolManager(self.config_manager)
        self.data_manager = get_unified_data_manager()
        self.validation_framework = DataValidationFramework()

        # 新架构组件
        pm = PathManager()
        self.metadata_manager = MetadataManager(metadata_root=str(pm.get_data_dir("metadata")))
        self.tushare_handler = TushareDownloadHandler()

        # 数据存储根目录
        self.data_root = pm.get_data_dir("raw")

        # 错误处理配置
        self.fail_fast = self.get_config_value("downloader.fail_fast", True)

        self.logger.info("UnifiedDataDownloadCore initialized")

    def _ensure_target_parent_writable(self, *, full_path: Path, data_type: DataType) -> None:
        """在真正请求外部数据前，先校验目标目录可写。"""
        parent = full_path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"target_parent_prepare_failed:{data_type.value}:{parent.as_posix()}:{exc}"
            ) from exc

        if not os.access(parent, os.W_OK):
            raise RuntimeError(
                "target_path_not_writable:"
                f"{data_type.value}:{parent.as_posix()}; "
                "likely running a write task in a read-only runner "
                "(e.g. scheduler_iofast/heavy) or against a read-only mount"
            )

    # ==================== 缺口分析 ====================

    def analyze_gaps(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        trace_id: str | None = None,
    ) -> GapAnalysisResult:
        """分析数据缺口

        Args:
            data_type: 数据类型
            symbols: 股票代码列表,None则自动获取
            use_full_market: 是否使用全量市场数据
            trace_id: 追踪ID

        Returns:
            GapAnalysisResult: 缺口分析结果

        Raises:
            GapAnalysisError: 分析失败
        """
        try:
            # 1. 获取股票列表
            if symbols is None:
                symbols = self._get_symbols(data_type, use_full_market)

            if not symbols:
                raise GapAnalysisError(f"无法获取{data_type.value}的股票列表")

            # 2. 调用缺口分析服务
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                data_type=data_type,
                use_full_market=use_full_market,
                trace_id=trace_id or self._generate_trace_id()
            )

            # 3. 转换为标准格式
            return GapAnalysisResult(
                data_type=data_type.value,
                symbols=symbols,
                gaps=[
                    GapInfo(
                        symbol=gap.symbol,
                        start_date=gap.start_date,
                        end_date=gap.end_date,
                        gap_days=(
                            (datetime.strptime(gap.end_date, "%Y-%m-%d") -
                             datetime.strptime(gap.start_date, "%Y-%m-%d")).days
                            if isinstance(gap.start_date, str) else 0
                        )
                    )
                    for gap in gap_result.gaps
                ],
                total_gaps=len(gap_result.gaps),
                estimated_time_minutes=getattr(gap_result, "estimated_time_minutes", 0.0),
                estimated_volume_mb=getattr(gap_result, "estimated_volume_mb", 0),
                trace_id=trace_id
            )

        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS + (GapAnalysisError,) as e:
            self.logger.error(f"Gap analysis failed: {e}")
            raise GapAnalysisError(f"缺口分析失败: {e}") from e

    # ==================== 数据下载 ====================

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
        *,
        check_cancelled: Callable[[], None] | None = None,
        **kwargs
    ) -> DownloadResult:
        """下载数据

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            date_range: 日期范围 (start, end)
            **kwargs: 其他参数

        Returns:
            DownloadResult: 下载结果
        """
        start_time = datetime.now()
        completed = []
        failed = []

        try:
            self.logger.info(
                f"Starting download: {data_type.value}, {len(symbols)} symbols"
            )

            for i, symbol in enumerate(symbols):
                if check_cancelled is not None:
                    check_cancelled()
                try:
                    self._download_single_symbol(
                        data_type, symbol, date_range, check_cancelled=check_cancelled, **kwargs
                    )
                    completed.append(symbol)

                    if (i + 1) % 10 == 0:
                        self.logger.info(
                            f"Progress: {i + 1}/{len(symbols)} "
                            f"({(i + 1) / len(symbols) * 100:.1f}%)"
                        )

                except DOWNLOAD_SINGLE_SYMBOL_EXCEPTIONS as e:
                    self.logger.error(f"Failed to download {symbol}: {e}")
                    failed.append(symbol)

                    # 单标的技术指标空响应属于可重试的局部失败；继续处理其余
                    # 标的，避免一个停牌/新上市标的中断整批下载。
                    technical_empty = (
                        data_type == DataType.STOCK_TECHNICAL
                        and "empty provider result for symbol range" in str(e)
                    )
                    if self.fail_fast and not technical_empty:
                        raise

            duration = (datetime.now() - start_time).total_seconds()
            status = DownloadStatus.COMPLETED if not failed else DownloadStatus.FAILED

            return DownloadResult(
                status=status,
                data_type=data_type.value,
                total_symbols=len(symbols),
                completed_symbols=len(completed),
                failed_symbols=failed,
                duration_seconds=duration
            )

        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            duration = (datetime.now() - start_time).total_seconds()
            self.logger.error(f"Download failed: {e}")

            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=len(symbols),
                completed_symbols=len(completed),
                failed_symbols=failed,
                duration_seconds=duration,
                error_message=str(e)
            )

    def download_global_versioned(
        self,
        data_type: DataType,
        *,
        force: bool = False,
        check_cancelled: Callable[[], None] | None = None,
    ) -> DownloadResult:
        """下载 global_versioned 类型数据（例如 stock_basic / macro）。

        说明：
        - global_versioned 不依赖 symbols；每次下载生成一个带版本日期的文件。
        - force 跳过复用检查，只重新发布本次选定的版本路径。
        - DataType.MACRO 复用该入口，但写入自然年分区文件，不生成运行日版本快照。
        """
        start_time = datetime.now()
        try:
            if check_cancelled is not None:
                check_cancelled()
            if data_type == DataType.MACRO:
                return self._download_macro_yearly(
                    force=force, start_time=start_time, check_cancelled=check_cancelled
                )

            # 以 `今日版本` 作为写入目标是否存在的判断依据
            rel_path = self._get_global_versioned_rel_path(data_type=data_type)
            full_path = self.data_root / rel_path
            version = self._extract_global_versioned_key(full_path.name) or start_time.strftime(
                "%Y%m%d"
            )
            # A zero-byte target is not a reusable snapshot.  Treat it like a
            # missing file so the provider is retried instead of publishing a
            # false completed/metadata state after an interrupted write.
            existing_reusable = full_path.exists() and full_path.stat().st_size > 0
            if existing_reusable and not force:
                # Non-empty bytes are not enough: a truncated/invalid CSV must
                # not be reused as a successful global snapshot.
                try:
                    import pandas as pd

                    existing_df = pd.read_csv(full_path)
                    existing_reusable = not existing_df.empty and len(existing_df.columns) > 0
                except (OSError, TypeError, ValueError, ImportError):
                    existing_reusable = False
            if existing_reusable and not force:
                # Rebuild read-side metadata from the existing file.  Writing
                # record_count=0 here used to make a valid reused snapshot look
                # empty in UI/statistics even though the file was non-empty.
                if check_cancelled is not None:
                    check_cancelled()
                self._update_snapshot_metadata_from_file(
                    data_type=data_type,
                    key=version,
                    file_path=rel_path,
                    start_date=version,
                    end_date=version,
                )
                return DownloadResult(
                    status=DownloadStatus.COMPLETED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=1,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    metadata={
                        "skipped": True,
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": int(len(existing_df)),
                        "file_size_kb": round(full_path.stat().st_size / 1024.0, 2),
                    },
                )

            self._ensure_target_parent_writable(full_path=full_path, data_type=data_type)
            df = self.tushare_handler.download(data_type=data_type)
            if check_cancelled is not None:
                check_cancelled()
            # Fail-fast (business semantics): for global_versioned data, an empty
            # provider result is NOT a successful download. This prevents "success
            # recorded but file is 0 bytes / unreadable" false capabilities.
            if df is None or getattr(df, "empty", True):
                # Best-effort cleanup: remove 0-byte artifacts from previous runs.
                try:
                    if full_path.exists() and full_path.stat().st_size == 0:
                        full_path.unlink()
                except (RuntimeError, OSError, TypeError, ValueError):
                    pass
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message=(
                        f"empty provider result for global_versioned: {data_type.value}"
                    ),
                )

            publication = self._publish_csv(
                df=df,
                full_path=full_path,
                check_cancelled=check_cancelled,
                record_publication=data_type in {DataType.THS_INDEX, DataType.THS_MEMBER},
            )
            publication_fields = (
                {"snapshot_publication": publication} if publication is not None else {}
            )
            # Board publication needs the CSV and its corresponding metadata on disk.
            try:
                file_size_kb = (
                    round(full_path.stat().st_size / 1024.0, 2) if full_path.exists() else 0.0
                )
                self.metadata_manager.update_metadata(
                    data_type=data_type,
                    key=version,
                    file_path=rel_path,
                    start_date=version,
                    end_date=version,
                    record_count=int(len(df)),
                    file_size_kb=file_size_kb,
                    downloaded=True,
                    **publication_fields,
                )
                if publication is not None:
                    self.metadata_manager.save(data_type, raise_on_error=True)
                else:
                    self.metadata_manager.save(data_type)
            except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as exc:
                if publication is not None:
                    raise RuntimeError(f"board snapshot publication metadata save failed: {rel_path}") from exc
            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=1,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "relative_path": rel_path,
                    "file_path": str(full_path),
                    "record_count": int(len(df)),
                },
            )
        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=str(e),
            )

    def _download_macro_yearly(
        self,
        *,
        force: bool,
        start_time: datetime,
        check_cancelled: Callable[[], None] | None = None,
    ) -> DownloadResult:
        """下载 macro_v2 并按自然年分区写入。

        宏观数据是历史事实表，不使用运行日版本快照；仍复用
        `download_global_versioned(DataType.MACRO)` 入口以保持 UI/调度链路稳定。
        """
        try:
            refresh_mode = "force" if force else "refresh"
            df = self.tushare_handler.download(data_type=DataType.MACRO)
            if check_cancelled is not None:
                check_cancelled()
            if df is None or getattr(df, "empty", True):
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=DataType.MACRO.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message="empty provider result for macro yearly",
                )
            if "period" not in df.columns:
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=DataType.MACRO.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message="macro yearly missing required column: period",
                )

            out = df.copy()
            out["_year"] = out["period"].astype(str).str.slice(0, 4)
            out = out[out["_year"].str.fullmatch(r"\d{4}", na=False)].copy()
            if out.empty:
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=DataType.MACRO.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message="macro yearly no valid period year",
                )

            yearly_dir = self.data_root / "macro" / "yearly"
            self._ensure_target_parent_writable(
                full_path=yearly_dir / "write_guard.tmp",
                data_type=DataType.MACRO,
            )
            yearly_dir.mkdir(parents=True, exist_ok=True)

            written: list[dict[str, object]] = []
            for year, group in out.groupby("_year", sort=True):
                rel_path = f"macro/yearly/{year}_macro.csv"
                full_path = self.data_root / rel_path

                clean = group.drop(columns=["_year"]).sort_values(
                    by=["period", "frequency", "api_name", "indicator_name"],
                    kind="mergesort",
                )
                clean.to_csv(full_path, index=False, encoding="utf-8")
                file_size_kb = round(full_path.stat().st_size / 1024.0, 2)
                self.metadata_manager.update_metadata(
                    data_type=DataType.MACRO,
                    key=str(year),
                    file_path=rel_path,
                    start_date=f"{year}0101",
                    end_date=f"{year}1231",
                    record_count=int(len(clean)),
                    file_size_kb=file_size_kb,
                    downloaded=True,
                )
                written.append(
                    {
                        "year": str(year),
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": int(len(clean)),
                        "file_size_kb": file_size_kb,
                    }
                )

            self.metadata_manager.save(DataType.MACRO)
            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=DataType.MACRO.value,
                total_symbols=1,
                completed_symbols=1,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "storage_layout": "macro_yearly",
                    "refresh_mode": refresh_mode,
                    "written_files": written,
                    "record_count": sum(_int_or_zero(item.get("record_count", 0)) for item in written),
                },
            )
        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=DataType.MACRO.value,
                total_symbols=1,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=str(e),
            )

    def download_date_snapshot(
        self,
        data_type: DataType,
        *,
        trade_date: str,
        force: bool = False,
        expected_symbols: Sequence[str] | None = None,
        check_cancelled: Callable[[], None] | None = None,
    ) -> DownloadResult:
        """按交易日下载 date snapshot（日期版本文件）。

        约束：
        - date snapshot 覆盖写入（force=True）；
        - 不引入新命名口径（文件路径/命名必须对齐既有落盘事实）。
        """
        start_time = datetime.now()
        trade_date_yyyymmdd = trade_date.replace("-", "")
        rel_path = self._get_snapshot_rel_path(data_type=data_type, trade_date=trade_date_yyyymmdd)
        full_path = self.data_root / rel_path

        if data_type == DataType.CYQ_PERF and expected_symbols is None:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=0,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message="cyq_perf_expected_symbols_required",
            )

        def _allow_empty_snapshot(dt: DataType) -> bool:
            # Event-driven snapshots: empty provider result can be a legitimate "no_data" day.
            return dt in {DataType.DRAGON_TIGER_LIST, DataType.INSTITUTIONAL_FLOW}

        def _empty_snapshot_df(dt: DataType) -> pd.DataFrame:
            import pandas as pd

            if dt == DataType.DRAGON_TIGER_LIST:
                cols = [
                    "trade_date",
                    "ts_code",
                    "name",
                    "close",
                    "pct_change",
                    "turnover_rate",
                    "amount",
                    "l_sell",
                    "l_buy",
                    "l_amount",
                    "net_amount",
                    "net_rate",
                    "amount_rate",
                    "float_values",
                    "reason",
                ]
                return pd.DataFrame(columns=cols)
            if dt == DataType.INSTITUTIONAL_FLOW:
                cols = ["ts_code", "trade_date", "price", "vol", "amount", "buyer", "seller"]
                return pd.DataFrame(columns=cols)
            # Fallback: keep it explicit to avoid silent schema drift.
            return pd.DataFrame()

        try:
            if check_cancelled is not None:
                check_cancelled()
            # share_capital：不直接请求 API；复用 stock_fundamental 的 daily_basic 快照派生。
            # 约束：必须先存在同日的 fundamental snapshot，否则 fail-fast。
            if data_type == DataType.SHARE_CAPITAL:
                return self._derive_share_capital_snapshot_from_fundamental_snapshot(
                    trade_date_yyyymmdd=trade_date_yyyymmdd,
                    force=force,
                    start_time=start_time,
                    check_cancelled=check_cancelled,
                )

            limit_symbols: set[str] = set()
            if data_type == DataType.STK_LIMIT:
                stock_path = self.data_root / self._get_snapshot_rel_path(
                    data_type=DataType.STOCK, trade_date=trade_date_yyyymmdd,
                )
                limit_symbols = read_same_day_stock_symbols(stock_path, trade_date_yyyymmdd)

            # Treat 0-byte and known-partial margin artifacts as missing.  A
            # previous partial response must be retried, otherwise the
            # scheduler would report a false success without contacting the
            # provider again.
            existing_reusable = full_path.exists() and full_path.stat().st_size > 0
            existing_snapshot_present = existing_reusable
            if existing_reusable and not force and data_type in {DataType.STOCK, DataType.INDEX_DAILY}:
                try:
                    existing_frame = pd.read_csv(
                        full_path,
                        usecols=None if data_type == DataType.INDEX_DAILY else ["trade_date"],
                        dtype={"trade_date": "string"},
                    )
                    self._require_ohlcv_snapshot_trade_date(
                        existing_frame, data_type=data_type, trade_date_yyyymmdd=trade_date_yyyymmdd,
                    )
                    if data_type == DataType.INDEX_DAILY:
                        valid_rows = filter_valid_index_daily_ohlcv_rows(existing_frame)
                        self._require_index_daily_snapshot_coverage(valid_rows, trade_date_yyyymmdd)
                        existing_reusable = len(valid_rows) == len(existing_frame)
                except DOWNLOAD_RESULT_REPORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and not force and data_type == DataType.STK_LIMIT:
                try:
                    require_stk_limit_snapshot(
                        pd.read_csv(full_path, dtype={"date": "string"}),
                        trade_date_yyyymmdd,
                        limit_symbols,
                    )
                except DOWNLOAD_RESULT_REPORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and not force and data_type == DataType.SUSPEND:
                try:
                    require_suspend_snapshot(pd.read_csv(full_path, dtype="string"), trade_date_yyyymmdd)
                except DOWNLOAD_RESULT_REPORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and not force and data_type == DataType.DRAGON_TIGER_LIST:
                try:
                    existing_identity = pd.read_csv(
                        full_path, usecols=["trade_date", "ts_code"], dtype="string",
                    )
                    self._require_dragon_tiger_snapshot_trade_date(existing_identity, trade_date_yyyymmdd)
                except DOWNLOAD_RESULT_REPORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and data_type == DataType.MARGIN:
                try:
                    existing_df = pd.read_csv(full_path, dtype={"date": "string"})
                    self._require_margin_snapshot_trade_date(existing_df, trade_date_yyyymmdd)
                    _, _, existing_missing = self._margin_exchange_coverage(
                        existing_df, trade_date_yyyymmdd
                    )
                    existing_reusable = not existing_missing
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and data_type == DataType.THS_DAILY:
                try:
                    existing_reusable = is_ths_daily_complete(
                        data_root=self.data_root,
                        trade_date=trade_date_yyyymmdd,
                        frame=pd.read_csv(full_path),
                    )
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and data_type == DataType.CYQ_PERF and expected_symbols is not None:
                try:
                    existing_result = assess_cyq_perf_frame(
                        frame=pd.read_csv(full_path),
                        expected_symbols=expected_symbols,
                        trade_date=trade_date_yyyymmdd,
                    )
                    existing_reusable = existing_result["status"] == "complete"
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    existing_reusable = False
            if existing_reusable and not force:
                if check_cancelled is not None:
                    check_cancelled()
                self._update_snapshot_metadata_from_file(
                    data_type=data_type,
                    key=trade_date_yyyymmdd,
                    file_path=rel_path,
                    start_date=trade_date_yyyymmdd,
                    end_date=trade_date_yyyymmdd,
                )
                return DownloadResult(
                    status=DownloadStatus.COMPLETED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=1,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    metadata={
                        "skipped": True,
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": 0,
                    },
                )

            self._ensure_target_parent_writable(full_path=full_path, data_type=data_type)
            df_raw = self.tushare_handler.download(
                data_type=data_type, trade_date=trade_date_yyyymmdd
            )
            if check_cancelled is not None:
                check_cancelled()
            # Fail-fast (business semantics): for trade-date snapshots that are
            # expected on every trading day (e.g. stock_fundamental), an empty
            # provider result should be a FAILED download (not a "completed"
            # empty file). This avoids downstream parse errors like
            # "No columns to parse from file" and prevents fake success.
            if df_raw is None or getattr(df_raw, "empty", True):
                if isinstance(df_raw, pd.DataFrame) and _allow_empty_snapshot(data_type):
                    df = _empty_snapshot_df(data_type)
                    if existing_snapshot_present:
                        existing = pd.read_csv(full_path, nrows=1)
                        if not existing.empty or not {"trade_date", "ts_code"}.issubset(existing.columns):
                            raise ValueError(
                                f"empty event response cannot replace existing snapshot: "
                                f"{data_type.value}/{trade_date_yyyymmdd}"
                            )
                        if check_cancelled is not None:
                            check_cancelled()
                    else:
                        self._publish_csv(df=df, full_path=full_path, check_cancelled=check_cancelled)
                    self._update_snapshot_metadata(
                        data_type=data_type,
                        key=trade_date_yyyymmdd,
                        df=df,
                        file_path=rel_path,
                        start_date=trade_date_yyyymmdd,
                        end_date=trade_date_yyyymmdd,
                    )
                    return DownloadResult(
                        status=DownloadStatus.COMPLETED,
                        data_type=data_type.value,
                        total_symbols=1,
                        completed_symbols=1,
                        duration_seconds=(datetime.now() - start_time).total_seconds(),
                        metadata={
                            "relative_path": rel_path,
                            "file_path": str(full_path),
                            "record_count": 0,
                            "no_data": True,
                        },
                    )
                try:
                    if full_path.exists() and full_path.stat().st_size == 0:
                        full_path.unlink()
                except (RuntimeError, OSError, TypeError, ValueError):
                    pass
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message=(
                        "empty provider result for trade_date snapshot: "
                        f"{data_type.value}/{trade_date_yyyymmdd}"
                    ),
                )

            df = self._normalize_snapshot_df(
                data_type=data_type,
                df=df_raw,
                trade_date_yyyymmdd=trade_date_yyyymmdd,
            )
            if data_type == DataType.INDEX_DAILY:
                self._require_index_daily_snapshot_coverage(df, trade_date_yyyymmdd)
            if data_type == DataType.STK_LIMIT:
                require_stk_limit_snapshot(df, trade_date_yyyymmdd, limit_symbols)
            if data_type == DataType.SUSPEND:
                require_suspend_snapshot(df, trade_date_yyyymmdd)
            if df is None or getattr(df, "empty", True) or len(getattr(df, "columns", [])) == 0:
                # A nonempty provider response that failed normalization is invalid.
                try:
                    if full_path.exists() and full_path.stat().st_size == 0:
                        full_path.unlink()
                except (RuntimeError, OSError, TypeError, ValueError):
                    pass
                return DownloadResult(
                    status=DownloadStatus.FAILED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    error_message=(
                        "normalized snapshot is empty/invalid: "
                        f"{data_type.value}/{trade_date_yyyymmdd}"
                    ),
                )
            if data_type == DataType.MARGIN:
                self._require_margin_snapshot_trade_date(df, trade_date_yyyymmdd)
                observed, expected, missing = self._margin_exchange_coverage(
                    df, trade_date_yyyymmdd
                )
                if missing:
                    # Never publish a partial exchange response.  Leaving an
                    # existing file untouched allows a later scheduled retry
                    # to replace it only after complete coverage is available.
                    return DownloadResult(
                        status=DownloadStatus.FAILED,
                        data_type=data_type.value,
                        total_symbols=1,
                        completed_symbols=0,
                        duration_seconds=(datetime.now() - start_time).total_seconds(),
                        error_message=(
                            "incomplete exchange coverage for trade_date snapshot: "
                            f"{data_type.value}/{trade_date_yyyymmdd}; "
                            f"observed={','.join(observed) or 'none'}; "
                            f"expected={','.join(expected)}; "
                            f"missing={','.join(missing)}"
                        ),
                    )
            if data_type == DataType.THS_DAILY:
                completeness_error = validate_ths_daily_frame(
                    data_root=self.data_root,
                    trade_date=trade_date_yyyymmdd,
                    frame=df,
                )
                if completeness_error:
                    return DownloadResult(
                        status=DownloadStatus.FAILED,
                        data_type=data_type.value,
                        total_symbols=1,
                        completed_symbols=0,
                        duration_seconds=(datetime.now() - start_time).total_seconds(),
                        error_message=completeness_error,
                    )
            if data_type == DataType.CYQ_PERF and expected_symbols is not None:
                completeness = assess_cyq_perf_frame(
                    frame=df,
                    expected_symbols=expected_symbols,
                    trade_date=trade_date_yyyymmdd,
                )
                if completeness["status"] != "complete":
                    return DownloadResult(
                        status=DownloadStatus.FAILED,
                        data_type=data_type.value,
                        total_symbols=1,
                        completed_symbols=0,
                        duration_seconds=(datetime.now() - start_time).total_seconds(),
                        error_message=cyq_perf_completeness_error(
                            trade_date=trade_date_yyyymmdd,
                            result=completeness,
                        ),
                    )
            if check_cancelled is not None:
                check_cancelled()
            full_path.parent.mkdir(parents=True, exist_ok=True)
            publication = self._publish_csv(
                df=df,
                full_path=full_path,
                check_cancelled=check_cancelled,
                record_publication=data_type == DataType.MARGIN,
            )
            self._update_snapshot_metadata(
                data_type=data_type,
                key=trade_date_yyyymmdd,
                df=df,
                file_path=rel_path,
                start_date=trade_date_yyyymmdd,
                end_date=trade_date_yyyymmdd,
                snapshot_publication=publication,
            )

            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=1,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "relative_path": rel_path,
                    "file_path": str(full_path),
                    "record_count": int(len(df)),
                },
            )
        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=str(e),
            )

    @staticmethod
    def _publish_csv(
        *,
        df: pd.DataFrame,
        full_path: Path,
        check_cancelled: Callable[[], None] | None,
        append: bool = False,
        record_publication: bool = False,
    ) -> dict[str, str] | None:
        writer = AtomicFileWriter(full_path, backup=False)
        sha256 = None
        with writer.open("w", encoding="utf-8", newline="") as temp_file:
            out = cast(TextIO, temp_file)
            if append:
                with full_path.open("r", encoding="utf-8", newline="") as existing:
                    shutil.copyfileobj(existing, out)
                    existing.buffer.seek(-1, os.SEEK_END)
                    if existing.buffer.read(1) not in {b"\n", b"\r"}:
                        out.write("\n")
            df.to_csv(out, index=False, header=not append)
            if record_publication:
                staged_path = writer.temp_file
                if staged_path is None:
                    raise RuntimeError("csv_publication_staging_file_missing")
                out.flush()
                with staged_path.open("rb") as staged_csv:
                    sha256 = hashlib.file_digest(staged_csv, "sha256").hexdigest()
            if check_cancelled is not None:
                out.flush()
                check_cancelled()
        if sha256 is None:
            return None
        return {"sha256": sha256, "committed_at_utc": datetime.now(UTC).isoformat()}

    @staticmethod
    def _require_margin_snapshot_trade_date(frame: pd.DataFrame, trade_date_yyyymmdd: str) -> None:
        expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
        if "date" not in frame.columns or not frame["date"].astype("string").str.strip().isin(
            (trade_date_yyyymmdd, expected_iso)
        ).all():
            raise ValueError(f"margin_snapshot_trade_date_mismatch:{trade_date_yyyymmdd}")

    @staticmethod
    def _margin_exchange_coverage(
        df,
        trade_date_yyyymmdd: str,
    ) -> tuple[list[str], list[str], list[str]]:
        """Return observed/expected/missing exchanges for a margin snapshot."""
        import re

        observed: set[str] = set()
        symbols = df.get("symbol") if "symbol" in df.columns else df.get("ts_code")
        if symbols is not None:
            for raw_symbol in symbols.astype(str):
                match = re.search(r"\.([A-Za-z]{2})$", raw_symbol.strip())
                if match:
                    exchange = match.group(1).upper()
                    if exchange in MARGIN_EXPECTED_EXCHANGES:
                        observed.add(exchange)
        expected = ["SH", "SZ"]
        if str(trade_date_yyyymmdd) >= MARGIN_BEIJING_EXCHANGE_START:
            expected.append("BJ")
        observed_sorted = sorted(observed)
        missing = [exchange for exchange in expected if exchange not in observed]
        return observed_sorted, expected, missing

    def download_period_snapshot(
        self,
        data_type: DataType,
        *,
        period: str,
        symbols: list[str] | None = None,
        force: bool = False,
    ) -> DownloadResult:
        """按报告期下载 period snapshot（例如季报财务指标）。"""
        start_time = datetime.now()
        period_yyyymmdd = str(period).replace("-", "").strip()
        rel_path = self._get_period_rel_path(data_type=data_type, period=period_yyyymmdd)
        full_path = self.data_root / rel_path

        try:
            allow_existing_refresh = (
                full_path.exists()
                and full_path.stat().st_size > 0
                and not force
                and self._should_refresh_existing_period_snapshot(
                    data_type=data_type,
                    period_yyyymmdd=period_yyyymmdd,
                )
            )
            if full_path.exists() and full_path.stat().st_size > 0 and not force and not allow_existing_refresh:
                self._update_snapshot_metadata_from_file(
                    data_type=data_type,
                    key=period_yyyymmdd,
                    file_path=rel_path,
                    start_date=period_yyyymmdd,
                    end_date=period_yyyymmdd,
                )
                return DownloadResult(
                    status=DownloadStatus.COMPLETED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=1,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    metadata={
                        "skipped": True,
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": 0,
                    },
                )

            if symbols is None:
                symbols = self._get_symbols(data_type=data_type, use_full_market=True)

            df_raw = self.tushare_handler.download_period_snapshot(
                data_type=data_type,
                period=period_yyyymmdd,
                symbols=symbols,
            )
            df = self._normalize_period_snapshot_df(
                data_type=data_type,
                df=df_raw,
                period_yyyymmdd=period_yyyymmdd,
            )

            if df.empty and full_path.exists() and full_path.stat().st_size > 0 and allow_existing_refresh:
                self._update_snapshot_metadata_from_file(
                    data_type=data_type,
                    key=period_yyyymmdd,
                    file_path=rel_path,
                    start_date=period_yyyymmdd,
                    end_date=period_yyyymmdd,
                )
                return DownloadResult(
                    status=DownloadStatus.COMPLETED,
                    data_type=data_type.value,
                    total_symbols=1,
                    completed_symbols=1,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    metadata={
                        "skipped": True,
                        "refreshed_existing_preserved": True,
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": 0,
                    },
                )

            if df.empty:
                raise RuntimeError(
                    f"normalized period snapshot is empty/invalid: {data_type.value}/{period_yyyymmdd}"
                )

            full_path.parent.mkdir(parents=True, exist_ok=True)
            if full_path.exists() and full_path.stat().st_size > 0:
                existing_df = pd.read_csv(full_path)
                df = self._merge_period_snapshot_data(
                    data_type=data_type,
                    period_yyyymmdd=period_yyyymmdd,
                    existing_df=existing_df,
                    new_df=df,
                )
            AtomicFileWriter.write_csv(df, full_path)

            try:
                file_size_kb = round(full_path.stat().st_size / 1024.0, 2) if full_path.exists() else 0.0
                self.metadata_manager.update_metadata(
                    data_type=data_type,
                    key=period_yyyymmdd,
                    file_path=rel_path,
                    start_date=period_yyyymmdd,
                    end_date=period_yyyymmdd,
                    record_count=int(len(df)),
                    file_size_kb=file_size_kb,
                    downloaded=True,
                )
                self.metadata_manager.save(data_type)
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                pass

            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=1,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "relative_path": rel_path,
                    "file_path": str(full_path),
                    "record_count": int(len(df)),
                },
            )
        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=1,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=str(e),
            )

    def repair_period_snapshot(
        self,
        data_type: DataType,
        *,
        period: str,
        symbols: list[str] | None = None,
        min_coverage_ratio: float = 0.20,
    ) -> DownloadResult:
        """有界修复单个 period snapshot，验证通过后才原子替换旧文件。"""
        start_time = datetime.now()
        period_yyyymmdd = str(period).replace("-", "").strip()
        if data_type != DataType.FINA_INDICATOR:
            raise ValueError("quarterly repair only supports fina_indicator")
        if (
            len(period_yyyymmdd) != 8
            or not period_yyyymmdd.isdigit()
            or period_yyyymmdd[4:] not in {"0331", "0630", "0930", "1231"}
        ):
            raise ValueError(f"invalid period: {period}")
        try:
            datetime.strptime(period_yyyymmdd, "%Y%m%d")
        except ValueError as exc:
            raise ValueError(f"invalid period: {period}") from exc

        rel_path = self._get_period_rel_path(data_type=data_type, period=period_yyyymmdd)
        full_path = self.data_root / rel_path
        request_diagnostics: JsonDict = {}
        response_diagnostics: JsonDict = {}
        try:
            requested_symbols = symbols
            if requested_symbols is None:
                requested_symbols = self._get_symbols(data_type=data_type, use_full_market=True)
            requested_symbols = list(requested_symbols)
            requested_symbols_raw = [str(item).strip() for item in requested_symbols]
            requested_symbols = list(dict.fromkeys(item for item in requested_symbols_raw if item))
            requested_set = {str(item).strip() for item in requested_symbols if str(item).strip()}
            duplicate_symbols: list[str] = []
            seen_symbols: set[str] = set()
            for item in requested_symbols_raw:
                if item in seen_symbols:
                    if item not in duplicate_symbols:
                        duplicate_symbols.append(item)
                else:
                    seen_symbols.add(item)
            request_diagnostics = {
                "requested_symbol_count": len(requested_symbols_raw),
                "requested_symbol_unique_count": len(requested_symbols),
                "requested_symbol_duplicate_count": len(requested_symbols_raw) - len(requested_symbols),
                "requested_symbol_duplicate_sample": duplicate_symbols[:10],
            }

            df_raw = self.tushare_handler.download_period_snapshot(
                data_type=data_type,
                period=period_yyyymmdd,
                symbols=requested_symbols,
            )
            response_diagnostics = self._period_snapshot_response_diagnostics(df_raw)
            new_df = self._normalize_period_snapshot_df(
                data_type=data_type,
                df=df_raw,
                period_yyyymmdd=period_yyyymmdd,
            )
            existing_df = None
            if full_path.exists() and full_path.stat().st_size > 0:
                existing_df = pd.read_csv(full_path)

            new_symbols = (
                {str(item).strip() for item in new_df["symbol"].tolist() if str(item).strip()}
                if not new_df.empty and "symbol" in new_df.columns
                else set()
            )
            existing_symbols = (
                {
                    str(item).strip()
                    for item in existing_df["symbol"].tolist()
                    if str(item).strip()
                }
                if existing_df is not None and "symbol" in existing_df.columns
                else set()
            )
            coverage_base = len(requested_set) or len(existing_symbols)
            coverage_ratio = (len(new_symbols) / coverage_base) if coverage_base else 0.0
            existing_count = int(len(existing_df)) if existing_df is not None else 0
            if new_df.empty or (coverage_base and coverage_ratio < max(float(min_coverage_ratio), 0.0)):
                return DownloadResult(
                    status=DownloadStatus.COMPLETED,
                    data_type=data_type.value,
                    total_symbols=len(requested_symbols),
                    completed_symbols=0,
                    duration_seconds=(datetime.now() - start_time).total_seconds(),
                    metadata={
                        "repair": "preserved_existing",
                        "relative_path": rel_path,
                        "file_path": str(full_path),
                        "record_count": existing_count,
                        "new_record_count": int(len(new_df)),
                        "coverage_ratio": coverage_ratio,
                        **request_diagnostics,
                        **response_diagnostics,
                    },
                )

            merged_df = self._merge_period_snapshot_data(
                data_type=data_type,
                period_yyyymmdd=period_yyyymmdd,
                existing_df=existing_df,
                new_df=new_df,
            )
            AtomicFileWriter.write_csv(merged_df, full_path)
            self._update_snapshot_metadata_from_file(
                data_type=data_type,
                key=period_yyyymmdd,
                file_path=rel_path,
                start_date=period_yyyymmdd,
                end_date=period_yyyymmdd,
            )
            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=data_type.value,
                total_symbols=len(requested_symbols),
                completed_symbols=len(new_symbols),
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "repair": "replaced",
                    "relative_path": rel_path,
                    "file_path": str(full_path),
                    "record_count": int(len(merged_df)),
                    "new_record_count": int(len(new_df)),
                    "coverage_ratio": coverage_ratio,
                    **request_diagnostics,
                    **response_diagnostics,
                },
            )
        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=data_type.value,
                total_symbols=0,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=str(e),
                metadata={
                    **request_diagnostics,
                    **response_diagnostics,
                    "period": period_yyyymmdd,
                    "repair": "failed_preserved_existing",
                },
            )

    @staticmethod
    def _period_snapshot_response_diagnostics(df: pd.DataFrame | None) -> JsonDict:
        """Return bounded identity diagnostics without changing the provider payload."""
        if df is None or df.empty:
            return {
                "response_row_count": 0,
                "response_symbol_count": 0,
                "response_duplicate_identity_count": 0,
                "response_conflicting_identity_count": 0,
                "response_conflict_identity_sample": [],
            }

        work = df.copy()
        symbol_column = "symbol" if "symbol" in work.columns else "ts_code"
        identity_columns = [symbol_column, "ann_date", "end_date"]
        if not all(column in work.columns for column in identity_columns):
            return {
                "response_row_count": int(len(work)),
                "response_symbol_count": 0,
                "response_duplicate_identity_count": 0,
                "response_conflicting_identity_count": 0,
                "response_conflict_identity_sample": [],
            }

        for column in identity_columns:
            work[column] = work[column].astype("string").fillna("").str.strip()
        grouped = work.groupby(identity_columns, dropna=False, sort=False)
        duplicate_identity_count = 0
        conflicting_identity_count = 0
        conflict_sample: list[str] = []
        value_columns = [column for column in work.columns if column not in identity_columns]
        for identity, group in grouped:
            if len(group) <= 1:
                continue
            duplicate_identity_count += 1
            if value_columns and len(group[value_columns].drop_duplicates()) > 1:
                conflicting_identity_count += 1
                if len(conflict_sample) < 10:
                    conflict_sample.append("|".join(str(value) for value in identity))

        return {
            "response_row_count": int(len(work)),
            "response_symbol_count": int(work[symbol_column].nunique()),
            "response_duplicate_identity_count": duplicate_identity_count,
            "response_conflicting_identity_count": conflicting_identity_count,
            "response_conflict_identity_sample": conflict_sample,
        }

    @staticmethod
    def _get_period_snapshot_disclosure_deadline(*, data_type: DataType, period_yyyymmdd: str) -> datetime | None:
        if data_type != DataType.FINA_INDICATOR:
            return None
        period_str = str(period_yyyymmdd or "").strip()
        if len(period_str) != 8 or not period_str.isdigit():
            return None
        year = int(period_str[:4])
        month = int(period_str[4:6])
        day = int(period_str[6:8])
        if (month, day) == (3, 31):
            return datetime(year, 4, 30)
        if (month, day) == (6, 30):
            return datetime(year, 8, 31)
        if (month, day) == (9, 30):
            return datetime(year, 10, 31)
        if (month, day) == (12, 31):
            return datetime(year + 1, 4, 30)
        return None

    @classmethod
    def _should_refresh_existing_period_snapshot(
        cls,
        *,
        data_type: DataType,
        period_yyyymmdd: str,
        now_dt: datetime | None = None,
    ) -> bool:
        deadline = cls._get_period_snapshot_disclosure_deadline(
            data_type=data_type,
            period_yyyymmdd=period_yyyymmdd,
        )
        if deadline is None:
            return False
        current = now_dt or datetime.now()
        return current.date() <= deadline.date()

    @classmethod
    def _merge_period_snapshot_data(
        cls,
        *,
        data_type: DataType,
        period_yyyymmdd: str,
        existing_df: pd.DataFrame | None,
        new_df: pd.DataFrame | None,
    ) -> pd.DataFrame:
        if data_type != DataType.FINA_INDICATOR:
            return new_df if new_df is not None else pd.DataFrame()

        existing_norm = cls._normalize_period_snapshot_df(
            data_type=data_type,
            df=existing_df,
            period_yyyymmdd=period_yyyymmdd,
        )
        new_norm = cls._normalize_period_snapshot_df(
            data_type=data_type,
            df=new_df,
            period_yyyymmdd=period_yyyymmdd,
        )
        if existing_norm.empty:
            return new_norm
        if new_norm.empty:
            return existing_norm

        combined = cls._normalize_period_snapshot_df(
            data_type=data_type,
            df=pd.concat([existing_norm, new_norm], ignore_index=True),
            period_yyyymmdd=period_yyyymmdd,
        )
        return combined.sort_values(by=["symbol", "end_date", "ann_date"], kind="mergesort").reset_index(drop=True)

    def _derive_share_capital_snapshot_from_fundamental_snapshot(
        self,
        *,
        trade_date_yyyymmdd: str,
        force: bool,
        start_time: datetime,
        check_cancelled: Callable[[], None] | None = None,
    ) -> DownloadResult:
        """从 stock_fundamental 的 daily_basic 快照派生 share_capital（日快照 SSOT）。"""
        import pandas as pd

        target_rel = self._get_snapshot_rel_path(
            data_type=DataType.SHARE_CAPITAL,
            trade_date=trade_date_yyyymmdd,
        )
        target_path = self.data_root / target_rel
        if target_path.exists() and not force:
            return DownloadResult(
                status=DownloadStatus.COMPLETED,
                data_type=DataType.SHARE_CAPITAL.value,
                total_symbols=1,
                completed_symbols=1,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                metadata={
                    "skipped": True,
                    "relative_path": target_rel,
                    "file_path": str(target_path),
                    "record_count": 0,
                },
            )

        src_rel = self._get_snapshot_rel_path(
            data_type=DataType.STOCK_FUNDAMENTAL,
            trade_date=trade_date_yyyymmdd,
        )
        src_path = self.data_root / src_rel
        if not src_path.exists():
            return DownloadResult(
                status=DownloadStatus.FAILED,
                data_type=DataType.SHARE_CAPITAL.value,
                total_symbols=1,
                completed_symbols=0,
                duration_seconds=(datetime.now() - start_time).total_seconds(),
                error_message=(
                    "share_capital snapshot 派生失败：缺少同日 stock_fundamental 快照 "
                    f"(expected={src_path})"
                ),
            )

        df_src = pd.read_csv(src_path)
        if df_src.empty:
            # 仍写入空文件（保留表头口径），便于审计/回放，且避免下游 `文件不存在` 歧义。
            cols = [
                "symbol",
                "date",
                "close",
                "turnover_rate",
                "turnover_rate_free",
                "volume_ratio",
                "pe_ratio",
                "pe_ttm",
                "pb_ratio",
                "ps_ratio",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "total_shares",
                "float_shares",
                "free_shares",
                "total_market_value",
                "float_market_value",
            ]
            df_out = pd.DataFrame(columns=cols)
        else:
            df_out = df_src.rename(
                columns={
                    "ts_code": "symbol",
                    "trade_date": "date",
                    "turnover_rate_f": "turnover_rate_free",
                    "pe": "pe_ratio",
                    "pb": "pb_ratio",
                    "ps": "ps_ratio",
                    "total_share": "total_shares",
                    "float_share": "float_shares",
                    "free_share": "free_shares",
                    "total_mv": "total_market_value",
                    "circ_mv": "float_market_value",
                }
            )

            cols = [
                "symbol",
                "date",
                "close",
                "turnover_rate",
                "turnover_rate_free",
                "volume_ratio",
                "pe_ratio",
                "pe_ttm",
                "pb_ratio",
                "ps_ratio",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "total_shares",
                "float_shares",
                "free_shares",
                "total_market_value",
                "float_market_value",
            ]
            for c in cols:
                if c not in df_out.columns:
                    df_out[c] = None
            df_out = df_out.loc[:, cols]

        if check_cancelled is not None:
            check_cancelled()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        self._publish_csv(df=df_out, full_path=target_path, check_cancelled=check_cancelled)
        return DownloadResult(
            status=DownloadStatus.COMPLETED,
            data_type=DataType.SHARE_CAPITAL.value,
            total_symbols=1,
            completed_symbols=1,
            duration_seconds=(datetime.now() - start_time).total_seconds(),
            metadata={
                "relative_path": target_rel,
                "file_path": str(target_path),
                "record_count": int(len(df_out)),
                "derived_from": str(src_path),
            },
        )

    def convert_date_snapshot_to_symbol_store(
        self,
        data_type: DataType,
        *,
        trade_date: str,
        check_cancelled: Callable[[], None] | None = None,
    ) -> JsonDict:
        """将单日 date snapshot 派生/增量更新 symbol 文件（同日期覆盖，不丢历史）。"""
        import pandas as pd

        spec = self._get_dual_storage_spec(data_type)
        if spec is None:
            return {"status": "skipped", "reason": "not_dual_storage"}

        trade_date_yyyymmdd = trade_date.replace("-", "")
        snapshot_rel_path = spec["snapshot_rel_path"](trade_date_yyyymmdd)
        snapshot_path = self.data_root / snapshot_rel_path
        if not snapshot_path.exists():
            raise FileNotFoundError(f"snapshot file not found: {snapshot_path}")
        if snapshot_path.stat().st_size == 0:
            raise ValueError(f"snapshot file is empty (0 bytes): {snapshot_path}")

        df = pd.read_csv(snapshot_path)
        if data_type == DataType.INDEX_DAILY:
            df = filter_valid_index_daily_ohlcv_rows(df)
        if df.empty:
            return {"status": "success", "updated_symbols": 0, "trade_date": trade_date_yyyymmdd}

        symbol_col: str = spec["symbol_col"]
        date_col: str = spec["date_col"]
        snapshot_date_col: str = spec.get("snapshot_date_col", date_col)
        date_value: str = spec["date_value"](trade_date_yyyymmdd)
        symbol_store_date_format: str | None = spec.get("symbol_store_date_format")
        if symbol_col not in df.columns:
            raise ValueError(f"snapshot missing symbol column: {symbol_col}")
        if snapshot_date_col not in df.columns:
            raise ValueError(f"snapshot missing date column: {snapshot_date_col}")

        metadata_manager = getattr(self, "metadata_manager", None)
        active_metadata_manager = metadata_manager if isinstance(metadata_manager, MetadataManager) else None
        metadata_index: dict[str, dict] = {}
        if active_metadata_manager is not None:
            try:
                metadata_index = active_metadata_manager.get_index_mapping(data_type)
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                metadata_index = {}

        updated = 0
        metadata_updated = False
        for sym, grp in df.groupby(symbol_col):
            if not isinstance(sym, str) or not sym:
                continue
            if check_cancelled is not None:
                check_cancelled()
            target_rel_path = spec["symbol_rel_path"](sym)
            target_path = self.data_root / target_rel_path
            target_path.parent.mkdir(parents=True, exist_ok=True)

            grp = grp.copy()
            extra = spec.get("prepare_symbol_rows")
            if callable(extra):
                grp = extra(grp, sym)
            if date_col in grp.columns:
                grp[date_col] = date_value
                if symbol_store_date_format == "yyyymmdd":
                    raw_dates = grp[date_col].astype(str).str.strip()
                    parsed_dates = pd.to_datetime(raw_dates, errors="coerce")
                    if parsed_dates.isna().any():
                        parsed_dates = parsed_dates.fillna(
                            pd.to_datetime(raw_dates.str.slice(0, 10), errors="coerce")
                        )
                    formatted_dates = parsed_dates.dt.strftime("%Y%m%d")
                    grp[date_col] = formatted_dates.where(
                        ~formatted_dates.isna(),
                        raw_dates.str.replace("-", "", regex=False),
                    )
            if data_type == DataType.CYQ_PERF:
                grp = _deduplicate_symbol_store_dates(grp, date_col=date_col)

            existing_meta = metadata_index.get(str(sym)) if isinstance(metadata_index, dict) else None

            existing_store_end = ""
            existing_store_start = ""
            existing_store_count = 0
            existing_store_append_safe = False
            if data_type == DataType.CYQ_PERF and target_path.exists() and date_col in grp.columns:
                try:
                    existing_dates = pd.read_csv(target_path, usecols=[date_col], dtype=str)[date_col]
                    parsed_existing_dates = pd.to_datetime(existing_dates, format="mixed", errors="coerce")
                    if not parsed_existing_dates.dropna().empty:
                        existing_store_end = parsed_existing_dates.max().strftime("%Y%m%d")
                        existing_store_start = parsed_existing_dates.min().strftime("%Y%m%d")
                        existing_store_count = len(existing_dates)
                        existing_store_append_safe = (
                            bool(parsed_existing_dates.notna().all())
                            and not bool(parsed_existing_dates.dt.normalize().duplicated().any())
                            and bool(existing_dates.eq(parsed_existing_dates.dt.strftime("%Y%m%d")).all())
                        )
                except (OSError, TypeError, ValueError, KeyError, pd.errors.EmptyDataError, pd.errors.ParserError):
                    existing_store_end = ""

            if (
                data_type == DataType.CYQ_PERF
                and symbol_store_date_format == "yyyymmdd"
                and target_path.exists()
                and isinstance(existing_meta, dict)
                and date_col in grp.columns
            ):
                grp_dates = [
                    str(x).strip()
                    for x in grp[date_col].dropna().astype(str).unique().tolist()
                    if str(x).strip()
                ]
                existing_end = str(existing_meta.get("end_date") or "").strip()
                if (
                    len(grp_dates) == 1
                    and existing_end
                    and existing_end < grp_dates[0]
                    and existing_store_append_safe
                    and existing_store_end < grp_dates[0]
                ):
                    try:
                        with target_path.open("r", encoding="utf-8") as fh:
                            header_line = fh.readline().strip()
                        existing_cols = [part.strip() for part in header_line.split(",") if part.strip()]
                    except OSError:
                        existing_cols = []
                    if existing_cols and set(existing_cols) == set(grp.columns) and len(existing_cols) == len(grp.columns):
                        grp_out = grp.reindex(columns=existing_cols)
                        self._publish_csv(
                            df=grp_out, full_path=target_path, check_cancelled=check_cancelled, append=True,
                        )
                        file_size_kb = round(target_path.stat().st_size / 1024.0, 2) if target_path.exists() else 0.0
                        if active_metadata_manager is None:
                            continue
                        active_metadata_manager.update_metadata(
                            data_type=data_type,
                            key=str(sym),
                            file_path=target_rel_path,
                            start_date=existing_store_start,
                            end_date=grp_dates[0],
                            record_count=existing_store_count + int(len(grp_out)),
                            file_size_kb=file_size_kb,
                            downloaded=True,
                        )
                        metadata_updated = True
                        updated += 1
                        continue

            if target_path.exists() and target_path.stat().st_size > 0:
                existing = pd.read_csv(target_path)
            else:
                existing = pd.DataFrame()

            # 删除同日期旧行（覆盖语义）
            if data_type != DataType.INDEX_DAILY and not existing.empty and date_col in existing.columns:
                # Historical symbol store may contain timestamp-like values (e.g. "2026-01-23 00:00:00")
                # while date snapshots use date-only ("YYYY-MM-DD"). Normalize to date-only when possible
                # to keep overwrite semantics idempotent and avoid accidental duplicates.
                existing = _drop_replaced_symbol_store_dates(
                    existing, date_col=date_col, trade_dates=[date_value],
                )

            combined = pd.concat([existing, grp], ignore_index=True)
            if data_type == DataType.CYQ_PERF:
                combined = _deduplicate_symbol_store_dates(combined, date_col=date_col)
            elif data_type == DataType.INDEX_DAILY:
                combined = sanitize_index_daily_ohlcv_frame(combined, date_column=date_col)
                combined[date_col] = combined[date_col].dt.strftime("%Y-%m-%d")

            # 列顺序：existing 优先，追加新列
            cols: list[str] = list(existing.columns)
            for c in grp.columns:
                if c not in cols:
                    cols.append(c)
            if cols:
                combined = combined.reindex(columns=cols)

            # 排序：按 date_col（可转 datetime 则按时间排序）
            try:
                sdt = combined[date_col].astype(str)
                # Mixed formats are common in historical symbol stores (YYYY-MM-DD vs YYYY-MM-DD HH:MM:SS).
                # Slice to date-only when a dash-based date is detected to keep sorting stable.
                if bool(getattr(sdt, "str", None)) and bool(sdt.str.contains("-", regex=False).any()):
                    dt = pd.to_datetime(sdt.str.slice(0, 10), format="mixed", errors="coerce")
                else:
                    dt = pd.to_datetime(sdt, format="mixed", errors="coerce")
                combined = (
                    combined.assign(_dt=dt)
                    .sort_values(by=["_dt"], kind="mergesort")
                    .drop(columns=["_dt"])
                )
            except (KeyError, TypeError, ValueError):
                combined = combined.sort_values(by=[date_col], kind="mergesort")

            self._publish_csv(df=combined, full_path=target_path, check_cancelled=check_cancelled)
            metadata_updated = self._update_dual_storage_symbol_metadata(
                data_type=data_type,
                key=sym,
                df=combined,
                file_path=target_rel_path,
            ) or metadata_updated
            updated += 1

        if metadata_updated:
            self.metadata_manager.save(data_type)

        return {"status": "success", "updated_symbols": updated, "trade_date": trade_date_yyyymmdd}

    def convert_date_snapshots_to_symbol_store(
        self,
        data_type: DataType,
        *,
        start_date: str,
        end_date: str,
        trade_dates: Sequence[str] | None = None,
    ) -> JsonDict:
        """将一段日期范围内的 date snapshot 回放为 symbol 文件（用于初始下载后处理）。

        设计目标：
        - 保持与单日增量更新一致的覆盖语义（同日期覆盖，不丢历史）；
        - 避免 `按日循环 + 每日逐 symbol 读写一次` 导致的爆炸性 IO：
          这里按日期分批聚合，再按 symbol 批量合并，显著减少重复读写。
        """
        import pandas as pd

        spec = self._get_dual_storage_spec(data_type)
        if spec is None:
            return {"status": "skipped", "reason": "not_dual_storage"}

        if trade_dates is None:
            trade_dates = self._list_snapshot_trade_dates(
                data_type=data_type,
                start_date=start_date,
                end_date=end_date,
            )
        else:
            trade_dates = sorted({day.replace("-", "") for day in trade_dates})
        if not trade_dates:
            return {"status": "success", "processed_trade_dates": 0, "updated_symbols": 0}

        symbol_col: str = spec["symbol_col"]
        date_col: str = spec["date_col"]
        snapshot_date_col: str = spec.get("snapshot_date_col", date_col)
        date_value_fn = spec["date_value"]
        symbol_store_date_format: str | None = spec.get("symbol_store_date_format")
        prepare_rows = spec.get("prepare_symbol_rows")

        # 批大小：在 0.16 年（~40 交易日）场景下，20 可以把读写次数压到 2 次级别；
        # 对更大范围也能控制内存峰值。
        batch_size = 20
        updated_symbols: set[str] = set()
        processed_trade_dates = 0
        metadata_updated = False

        for i in range(0, len(trade_dates), batch_size):
            batch = trade_dates[i : i + batch_size]
            dfs: list[pd.DataFrame] = []
            batch_date_values: set[str] = set()
            missing_snapshots: list[str] = []
            empty_snapshots: list[str] = []

            for td in batch:
                snapshot_rel_path = spec["snapshot_rel_path"](td)
                snapshot_path = self.data_root / snapshot_rel_path
                if not snapshot_path.exists():
                    missing_snapshots.append(str(snapshot_path))
                    continue
                if snapshot_path.stat().st_size == 0:
                    empty_snapshots.append(str(snapshot_path))
                    continue

                df = pd.read_csv(snapshot_path)
                processed_trade_dates += 1
                if df is None or df.empty:
                    continue
                if data_type == DataType.INDEX_DAILY:
                    df = filter_valid_index_daily_ohlcv_rows(df)
                if df.empty:
                    continue

                if symbol_col not in df.columns:
                    raise ValueError(f"snapshot missing symbol column: {symbol_col}")
                if snapshot_date_col not in df.columns:
                    raise ValueError(f"snapshot missing date column: {snapshot_date_col}")

                dfs.append(df)
                try:
                    batch_date_values.add(str(date_value_fn(td)))
                except (RuntimeError, TypeError, ValueError):
                    pass

            # Fail-fast: missing/empty snapshot files indicate a broken SSOT chain
            # (either download failure or bad artifacts). Do not silently skip,
            # otherwise the derived symbol store becomes a fake success.
            if missing_snapshots or empty_snapshots:
                sample_missing = missing_snapshots[:5]
                sample_empty = empty_snapshots[:5]
                raise RuntimeError(
                    "convert_date_snapshots_to_symbol_store: snapshot integrity check failed: "
                    f"missing={len(missing_snapshots)} empty={len(empty_snapshots)} "
                    f"missing_sample={sample_missing} empty_sample={sample_empty}"
                )

            if not dfs:
                continue

            df_batch = pd.concat(dfs, ignore_index=True)
            if df_batch.empty:
                continue

            # 覆盖集合兜底：如果 date_value_fn 失败，则直接从 df 中取 unique date_col。
            if not batch_date_values:
                batch_date_values = set(
                    str(x) for x in df_batch[date_col].dropna().astype(str).unique().tolist()
                )

            for sym, grp in df_batch.groupby(symbol_col):
                if not isinstance(sym, str) or not sym:
                    continue

                grp = grp.copy()
                if callable(prepare_rows):
                    grp = prepare_rows(grp, sym)
                if date_col in grp.columns:
                    raw_dates = grp[date_col].astype(str).str.strip()
                    parsed_dates = pd.to_datetime(raw_dates, errors="coerce")
                    if parsed_dates.isna().any():
                        parsed_dates = parsed_dates.fillna(
                            pd.to_datetime(raw_dates.str.slice(0, 10), errors="coerce")
                        )
                    if symbol_store_date_format == "yyyymmdd":
                        formatted_dates = parsed_dates.dt.strftime("%Y%m%d")
                        grp[date_col] = formatted_dates.where(
                            ~formatted_dates.isna(),
                            raw_dates.str.replace("-", "", regex=False),
                        )
                    else:
                        grp[date_col] = parsed_dates.dt.strftime("%Y-%m-%d")
                if data_type == DataType.CYQ_PERF:
                    grp = _deduplicate_symbol_store_dates(grp, date_col=date_col)

                target_rel_path = spec["symbol_rel_path"](sym)
                target_path = self.data_root / target_rel_path
                target_path.parent.mkdir(parents=True, exist_ok=True)

                if target_path.exists() and target_path.stat().st_size > 0:
                    existing = pd.read_csv(target_path)
                else:
                    existing = pd.DataFrame()

                replacement_dates = batch_date_values
                if data_type == DataType.CYQ_PERF:
                    # Sparse daily snapshots do not invalidate an absent symbol's history.
                    replacement_dates = set(grp[date_col].dropna().astype(str).tolist())
                if (
                    data_type != DataType.INDEX_DAILY
                    and not existing.empty
                    and date_col in existing.columns
                    and replacement_dates
                ):
                    existing = _drop_replaced_symbol_store_dates(
                        existing, date_col=date_col, trade_dates=sorted(replacement_dates),
                    )

                combined = pd.concat([existing, grp], ignore_index=True)

                # 列顺序：existing 优先，追加新列
                cols: list[str] = list(existing.columns)
                for c in grp.columns:
                    if c not in cols:
                        cols.append(c)
                if cols:
                    combined = combined.reindex(columns=cols)
                if data_type == DataType.CYQ_PERF:
                    combined = _deduplicate_symbol_store_dates(combined, date_col=date_col)
                elif data_type == DataType.INDEX_DAILY:
                    combined = sanitize_index_daily_ohlcv_frame(combined, date_column=date_col)
                    combined[date_col] = combined[date_col].dt.strftime("%Y-%m-%d")

                # 排序：按 date_col（可转 datetime 则按时间排序）
                try:
                    sdt = combined[date_col].astype(str)
                    # Mixed formats are common in historical symbol stores (YYYY-MM-DD vs YYYY-MM-DD HH:MM:SS).
                    if bool(getattr(sdt, "str", None)) and bool(sdt.str.contains("-", regex=False).any()):
                        dt = pd.to_datetime(sdt.str.slice(0, 10), format="mixed", errors="coerce")
                    else:
                        dt = pd.to_datetime(sdt, format="mixed", errors="coerce")
                    combined = (
                        combined.assign(_dt=dt)
                        .sort_values(by=["_dt"], kind="mergesort")
                        .drop(columns=["_dt"])
                    )
                except (KeyError, TypeError, ValueError):
                    combined = combined.sort_values(by=[date_col], kind="mergesort")

                AtomicFileWriter.write_csv(combined, target_path)
                metadata_updated = self._update_dual_storage_symbol_metadata(
                    data_type=data_type,
                    key=sym,
                    df=combined,
                    file_path=target_rel_path,
                ) or metadata_updated
                updated_symbols.add(sym)

        if metadata_updated:
            self.metadata_manager.save(data_type)

        return {
            "status": "success",
            "processed_trade_dates": processed_trade_dates,
            "updated_symbols": len(updated_symbols),
            "batch_size": batch_size,
        }

    def _update_dual_storage_symbol_metadata(
        self,
        *,
        data_type: DataType,
        key: str,
        df,
        file_path: str,
    ) -> bool:
        """Update existing unified metadata after date snapshot -> symbol store conversion."""
        metadata_manager = getattr(self, "metadata_manager", None)
        if metadata_manager is None:
            return False
        payload = self._build_metadata_update_payload(
            data_type=data_type,
            key=str(key),
            df=df,
            file_path=file_path,
            start_date=None,
            end_date=None,
        )
        extra_metadata = _dict_or_empty(payload.get("extra_metadata"))
        metadata_manager.update_metadata(
            data_type=data_type,
            key=str(key),
            file_path=file_path,
            start_date=payload["start_date"],
            end_date=payload["end_date"],
            record_count=payload["record_count"],
            file_size_kb=round(_float_or_zero(payload.get("file_size_kb")), 2),
            downloaded=True,
            **extra_metadata,
        )
        return True

    @staticmethod
    def _get_snapshot_path_spec(data_type: DataType) -> tuple[str, str] | None:
        from share.contracts.unified_storage_layout import get_daily_snapshot_path_spec

        return get_daily_snapshot_path_spec(data_type)

    @classmethod
    def _get_snapshot_scan_spec(cls, data_type: DataType) -> tuple[str, re.Pattern[str]] | None:
        spec = cls._get_snapshot_path_spec(data_type)
        if spec is None:
            return None

        rel_dir, file_name_template = spec
        pattern = "^" + re.escape(file_name_template).replace(
            re.escape("{trade_date}"),
            r"(\d{8})",
        ) + "$"
        return rel_dir, re.compile(pattern)

    @classmethod
    def _get_snapshot_rel_path(cls, *, data_type: DataType, trade_date: str) -> str:
        """date snapshot 的相对路径（相对于 data_root=/.../unified/raw）。"""
        spec = cls._get_snapshot_path_spec(data_type)
        if spec is None:
            raise ValueError(f"unsupported snapshot data_type: {data_type}")
        rel_dir, file_name_template = spec
        file_name = file_name_template.format(trade_date=trade_date)
        return f"{rel_dir}/{file_name}"

    def _get_period_rel_path(self, *, data_type: DataType, period: str) -> str:
        """period snapshot 的相对路径（相对于 data_root=/.../unified/raw）。"""
        if data_type == DataType.FINA_INDICATOR:
            return f"stock/fina_indicator/quarterly/{period}_fina_indicator.csv"
        raise ValueError(f"unsupported period snapshot data_type: {data_type}")

    def _get_default_global_versioned_rel_path(
        self, *, data_type: DataType, version: str
    ) -> str:
        subdir = self._get_subdir(data_type)
        return f"{subdir}/{data_type.value}_{version}.csv"

    @staticmethod
    def _get_special_date_based_file_name(data_type: DataType, trade_date: str) -> str | None:
        if data_type == DataType.FUND_DATA:
            # 既有事实：fund/flow/fund_flow_{YYYYMMDD}.csv
            return f"fund_flow_{trade_date}.csv"
        return None

    def _get_global_versioned_rel_path(self, *, data_type: DataType) -> str:
        version = datetime.now().strftime("%Y%m%d")
        if data_type == DataType.MACRO:
            # Legacy helper retained for old path resolution callers; macro_v2 writes through
            # _download_macro_yearly() to trad_data/unified/raw/macro/yearly/{YYYY}_macro.csv.
            return f"macro/{version}_macro.csv"

        # SSOT: for all other global_versioned types, use unified_storage_layout subdir.
        return self._get_default_global_versioned_rel_path(data_type=data_type, version=version)

    @staticmethod
    def _normalize_trade_date_column(df):
        import pandas as pd

        if "trade_date" not in df.columns:
            return df
        td = pd.to_datetime(df["trade_date"].astype(str), errors="coerce")
        out = df.copy()
        out["trade_date"] = td.dt.strftime("%Y-%m-%d")
        return out

    @staticmethod
    def _require_ohlcv_snapshot_trade_date(
        frame: pd.DataFrame, *, data_type: DataType, trade_date_yyyymmdd: str,
    ) -> str:
        identity = f"{data_type.value}/{trade_date_yyyymmdd}"
        if "trade_date" not in frame.columns:
            raise ValueError(f"ohlcv_snapshot_columns_missing:{identity}")
        expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
        observed_dates = frame["trade_date"].astype("string").str.strip()
        if observed_dates.empty or not observed_dates.isin((trade_date_yyyymmdd, expected_iso)).all():
            raise ValueError(f"ohlcv_snapshot_trade_date_mismatch:{identity}")
        return expected_iso

    @staticmethod
    def _require_index_daily_snapshot_coverage(frame: pd.DataFrame, trade_date_yyyymmdd: str) -> None:
        if not {"symbol", "volume"}.issubset(frame.columns):
            raise ValueError(f"index_daily_snapshot_columns_missing:{trade_date_yyyymmdd}")
        counts = frame["symbol"].value_counts()
        missing = [symbol for symbol in DEFAULT_INDEX_SYMBOLS if counts.get(symbol, 0) == 0]
        duplicate = [symbol for symbol in DEFAULT_INDEX_SYMBOLS if counts.get(symbol, 0) > 1]
        if missing or duplicate:
            raise ValueError(
                f"index_daily_snapshot_coverage_invalid:{trade_date_yyyymmdd}:"
                f"missing={','.join(missing)}:duplicate={','.join(duplicate)}"
            )

    @staticmethod
    def _require_dragon_tiger_snapshot_trade_date(df: pd.DataFrame, trade_date_yyyymmdd: str) -> None:
        if not {"trade_date", "ts_code"}.issubset(df.columns):
            raise ValueError(f"dragon_tiger_snapshot_columns_missing:{trade_date_yyyymmdd}")
        expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
        observed_dates = df["trade_date"].astype("string").str.strip()
        if not observed_dates.isin((trade_date_yyyymmdd, expected_iso)).all():
            raise ValueError(f"dragon_tiger_snapshot_trade_date_mismatch:{trade_date_yyyymmdd}")

    @staticmethod
    def _normalize_snapshot_df(*, data_type: DataType, df, trade_date_yyyymmdd: str):
        """将 provider 返回的 DataFrame 归一到既有落盘口径（列名/列集合）。"""
        import pandas as pd

        if df is None or getattr(df, "empty", True):
            return pd.DataFrame()

        df = df.copy()

        if data_type in {DataType.STOCK, DataType.INDEX_DAILY}:
            df["trade_date"] = UnifiedDataDownloadCore._require_ohlcv_snapshot_trade_date(
                df, data_type=data_type, trade_date_yyyymmdd=trade_date_yyyymmdd,
            )
            df = df.rename(columns={"ts_code": "symbol", "vol": "volume"})
            cols = ["trade_date", "symbol", "open", "high", "low", "close", "pct_chg", "volume", "amount"]
            df = df[[c for c in cols if c in df.columns]]
            if data_type == DataType.INDEX_DAILY:
                return filter_valid_index_daily_ohlcv_rows(df).reset_index(drop=True)
            return df

        if data_type == DataType.STOCK_FUNDAMENTAL:
            cols = [
                "ts_code",
                "trade_date",
                "close",
                "turnover_rate",
                "turnover_rate_f",
                "volume_ratio",
                "pe",
                "pe_ttm",
                "pb",
                "ps",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "total_share",
                "float_share",
                "free_share",
                "total_mv",
                "circ_mv",
            ]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.FUND_DATA:
            cols = [
                "ts_code",
                "trade_date",
                "buy_sm_vol",
                "buy_sm_amount",
                "sell_sm_vol",
                "sell_sm_amount",
                "buy_md_vol",
                "buy_md_amount",
                "sell_md_vol",
                "sell_md_amount",
                "buy_lg_vol",
                "buy_lg_amount",
                "sell_lg_vol",
                "sell_lg_amount",
                "buy_elg_vol",
                "buy_elg_amount",
                "sell_elg_vol",
                "sell_elg_amount",
                "net_mf_vol",
                "net_mf_amount",
            ]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.ENHANCED_MONEY_FLOW:
            df = df.rename(
                columns={
                    "trade_date": "date",
                    "ts_code": "symbol",
                    "buy_sm_amount": "small_buy",
                    "sell_sm_amount": "small_sell",
                    "buy_md_amount": "medium_buy",
                    "sell_md_amount": "medium_sell",
                    "buy_lg_amount": "large_buy",
                    "sell_lg_amount": "large_sell",
                    "buy_elg_amount": "xlarge_buy",
                    "sell_elg_amount": "xlarge_sell",
                }
            )
            cols = [
                "date",
                "symbol",
                "small_buy",
                "small_sell",
                "medium_buy",
                "medium_sell",
                "large_buy",
                "large_sell",
                "xlarge_buy",
                "xlarge_sell",
            ]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.DRAGON_TIGER_LIST:
            UnifiedDataDownloadCore._require_dragon_tiger_snapshot_trade_date(df, trade_date_yyyymmdd)
            df = df.rename(columns={"pct_chg": "pct_change"})
            cols = [
                "trade_date",
                "ts_code",
                "name",
                "close",
                "pct_change",
                "turnover_rate",
                "amount",
                "l_sell",
                "l_buy",
                "l_amount",
                "net_amount",
                "net_rate",
                "amount_rate",
                "float_values",
                "reason",
            ]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.INSTITUTIONAL_FLOW:
            cols = ["ts_code", "trade_date", "price", "vol", "amount", "buyer", "seller"]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.STK_LIMIT:
            df = df.rename(columns={"ts_code": "symbol", "trade_date": "date"})
            cols = ["symbol", "date", "up_limit", "down_limit"]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.SUSPEND:
            df = df.rename(columns={"ts_code": "symbol", "trade_date": "date"})
            cols = ["symbol", "date", "suspend_timing"]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.ADJ_FACTOR:
            df = df.rename(columns={"ts_code": "symbol", "trade_date": "date"})
            cols = ["symbol", "date", "adj_factor"]
            return df[[c for c in cols if c in df.columns]]

        if data_type == DataType.MARGIN:
            df = df.rename(columns={
                "ts_code": "symbol",
                "trade_date": "date",
                "rzye": "margin_balance",
                "rqye": "short_balance",
                "rzmre": "margin_buy",
                "rqmcl": "short_sell",
                "rzrqye": "total_balance",
                "rqyl": "short_volume",
            })
            cols = ["symbol", "date", "margin_balance", "short_balance",
                    "margin_buy", "short_sell", "total_balance", "short_volume"]
            return df[[c for c in cols if c in df.columns]]

        if data_type in {DataType.MONEYFLOW_IND_THS, DataType.MONEYFLOW_CNT_THS}:
            df = UnifiedDataDownloadCore._normalize_trade_date_column(df)
            priority = [
                "trade_date",
                "ts_code",
                "name",
                "pct_change",
                "close_price",
                "net_amount",
                "net_amount_rate",
                "buy_elg_amount",
                "sell_elg_amount",
                "buy_lg_amount",
                "sell_lg_amount",
                "buy_md_amount",
                "sell_md_amount",
                "buy_sm_amount",
                "sell_sm_amount",
            ]
            remaining = [c for c in df.columns if c not in priority]
            return df[[c for c in priority if c in df.columns] + remaining]

        if data_type == DataType.CYQ_PERF:
            df = UnifiedDataDownloadCore._normalize_trade_date_column(df)
            priority = [
                "trade_date",
                "ts_code",
                "his_low",
                "his_high",
                "cost_5pct",
                "cost_15pct",
                "cost_50pct",
                "cost_85pct",
                "cost_95pct",
                "weight_avg",
                "winner_rate",
            ]
            remaining = [c for c in df.columns if c not in priority]
            return df[[c for c in priority if c in df.columns] + remaining]

        return df

    @staticmethod
    def _normalize_period_snapshot_df(
        *, data_type: DataType, df: pd.DataFrame | None, period_yyyymmdd: str,
    ) -> pd.DataFrame:
        """将 provider 返回的 period snapshot DataFrame 归一到既有落盘口径（列名/列集合）。"""
        if df is None or df.empty:
            return pd.DataFrame()

        df = df.copy()

        if data_type == DataType.FINA_INDICATOR:
            # 约束：保留用于 PIT 对齐与特征工程的子集字段，避免文件膨胀。
            df = df.rename(columns={"ts_code": "symbol"})
            if not df.columns.is_unique or not {"symbol", "ann_date", "end_date"}.issubset(df.columns):
                raise ValueError("fina_indicator_missing_or_duplicate_identity_columns")
            cols = [
                "symbol",
                "ann_date",
                "end_date",
                "roe",
                "gross_margin",
                "debt_to_assets",
                "ocf_to_or",
                "current_ratio",
            ]
            df = df[[c for c in cols if c in df.columns]]
            # IMPORTANT: ann_date/end_date must be stable YYYYMMDD strings.
            # Provider data may contain NaN which makes pandas infer float and write "20230425.0".
            # Fix it at the source so PIT gating works and files are audit-friendly.
            for col in ("ann_date", "end_date"):
                s = pd.to_numeric(df[col], errors="coerce").astype("Int64")
                df[col] = s.map(lambda v: f"{int(v):08d}" if pd.notna(v) else "")

            symbols = df["symbol"].astype("string").str.strip()
            if symbols.isna().any() or symbols.eq("").any():
                raise ValueError("fina_indicator_empty_symbol")
            df["symbol"] = symbols
            for column in ("ann_date", "end_date"):
                dates = df[column]
                if not dates.str.fullmatch(r"[0-9]{8}", na=False).all() or pd.to_datetime(
                    dates, format="%Y%m%d", errors="coerce",
                ).isna().any():
                    raise ValueError(f"fina_indicator_invalid_date:{column}")
            if not df["end_date"].eq(str(period_yyyymmdd)).all():
                raise ValueError("fina_indicator_report_period_mismatch")
            df = df.drop_duplicates().reset_index(drop=True)
            if df.duplicated(subset=["symbol", "ann_date", "end_date"]).any():
                raise ValueError("fina_indicator_conflicting_disclosure_identity")
            return df

        raise ValueError(f"unsupported period snapshot normalize: {data_type} period={period_yyyymmdd}")

    def _get_dual_storage_spec(self, data_type: DataType) -> _DualStorageSpec | None:
        """双存储（date snapshot -> symbol 派生）规格定义。"""
        layouts = {
            DataType.STOCK: ("stock/stock_daily/symbol/{sym}_stock_daily.csv", "symbol", "trade_date"),
            DataType.STOCK_FUNDAMENTAL: ("stock/fundamental/{sym}_fundamental.csv", "ts_code", "trade_date"),
            DataType.SHARE_CAPITAL: ("stock/share_capital/symbol/{sym}_share_capital.csv", "symbol", "date"),
            DataType.INDEX_DAILY: ("index/daily/{sym}_daily.csv", "symbol", "date"),
            DataType.INSTITUTIONAL_FLOW: ("fund/institutional_flow/symbol/{sym}_institutional_flow.csv", "ts_code", "trade_date"),
            DataType.ENHANCED_MONEY_FLOW: ("fund/moneyflow/{sym}_moneyflow.csv", "symbol", "date"),
            DataType.ADJ_FACTOR: ("stock/adj_factor/symbol/{sym}_adj_factor.csv", "symbol", "date"),
            DataType.CYQ_PERF: ("stock/cyq_perf/symbol/{sym}_cyq_perf.csv", "ts_code", "trade_date"),
        }
        layout = layouts.get(data_type)
        if layout is None:
            return None
        symbol_path, symbol_col, date_col = layout
        spec: _DualStorageSpec = {
            "snapshot_rel_path": lambda td: self._get_snapshot_rel_path(data_type=data_type, trade_date=td),
            "symbol_rel_path": lambda sym: symbol_path.format(sym=sym),
            "symbol_col": symbol_col,
            "date_col": date_col,
            "date_value": lambda td: td,
        }
        if data_type in {DataType.STOCK, DataType.INDEX_DAILY}:
            spec["date_value"] = lambda td: datetime.strptime(td, "%Y%m%d").strftime("%Y-%m-%d")
        if data_type == DataType.INDEX_DAILY:
            spec["snapshot_date_col"] = "trade_date"
            spec["prepare_symbol_rows"] = lambda g, sym: g.rename(columns={"trade_date": "date"}).assign(symbol=sym)
        elif data_type == DataType.INSTITUTIONAL_FLOW:
            spec["prepare_symbol_rows"] = lambda g, sym: g.assign(symbol=sym) if "symbol" not in g.columns else g
        elif data_type == DataType.CYQ_PERF:
            spec["symbol_store_date_format"] = "yyyymmdd"
            spec["prepare_symbol_rows"] = lambda g, sym: g.assign(ts_code=sym)
        return spec

    def _list_snapshot_trade_dates(self, *, data_type: DataType, start_date: str, end_date: str) -> list[str]:
        """从 snapshot 目录扫描可用日期（基于文件名），并按范围过滤。"""
        start_yyyymmdd = start_date.replace("-", "")
        end_yyyymmdd = end_date.replace("-", "")

        scan_spec = self._get_snapshot_scan_spec(data_type)
        if scan_spec is None:
            return []
        rel_dir, pat = scan_spec

        d = self.data_root / rel_dir
        if not d.exists():
            return []

        dates: list[str] = []
        for f in d.glob("*.csv"):
            m = pat.match(f.name)
            if not m:
                continue
            td = m.group(1)
            if start_yyyymmdd <= td <= end_yyyymmdd:
                dates.append(td)
        return sorted(set(dates))

    def _download_single_symbol(
        self,
        data_type: DataType,
        symbol: str,
        date_range: tuple[datetime, datetime] | None,
        *,
        check_cancelled: Callable[[], None] | None = None,
        **kwargs,
    ) -> None:
        """下载单个股票数据并保存

        Args:
            data_type: 数据类型
            symbol: 标的代码
            date_range: 日期范围 (start, end)
            **kwargs: 其他参数（如 trade_date）
        """
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"📥 [DOWNLOAD-SINGLE] 开始下载单标的: {data_type.value}/{symbol}"
        )
        # ===== 临时调试日志 END =====

        try:
            # 1. 准备下载参数
            start_date: str | None
            end_date: str | None
            if data_type == DataType.INDEX_MINUTE_30M and date_range:
                start_date = date_range[0].strftime("%Y-%m-%d 09:00:00")
                end_date = date_range[1].strftime("%Y-%m-%d 16:00:00")
            else:
                start_date = date_range[0].strftime("%Y%m%d") if date_range else None
                end_date = date_range[1].strftime("%Y%m%d") if date_range else None
            trade_date = kwargs.get("trade_date")
            storage_mode = self.metadata_manager._get_storage_mode(data_type)

            # 2. 调用 TushareDownloadHandler 下载数据
            df = self.tushare_handler.download(
                data_type=data_type,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                trade_date=trade_date
            )
            if check_cancelled is not None:
                check_cancelled()

            # 3. 处理下载结果
            if df is None or df.empty:
                # 技术指标是按标的/区间请求的。对该接口把空响应记成成功会
                # 让缺口长期停留在旧日期，并阻断后续自动重试；空响应应回到
                # DownloadResult.failed，由调度层按既有重试/告警策略处理。
                if data_type == DataType.STOCK_TECHNICAL and date_range is not None:
                    raise RuntimeError(
                        "empty provider result for symbol range: "
                        f"{data_type.value}/{symbol}"
                    )
                # 无数据：记录元数据（downloaded=true, record_count=0）
                # ===== 临时调试日志 START =====
                self.logger.info(
                    f"⚠️ [DOWNLOAD-SINGLE] 无数据: {data_type.value}/{symbol} "
                    f"(业务层面无数据，非下载失败)"
                )
                # ===== 临时调试日志 END =====
                meta_key, meta_start, meta_end = self._resolve_metadata_identity(
                    data_type=data_type,
                    symbol=symbol,
                    trade_date=trade_date,
                    file_path=None,
                    storage_mode=storage_mode,
                    start_date=start_date,
                    end_date=end_date,
                )
                self._update_metadata_no_data(data_type, meta_key, meta_start, meta_end)
                return

            # 4. 保存数据到文件
            file_path = self._save_data(data_type, symbol, df, trade_date, check_cancelled=check_cancelled)
            metadata_df = self._load_saved_data_for_metadata(data_type=data_type, file_path=file_path, fallback_df=df)

            # 5. 更新元数据
            meta_key, meta_start, meta_end = self._resolve_metadata_identity(
                data_type=data_type,
                symbol=symbol,
                trade_date=trade_date,
                file_path=file_path,
                storage_mode=storage_mode,
                start_date=start_date,
                end_date=end_date,
            )
            self._update_metadata_with_data(
                data_type, meta_key, metadata_df, file_path, meta_start, meta_end
            )

            # ===== 临时调试日志 START =====
            self.logger.info(
                f"✅ [DOWNLOAD-SINGLE] 下载成功: {data_type.value}/{symbol} - "
                f"{len(df)} records, saved to {file_path}"
            )
            # ===== 临时调试日志 END =====

        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            # ===== 临时调试日志 START =====
            self.logger.error(
                f"❌ [DOWNLOAD-SINGLE] 下载失败: {data_type.value}/{symbol}: {e}"
            )
            # ===== 临时调试日志 END =====
            raise

    def _save_data(
        self,
        data_type: DataType,
        symbol: str,
        df: pd.DataFrame,
        trade_date: str | None,
        *,
        check_cancelled: Callable[[], None] | None = None,
    ) -> str:
        """保存数据到文件

        Args:
            data_type: 数据类型
            symbol: 标的代码或日期
            df: DataFrame
            trade_date: 交易日期（用于date-based数据）
            check_cancelled: 可选的任务超时检查，原子提交前调用

        Returns:
            相对文件路径
        """
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"💾 [FILE-SAVE] 开始保存文件: {data_type.value}/{symbol}, "
            f"records={len(df)}"
        )
        # ===== 临时调试日志 END =====

        # 根据存储模式确定文件路径
        storage_mode = self.metadata_manager._get_storage_mode(data_type)

        # Normalize schema for symbol-based stock daily SSOT:
        # - Preflight tail-scan assumes the first column is a trade-date-like field and is non-empty.
        # - Some provider paths may return `date` instead of `trade_date`; unify to `trade_date`.
        if data_type == DataType.STOCK:
            try:
                if isinstance(df, pd.DataFrame) and not df.empty:
                    if "trade_date" not in df.columns and "date" in df.columns:
                        df = df.rename(columns={"date": "trade_date"})
                    if "trade_date" in df.columns and "date" in df.columns:
                        df["trade_date"] = df["trade_date"].fillna(df["date"])
                        df = df.drop(columns=["date"])
                    if "trade_date" in df.columns:
                        # Provider results may be in descending order. Enforce ascending trade_date order
                        # to match scheduler preflight assumptions (tail-scan reads the last row).
                        td = pd.to_datetime(df["trade_date"].astype(str).str.strip(), errors="coerce")
                        df = df.assign(trade_date=td.dt.strftime("%Y-%m-%d"))
                        df = df.dropna(subset=["trade_date"])
                        df = df.drop_duplicates(subset=["trade_date"], keep="last")
                        df = (
                            df.assign(_dt=pd.to_datetime(df["trade_date"], errors="coerce"))
                            .sort_values(by=["_dt"], kind="mergesort")
                            .drop(columns=["_dt"])
                            .reset_index(drop=True)
                        )
                        cols = ["trade_date"] + [c for c in df.columns if c != "trade_date"]
                        df = df[cols]
            except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                # Facts-only guardrail: do not fail the download on normalization best-effort.
                pass

        if data_type == DataType.INDEX_MINUTE_30M:
            df = self._normalize_index_minute_30m_df(df)

        rel_path = self._resolve_storage_rel_path(
            data_type=data_type,
            storage_mode=storage_mode,
            symbol=symbol,
            trade_date=trade_date,
        )

        # 保存文件
        full_path = self.data_root / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)

        if data_type == DataType.INDEX_DAILY and storage_mode == "symbol_based":
            existing = pd.read_csv(full_path) if full_path.exists() and full_path.stat().st_size > 0 else pd.DataFrame()
            combined = pd.concat([existing, df], ignore_index=True)
            combined = sanitize_index_daily_ohlcv_frame(combined)
            combined["date"] = combined["date"].dt.strftime("%Y-%m-%d")
            self._publish_csv(df=combined, full_path=full_path, check_cancelled=check_cancelled)
        elif storage_mode == "symbol_based" and full_path.exists():
            self._write_symbol_based_file(full_path=full_path, df=df, check_cancelled=check_cancelled)
        else:
            self._publish_csv(df=df, full_path=full_path, check_cancelled=check_cancelled)

        # ===== 临时调试日志 START =====
        file_size_kb = full_path.stat().st_size / 1024
        self.logger.debug(
            f"✅ [FILE-SAVE] 文件保存成功: {rel_path}, "
            f"size={file_size_kb:.2f}KB, storage_mode={storage_mode}"
        )
        # ===== 临时调试日志 END =====

        return rel_path

    def _resolve_storage_rel_path(
        self,
        *,
        data_type: DataType,
        storage_mode: str,
        symbol: str,
        trade_date: str | None,
    ) -> str:
        if storage_mode == "symbol_based":
            subdir = self._get_subdir(data_type)
            file_name = f"{symbol}_{self._get_file_suffix(data_type)}.csv"
            return f"{subdir}/{file_name}"

        if storage_mode == "date_based":
            subdir = self._get_subdir(data_type)
            if trade_date is None:
                raise ValueError("trade_date is required for date_based storage")
            file_name = self._get_date_based_file_name(data_type, trade_date)
            return f"{subdir}/{file_name}"

        if storage_mode == "global_versioned":
            return self._get_global_versioned_rel_path(data_type=data_type)

        subdir = self._get_subdir(data_type)
        file_name = f"{symbol}_{self._get_file_suffix(data_type)}.csv"
        return f"{subdir}/{file_name}"

    def _write_symbol_based_file(
        self, *, full_path: Path, df: pd.DataFrame, check_cancelled: Callable[[], None] | None,
    ) -> None:
        """Preserve existing history if reading, merging or publishing fails."""
        existing = pd.read_csv(full_path)
        merged = self._merge_symbol_based_data(existing_df=existing, new_df=df)
        self._publish_csv(df=merged, full_path=full_path, check_cancelled=check_cancelled)

    @staticmethod
    def _merge_symbol_based_data(*, existing_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
        """symbol 文件增量合并策略：同日期以新数据覆盖旧记录，但不丢历史日期。"""
        import pandas as pd

        if existing_df is None or getattr(existing_df, "empty", True):
            existing_df = pd.DataFrame()
        if new_df is None or getattr(new_df, "empty", True):
            return existing_df

        date_col = None
        for candidate in ("trade_time", "trade_date", "date"):
            if candidate in existing_df.columns or candidate in new_df.columns:
                date_col = candidate
                break

        combined: pd.DataFrame = pd.concat([existing_df, new_df], ignore_index=True)

        # 尽量保持原有列顺序（existing 优先，追加 new 的新列）
        columns: list[str] = list(existing_df.columns)
        for c in new_df.columns:
            if c not in columns:
                columns.append(c)
        combined = combined.reindex(columns=columns)

        if date_col is None or date_col not in combined.columns:
            return combined.reset_index(drop=True)

        date_key = combined[date_col].astype(str).str.strip()
        combined = combined.assign(_date_key=date_key)
        if "ts_code" in combined.columns and date_col == "trade_time":
            combined["_symbol_key"] = combined["ts_code"].astype(str).str.strip()
            combined = combined.drop_duplicates(subset=["_symbol_key", "_date_key"], keep="last")
            combined = combined.drop(columns=["_symbol_key"])
        else:
            combined = combined.drop_duplicates(subset=["_date_key"], keep="last")
        combined = combined.drop(columns=["_date_key"])

        try:
            dt = pd.to_datetime(combined[date_col], errors="coerce")
            combined = combined.assign(_dt=dt).sort_values(
                by=["_dt"], kind="mergesort"
            ).drop(columns=["_dt"])
        except (KeyError, TypeError, ValueError):
            combined = combined.sort_values(by=[date_col], kind="mergesort")

        return combined.reset_index(drop=True)

    @staticmethod
    def _normalize_index_minute_30m_df(df):
        """规范化 INDEX_MINUTE_30M：trade_time 可解析、升序、按 ts_code+trade_time 去重。"""
        import pandas as pd

        if df is None or getattr(df, "empty", True):
            return df
        if "trade_time" not in df.columns:
            raise ValueError("index_minute_30m missing required column: trade_time")

        out = df.copy()
        trade_time = pd.to_datetime(out["trade_time"].astype(str).str.strip(), errors="coerce")
        out = out.assign(trade_time=trade_time.dt.strftime("%Y-%m-%d %H:%M:%S"))
        out = out.dropna(subset=["trade_time"])
        if out.empty:
            raise ValueError("index_minute_30m trade_time is not parseable")

        if "ts_code" in out.columns:
            out = out.drop_duplicates(subset=["ts_code", "trade_time"], keep="last")
            sort_cols = ["ts_code", "trade_time"]
        else:
            out = out.drop_duplicates(subset=["trade_time"], keep="last")
            sort_cols = ["trade_time"]
        out = out.sort_values(by=sort_cols, kind="mergesort").reset_index(drop=True)

        leading = [c for c in ("ts_code", "trade_time") if c in out.columns]
        return out[leading + [c for c in out.columns if c not in leading]]

    def _load_saved_data_for_metadata(self, *, data_type: DataType, file_path: str, fallback_df):
        if (data_type == DataType.INDEX_DAILY
                or self.metadata_manager._get_storage_mode(data_type) == "symbol_based"):
            return pd.read_csv(self.data_root / file_path)
        if data_type != DataType.INDEX_MINUTE_30M:
            return fallback_df
        try:
            full_path = self.data_root / file_path
            if full_path.exists():
                return pd.read_csv(full_path)
        except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
            pass
        return fallback_df

    @staticmethod
    def _get_date_based_file_name(data_type: DataType, trade_date: str) -> str:
        """date_based 文件命名：必须与既有落盘事实一致，禁止引入新命名口径。"""
        special_name = UnifiedDataDownloadCore._get_special_date_based_file_name(
            data_type, trade_date
        )
        if special_name is not None:
            return special_name
        return f"{trade_date}_{UnifiedDataDownloadCore._get_file_suffix(data_type)}.csv"

    @staticmethod
    def _normalize_yyyymmdd(s: str | None) -> str | None:
        v = str(s or "").strip()
        if not v:
            return None
        v = v.replace("-", "")
        if len(v) >= 8 and v[:8].isdigit():
            return v[:8]
        return None

    @staticmethod
    def _is_date_key_storage_mode(storage_mode: str) -> bool:
        return storage_mode in {"date_based", "period_based", "global_versioned"}

    @staticmethod
    def _extract_global_versioned_key(file_path: str | None) -> str | None:
        fp = str(file_path or "")
        m = re.search(r"(\d{8})", fp)
        return m.group(1) if m else None

    @classmethod
    def _coerce_metadata_key(
        cls,
        *,
        data_type: DataType,
        symbol: str,
        trade_date: str | None,
        file_path: str | None,
        storage_mode: str,
    ) -> str:
        """将 `下载调用的 symbol 参数` 纠正为 `元数据索引 key`。

        约束：不改变业务语义；仅修复元数据索引的正确性与可观测性。
        """
        if storage_mode in {"date_based", "period_based"}:
            td = cls._normalize_yyyymmdd(trade_date)
            if td:
                return td

        if storage_mode == "global_versioned":
            version_key = cls._extract_global_versioned_key(file_path)
            if version_key:
                return version_key

        return str(symbol)

    @classmethod
    def _coerce_metadata_date_range(
        cls,
        *,
        key: str,
        start_date: str | None,
        end_date: str | None,
        storage_mode: str,
    ) -> tuple[str | None, str | None]:
        """为不同 storage_mode 统一元数据的 start/end 口径。"""
        if cls._is_date_key_storage_mode(storage_mode):
            k = cls._normalize_yyyymmdd(key)
            if k:
                return k, k
        return start_date, end_date

    @classmethod
    def _resolve_metadata_identity(
        cls,
        *,
        data_type: DataType,
        symbol: str,
        trade_date: str | None,
        file_path: str | None,
        storage_mode: str,
        start_date: str | None,
        end_date: str | None,
    ) -> tuple[str, str | None, str | None]:
        key = cls._coerce_metadata_key(
            data_type=data_type,
            symbol=symbol,
            trade_date=trade_date,
            file_path=file_path,
            storage_mode=storage_mode,
        )
        actual_start, actual_end = cls._coerce_metadata_date_range(
            key=key,
            start_date=start_date,
            end_date=end_date,
            storage_mode=storage_mode,
        )
        return key, actual_start, actual_end

    def _update_metadata_no_data(
        self,
        data_type: DataType,
        key: str,
        start_date: str | None,
        end_date: str | None
    ):
        """更新元数据（无数据场景）"""
        metadata_manager = getattr(self, "metadata_manager", None)
        if metadata_manager is not None:
            try:
                storage_mode = str(metadata_manager._get_storage_mode(data_type) or "")
            except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                storage_mode = ""
            if storage_mode == "symbol_based":
                existing = None
                try:
                    existing = metadata_manager.get_metadata(data_type, key)
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    existing = None

                candidate_rel_paths: list[str] = []
                existing_rel = (
                    str(existing.get("file_path") or "").strip()
                    if isinstance(existing, dict)
                    else ""
                )
                if existing_rel:
                    candidate_rel_paths.append(existing_rel)
                try:
                    conventional_rel = (
                        f"{self._get_subdir(data_type)}/{key}_{self._get_file_suffix(data_type)}.csv"
                    )
                    if conventional_rel not in candidate_rel_paths:
                        candidate_rel_paths.append(conventional_rel)
                except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                    pass

                for rel_path in candidate_rel_paths:
                    try:
                        full_path = self.data_root / rel_path
                    except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                        continue
                    if not full_path.exists():
                        continue
                    try:
                        import pandas as pd

                        df = pd.read_csv(full_path)
                    except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
                        df = None
                    if df is not None and not getattr(df, "empty", True):
                        payload = self._build_metadata_update_payload(
                            data_type=data_type,
                            key=key,
                            df=df,
                            file_path=rel_path,
                            start_date=start_date,
                            end_date=end_date,
                        )
                        extra_metadata = _dict_or_empty(payload.get("extra_metadata"))
                        extra_metadata["note"] = "no_data_existing_local_file_preserved"
                        payload["extra_metadata"] = extra_metadata
                        self._persist_metadata_payload(payload=payload, downloaded=True)
                        return

        self._persist_metadata_update(
            data_type=data_type,
            key=key,
            file_path=None,
            start_date=start_date,
            end_date=end_date,
            record_count=0,
            file_size_kb=0,
            downloaded=False,
            extra_metadata={"note": "no_data_or_not_downloaded"},
        )

    @staticmethod
    def _build_metadata_range_and_extras(
        data_type: DataType,
        df,
        start_date: str | None,
        end_date: str | None,
    ) -> tuple[str | None, str | None, dict[str, object]]:
        import pandas as pd

        extra_metadata: dict[str, object] = {}

        if data_type == DataType.MARGIN:
            date_value = str(start_date or end_date or "").replace("-", "")[:8]
            observed, expected, missing = UnifiedDataDownloadCore._margin_exchange_coverage(df, date_value)
            if not observed:
                coverage_status = "unknown"
            elif missing:
                coverage_status = "partial"
            else:
                coverage_status = "complete"
            extra_metadata.update(
                {
                    "exchange_coverage": sorted(observed),
                    "expected_exchanges": expected,
                    "missing_exchanges": missing,
                    "coverage_status": coverage_status,
                    "coverage_reason": (
                        "all_expected_exchanges_present"
                        if coverage_status == "complete"
                        else "missing_expected_exchange_rows"
                        if coverage_status == "partial"
                        else "no_recognized_exchange_codes"
                    ),
                }
            )
            return start_date, end_date, extra_metadata

        if data_type == DataType.INDEX_MINUTE_30M and "trade_time" in df.columns:
            ts = pd.to_datetime(df["trade_time"], errors="coerce").dropna()
            if ts.empty:
                return start_date, end_date, extra_metadata

            bars_per_day = ts.dt.strftime("%Y%m%d").value_counts()
            return (
                ts.min().strftime("%Y%m%d"),
                ts.max().strftime("%Y%m%d"),
                {
                    "latest_trade_time": ts.max().strftime("%Y-%m-%d %H:%M:%S"),
                    "bars_per_day_min": int(bars_per_day.min()),
                    "bars_per_day_median": float(bars_per_day.median()),
                    "time_grid_version": INDEX_MINUTE_30M_TIME_GRID_VERSION,
                },
            )

        for date_col in ("trade_date", "date"):
            if date_col not in df.columns:
                continue
            raw = df[date_col].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
            dates = pd.to_datetime(raw, format="mixed", errors="coerce").dropna()
            if dates.empty or len(dates) != len(raw):
                fallback_dates = pd.to_datetime(raw.str.slice(0, 10), errors="coerce")
                dates = dates.reindex(raw.index).fillna(fallback_dates).dropna()
            if dates.empty:
                return start_date, end_date, extra_metadata
            return dates.min().strftime("%Y%m%d"), dates.max().strftime("%Y%m%d"), extra_metadata

        return start_date, end_date, extra_metadata

    def _persist_metadata_update(
        self,
        *,
        data_type: DataType,
        key: str,
        file_path: str | None,
        start_date: str | None,
        end_date: str | None,
        record_count: int,
        file_size_kb: float,
        downloaded: bool,
        extra_metadata: dict[str, object],
    ) -> None:
        self.metadata_manager.update_metadata(
            data_type=data_type,
            key=key,
            file_path=file_path,
            start_date=start_date,
            end_date=end_date,
            record_count=record_count,
            file_size_kb=round(file_size_kb, 2),
            downloaded=downloaded,
            **extra_metadata,
        )
        self.metadata_manager.save(data_type)

    def _persist_metadata_payload(self, *, payload: dict[str, object], downloaded: bool) -> None:
        data_type = payload.get("data_type")
        if not isinstance(data_type, DataType):
            raise TypeError("metadata payload data_type must be DataType")
        key = str(payload.get("key") or "")
        file_path_obj = payload.get("file_path")
        start_date_obj = payload.get("start_date")
        end_date_obj = payload.get("end_date")
        record_count_obj = payload.get("record_count")
        extra_metadata = _dict_or_empty(payload.get("extra_metadata"))
        self._persist_metadata_update(
            data_type=data_type,
            key=key,
            file_path=str(file_path_obj) if file_path_obj is not None else None,
            start_date=str(start_date_obj) if start_date_obj is not None else None,
            end_date=str(end_date_obj) if end_date_obj is not None else None,
            record_count=int(record_count_obj) if isinstance(record_count_obj, int) else 0,
            file_size_kb=_float_or_zero(payload.get("file_size_kb")),
            downloaded=downloaded,
            extra_metadata=extra_metadata,
        )

    def _update_snapshot_metadata(
        self,
        *,
        data_type: DataType,
        key: str,
        df,
        file_path: str,
        start_date: str,
        end_date: str,
        snapshot_publication: dict[str, str] | None = None,
    ) -> None:
        metadata_manager = getattr(self, "metadata_manager", None)
        if metadata_manager is None:
            return
        if df is None or getattr(df, "empty", True):
            file_size_kb = 0.0
            try:
                full_path = self.data_root / file_path
                file_size_kb = full_path.stat().st_size / 1024 if full_path.exists() else 0.0
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                file_size_kb = 0.0
            self._persist_metadata_update(
                data_type=data_type,
                key=key,
                file_path=file_path,
                start_date=start_date,
                end_date=end_date,
                record_count=0,
                file_size_kb=file_size_kb,
                downloaded=True,
                extra_metadata={},
            )
            return

        payload = self._build_metadata_update_payload(
            data_type=data_type,
            key=key,
            df=df,
            file_path=file_path,
            start_date=start_date,
            end_date=end_date,
        )
        if snapshot_publication is not None:
            extra_metadata = _dict_or_empty(payload.get("extra_metadata"))
            payload["extra_metadata"] = {**extra_metadata, "snapshot_publication": snapshot_publication}
        self._persist_metadata_payload(payload=payload, downloaded=True)

    def _update_snapshot_metadata_from_file(
        self,
        *,
        data_type: DataType,
        key: str,
        file_path: str,
        start_date: str,
        end_date: str,
    ) -> None:
        metadata_manager = getattr(self, "metadata_manager", None)
        if metadata_manager is None:
            return
        try:
            import pandas as pd

            full_path = self.data_root / file_path
            df = pd.read_csv(full_path)
        except DOWNLOAD_BEST_EFFORT_EXCEPTIONS:
            return
        self._update_snapshot_metadata(
            data_type=data_type,
            key=key,
            df=df,
            file_path=file_path,
            start_date=start_date,
            end_date=end_date,
        )

    def _build_metadata_update_payload(
        self,
        *,
        data_type: DataType,
        key: str,
        df,
        file_path: str,
        start_date: str | None,
        end_date: str | None,
    ) -> dict[str, object]:
        full_path = self.data_root / file_path
        file_size_kb = full_path.stat().st_size / 1024 if full_path.exists() else 0
        actual_start, actual_end, extra_metadata = self._build_metadata_range_and_extras(
            data_type=data_type,
            start_date=start_date,
            end_date=end_date,
            df=df,
        )
        return {
            "data_type": data_type,
            "key": key,
            "file_path": file_path,
            "start_date": actual_start,
            "end_date": actual_end,
            "record_count": len(df),
            "file_size_kb": file_size_kb,
            "extra_metadata": extra_metadata,
        }

    def _update_metadata_with_data(
        self,
        data_type: DataType,
        key: str,
        df,
        file_path: str,
        start_date: str | None,
        end_date: str | None
    ):
        """更新元数据（有数据场景）"""
        payload = self._build_metadata_update_payload(
            data_type=data_type,
            key=key,
            df=df,
            file_path=file_path,
            start_date=start_date,
            end_date=end_date,
        )
        self._persist_metadata_payload(payload=payload, downloaded=True)

    def _get_subdir(self, data_type: DataType) -> str:
        """获取子目录名称"""
        # SSOT：统一目录布局（避免多处重复 mapping 造成 `脑裂路径`）
        from zservices.data.core.unified_storage_layout import get_raw_subdir

        return get_raw_subdir(data_type)

    @staticmethod
    def _get_file_suffix(data_type: DataType) -> str:
        """获取文件后缀名称"""
        from zservices.data.core.unified_storage_layout import get_file_suffix

        return get_file_suffix(data_type)

    # ==================== 数据验证 ====================

    def validate_data(
        self,
        data_type: DataType,
        validation_level: ValidationLevel = ValidationLevel.NORMAL
    ) -> ValidationReport:
        """验证数据

        Args:
            data_type: 数据类型
            validation_level: 验证级别

        Returns:
            ValidationReport: 验证报告
        """
        try:
            # 使用数据验证框架（目录级验证）并转换为核心层 ValidationReport
            data_dir = self.data_root / self._get_subdir(data_type)
            framework_report = self.validation_framework.validate_data_directory(data_dir)

            validation_errors: JsonRows = []
            for issue in framework_report.issues:
                validation_errors.append(
                    {
                        "severity": getattr(getattr(issue, "severity", None), "value", str(getattr(issue, "severity", ""))),
                        "message": getattr(issue, "message", ""),
                        "file_path": getattr(issue, "file_path", None),
                        "details": getattr(issue, "details", None),
                        "category": getattr(issue, "category", "validation"),
                    }
                )

            is_valid = framework_report.error_files == 0
            return ValidationReport(
                data_type=data_type.value,
                is_valid=is_valid,
                total_records=framework_report.total_files,
                invalid_records=framework_report.error_files,
                validation_errors=validation_errors,
                metadata={
                    "passed_files": framework_report.passed_files,
                    "warning_files": framework_report.warning_files,
                    "data_dir": str(data_dir),
                    "validation_level": getattr(validation_level, "value", str(validation_level)),
                },
            )

        except DOWNLOAD_RESULT_REPORT_EXCEPTIONS as e:
            self.logger.error(f"Validation failed: {e}")
            return ValidationReport(
                data_type=data_type.value,
                is_valid=False,
                total_records=0,
                invalid_records=0,
                validation_errors=[{"error": str(e)}]
            )

    # ==================== Helper Methods ====================

    def _get_symbols(self, data_type: DataType, use_full_market: bool) -> list[str]:
        """获取股票列表"""
        if use_full_market or data_type == DataType.FUND_DATA:
            all_stocks = self.stock_pool_manager.get_all_stocks_full()
        else:
            all_stocks = self.stock_pool_manager.get_stock_pool()

        return all_stocks["symbol"].tolist() if not all_stocks.empty else []

    def _generate_trace_id(self) -> str:
        """生成追踪ID"""
        from zinfra.base.audit import generate_trace_id
        return generate_trace_id()

    def set_error_handling_mode(self, fail_fast: bool = True):
        """设置错误处理模式

        Args:
            fail_fast: True=快速失败, False=容错继续
        """
        self.fail_fast = fail_fast
        self.logger.info(f"Error handling mode: {'fail-fast' if fail_fast else 'tolerant'}")

    def get_config_value(self, key: str, default: object | None = None) -> object:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值或默认值
        """
        return self._config.get(key, default)
