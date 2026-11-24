#!/usr/bin/env python3
"""
文件路径：zservices/jobs/unified_data_download_job.py
文件名：unified_data_download_job.py
文件职责：保留旧同步下载入口，包装已有缺口分析和下载核心。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Protocol, TypeGuard

from share.types import AuditLevel
from share.utils.json_mapping import as_json_dict as _json_dict
from zinfra.base.audit import AuditAction, audit_logger, generate_trace_id
from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]

if TYPE_CHECKING:
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike


class _GapInfoLike(Protocol):
    symbol: str
    start_date: datetime | str
    end_date: datetime | str
    metadata: Mapping[str, object]


class _GapResultLike(Protocol):
    gaps: Sequence[_GapInfoLike]
    total_gaps: int
    total_symbols: int




def _int_value(raw: object, default: int = 0) -> int:
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    if isinstance(raw, str):
        try:
            return int(float(raw))
        except ValueError:
            return default
    return default


def _float_value(raw: object, default: float = 0.0) -> float:
    if isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, int | float):
        return float(raw)
    if isinstance(raw, str):
        try:
            return float(raw)
        except ValueError:
            return default
    return default


def _is_gap_result_like(raw: object) -> TypeGuard[_GapResultLike]:
    return (
        hasattr(raw, "gaps")
        and isinstance(raw.gaps, Sequence)
        and hasattr(raw, "total_gaps")
        and hasattr(raw, "total_symbols")
    )


def _confirmed_gaps(gap_result: _GapResultLike) -> list[_GapInfoLike]:
    """仅返回已确认的缺口，避免对元数据未知标的盲目重拉。"""
    confirmed: list[_GapInfoLike] = []
    for gap in gap_result.gaps:
        metadata = getattr(gap, "metadata", None)
        status = metadata.get("status") if isinstance(metadata, Mapping) else None
        if status != "metadata_unavailable":
            confirmed.append(gap)
    return confirmed


def _gap_date_range(gaps: Sequence[_GapInfoLike]) -> tuple[datetime, datetime] | None:
    """把缺口区间折叠成一次下载所需的最小包络日期范围。"""
    parsed: list[tuple[datetime, datetime]] = []
    for gap in gaps:
        raw_start = getattr(gap, "start_date", None)
        raw_end = getattr(gap, "end_date", None)
        try:
            start = raw_start if isinstance(raw_start, datetime) else datetime.fromisoformat(str(raw_start))
            end = raw_end if isinstance(raw_end, datetime) else datetime.fromisoformat(str(raw_end))
        except (TypeError, ValueError):
            continue
        if start <= end:
            parsed.append((start, end))
    if not parsed:
        return None
    return min(item[0] for item in parsed), max(item[1] for item in parsed)

RECOVERABLE_JOB_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
    ModuleNotFoundError,
)


def _compute_recent_3y_date_range(now: datetime) -> tuple[str, str]:
    """返回日更任务实际需要维护的近期窗口。

    保留旧函数名以兼容外部调用；当前正式消费者只依赖约一年（技术指标
    252 个交易日、候选池 180 天、RL 训练 80 天），不再因缺口分析默认
    扫描三年而触发无业务价值的历史补数。
    """
    from datetime import timedelta

    end_date = now
    start_date = end_date - timedelta(days=365)
    return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")


def _update_mongodb_task_status(
    mongodb_task_id: str | None,
    *,
    status: str,
    progress: int | None = None,
    current_step: str | None = None,
    error: str | None = None,
) -> None:
    if not mongodb_task_id:
        return
    try:
        from zservices.jobs.task_queue_manager import resolve_task_queue_manager

        task_manager = resolve_task_queue_manager()
        task_manager.update_task_status(
            task_id=mongodb_task_id,
            status=status,
            progress=int(progress) if progress is not None else None,
            current_step=current_step,
            error=error,
        )
    except RECOVERABLE_JOB_EXCEPTIONS as exc:  # pragma: no cover - 观测兜底
        logger.warning("更新MongoDB任务状态失败: %s", exc)


def _get_stock_pool_factory(
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> StockPoolManagerFactoryLike:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

    return resolve_stock_pool_manager_factory(stock_pool_factory)


def _load_symbol_universe(
    trace_id: str,
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> tuple[list[str], list[str]]:
    from zservices.data.unified_symbol_service import get_unified_symbol_service

    factory = _get_stock_pool_factory(stock_pool_factory)
    spm = factory.get_stock_pool_manager()
    stock_pool = spm.get_stock_pool()
    stock_symbols = stock_pool["symbol"].tolist() if not stock_pool.empty else []

    symbol_service = get_unified_symbol_service()
    index_result = symbol_service.get_index_symbols()
    index_symbols = index_result.symbols if index_result and index_result.symbols else []

    logger.info(
        "[%s] 开始多数据类型缺口分析 - 股票:%d只, 指数:%d个",
        trace_id,
        len(stock_symbols),
        len(index_symbols),
    )
    return stock_symbols, index_symbols


def _run_gap_analysis(
    *,
    stock_symbols: list[str],
    index_symbols: list[str],
    data_types: list[str] | None,
    force_refresh: bool,
    start_date_str: str,
    end_date_str: str,
    trace_id: str,
) -> JsonDict:
    from zservices.data.data_operation_service import get_data_operation_service

    data_operation_service = get_data_operation_service()
    return _json_dict(
        data_operation_service.orchestrate_multi_type_data_download(
            stock_symbols=stock_symbols,
            index_symbols=index_symbols,
            data_types=data_types,
            enable_integrity_check=True,
            use_cache=not force_refresh,
            start_date=start_date_str,
            end_date=end_date_str,
        )
    )


def _refresh_metadata_for_downloaded_types(
    *,
    download_details: Mapping[str, object],
    trace_id: str,
) -> None:
    downloaded_types = [
        dt
        for dt, details in download_details.items()
        if not _json_dict(details).get("skipped")
        and _int_value(_json_dict(details).get("completed")) > 0
    ]
    if not downloaded_types:
        logger.info("[%s] 无成功下载的数据，跳过元数据刷新", trace_id)
        return

    logger.info("[%s] 成功下载的数据类型: %s", trace_id, ", ".join(downloaded_types))

    # B2：legacy 元数据扫描器退役。
    # 元数据 SSOT 由 UnifiedDataDownloadCore 在下载完成时增量写入 `unified/metadata/*.meta.json`。
    audit_logger.log(
        action=AuditAction.EXECUTE,
        resource="metadata/ssot",
        level=AuditLevel.INFO,
        details={
            "event": "metadata_ssot_refresh_noop",
            "downloaded_types": list(downloaded_types),
            "trace_id": trace_id,
            "note": "legacy scanner retired; SSOT updated by UnifiedDataDownloadCore",
        },
    )
    logger.info(
        "[%s] 元数据刷新：SSOT-only（legacy 已退役）。如怀疑索引不一致，可运行 recent check/backfill 工具。",
        trace_id,
    )
    return


def execute_daily_data_update(
    data_types: list[str] | None = None,
    force_refresh: bool = False,
    trace_id: str | None = None,
    mongodb_task_id: str | None = None,  # ✅ 添加MongoDB任务ID参数
) -> JsonDict:
    """执行每日数据更新（增量更新10种数据类型）

    正式 17:30 日更由数据更新调度器执行。本函数保留旧同步下载接口。

    Args:
        data_types: 要更新的数据类型列表，None表示更新所有10种类型
        force_refresh: 是否强制刷新（忽略缓存）
        trace_id: 追踪ID，用于审计日志

    Returns:
        {
            "success": True,
            "analysis": { ... },      # 缺口分析结果
            "download": { ... },      # 下载和未完成项
            "duration_minutes": 45.5,
            "timestamp": "2025-10-15T12:00:00",
        }
    """
    if trace_id is None:
        trace_id = generate_trace_id()

    start_time = datetime.now()

    start_date_str, end_date_str = _compute_recent_3y_date_range(start_time)

    # 记录任务开始
    audit_logger.log(
        action=AuditAction.EXECUTE,
        resource="daily_data_update",
        level=AuditLevel.INFO,
        details={
            "event": "job_started",
            "data_types": data_types or "all_10_types",
            "force_refresh": force_refresh,
            "trace_id": trace_id,
        },
    )

    try:
        stock_symbols, index_symbols = _load_symbol_universe(trace_id)

        # ========== 阶段1: 缺口分析（复用已有功能）==========
        analysis_result = _run_gap_analysis(
            stock_symbols=stock_symbols,
            index_symbols=index_symbols,
            data_types=data_types,
            force_refresh=force_refresh,
            start_date_str=start_date_str,
            end_date_str=end_date_str,
            trace_id=trace_id,
        )

        if not analysis_result.get("success"):
            error_msg = analysis_result.get("error", "未知错误")
            logger.error("[%s] 缺口分析失败: %s", trace_id, error_msg)
            _update_mongodb_task_status(
                mongodb_task_id,
                status="failed",
                progress=0,
                error=f"gap_analysis_failed: {error_msg}",
            )
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="daily_data_update/analysis",
                level=AuditLevel.ERROR,
                details={
                    "event": "analysis_failed",
                    "error": error_msg,
                    "trace_id": trace_id,
                },
            )
            return {
                "success": False,
                "error": error_msg,
                "stage": "analysis",
                "duration_minutes": (datetime.now() - start_time).total_seconds() / 60.0,
                "timestamp": datetime.now().isoformat(),
            }

        summary = _json_dict(analysis_result.get("summary"))
        logger.info(
            "[%s] 缺口分析完成 - 总缺口数:%s, 预估时间:%.1f分钟",
            trace_id,
            summary.get("total_gaps"),
            _float_value(summary.get("total_estimated_time_minutes")),
        )

        analysis_results = _json_dict(analysis_result.get("analysis_results"))
        # 分析失败的类型不会计入汇总缺口数，需要逐类确认才能判定完整。
        if _int_value(summary.get("total_gaps")) == 0 and all(
            _is_gap_result_like(result) and result.total_gaps == 0
            for result in analysis_results.values()
        ):
            logger.info("[%s] 所有数据完整，无需下载", trace_id)
            _update_mongodb_task_status(
                mongodb_task_id,
                status="completed",
                progress=100,
                current_step="无缺口，无需下载",
            )
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="daily_data_update",
                level=AuditLevel.INFO,
                details={
                    "event": "no_gaps_found",
                    "trace_id": trace_id,
                    **summary,
                },
            )
            duration = (datetime.now() - start_time).total_seconds() / 60.0
            return {
                "success": True,
                "analysis": analysis_result,
                "download": {"message": "所有数据完整，无需下载"},
                "duration_minutes": duration,
                "timestamp": datetime.now().isoformat(),
            }

        # ========== 阶段2: 执行下载 ==========
        logger.info("[%s] 开始执行多数据类型下载", trace_id)

        # 使用核心下载器执行下载
        from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
        from zservices.data.gap_analysis_service import get_gap_analysis_service

        download_core: UnifiedDataDownloadCore | None = None
        total_downloaded = 0
        total_failed = 0
        download_details: dict[str, JsonDict] = {}

        # ✅ 初始化进度跟踪
        total_data_types = len(analysis_results)
        completed_data_types = 0

        # 遍历每个数据类型的缺口分析结果，执行下载
        for data_type_str, gap_result in analysis_results.items():
            completed_data_types += 1
            # ✅ 更新MongoDB进度（数据类型切换）
            progress = int((completed_data_types / max(1, total_data_types)) * 100)
            _update_mongodb_task_status(
                mongodb_task_id,
                status="running",
                progress=progress,
                current_step=(
                    f"正在处理 {data_type_str} ({completed_data_types}/{total_data_types})"
                ),
            )

            # 跳过错误或无缺口的数据类型
            if _json_dict(gap_result).get("error"):
                logger.warning("[%s] 跳过%s：分析失败", trace_id, data_type_str)
                # An analysis failure leaves the requested data unresolved.  It
                # must not be reported as an overall successful download merely
                # because no provider call was attempted.
                download_details[data_type_str] = {
                    "success": False,
                    "skipped": True,
                    "reason": "analysis_failed",
                    "error": str(_json_dict(gap_result).get("error") or "gap_analysis_failed"),
                }
                total_failed += 1
                continue

            if not _is_gap_result_like(gap_result):
                logger.warning("[%s] 跳过%s：分析结果格式无效", trace_id, data_type_str)
                download_details[data_type_str] = {
                    "success": False,
                    "skipped": True,
                    "reason": "invalid_gap_result",
                }
                total_failed += 1
                continue

            if gap_result.total_gaps == 0:
                logger.info("[%s] 跳过%s：无缺口", trace_id, data_type_str)
                download_details[data_type_str] = {"skipped": True, "reason": "no_gaps"}
                continue

            confirmed_gaps = _confirmed_gaps(gap_result)
            if not confirmed_gaps:
                logger.info("[%s] 跳过%s：仅存在元数据未知项", trace_id, data_type_str)
                download_details[data_type_str] = {
                    "success": False,
                    "skipped": True,
                    "reason": "metadata_unavailable",
                }
                # The gap is intentionally not guessed or blindly re-downloaded,
                # but it is still unresolved and therefore cannot yield success.
                total_failed += 1
                continue

            gap_date_range = _gap_date_range(confirmed_gaps)
            if gap_date_range is None:
                logger.error("[%s] %s缺口日期无效，未执行下载", trace_id, data_type_str)
                download_details[data_type_str] = {
                    "success": False,
                    "error": "invalid_confirmed_gap_date_range",
                }
                total_failed += len(confirmed_gaps)
                continue

            if download_core is None:
                download_core = UnifiedDataDownloadCore(
                    name="daily_download_core",
                    gap_analysis_service=get_gap_analysis_service(),
                )
                download_core.initialize()

            # 执行下载
            try:
                logger.info(
                    "[%s] 下载%s: %d个缺口, %d个标的",
                    trace_id,
                    data_type_str,
                    len(confirmed_gaps),
                    len({gap.symbol for gap in confirmed_gaps}),
                )

                # 从字符串转换为DataType枚举
                from share.types import DataType

                data_type = DataType.from_string(data_type_str)

                # 提取需要下载的股票列表（从缺口信息中获取）
                symbols_to_download = list({gap.symbol for gap in confirmed_gaps})

                # 调用核心下载器
                download_result = download_core.download_data(
                    data_type=data_type,
                    symbols=symbols_to_download,
                    # 缺口分析已给出真实区间；显式传入，避免 symbol-based
                    # provider 因缺少起止日期返回空结果并被误记为成功。
                    date_range=gap_date_range,
                )

                # 统计结果
                total_downloaded += download_result.completed_symbols
                total_failed += len(download_result.failed_symbols)

                download_details[data_type_str] = {
                    "success": download_result.status.value == "completed",
                    "completed": download_result.completed_symbols,
                    "failed": len(download_result.failed_symbols),
                    "duration_seconds": download_result.duration_seconds,
                    "date_range": [
                        gap_date_range[0].strftime("%Y-%m-%d"),
                        gap_date_range[1].strftime("%Y-%m-%d"),
                    ],
                }

                logger.info(
                    "[%s] %s下载完成: 成功%d, 失败%d",
                    trace_id,
                    data_type_str,
                    download_result.completed_symbols,
                    len(download_result.failed_symbols),
                )

            except RECOVERABLE_JOB_EXCEPTIONS as e:
                logger.error("[%s] %s下载失败: %s", trace_id, data_type_str, e, exc_info=True)
                download_details[data_type_str] = {
                    "success": False,
                    "error": str(e),
                }
                total_failed += len(confirmed_gaps)

        # ========== 阶段3: 刷新元数据 ==========
        logger.info("[%s] 开始刷新元数据（确保缺口分析准确性）", trace_id)
        try:
            _refresh_metadata_for_downloaded_types(
                download_details=download_details,
                trace_id=trace_id,
            )
        except RECOVERABLE_JOB_EXCEPTIONS as exc:
            logger.error("[%s] 元数据刷新过程失败: %s", trace_id, exc, exc_info=True)

        # 计算总耗时
        duration = (datetime.now() - start_time).total_seconds() / 60.0

        incomplete_types = sorted(
            data_type
            for data_type, detail in download_details.items()
            if _json_dict(detail).get("success") is False
        )
        overall_success = total_failed == 0 and not incomplete_types
        terminal_status = "completed" if overall_success else "failed"
        terminal_error = None if overall_success else (
            "daily_data_update_incomplete:"
            f" failed_items={total_failed}; incomplete_types={','.join(incomplete_types)}"
        )

        # MongoDB task state must agree with the actual download outcome.  The
        # old code always wrote completed here, which made failed provider
        # responses and unresolved gap-analysis rows look successful to UI/task
        # consumers.
        _update_mongodb_task_status(
            mongodb_task_id,
            status=terminal_status,
            progress=100,
            current_step=f"下载完成 - 成功:{total_downloaded}, 失败:{total_failed}",
            error=terminal_error,
        )

        # 记录下载完成的审计日志
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="daily_data_update/download",
            level=AuditLevel.INFO if overall_success else AuditLevel.ERROR,
            details={
                "event": "download_completed" if overall_success else "download_failed",
                "success": overall_success,
                "total_gaps": _int_value(summary.get("total_gaps")),
                "total_downloaded": total_downloaded,
                "total_failed": total_failed,
                "duration_minutes": duration,
                "download_details": download_details,
                "trace_id": trace_id,
            },
        )

        logger.info(
            "[%s] 数据更新任务完成 - 缺口数:%s, 成功:%d, 失败:%d, 耗时:%.1f分钟",
            trace_id,
            summary.get("total_gaps"),
            total_downloaded,
            total_failed,
            duration,
        )

        return {
            "success": overall_success,
            "analysis": analysis_result,
            "download": {
                "summary": {
                    "total_downloaded": total_downloaded,
                    "total_failed": total_failed,
                    "incomplete_types": incomplete_types,
                },
                "details": download_details,
            },
            "duration_minutes": duration,
            "timestamp": datetime.now().isoformat(),
        }

    except RECOVERABLE_JOB_EXCEPTIONS as e:
        duration = (datetime.now() - start_time).total_seconds() / 60.0
        logger.error("[%s] 数据更新任务失败: %s", trace_id, e, exc_info=True)

        # ✅ 更新MongoDB任务状态为失败
        _update_mongodb_task_status(
            mongodb_task_id,
            status="failed",
            progress=0,
            error=str(e),
        )

        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="daily_data_update",
            level=AuditLevel.ERROR,
            details={
                "event": "job_failed",
                "error": str(e),
                "duration_minutes": duration,
                "trace_id": trace_id,
            },
        )
        return {
            "success": False,
            "error": str(e),
            "stage": "execution",
            "duration_minutes": duration,
            "timestamp": datetime.now().isoformat(),
        }
