"""
文件路径：zservices/data/data_operation_service_orchestration_mixin.py
文件名：data_operation_service_orchestration_mixin.py
主要职责：DataOperationService 的编排/下载相关重方法同层拆分（超大文件治理，>800）。

说明：
- 仅做同层拆分与职责聚合，不改业务语义；
- 对外 import surface 保持由 data_operation_service.py 统一提供；
- 本文件仅包含 mixin，不应被跨层引用。
"""

from __future__ import annotations
from zinfra.logging import get_logger

import logging
from datetime import datetime, timedelta
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol, TypeGuard, cast

from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.base.unified_base_manager import UnifiedManager
from zinfra.interfaces.i_data_operation_service import (
    IDataOperationService,
    OperationType,
    TaskStatus,
)

DATA_OPERATION_ORCHESTRATION_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

# 延迟导入ServiceOrchestrator避免循环依赖
# from zservices.governance.service_orchestrator import ServiceOrchestrator
# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from zinfra.persistence.unified_data_manager import (
    UnifiedDataManager,
    get_unified_data_manager,
)
from zservices.monitoring.data_status_checker import DataStatusChecker
from zservices.jobs.task_queue_manager import TaskQueueManager

if TYPE_CHECKING:
    from trad_data.loader.base_loader import BaseLoader as DataLoader

    ServiceOrchestrator = Any
else:
    DataLoader = Any  # 运行时使用Any类型
    ServiceOrchestrator = Any  # 运行时使用Any类型

from zinfra.config.mongo_settings import (
    DEFAULT_MONGO_URI,
    mongo_db_name_from_env,
    mongo_uri_from_env,
)

logger = get_logger(__name__)


class _GapInfoLike(Protocol):
    metadata: dict[str, Any]


class _GapAnalysisResultLike(Protocol):
    gaps: Sequence[_GapInfoLike]
    total_gaps: int


class _BucketStatsLike(Protocol):
    @property
    def total_gaps(self) -> int: ...


class _StatusGapAnalysisResultLike(Protocol):
    @property
    def gaps(self) -> Sequence[object]: ...

    @property
    def bucket_stats(self) -> _BucketStatsLike | None: ...


class _StatusGapAnalysisResultWithTotalGaps(_StatusGapAnalysisResultLike, Protocol):
    total_gaps: int


class _UnifiedTypeManagerLike(Protocol):
    def get_storage_key(self, data_type: object) -> str: ...


def _is_gap_analysis_result_like(result: object, gap_analysis_result_cls: type) -> TypeGuard[_GapAnalysisResultLike]:
    return isinstance(result, gap_analysis_result_cls)


def _count_status_total_gaps(result: _StatusGapAnalysisResultLike) -> int:
    bucket_stats = result.bucket_stats
    if bucket_stats is not None:
        return bucket_stats.total_gaps
    return len(result.gaps)


def _with_status_total_gaps(
    result: _StatusGapAnalysisResultLike,
) -> _StatusGapAnalysisResultWithTotalGaps:
    setattr(result, "total_gaps", _count_status_total_gaps(result))
    return cast(_StatusGapAnalysisResultWithTotalGaps, result)


def _append_metadata_unavailable_recommendation(
    recommendations: list[str],
    *,
    unknown_count: int,
    metadata_unavailable_types: list[str],
) -> None:
    if unknown_count <= 0:
        return
    recommendations.append(
        f"⚠️ 检测到 {unknown_count} 种数据类型的元数据未就绪（{', '.join(metadata_unavailable_types[:3])}等），"
        "建议先运行元数据扫描或等待元数据预热完成"
    )


def _append_volume_recommendation(recommendations: list[str], *, total_estimated_volume: int) -> None:
    if total_estimated_volume > 100 * 1024:
        recommendations.append(
            f"💾 预估数据量较大（{total_estimated_volume / 1024:.1f} GB），"
            "建议分批下载或缩小时间窗口"
        )
    elif total_estimated_volume > 10 * 1024:
        recommendations.append(
            f"💡 预估数据量约 {total_estimated_volume / 1024:.1f} GB，建议确保磁盘空间充足"
        )


