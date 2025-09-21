#!/usr/bin/env python3
"""
UI层统一数据访问服务

作为UI层与统一数据访问服务之间的适配器，提供简化的数据访问接口。
这是UI层接口迁移的核心组件，逐步替代分散的数据访问方式。

设计原则：
1. 封装复杂的底层数据访问逻辑
2. 提供UI友好的数据格式
3. 统一异常处理和降级策略
4. 支持缓存和性能优化
5. 向后兼容现有UI接口

Author: AI Assistant
Date: 2024-12-19
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from core.audit import AuditLogger, generate_trace_id
from core.config.unified_data_type_manager import unified_data_type_manager
from core.data.unified_data_access_service import UnifiedDataAccessService
from services.unified_data_download_service import UnifiedDataDownloadService
from trad_data.data_type_definitions import DataType


@dataclass
class UIDataSummary:
    """UI数据摘要"""

    data_type: str
    display_name: str
    total_symbols: int
    covered_symbols: int
    coverage_percentage: float
    total_files: int
    total_size_mb: float
    date_range_start: datetime | None
    date_range_end: datetime | None
    last_updated: datetime
    status: str  # 'healthy', 'warning', 'error'
    issues: list[str]


@dataclass
class UISymbolStatus:
    """UI标的状态"""

    symbol: str
    name: str | None
    data_type: str
    has_data: bool
    file_count: int
    size_mb: float
    date_range_start: datetime | None
    date_range_end: datetime | None
    quality_score: float
    gaps_count: int
    last_updated: datetime
    status: str  # 'complete', 'partial', 'missing'


@dataclass
class UIDataOperation:
    """UI数据操作结果"""

    operation_id: str
    operation_type: str  # 'download', 'refresh', 'validate'
    data_type: str
    symbols: list[str]
    status: str  # 'pending', 'running', 'completed', 'failed'
    progress: float  # 0.0 - 1.0
    message: str
    started_at: datetime
    completed_at: datetime | None
    errors: list[str]
    results: dict[str, Any]


class UnifiedUIDataService:
    """UI层统一数据访问服务

    为UI层提供统一的数据访问接口，封装底层复杂性。
    """

    def __init__(self, config: dict[str, Any] = None):
        self.config = config or {}
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 初始化底层服务
        self.unified_service = UnifiedDataAccessService(config)

        # 初始化统一数据下载服务
        self.download_service = UnifiedDataDownloadService()

        # UI特定配置
        self.cache_ttl = self.config.get("ui_cache_ttl", 300)  # 5分钟
        self.max_symbols_per_request = self.config.get("max_symbols_per_request", 1000)

        self.logger.info("UI层统一数据访问服务初始化完成")

    # ==================== 数据概览接口 ====================

    def get_data_overview(self, force_refresh: bool = False) -> list[UIDataSummary]:
        """获取所有数据类型的概览

        Args:
            force_refresh: 是否强制刷新缓存

        Returns:
            List[UIDataSummary]: 数据概览列表
        """
        trace_id = generate_trace_id()

        try:
            summaries = []

            # 获取所有主要数据类型
            primary_types = unified_data_type_manager.get_primary_types()

            for data_type_enum in primary_types:
                try:
                    summary = self._build_data_summary(data_type_enum, force_refresh, trace_id)
                    summaries.append(summary)
                except Exception as e:
                    self.logger.error(f"构建数据类型 {data_type_enum} 概览失败: {e}")
                    # 创建错误状态的摘要
                    summaries.append(self._create_error_summary(data_type_enum, str(e)))

            # 审计日志
            self.audit_logger.log(
                stage="ui_data_access",
                event="get_data_overview",
                data={
                    "data_types_count": len(summaries),
                    "force_refresh": force_refresh,
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            return summaries

        except Exception as e:
            self.logger.error(f"获取数据概览失败: {e}", exc_info=True)
            return []

    def get_symbol_status_list(
        self, data_type: DataType, symbols: list[str] = None, limit: int = 100
    ) -> list[UISymbolStatus]:
        """获取标的状态列表

        Args:
            data_type: 数据类型
            symbols: 可选的标的列表，如果为None则获取所有
            limit: 最大返回数量

        Returns:
            List[UISymbolStatus]: 标的状态列表
        """
        trace_id = generate_trace_id()

        try:
            storage_key = unified_data_type_manager.get_storage_key(data_type)

            # 如果没有指定symbols，获取所有可用的symbols
            if symbols is None:
                available_symbols = self.unified_service.get_available_symbols(storage_key)
                symbols = list(available_symbols)[:limit]
            else:
                symbols = symbols[:limit]  # 限制数量

            status_list = []

            for symbol in symbols:
                try:
                    symbol_status = self.unified_service.get_symbol_data_status(symbol, storage_key)
                    ui_status = self._convert_to_ui_symbol_status(symbol_status, data_type)
                    status_list.append(ui_status)
                except Exception as e:
                    self.logger.warning(f"获取标的 {symbol} 状态失败: {e}")
                    # 创建错误状态
                    status_list.append(self._create_error_symbol_status(symbol, data_type, str(e)))

            # 审计日志
            self.audit_logger.log(
                stage="ui_data_access",
                event="get_symbol_status_list",
                data={
                    "data_type": data_type.value,
                    "symbols_count": len(symbols),
                    "results_count": len(status_list),
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            return status_list

        except Exception as e:
            self.logger.error(f"获取标的状态列表失败: {e}", exc_info=True)
            return []

    # ==================== 数据操作接口 ====================

    def trigger_data_download(
        self,
        data_type: DataType,
        symbols: list[str] = None,
        start_date: datetime = None,
        end_date: datetime = None,
        dry_run: bool = False,
    ) -> UIDataOperation:
        """触发数据下载

        Args:
            data_type: 数据类型
            symbols: 标的列表，如果为None则下载所有
            start_date: 开始日期
            end_date: 结束日期
            dry_run: 是否为试运行

        Returns:
            UIDataOperation: 操作结果
        """
        trace_id = generate_trace_id()
        operation_id = f"download_{data_type.value}_{trace_id}"

        try:
            # 参数验证
            if symbols and len(symbols) > self.max_symbols_per_request:
                raise ValueError(f"标的数量超过限制 {self.max_symbols_per_request}")

            # 设置默认日期范围（使用配置化时间窗口）
            if end_date is None:
                end_date = datetime.now()
            if start_date is None:
                try:
                    from config.time_window_config import calculate_date_range

                    start_date_str, _ = calculate_date_range("ui_data_download", end_date)
                    start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
                except Exception:
                    # 向后兼容：配置加载失败时使用默认值
                    start_date = end_date - timedelta(days=365)  # 默认一年

            # 创建操作记录
            operation = UIDataOperation(
                operation_id=operation_id,
                operation_type="download",
                data_type=data_type.value,
                symbols=symbols or [],
                status="pending",
                progress=0.0,
                message="准备开始下载",
                started_at=datetime.now(),
                completed_at=None,
                errors=[],
                results={},
            )

            # 如果是试运行，直接返回模拟结果
            if dry_run:
                operation.status = "completed"
                operation.progress = 1.0
                operation.message = "试运行完成"
                operation.completed_at = datetime.now()
                operation.results = {
                    "dry_run": True,
                    "estimated_symbols": len(symbols) if symbols else "all",
                    "estimated_date_range": f"{start_date.date()} - {end_date.date()}",
                }
                return operation

            # TODO: 实际的异步下载逻辑
            # 集成统一数据下载服务
            try:
                # 转换数据类型为字符串列表
                data_types = [data_type.value]

                # 创建异步任务执行下载
                async def execute_download():
                    try:
                        # 调用统一数据下载服务
                        download_result = await self.download_service.download_data(
                            data_types=data_types,
                            symbols=symbols or [],
                            start_date=start_date,
                            end_date=end_date,
                            trace_id=trace_id,
                        )

                        # 更新操作状态
                        if download_result.get("status") == "completed":
                            operation.status = "completed"
                            operation.progress = 1.0
                            operation.message = "下载完成"
                            operation.completed_at = datetime.now()
                            operation.results = {
                                "task_id": download_result.get("task_id"),
                                "symbols_count": download_result.get("symbols_count", 0),
                                "completed_count": download_result.get("completed_count", 0),
                                "errors": download_result.get("errors", []),
                            }
                        else:
                            operation.status = "failed"
                            error_msg = download_result.get("error", "未知错误")
                            operation.message = f"下载失败: {error_msg}"
                            operation.completed_at = datetime.now()
                            operation.errors = download_result.get("errors", [])

                    except Exception as e:
                        self.logger.error(f"异步下载执行失败: {e}", exc_info=True)
                        operation.status = "failed"
                        operation.message = f"下载执行失败: {str(e)}"
                        operation.completed_at = datetime.now()
                        operation.errors = [str(e)]

                # 启动异步下载任务
                asyncio.create_task(execute_download())

                # 立即返回运行状态
                operation.status = "running"
                operation.message = "异步下载已启动..."

            except Exception as e:
                self.logger.error(f"启动异步下载失败: {e}", exc_info=True)
                operation.status = "failed"
                operation.message = f"启动下载失败: {str(e)}"
                operation.completed_at = datetime.now()
                operation.errors = [str(e)]

            # 审计日志
            self.audit_logger.log(
                stage="ui_data_access",
                event="trigger_data_download",
                data={
                    "operation_id": operation_id,
                    "data_type": data_type.value,
                    "symbols_count": len(symbols) if symbols else "all",
                    "date_range": f"{start_date.date()} - {end_date.date()}",
                    "dry_run": dry_run,
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            return operation

        except Exception as e:
            self.logger.error(f"触发数据下载失败: {e}", exc_info=True)
            return UIDataOperation(
                operation_id=operation_id,
                operation_type="download",
                data_type=data_type.value,
                symbols=symbols or [],
                status="failed",
                progress=0.0,
                message=f"下载失败: {str(e)}",
                started_at=datetime.now(),
                completed_at=datetime.now(),
                errors=[str(e)],
                results={},
            )

    def refresh_data_index(self, data_type: DataType = None) -> UIDataOperation:
        """刷新数据索引

        Args:
            data_type: 数据类型，如果为None则刷新所有

        Returns:
            UIDataOperation: 操作结果
        """
        trace_id = generate_trace_id()
        operation_id = f"refresh_{data_type.value if data_type else 'all'}_{trace_id}"

        try:
            operation = UIDataOperation(
                operation_id=operation_id,
                operation_type="refresh",
                data_type=data_type.value if data_type else "all",
                symbols=[],
                status="running",
                progress=0.0,
                message="刷新索引中...",
                started_at=datetime.now(),
                completed_at=None,
                errors=[],
                results={},
            )

            # 执行刷新
            if data_type:
                storage_key = unified_data_type_manager.get_storage_key(data_type)
                self.unified_service.refresh_data_index(storage_key)
            else:
                # 刷新所有数据类型
                for dt in unified_data_type_manager.get_primary_types():
                    storage_key = unified_data_type_manager.get_storage_key(dt)
                    self.unified_service.refresh_data_index(storage_key)

            operation.status = "completed"
            operation.progress = 1.0
            operation.message = "索引刷新完成"
            operation.completed_at = datetime.now()

            # 审计日志
            self.audit_logger.log(
                stage="ui_data_access",
                event="refresh_data_index",
                data={
                    "operation_id": operation_id,
                    "data_type": data_type.value if data_type else "all",
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            return operation

        except Exception as e:
            self.logger.error(f"刷新数据索引失败: {e}", exc_info=True)
            return UIDataOperation(
                operation_id=operation_id,
                operation_type="refresh",
                data_type=data_type.value if data_type else "all",
                symbols=[],
                status="failed",
                progress=0.0,
                message=f"刷新失败: {str(e)}",
                started_at=datetime.now(),
                completed_at=datetime.now(),
                errors=[str(e)],
                results={},
            )

    # ==================== 辅助方法 ====================

    def _build_data_summary(
        self, data_type: DataType, force_refresh: bool, trace_id: str
    ) -> UIDataSummary:
        """构建数据摘要"""
        storage_key = unified_data_type_manager.get_storage_key(data_type)
        display_name = unified_data_type_manager.get_display_name(data_type)

        # 获取覆盖信息
        coverage_info = self.unified_service.get_data_coverage(storage_key)

        # 计算状态
        status = "healthy"
        issues = []

        if coverage_info.total_symbols == 0:
            status = "error"
            issues.append("无数据")
        elif coverage_info.coverage_percentage < 0.8:
            status = "warning"
            issues.append(f"覆盖率较低: {coverage_info.coverage_percentage:.1%}")

        return UIDataSummary(
            data_type=data_type.value,
            display_name=display_name,
            total_symbols=coverage_info.expected_symbols,
            covered_symbols=coverage_info.total_symbols,
            coverage_percentage=coverage_info.coverage_percentage,
            total_files=coverage_info.total_files,
            total_size_mb=coverage_info.total_size / (1024 * 1024),
            date_range_start=coverage_info.date_range_start,
            date_range_end=coverage_info.date_range_end,
            last_updated=coverage_info.last_updated,
            status=status,
            issues=issues,
        )

    def _create_error_summary(self, data_type: DataType, error_msg: str) -> UIDataSummary:
        """创建错误状态的数据摘要"""
        display_name = unified_data_type_manager.get_display_name(data_type)

        return UIDataSummary(
            data_type=data_type.value,
            display_name=display_name,
            total_symbols=0,
            covered_symbols=0,
            coverage_percentage=0.0,
            total_files=0,
            total_size_mb=0.0,
            date_range_start=None,
            date_range_end=None,
            last_updated=datetime.now(),
            status="error",
            issues=[f"获取数据失败: {error_msg}"],
        )

    def _convert_to_ui_symbol_status(self, symbol_status, data_type: DataType) -> UISymbolStatus:
        """转换为UI标的状态"""
        # 确定状态
        if not symbol_status.has_data:
            status = "missing"
        elif symbol_status.gaps_count > 0:
            status = "partial"
        else:
            status = "complete"

        return UISymbolStatus(
            symbol=symbol_status.symbol,
            name=None,  # TODO: 从标的信息服务获取名称
            data_type=data_type.value,
            has_data=symbol_status.has_data,
            file_count=symbol_status.file_count,
            size_mb=symbol_status.total_size / (1024 * 1024),
            date_range_start=symbol_status.date_range_start,
            date_range_end=symbol_status.date_range_end,
            quality_score=symbol_status.quality_score,
            gaps_count=symbol_status.gaps_count,
            last_updated=symbol_status.last_updated,
            status=status,
        )

    def _create_error_symbol_status(
        self, symbol: str, data_type: DataType, error_msg: str
    ) -> UISymbolStatus:
        """创建错误状态的标的状态"""
        return UISymbolStatus(
            symbol=symbol,
            name=None,
            data_type=data_type.value,
            has_data=False,
            file_count=0,
            size_mb=0.0,
            date_range_start=None,
            date_range_end=None,
            quality_score=0.0,
            gaps_count=0,
            last_updated=datetime.now(),
            status="error",
        )

    # ==================== 兼容性接口 ====================

    def get_legacy_data_status(self, data_type_str: str) -> dict[str, Any]:
        """获取传统格式的数据状态（向后兼容）

        Args:
            data_type_str: 数据类型字符串

        Returns:
            Dict[str, Any]: 传统格式的状态信息
        """
        try:
            # 尝试转换为DataType枚举
            data_type = unified_data_type_manager.from_catalog_string(data_type_str)
            summary = self._build_data_summary(data_type, False, generate_trace_id())

            # 转换为传统格式
            return {
                "data_type": data_type_str,
                "total_symbols": summary.total_symbols,
                "covered_symbols": summary.covered_symbols,
                "coverage_rate": summary.coverage_percentage,
                "total_files": summary.total_files,
                "total_size": summary.total_size_mb * 1024 * 1024,
                "status": summary.status,
                "last_updated": summary.last_updated.isoformat() if summary.last_updated else None,
            }

        except Exception as e:
            self.logger.error(f"获取传统数据状态失败: {e}")
            return {
                "data_type": data_type_str,
                "total_symbols": 0,
                "covered_symbols": 0,
                "coverage_rate": 0.0,
                "total_files": 0,
                "total_size": 0,
                "status": "error",
                "last_updated": None,
                "error": str(e),
            }


# ==================== 全局实例 ====================

_unified_ui_service_instance = None


def get_unified_ui_data_service(config: dict[str, Any] = None) -> UnifiedUIDataService:
    """获取UI层统一数据访问服务实例（单例模式）

    Args:
        config: 可选的配置字典

    Returns:
        UnifiedUIDataService: 服务实例
    """
    global _unified_ui_service_instance

    if _unified_ui_service_instance is None:
        _unified_ui_service_instance = UnifiedUIDataService(config)

    return _unified_ui_service_instance
