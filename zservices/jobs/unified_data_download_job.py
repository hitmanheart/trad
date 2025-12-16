#!/usr/bin/env python3
"""
统一数据下载任务 - 供工作流和手工按钮共同调用

这个模块只是对已有功能的简单包装，让定时任务和手工按钮使用同一套代码。
"""
import logging
from datetime import datetime
from typing import Any

from zinfra.base.audit import AuditAction, audit_logger, generate_trace_id
from share.types import AuditLevel

logger = logging.getLogger(__name__)


def execute_daily_data_update(
    data_types: list[str] | None = None,
    force_refresh: bool = False,
    trace_id: str | None = None,
    mongodb_task_id: str | None = None,  # ✅ 添加MongoDB任务ID参数
) -> dict[str, Any]:
    """执行每日数据更新（增量更新10种数据类型）

    这是统一的入口函数，可被以下方式调用：
    1. 定时任务（每日17:30）
    2. 手工按钮（UI触发）

    Args:
        data_types: 要更新的数据类型列表，None表示更新所有10种类型
        force_refresh: 是否强制刷新（忽略缓存）
        trace_id: 追踪ID，用于审计日志

    Returns:
        {
            "success": True,
            "analysis": { ... },      # 缺口分析结果
            "download": { ... },      # 下载结果（暂未实现）
            "duration_minutes": 45.5,
            "timestamp": "2025-10-15T12:00:00",
        }
    """
    if trace_id is None:
        trace_id = generate_trace_id()

    start_time = datetime.now()

    # ✅ 计算近3年日期范围（从今日往前推3年）
    from datetime import timedelta
    end_date = datetime.now()
    start_date = end_date - timedelta(days=3*365)  # 3年
    start_date_str = start_date.strftime("%Y-%m-%d")
    end_date_str = end_date.strftime("%Y-%m-%d")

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
        # 获取股票和指数列表
        from trad_data.stock_pool_factory import StockPoolManagerFactory
        from zservices.data.unified_symbol_service import get_unified_symbol_service

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager()
        stock_pool = spm.get_stock_pool(lightweight=True)
        stock_symbols = stock_pool["symbol"].tolist() if not stock_pool.empty else []

        symbol_service = get_unified_symbol_service()
        index_result = symbol_service.get_index_symbols()
        index_symbols = index_result.symbols if index_result and index_result.symbols else []

        logger.info(
            f"[{trace_id}] 开始多数据类型缺口分析 - "
            f"股票:{len(stock_symbols)}只, 指数:{len(index_symbols)}个"
        )

        # ========== 阶段1: 缺口分析（复用已有功能）==========
        from zservices.data.data_operation_service import DataOperationService

        data_operation_service = DataOperationService(manager_name="unified_job_service")

        # 调用已有的多数据类型缺口分析（✅ 传递近3年日期范围）
        analysis_result = data_operation_service.orchestrate_multi_type_data_download(
            stock_symbols=stock_symbols,
            index_symbols=index_symbols,
            data_types=data_types,
            enable_integrity_check=True,
            use_cache=not force_refresh,
            start_date=start_date_str,  # ✅ 添加开始日期
            end_date=end_date_str,      # ✅ 添加结束日期
        )

        if not analysis_result.get("success"):
            error_msg = analysis_result.get("error", "未知错误")
            logger.error(f"[{trace_id}] 缺口分析失败: {error_msg}")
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

        summary = analysis_result["summary"]
        logger.info(
            f"[{trace_id}] 缺口分析完成 - "
            f"总缺口数:{summary['total_gaps']}, "
            f"预估时间:{summary['total_estimated_time_minutes']:.1f}分钟"
        )

        # 如果没有缺口，直接返回
        if summary["total_gaps"] == 0:
            logger.info(f"[{trace_id}] 所有数据完整，无需下载")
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
        logger.info(f"[{trace_id}] 开始执行多数据类型下载")

        # 使用核心下载器执行下载
        from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

        download_core = UnifiedDataDownloadCore(name="daily_download_core")
        download_core.initialize()

        total_downloaded = 0
        total_failed = 0
        download_details = {}

        # ✅ 初始化进度跟踪
        total_data_types = len(analysis_result["analysis_results"])
        completed_data_types = 0

        # 遍历每个数据类型的缺口分析结果，执行下载
        for data_type_str, gap_result in analysis_result["analysis_results"].items():
            completed_data_types += 1
            # ✅ 更新MongoDB进度（数据类型切换）
            if mongodb_task_id:
                try:
                    from zservices.jobs.task_queue_manager import get_task_queue_manager
                    task_manager = get_task_queue_manager()
                    progress = int((completed_data_types / total_data_types) * 100)
                    task_manager.update_task_status(
                        task_id=mongodb_task_id,
                        status="running",
                        progress=progress,
                        current_step=f"正在处理 {data_type_str} ({completed_data_types}/{total_data_types})"
                    )
                except Exception as e:
                    logger.warning(f"更新MongoDB进度失败: {e}")

            # 跳过错误或无缺口的数据类型
            if isinstance(gap_result, dict) and gap_result.get("error"):
                logger.warning(f"[{trace_id}] 跳过{data_type_str}：分析失败")
                download_details[data_type_str] = {"skipped": True, "reason": "analysis_failed"}
                continue

            if gap_result.total_gaps == 0:
                logger.info(f"[{trace_id}] 跳过{data_type_str}：无缺口")
                download_details[data_type_str] = {"skipped": True, "reason": "no_gaps"}
                continue

            # 执行下载
            try:
                logger.info(
                    f"[{trace_id}] 下载{data_type_str}: "
                    f"{len(gap_result.gaps)}个缺口, {gap_result.total_symbols}个标的"
                )

                # 从字符串转换为DataType枚举
                from share.types import DataType
                data_type = DataType.from_string(data_type_str)

                # 提取需要下载的股票列表（从缺口信息中获取）
                symbols_to_download = list({gap.symbol for gap in gap_result.gaps})

                # 调用核心下载器
                download_result = download_core.download_data(
                    data_type=data_type,
                    symbols=symbols_to_download,
                    date_range=None,  # 核心层会根据缺口自动确定日期范围
                )

                # 统计结果
                total_downloaded += download_result.completed_symbols
                total_failed += len(download_result.failed_symbols)

                download_details[data_type_str] = {
                    "success": download_result.status.value == "completed",
                    "completed": download_result.completed_symbols,
                    "failed": len(download_result.failed_symbols),
                    "duration_seconds": download_result.duration_seconds,
                }

                logger.info(
                    f"[{trace_id}] {data_type_str}下载完成: "
                    f"成功{download_result.completed_symbols}, "
                    f"失败{len(download_result.failed_symbols)}"
                )

            except Exception as e:
                logger.error(f"[{trace_id}] {data_type_str}下载失败: {e}", exc_info=True)
                download_details[data_type_str] = {
                    "success": False,
                    "error": str(e),
                }
                total_failed += gap_result.total_symbols

        # ========== 阶段3: 刷新元数据 ==========
        logger.info(f"[{trace_id}] 开始刷新元数据（确保缺口分析准确性）")

        try:
            from trad_data.metadata.manager_factory import MetaManagerFactory

            # 收集已成功下载的数据类型
            downloaded_types = [
                dt for dt, details in download_details.items()
                if not details.get("skipped") and details.get("completed", 0) > 0
            ]

            if downloaded_types:
                logger.info(f"[{trace_id}] 需要刷新元数据的数据类型: {', '.join(downloaded_types)}")

                for data_type_str in downloaded_types:
                    try:
                        # 归一化数据类型名称（映射到元数据管理器）
                        type_mapping = {
                            "stock": "stock",
                            "index_daily": "index_daily",
                            "fund_data": "fund_data",
                            "stock_technical": "stock_technical",
                            "dragon_tiger_list": "dragon_tiger_list",
                            "institutional_flow": "institutional_flow",
                            "stock_fundamental": "stock_fundamental",
                            "stock_basic": "stock_basic",
                            "share_capital": "share_capital",
                        }
                        normalized_type = type_mapping.get(data_type_str, data_type_str)

                        # 获取元数据管理器
                        manager = MetaManagerFactory.get_manager(normalized_type)
                        if manager is None:
                            logger.warning(f"[{trace_id}] 未找到 {data_type_str} 的元数据管理器，跳过")
                            continue

                        # 刷新元数据（强制重新扫描CSV文件，提取start_date/end_date）
                        logger.info(f"[{trace_id}] 正在刷新 {data_type_str} 元数据...")
                        manager.refresh_cache()

                        # 导出到metadata.json文件
                        manager.export_metadata()

                        # 记录审计日志
                        audit_logger.log(
                            action=AuditAction.EXECUTE,
                            resource=f"metadata/{normalized_type}",
                            level=AuditLevel.INFO,
                            details={
                                "event": "metadata_refreshed",
                                "data_type": data_type_str,
                                "trace_id": trace_id,
                            },
                        )

                        logger.info(f"[{trace_id}] ✅ {data_type_str} 元数据已更新")

                    except Exception as e:
                        logger.error(
                            f"[{trace_id}] 刷新 {data_type_str} 元数据失败: {e}",
                            exc_info=True
                        )
                        # 元数据刷新失败不应阻塞整个流程，继续处理其他类型
                        audit_logger.log(
                            action=AuditAction.EXECUTE,
                            resource=f"metadata/{data_type_str}",
                            level=AuditLevel.ERROR,
                            details={
                                "event": "metadata_refresh_failed",
                                "data_type": data_type_str,
                                "error": str(e),
                                "trace_id": trace_id,
                            },
                        )

                logger.info(f"[{trace_id}] 元数据刷新完成，共处理 {len(downloaded_types)} 种数据类型")
            else:
                logger.info(f"[{trace_id}] 无成功下载的数据，跳过元数据刷新")

        except Exception as e:
            logger.error(f"[{trace_id}] 元数据刷新过程失败: {e}", exc_info=True)
            # 元数据刷新失败不应导致整个任务失败，记录日志即可

        # 计算总耗时
        duration = (datetime.now() - start_time).total_seconds() / 60.0

        # ✅ 更新MongoDB任务状态为完成
        if mongodb_task_id:
            try:
                from zservices.jobs.task_queue_manager import get_task_queue_manager
                task_manager = get_task_queue_manager()
                task_manager.update_task_status(
                    task_id=mongodb_task_id,
                    status="completed",
                    progress=100,
                    current_step=f"下载完成 - 成功:{total_downloaded}, 失败:{total_failed}"
                )
            except Exception as e:
                logger.warning(f"更新MongoDB任务状态失败: {e}")

        # 记录下载完成的审计日志
        audit_logger.log(
            action=AuditAction.EXECUTE,
            resource="daily_data_update/download",
            level=AuditLevel.INFO,
            details={
                "event": "download_completed",
                "total_gaps": summary["total_gaps"],
                "total_downloaded": total_downloaded,
                "total_failed": total_failed,
                "duration_minutes": duration,
                "download_details": download_details,
                "trace_id": trace_id,
            },
        )

        logger.info(
            f"[{trace_id}] 数据更新任务完成 - "
            f"缺口数:{summary['total_gaps']}, "
            f"成功:{total_downloaded}, 失败:{total_failed}, "
            f"耗时:{duration:.1f}分钟"
        )

        return {
            "success": True,
            "analysis": analysis_result,
            "download": {
                "summary": {
                    "total_downloaded": total_downloaded,
                    "total_failed": total_failed,
                },
                "details": download_details,
            },
            "duration_minutes": duration,
            "timestamp": datetime.now().isoformat(),
        }

    except Exception as e:
        duration = (datetime.now() - start_time).total_seconds() / 60.0
        logger.error(f"[{trace_id}] 数据更新任务失败: {e}", exc_info=True)

        # ✅ 更新MongoDB任务状态为失败
        if mongodb_task_id:
            try:
                from zservices.jobs.task_queue_manager import get_task_queue_manager
                task_manager = get_task_queue_manager()
                task_manager.update_task_status(
                    task_id=mongodb_task_id,
                    status="failed",
                    progress=0,
                    error=str(e)
                )
                logger.info(f"✅ MongoDB任务状态已更新为failed")
            except Exception as update_error:
                logger.error(f"更新MongoDB任务失败状态失败: {update_error}")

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