def _append_time_recommendation(recommendations: list[str], *, total_estimated_time: float) -> None:
    if total_estimated_time > 24 * 60:
        recommendations.append(
            f"⏰ 预估时间较长（{total_estimated_time / 60:.1f} 小时），"
            "建议缩小数据类型范围或使用增量更新"
        )
    elif total_estimated_time > 2 * 60:
        recommendations.append(
            f"⏱️ 预估时间约 {total_estimated_time / 60:.1f} 小时，建议在非高峰时段执行"
        )


def _append_gate_recommendations(recommendations: list[str], *, gate_counts: dict[str, int]) -> None:
    if gate_counts["block"] > 0:
        recommendations.append(
            f"🚫 有 {gate_counts['block']} 种数据类型被Gate阻塞，"
            "强烈建议先检查元数据状态或缩小范围再下载"
        )
    if gate_counts["warn"] > 0:
        recommendations.append(
            f"⚠️ 有 {gate_counts['warn']} 种数据类型触发Gate警告，建议分批下载以降低风险"
        )


def _append_high_gap_recommendation(
    recommendations: list[str], *, high_gap_types: list[tuple[str, int]]
) -> None:
    if not high_gap_types:
        return
    top_3 = sorted(high_gap_types, key=lambda x: x[1], reverse=True)[:3]
    recommendations.append(
        f"📊 以下数据类型缺口较多："
        + ", ".join(f"{dt}({count}个)" for dt, count in top_3)
        + "，建议优先下载或使用抽样分析"
    )


def _append_total_gap_recommendations(recommendations: list[str], *, total_gaps: int) -> None:
    if total_gaps > 2000:
        recommendations.append("💡 缺口数量较多，建议使用抽样分析功能以获得更准确的预估")


def _append_empty_gap_recommendation(
    recommendations: list[str], *, total_gaps: int, unknown_count: int
) -> None:
    if total_gaps != 0:
        return
    if unknown_count > 0:
        recommendations.append(
            "✅ 已有数据的部分完整，但部分数据类型元数据未知，"
            "建议先运行元数据扫描以确认真实状态"
        )
    else:
        recommendations.append("🎉 所有数据都已完整，无需下载！")


def _append_default_gap_recommendation(recommendations: list[str], *, total_gaps: int) -> None:
    if not recommendations and total_gaps > 0:
        recommendations.append(f"✅ 缺口分析完成，共发现 {total_gaps} 个缺口，可以开始下载")


def _collect_recommendation_inputs(
    analysis_results: dict[str, Any], *, gap_analysis_result_cls: type
) -> tuple[int, list[str], list[tuple[str, int]]]:
    unknown_count = 0
    metadata_unavailable_types: list[str] = []
    high_gap_types: list[tuple[str, int]] = []

    for data_type, result in analysis_results.items():
        if not _is_gap_analysis_result_like(result, gap_analysis_result_cls):
            continue

        unknown_gaps = sum(
            gap.metadata.get("status") == "metadata_unavailable" for gap in result.gaps
        )
        if unknown_gaps > 0:
            unknown_count += 1
            metadata_unavailable_types.append(data_type)
        if result.total_gaps > 1000:
            high_gap_types.append((data_type, result.total_gaps))

    return unknown_count, metadata_unavailable_types, high_gap_types


def _build_multi_type_download_summary(
    *,
    total_gaps: int,
    total_estimated_time: float,
    total_estimated_volume: int,
    stock_symbols_count: int,
    index_symbols_count: int,
    data_types_count: int,
) -> dict[str, Any]:
    return {
        "total_gaps": total_gaps,
        "total_estimated_time_minutes": total_estimated_time,
        "total_estimated_volume_mb": total_estimated_volume,
        "needs_download": total_gaps > 0,
        "stock_symbols_count": stock_symbols_count,
        "index_symbols_count": index_symbols_count,
        "data_types_count": data_types_count,
    }


def _build_multi_type_download_gate_summary(*, gate_counts: dict[str, int]) -> dict[str, int]:
    return {
        "pass_count": gate_counts["pass"],
        "warn_count": gate_counts["warn"],
        "block_count": gate_counts["block"],
    }


class DataOperationServiceOrchestrationMixin:
    logger: logging.Logger = logger

    def trigger_unified_download(
        self, dry_run: bool = False, trace_id: str | None = None
    ) -> dict[str, Any]:
        """统一触发数据下载（基于缺口检测的增量更新）

        使用新下载管线（DataDownloadFacade/UnifiedDataDownloadService）的缺口检测逻辑，统一进行增量更新

        Args:
            dry_run: 是否为预演模式，仅分析不下载
            trace_id: 跟踪ID，用于审计日志贯通，如果为None则自动生成
        Returns:
            Dict[str, Any]: 结果信息
        """
        # 导入审计相关模块
        from zinfra.base.audit import audit_logger, generate_trace_id

        # 优先使用传入的trace_id
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            logger.info(f"开始统一数据下载触发（基于缺口检测），trace_id: {trace_id}")

            # 记录统一编排开始的审计日志
            audit_logger.log(
                stage="unified_data_orchestration",
                event="orchestration_start",
                data={
                    "dry_run": dry_run,
                    "trigger_source": "data_operation_service",
                    "orchestration_type": "gap_based_download",
                },
                trace_id=trace_id,
            )

            # 创建下载门面（新管线）
            from zservices.data.download_facade import DataDownloadFacade

            facade = DataDownloadFacade()

            result = {
                "success": False,
                "action": "gap_based_download",
                "message": "",
                "dry_run": dry_run,
            }

            stock_result = facade.download_stock_data(
                symbols=None,
                use_full_market=True,
                dry_run=dry_run,
                trace_id=trace_id,
            )
            fund_result = facade.download_fund_data(
                symbols=None,
                dry_run=dry_run,
                trace_id=trace_id,
            )
            index_result = facade.download_index_data(
                symbols=None,
                dry_run=dry_run,
                trace_id=trace_id,
            )

            if dry_run:
                # 预演模式，返回分析结果
                result.update(
                    {
                        "success": True,
                        "message": "缺口分析完成（预演模式）",
                        "stock_analysis": stock_result,
                        "fund_analysis": fund_result,
                        "index_analysis": index_result,
                        "trace_id": trace_id,
                    }
                )

                # 记录预演模式的审计日志
                audit_logger.log(
                    stage="unified_data_orchestration",
                    event="dry_run_completed",
                    data={
                        "stock_gaps": (
                            stock_result.get("total_gaps", 0)
                            if isinstance(stock_result, dict)
                            else 0
                        ),
                        "fund_gaps": (
                            fund_result.get("total_gaps", 0) if isinstance(fund_result, dict) else 0
                        ),
                        "index_gaps": (
                            index_result.get("total_gaps", 0)
                            if isinstance(index_result, dict)
                            else 0
                        ),
                    },
                    trace_id=trace_id,
                )
            else:
                # 实际执行模式
                stock_success = stock_result.get("status") == "completed"
                fund_success = fund_result.get("status") == "completed"
                index_success = index_result.get("status") == "completed"

                overall_success = stock_success and fund_success and index_success

                result.update(
                    {
                        "success": overall_success,
                        "message": (
                            f"数据下载{' 成功' if overall_success else ' 部分失败'}: "
                            f"股票数据{' 成功' if stock_success else '失败'}, "
                            f"资金数据{' 成功' if fund_success else '失败'}, "
                            f"指数数据{' 成功' if index_success else '失败'}"
                        ),
                        "stock_result": stock_result,
                        "fund_result": fund_result,
                        "index_result": index_result,
                        "trace_id": trace_id,
                    }
                )

                # 记录实际执行完成的审计日志
                audit_logger.log(
                    stage="unified_data_orchestration",
                    event="orchestration_completed",
                    data={
                        "overall_success": overall_success,
                        "stock_success": stock_success,
                        "fund_success": fund_success,
                        "index_success": index_success,
                        "execution_summary": result["message"],
                    },
                    trace_id=trace_id,
                )

            logger.info(f"统一数据下载完成: {result['message']}, trace_id: {trace_id}")
            return result

        except DATA_OPERATION_ORCHESTRATION_EXCEPTIONS as e:
            logger.error(f"统一数据下载失败: {e}, trace_id: {trace_id}")

            # 记录异常的审计日志
            audit_logger.log(
                stage="unified_data_orchestration",
                event="orchestration_failed",
                data={"error_message": str(e), "error_type": type(e).__name__, "dry_run": dry_run},
                trace_id=trace_id,
            )

            return {
                "success": False,
                "action": "error",
                "message": f"下载失败: {str(e)}",
                "dry_run": dry_run,
                "trace_id": trace_id,
            }

    def orchestrate_multi_type_data_download(
        self,
        stock_symbols: list[str],
        index_symbols: list[str],
        data_types: list[str] | None = None,
        enable_integrity_check: bool = True,
        use_cache: bool = False,
        start_date: str | None = None,  # ✅ 添加开始日期参数
        end_date: str | None = None,  # ✅ 添加结束日期参数
    ) -> dict[str, Any]:
        """多数据类型统一下载编排（扩展到10种数据类型）

        100%复用 GapAnalysisService 的缜密逻辑，支持10种核心数据类型的智能缺口分析。

        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            data_types: 要下载的数据类型列表，默认为10种核心数据
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存

        Returns:
            {
                "analysis_results": {
                    "stock": GapAnalysisResult,
                    "index_daily": GapAnalysisResult,
                    "fund_data": GapAnalysisResult,
                    "stock_technical": GapAnalysisResult,
                    "dragon_tiger_list": GapAnalysisResult,
                    "enhanced_money_flow": GapAnalysisResult,
                    "institutional_flow": GapAnalysisResult,
                    "stock_fundamental": GapAnalysisResult,
                    "stock_basic": GapAnalysisResult,
                    "share_capital": GapAnalysisResult,
                },
                "summary": {
                    "total_gaps": 500,
                    "total_estimated_time_minutes": 75.5,
                    "total_estimated_volume_mb": 250,
                    "needs_download": True,
                },
                "gate_summary": {
                    "pass_count": 8,
                    "warn_count": 2,
                    "block_count": 0,
                }
            }
        """
        try:
            from share.types import DataType
            from zservices.data.gap_analysis_service import GapAnalysisService

            # 默认下载的9种数据类型
            if data_types is None:
                data_types = [
                    DataType.STOCK.value,
                    DataType.INDEX_DAILY.value,
                    DataType.FUND_DATA.value,
                    DataType.STOCK_TECHNICAL.value,
                    DataType.DRAGON_TIGER_LIST.value,
                    DataType.INSTITUTIONAL_FLOW.value,
                    DataType.STOCK_FUNDAMENTAL.value,
                    DataType.STOCK_BASIC.value,
                    DataType.SHARE_CAPITAL.value,
                ]

            logger.info(
                f"开始多数据类型缺口分析 - "
                f"股票:{len(stock_symbols)}个, 指数:{len(index_symbols)}个, "
                f"数据类型:{len(data_types)}种"
            )

            # ✅ 修复：使用工厂函数确保服务已正确初始化
            from zservices.data.gap_analysis_service import get_gap_analysis_service

            gap_service = get_gap_analysis_service()

            # 🔍 临时调试日志 - 检查服务初始化状态
            logger.info(f"🔍 [DEBUG] GapAnalysisService 初始化状态:")
            logger.info(f"   - is_initialized: {gap_service.is_initialized}")
            logger.info(f"   - is_started: {gap_service.is_started}")
            logger.info(f"   - has meta_factory: {hasattr(gap_service, 'meta_factory')}")
            if hasattr(gap_service, "meta_factory"):
                logger.info(f"   - meta_factory is None: {gap_service.meta_factory is None}")
                logger.info(f"   - meta_factory type: {type(gap_service.meta_factory).__name__}")

            # 结果汇总
            analysis_results: dict[str, Any] = {}
            total_gaps = 0
            total_estimated_time = 0.0
            total_estimated_volume = 0
            gate_counts = {"pass": 0, "warn": 0, "block": 0}

            # 对每种数据类型执行缺口分析（100%复用现有逻辑）
            for data_type_str in data_types:
                try:
                    data_type = DataType.from_string(data_type_str)

                    # 根据数据类型选择标的列表
                    if data_type == DataType.INDEX_DAILY:
                        symbols = index_symbols
                    else:
                        symbols = stock_symbols

                    logger.info(f"正在分析 {data_type_str} 的数据缺口...")

                    # 调用 GapAnalysisService（100%复用现有逻辑，✅ 传递日期范围）
                    gap_result = gap_service.analyze_gaps(
                        symbols=symbols,
                        data_type=data_type,
                        use_full_market=True,
                        force_refresh=not use_cache,
                        start_date=start_date,  # ✅ 传递开始日期
                        end_date=end_date,  # ✅ 传递结束日期
                    )

                    analysis_results[data_type_str] = gap_result

                    # 汇总统计
                    total_gaps += gap_result.total_gaps
                    total_estimated_time += gap_result.estimated_time_minutes
                    total_estimated_volume += gap_result.estimated_volume_mb

                    # Gate统计
                    gate_decision = gap_result.gate_decision.value
                    if gate_decision == "pass":
                        gate_counts["pass"] += 1
                    elif gate_decision == "warn":
                        gate_counts["warn"] += 1
                    else:
                        gate_counts["block"] += 1

                    logger.info(
                        f"缺口分析完成 - {data_type_str}: "
                        f"缺口数={gap_result.total_gaps}, "
                        f"预估时间={gap_result.estimated_time_minutes:.1f}分钟, "
                        f"Gate={gate_decision}"
                    )

                    # 🔍 临时调试日志 - 展示前3个缺口的详情
                    if gap_result.total_gaps > 0 and len(gap_result.gaps) > 0:
                        logger.info(f"🔍 [DEBUG-GAPS] {data_type_str} 前3个缺口示例:")
                        for i, gap in enumerate(gap_result.gaps[:3]):
                            logger.info(
                                f"   [{i + 1}] {gap.symbol}: {gap.start_date}~{gap.end_date} "
                                f"({gap.gap_days}天), status={gap.metadata.get('status', 'N/A')}"
                            )

                except (
                    ImportError,
                    RuntimeError,
                    OSError,
                    TypeError,
                    ValueError,
                    KeyError,
                    AttributeError,
                ) as e:
                    logger.error(f"分析{data_type_str}失败: {e}", exc_info=True)
                    analysis_results[data_type_str] = {
                        "error": str(e),
                        "success": False,
                        "total_gaps": 0,
                    }

            # 返回汇总结果
            result = {
                "success": True,
                "analysis_results": analysis_results,
                "summary": _build_multi_type_download_summary(
                    total_gaps=total_gaps,
                    total_estimated_time=total_estimated_time,
                    total_estimated_volume=total_estimated_volume,
                    stock_symbols_count=len(stock_symbols),
                    index_symbols_count=len(index_symbols),
                    data_types_count=len(data_types),
                ),
                "gate_summary": _build_multi_type_download_gate_summary(
                    gate_counts=gate_counts
                ),
                # ✅ Phase 2.2: 添加智能建议
                "recommendations": self._generate_recommendations(
                    analysis_results=analysis_results,
                    total_gaps=total_gaps,
                    total_estimated_time=total_estimated_time,
                    total_estimated_volume=total_estimated_volume,
                    gate_counts=gate_counts,
                ),
                "timestamp": datetime.now().isoformat(),
            }

            logger.info(
                f"多数据类型缺口分析完成 - "
                f"总缺口数:{total_gaps}, "
                f"需要下载:{total_gaps > 0}, "
                f"PASS:{gate_counts['pass']}, WARN:{gate_counts['warn']}, BLOCK:{gate_counts['block']}"
            )

            return result

        except (
            ImportError,
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
        ) as e:
            logger.error(f"多数据类型缺口分析失败: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            }

    def _generate_recommendations(
        self,
        analysis_results: dict[str, Any],
        total_gaps: int,
        total_estimated_time: float,
        total_estimated_volume: int,
        gate_counts: dict[str, int],
    ) -> list[str]:
        """生成智能建议（Phase 2.2）

        基于缺口分析结果，生成针对性的建议，帮助用户决策。

        Args:
            analysis_results: 各数据类型的分析结果
            total_gaps: 总缺口数
            total_estimated_time: 总预估时间（分钟）
            total_estimated_volume: 总预估数据量（MB）
            gate_counts: Gate统计

        Returns:
            建议列表
        """
        from zservices.data.gap_analysis_service import GapAnalysisResult

        recommendations: list[str] = []
        unknown_count, metadata_unavailable_types, high_gap_types = _collect_recommendation_inputs(
            analysis_results,
            gap_analysis_result_cls=GapAnalysisResult,
        )

        _append_metadata_unavailable_recommendation(
            recommendations,
            unknown_count=unknown_count,
            metadata_unavailable_types=metadata_unavailable_types,
        )
        _append_volume_recommendation(
            recommendations,
            total_estimated_volume=total_estimated_volume,
        )
        _append_time_recommendation(
            recommendations,
            total_estimated_time=total_estimated_time,
        )
        _append_gate_recommendations(recommendations, gate_counts=gate_counts)
        _append_high_gap_recommendation(recommendations, high_gap_types=high_gap_types)
        _append_total_gap_recommendations(recommendations, total_gaps=total_gaps)
        _append_empty_gap_recommendation(
            recommendations,
            total_gaps=total_gaps,
            unknown_count=unknown_count,
        )
        _append_default_gap_recommendation(recommendations, total_gaps=total_gaps)

        return recommendations

    def orchestrate_unified_data_analysis_and_download(
        self,
        stock_symbols: list[str],
        index_symbols: list[str],
        enable_integrity_check: bool = True,
        use_cache: bool = False,
    ) -> dict[str, Any]:
        """统一编排数据分析与下载流程（保留用于向后兼容）
        按照B2.1的核心编排器，复用现有3个窗口检测和指数检测的单独实现
        统一处理UI按钮触发的数据状态检测和下载触发逻辑

        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存

        Returns:
            Dict 包含分析结果与下载状态
        """
        try:
            from share.types import DataType
            from zinfra.config.unified_data_type_manager import get_unified_data_type_manager
            from zservices.data.unified_data_status_service import get_unified_data_status_service

            logger.info(
                f"开始统一数据编排 - 股票:{len(stock_symbols)}个, 指数:{len(index_symbols)}个"
            )

            # 使用统一类型管理器实例
            unified_type_manager: _UnifiedTypeManagerLike = get_unified_data_type_manager()
            unified_data_status_service = get_unified_data_status_service()

            # 获取对应的数据类型字符串
            stock_type = unified_type_manager.get_storage_key(DataType.STOCK)
            fund_type = unified_type_manager.get_storage_key(DataType.FUND_DATA)
            index_type = unified_type_manager.get_storage_key(DataType.INDEX_DAILY)

            # 统一分析各类数据状态（复用现有3个窗口检测逻辑）
            stock_analysis = _with_status_total_gaps(
                unified_data_status_service.analyze_data_status_and_gaps(
                    symbols=stock_symbols,
                    data_type=stock_type,
                    enable_integrity_check=enable_integrity_check,
                    use_cache=use_cache,
                )
            )

            fund_analysis = _with_status_total_gaps(
                unified_data_status_service.analyze_data_status_and_gaps(
                    symbols=stock_symbols,  # 资金数据使用相同的股票代码
                    data_type=fund_type,
                    enable_integrity_check=enable_integrity_check,
                    use_cache=use_cache,
                )
            )

            index_analysis = _with_status_total_gaps(
                unified_data_status_service.analyze_data_status_and_gaps(
                    symbols=index_symbols,
                    data_type=index_type,
                    enable_integrity_check=enable_integrity_check,
                    use_cache=use_cache,
                )
            )

            # 统计缺口总数
            stock_total_gaps = stock_analysis.total_gaps
            fund_total_gaps = fund_analysis.total_gaps
            index_total_gaps = index_analysis.total_gaps
            stock_needs_download = stock_total_gaps > 0
            fund_needs_download = fund_total_gaps > 0
            index_needs_download = index_total_gaps > 0

            total_gaps = (
                stock_total_gaps + fund_total_gaps + index_total_gaps
            )

            result = {
                "success": True,
                "analysis_results": {
                    "stock": stock_analysis,
                    "fund": fund_analysis,
                    "index": index_analysis,
                },
                "download_needs": {
                    "stock": stock_needs_download,
                    "fund": fund_needs_download,
                    "index": index_needs_download,
                },
                "summary": {
                    "total_gaps": total_gaps,
                    "needs_download": total_gaps > 0,
                    "stock_symbols_count": len(stock_symbols),
                    "index_symbols_count": len(index_symbols),
                },
                "timestamp": datetime.now().isoformat(),
            }

            logger.info(f"统一数据编排完成 - 总缺口数:{total_gaps}, 需要下载:{total_gaps > 0}")
            return result

        except (
            ImportError,
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
        ) as e:
            logger.error(f"统一数据编排失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    def get_operation_history(
        self,
        operation_type: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """获取操作历史记录

        Args:
            operation_type: 操作类型过滤
            start_date: 开始日期(YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            limit: 返回记录数限制
            offset: 偏移量
        Returns:
            操作历史记录列表
        """
        try:
            from pymongo import MongoClient

            # 连接MongoDB
            mongo_uri = mongo_uri_from_env() or DEFAULT_MONGO_URI
            db_name = mongo_db_name_from_env() or "trad_test"

            client: MongoClient = MongoClient(mongo_uri)
            db = client[db_name]
            collection = db["audit_logs"]

            # 构建查询
            query: dict[str, Any] = {}

            # 操作类型过滤
            if operation_type:
                query["operation"] = {"$regex": operation_type, "$options": "i"}

            # 日期范围过滤
            if start_date or end_date:
                date_filter: dict[str, Any] = {}
                if start_date:
                    date_filter["$gte"] = datetime.fromisoformat(start_date)
                if end_date:
                    date_filter["$lte"] = datetime.fromisoformat(end_date + "T23:59:59")
                query["timestamp"] = date_filter

            # 查询数据
            cursor = collection.find(query).sort("timestamp", -1).skip(offset).limit(limit)

            # 转换为用户友好格式
            history = []
            for record in cursor:
                # 处理时间戳
                timestamp = record.get("timestamp")
                if isinstance(timestamp, str):
                    formatted_time = timestamp
                else:
                    formatted_time = timestamp.isoformat() if timestamp else "未知时间"

                history_item = {
                    "id": str(record.get("_id", "")),
                    "timestamp": formatted_time,
                    "operation": record.get("operation", "未知操作"),
                    "stage": record.get("stage", ""),
                    "event": record.get("event", ""),
                    "trace_id": record.get("trace_id", ""),
                    "level": record.get("level", "INFO"),
                    "data": record.get("data", {}),
                }
                history.append(history_item)

            client.close()
            return history

        except ValueError:
            raise
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"获取操作历史记录失败: {e}")
            # 返回空列表而不是抛出异常，保证系统稳定性
            return []
