#!/usr/bin/env python3
"""
统一数据操作服务

整合 trigger_unified_download.py 的数据下载逻辑，提供统一的数据获取、更新和管理接口。
核心功能：
- 统一的数据获取
- 异步任务调度
- 进度跟踪
- 错误处理
- 性能决策（缓存）增强数据状态检查、Dry-run 模式
"""

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.base.unified_base_manager import UnifiedManager
from zinfra.interfaces.i_data_operation_service import (
    IDataOperationService,
    OperationType,
    TaskStatus,
)

# 延迟导入ServiceOrchestrator避免循环依赖
# from zservices.governance.service_orchestrator import ServiceOrchestrator
# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from zinfra.persistence.unified_data_manager import (
    UnifiedDataManager,
    get_unified_data_manager,
)
from zservices.utils.data_status_checker import DataStatusChecker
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

logger = logging.getLogger(__name__)


class DataOperationService(UnifiedManager, IDataOperationService):
    """统一数据操作服务

    提供数据获取、更新、管理等核心功能
    支持Web界面和命令行两种调用方式
    继承BaseManager以统一配置管理和初始化模式
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        manager_name: str = "DataOperationService",
        **kwargs,
    ):
        """初始化数据操作服务"""
        # UnifiedManager需要name参数
        super().__init__(name=manager_name, config=config or {})

        # 任务管理
        self._running_tasks: dict[str, dict[str, Any]] = {}
        self._task_counter = 0
        self.task_manager: TaskQueueManager | None = None

        # 服务编排器（延迟初始化）
        self._service_orchestrator: ServiceOrchestrator | None = None

    def _initialize(self, **kwargs) -> None:
        """数据操作服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        # 使用服务编排器替代SystemStatus和TaskManager
        self.service_orchestrator: ServiceOrchestrator | None = None

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "data")
        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)

        # 组件延迟实例缓存
        self._dsm: IUnifiedDataManager | None = None
        self._spm: StockPoolManager | None = None
        self._data_loader: DataLoader | None = None

        self.logger.info("数据操作服务初始化完成")

    def _initialize_components(
        self,
    ) -> tuple[IUnifiedDataManager, StockPoolManager, DataLoader | None]:
        """初始化核心组件（延迟初始化模式）

        Returns:
            Tuple[EnhancedDataManager, StockPoolManager, DataLoader]: 初始化的组件实例
        """
        if not self._dsm:
            self._dsm = get_unified_data_manager()
            self._spm = StockPoolManager(self.config_manager)
            # 不直接使用get_loader 而是通过UnifiedDataManager 获取数据
            # preferred_source = get_preferred_data_source("stock_basic")
            # self._data_loader = get_loader(singleton=True, source=preferred_source)
            self.logger.info("DataOperationService使用统一数据管理器")

            # 向后兼容：使用统一数据管理器的内部数据加载器
            # self._dsm.set_data_loader(self._data_loader)
            self._data_loader = getattr(self._dsm, "data_loader", None)
            if self._data_loader is not None:
                self._spm.set_data_loader(self._data_loader)

            logger.debug("核心组件初始化完成")

        assert self._dsm is not None
        assert self._spm is not None
        return self._dsm, self._spm, self._data_loader

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        Returns:
            默认配置字典
        """
        return {
            "data_dir": "data",
            "cache_enabled": True,
            "max_retry_attempts": 3,
            "timeout_seconds": 30,
            "batch_size": 100,
            "enable_integrity_check": True,
            "use_cache": False,
            "dry_run": False,
        }

    def _ensure_service_orchestrator(self) -> ServiceOrchestrator:
        """确保服务编排器已初始化

        Returns:
            ServiceOrchestrator: 服务编排器实例
        """
        if not self.service_orchestrator:
            # 延迟导入避免循环依赖
            import importlib

            orchestrator_mod = importlib.import_module("zservices.governance.service_orchestrator")
            ServiceOrchestrator = getattr(orchestrator_mod, "ServiceOrchestrator")
            self.service_orchestrator = ServiceOrchestrator()
            self.logger.debug("服务编排器初始化完成")

        return self.service_orchestrator

    def _ensure_task_manager(self) -> TaskQueueManager:
        """确保任务队列管理器已初始化（任务落盘 SSOT）。"""
        if self.task_manager is None:
            self.task_manager = TaskQueueManager()
        return self.task_manager

    def check_data_status(self) -> dict[str, Any]:
        """检查当前数据状态。"""
        try:
            status = self.data_status_checker.check()
            logger.info(f"数据状态检查完成 {status.get('message', '未知状态')}")
            return status
        except Exception as exc:  # noqa: BLE001
            logger.error(f"数据状态检查失败 {exc}")
            return {
                "has_data": False,
                "message": f"状态检查失败 {str(exc)}",
                "latest_date": None,
                "error": str(exc),
            }

    def download_data(self, dry_run: bool = False, trace_id: str | None = None) -> dict[str, Any]:
        """兼容入口：统一触发数据下载（契约/迁移期别名）。

        约束：薄别名，仅委托到 `trigger_unified_download`，不发明新业务规则。
        """
        return self.trigger_unified_download(dry_run=dry_run, trace_id=trace_id)

    def get_stock_symbols(self, use_full_market: bool = True) -> list[str]:
        """获取股票代码列表。"""
        try:
            from share.contracts.symbol_service_contracts import SymbolServiceConfig
            from zservices.data.unified_symbol_service import UnifiedSymbolService

            _ = use_full_market  # reserved for backward-compatible call sites
            config = SymbolServiceConfig(
                lightweight_mode=True,
                filter_st_stocks=True,
                config_manager=self.config_manager,
            )
            symbol_service = UnifiedSymbolService()
            result = symbol_service.get_stock_symbols(config)

            logger.info(f"获取股票代码列表成功: {result.total_count}只股票")
            return result.symbols
        except Exception as exc:  # noqa: BLE001
            logger.error(f"获取股票代码列表失败: {exc}")
            return []

    def trigger_full_load_async(self, years: int = 3) -> bool:
        """触发异步全量数据加载

        Args:
            years: 获取数据的年数，默认3年
        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info(f"开始触发{years}年的全量数据加载")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票列表
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 计算时间范围
            today = datetime.now()
            start_date = (today - timedelta(days=years * 365)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 添加批量数据加载任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"全量数据加载任务已启动 {len(symbols)}只股票，{start_date} 至 {end_date}")
            return True

        except Exception as e:
            logger.error(f"全量数据加载失败: {e}")
            return False

    def trigger_incremental_update_async(self, data_status: dict[str, Any] | None = None) -> bool:
        """触发异步增量数据更新

        Args:
            data_status: 数据状态信息，如果为None则自动检查
        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info("开始触发增量数据更新")

            # 获取数据状态
            if not data_status:
                data_status = self.check_data_status()

            latest_date_str = data_status.get("latest_date")
            if not latest_date_str:
                logger.error("无法确定最新数据日期，请考虑全量更新")
                return False

            # 检查是否需要更新
            latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")
            today = datetime.now()

            if latest_date.date() >= today.date():
                logger.info("数据已是最新，无需更新")
                return True

            # 计算增量更新时间范围
            start_date = (latest_date + timedelta(days=1)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票列表
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 添加增量更新任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"增量数据更新任务已启动 {len(symbols)}只股票，{start_date} 至 {end_date}")
            return True

        except Exception as e:
            logger.error(f"增量数据更新失败: {e}")
            return False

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

        except Exception as e:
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

    def check_task_status(self, task_id: str | None = None) -> dict[str, Any]:
        """检查当前任务状态

        Returns:
            Dict[str, Any]: 任务状态信息
        """
        try:
            task_manager = self._ensure_task_manager()
            counts = task_manager.get_task_counts()

            if task_id:
                task = task_manager.get_task(task_id)
                if not task:
                    return {"has_task": False, "message": "未找到指定任务", "task_id": task_id}
                return {
                    "has_task": True,
                    "task_id": task_id,
                    "status": task.get("status", "unknown"),
                    "progress": task.get("progress", 0),
                    "current_task": task.get("current_step", ""),
                    "task": task,
                }

            running_tasks = counts.get("running", 0)
            pending_tasks = counts.get("pending", 0)
            if running_tasks == 0 and pending_tasks == 0:
                return {"has_task": False, "message": "当前无运行中的数据加载任务"}

            return {
                "has_task": True,
                "status": "running" if running_tasks > 0 else "pending",
                "running_tasks": running_tasks,
                "pending_tasks": pending_tasks,
                "counts": counts,
            }

        except Exception as e:
            logger.error(f"检查任务状态失败 {e}")
            return {"has_task": False, "message": f"状态检查失败 {str(e)}", "error": str(e)}

    def stop_service_orchestrator(self) -> None:
        """停止服务编排器

        主要用于命令行模式下的资源清理
        """
        if self.service_orchestrator:
            try:
                self.service_orchestrator.stop()
                logger.info("服务编排器已停止")
            except Exception as e:
                logger.error(f"停止服务编排器失败 {e}")
            finally:
                self.service_orchestrator = None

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

                except Exception as e:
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
                "summary": {
                    "total_gaps": total_gaps,
                    "total_estimated_time_minutes": total_estimated_time,
                    "total_estimated_volume_mb": total_estimated_volume,
                    "needs_download": total_gaps > 0,
                    "stock_symbols_count": len(stock_symbols),
                    "index_symbols_count": len(index_symbols),
                    "data_types_count": len(data_types),
                },
                "gate_summary": {
                    "pass_count": gate_counts["pass"],
                    "warn_count": gate_counts["warn"],
                    "block_count": gate_counts["block"],
                },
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

        except Exception as e:
            logger.error(f"多数据类型缺口分析失败: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            }

    # UnifiedManager抽象方法实现
    def _post_stop(self) -> None:
        """停止后处理"""
        pass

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

        recommendations = []

        # 1. 检查元数据未知状态
        unknown_count = 0
        metadata_unavailable_types = []

        for data_type, result in analysis_results.items():
            if isinstance(result, GapAnalysisResult):
                # 统计"元数据未知"的缺口数
                unknown_gaps = sum(
                    1 for gap in result.gaps if gap.metadata.get("status") == "metadata_unavailable"
                )
                if unknown_gaps > 0:
                    unknown_count += 1
                    metadata_unavailable_types.append(data_type)

        if unknown_count > 0:
            recommendations.append(
                f"⚠️ 检测到 {unknown_count} 种数据类型的元数据未就绪（{', '.join(metadata_unavailable_types[:3])}等），"
                "建议先运行元数据扫描或等待元数据预热完成"
            )

        # 2. 检查数据量
        if total_estimated_volume > 100 * 1024:  # 超过100GB
            recommendations.append(
                f"💾 预估数据量较大（{total_estimated_volume / 1024:.1f} GB），"
                "建议分批下载或缩小时间窗口"
            )
        elif total_estimated_volume > 10 * 1024:  # 超过10GB
            recommendations.append(
                f"💡 预估数据量约 {total_estimated_volume / 1024:.1f} GB，建议确保磁盘空间充足"
            )

        # 3. 检查时间
        if total_estimated_time > 24 * 60:  # 超过24小时
            recommendations.append(
                f"⏰ 预估时间较长（{total_estimated_time / 60:.1f} 小时），"
                "建议缩小数据类型范围或使用增量更新"
            )
        elif total_estimated_time > 2 * 60:  # 超过2小时
            recommendations.append(
                f"⏱️ 预估时间约 {total_estimated_time / 60:.1f} 小时，建议在非高峰时段执行"
            )

        # 4. 检查Gate阻塞
        if gate_counts["block"] > 0:
            recommendations.append(
                f"🚫 有 {gate_counts['block']} 种数据类型被Gate阻塞，"
                "强烈建议先检查元数据状态或缩小范围再下载"
            )

        # 5. 检查Gate警告
        if gate_counts["warn"] > 0:
            recommendations.append(
                f"⚠️ 有 {gate_counts['warn']} 种数据类型触发Gate警告，建议分批下载以降低风险"
            )

        # 6. 检查缺口分布
        high_gap_types = []
        for data_type, result in analysis_results.items():
            if isinstance(result, GapAnalysisResult):
                if result.total_gaps > 1000:
                    high_gap_types.append((data_type, result.total_gaps))

        if high_gap_types:
            high_gap_types.sort(key=lambda x: x[1], reverse=True)
            top_3 = high_gap_types[:3]
            recommendations.append(
                f"📊 以下数据类型缺口较多："
                + ", ".join(f"{dt}({count}个)" for dt, count in top_3)
                + "，建议优先下载或使用抽样分析"
            )

        # 7. 提供抽样建议
        if total_gaps > 2000:
            recommendations.append("💡 缺口数量较多，建议使用抽样分析功能以获得更准确的预估")

        # 8. 无缺口时的建议
        if total_gaps == 0:
            if unknown_count > 0:
                recommendations.append(
                    "✅ 已有数据的部分完整，但部分数据类型元数据未知，"
                    "建议先运行元数据扫描以确认真实状态"
                )
            else:
                recommendations.append("🎉 所有数据都已完整，无需下载！")

        # 9. 默认建议（没有其他建议时）
        if not recommendations and total_gaps > 0:
            recommendations.append(f"✅ 缺口分析完成，共发现 {total_gaps} 个缺口，可以开始下载")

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
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            from zservices.data.unified_data_status_service import get_unified_data_status_service

            logger.info(
                f"开始统一数据编排 - 股票:{len(stock_symbols)}个, 指数:{len(index_symbols)}个"
            )

            # 使用统一类型管理器实例
            unified_type_manager = unified_data_type_manager
            unified_data_status_service = get_unified_data_status_service()

            # 获取对应的数据类型字符串
            stock_type = unified_type_manager.get_storage_key(DataType.STOCK)
            fund_type = unified_type_manager.get_storage_key(DataType.FUND_DATA)
            index_type = unified_type_manager.get_storage_key(DataType.INDEX_DAILY)

            # 统一分析各类数据状态（复用现有3个窗口检测逻辑）
            stock_analysis = unified_data_status_service.analyze_data_status_and_gaps(
                symbols=stock_symbols,
                data_type=stock_type,
                enable_integrity_check=enable_integrity_check,
                use_cache=use_cache,
            )

            fund_analysis = unified_data_status_service.analyze_data_status_and_gaps(
                symbols=stock_symbols,  # 资金数据使用相同的股票代码
                data_type=fund_type,
                enable_integrity_check=enable_integrity_check,
                use_cache=use_cache,
            )

            index_analysis = unified_data_status_service.analyze_data_status_and_gaps(
                symbols=index_symbols,
                data_type=index_type,
                enable_integrity_check=enable_integrity_check,
                use_cache=use_cache,
            )

            # 统计缺口总数
            stock_needs_download = stock_analysis.total_gaps > 0
            fund_needs_download = fund_analysis.total_gaps > 0
            index_needs_download = index_analysis.total_gaps > 0

            total_gaps = (
                stock_analysis.total_gaps + fund_analysis.total_gaps + index_analysis.total_gaps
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

        except Exception as e:
            logger.error(f"统一数据编排失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    # ========== IDataOperationService 接口实现 ==========

    def check_data_status_interface(self) -> dict[str, Any]:
        """IDataOperationService 接口实现：检查数据状态

        Returns:
            数据状态信息字典
        """
        return self.check_data_status()

    def trigger_unified_download_interface(
        self,
        operation_type: OperationType = OperationType.INCREMENTAL,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """IDataOperationService 接口实现：触发统一下载

        Args:
            operation_type: 操作类型
            dry_run: 是否为Dry-run模式
            trace_id: 跟踪ID

        Returns:
            操作结果字典
        """
        return self.trigger_unified_download(dry_run=dry_run, trace_id=trace_id)

    def get_stock_symbols_interface(self) -> list[str]:
        """IDataOperationService 接口实现：获取股票代码列表

        Returns:
            股票代码列表
        """
        return self.get_stock_symbols()

    def check_task_status_interface(self) -> dict[str, Any]:
        """IDataOperationService 接口实现：检查任务状态

        Returns:
            任务状态信息字典
        """
        task_status = self.check_task_status()

        # 转换为标准定义的状态格式
        status_mapping = {
            "idle": TaskStatus.IDLE,
            "running": TaskStatus.RUNNING,
            "completed": TaskStatus.COMPLETED,
            "failed": TaskStatus.FAILED,
            "cancelled": TaskStatus.CANCELLED,
        }

        current_status = task_status.get("status", "idle")
        mapped_status = status_mapping.get(current_status, TaskStatus.IDLE)

        return {
            "status": mapped_status,
            "progress": task_status.get("progress", 0),
            "current_task": task_status.get("current_task", ""),
            "total_tasks": task_status.get("total_tasks", 0),
            "completed_tasks": task_status.get("completed_tasks", 0),
            "error_count": task_status.get("error_count", 0),
            "last_update": task_status.get("last_update", ""),
        }

    def stop_task_manager_interface(self) -> bool:
        """IDataOperationService 接口实现：停止任务管理器

        Returns:
            是否成功停止
        """
        try:
            # 停止所有运行中的任务
            for task_id in list(self._running_tasks.keys()):
                self._running_tasks[task_id]["status"] = "stopped"

            # 清空任务列表
            self._running_tasks.clear()

            return True
        except Exception as e:
            logger.error(f"停止任务管理器失败: {e}")
            return False

    def orchestrate_data_analysis_interface(
        self,
        stock_symbols: list[str],
        index_symbols: list[str] | None = None,
        enable_integrity_check: bool = True,
        use_cache: bool = False,
    ) -> dict[str, Any]:
        """IDataOperationService 接口实现：编排数据分析与下载

        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存

        Returns:
            编排结果字典
        """
        if index_symbols is None:
            index_symbols = []

        return self.orchestrate_unified_data_analysis_and_download(
            stock_symbols=stock_symbols,
            index_symbols=index_symbols,
            enable_integrity_check=enable_integrity_check,
            use_cache=use_cache,
        )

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
            from datetime import datetime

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
        except Exception as e:
            self.logger.error(f"获取操作历史记录失败: {e}")
            # 返回空列表而不是抛出异常，保证系统稳定性
            return []

    def stop_task(self, task_id: str | None = None) -> bool:
        """停止任务

        Args:
            task_id: 任务ID, None时停止当前活跃任务
        Returns:
            是否成功停止
        """
        try:
            task_manager = self._ensure_task_manager()
            if task_id:
                updated = task_manager.update_task_status(
                    task_id=task_id, status="failed", error="stopped"
                )
                task_manager.stop()
                return bool(updated)

            for running_task in task_manager.get_running_tasks():
                running_id = str(running_task.get("_id", ""))
                if running_id:
                    task_manager.update_task_status(
                        task_id=running_id, status="failed", error="stopped"
                    )
            task_manager.stop()
            return True
        except Exception as e:
            logger.error(f"停止任务失败: {e}")
            return False

    def validate_operation_parameters(
        self, operation_type: OperationType, parameters: dict[str, Any]
    ) -> dict[str, Any]:
        """验证操作参数

        Args:
            operation_type: 操作类型
            parameters: 参数字典

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        error_messages = []

        # 基本参数验证
        if operation_type == OperationType.FULL_LOAD:
            years = parameters.get("years", 3)
            if not isinstance(years, int) or years <= 0:
                error_messages.append("years 参数必须是正整数")

        elif operation_type == OperationType.INCREMENTAL:
            # 增量更新暂无特殊参数需要验证
            pass

        elif operation_type == OperationType.UNIFIED_DOWNLOAD:
            dry_run = parameters.get("dry_run", False)
            if not isinstance(dry_run, bool):
                error_messages.append("dry_run 参数必须是布尔值")

        return {"is_valid": len(error_messages) == 0, "error_messages": error_messages}

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现

        验证必要的配置项
        """
        if not self._config:
            return

        # 可以添加更多配置验证逻辑
        logger.debug("数据操作服务配置验证通过")

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调

        Args:
            config_updates: 配置更新字典
        """
        logger.info(f"数据操作服务配置已更新: {list(config_updates.keys())}")

    def _perform_health_check(self) -> dict[str, Any]:
        """执行健康检查

        Returns:
            健康检查结果字典
        """
        health_info = {
            "data_status_checker": "ok"
            if hasattr(self, "data_status_checker") and self.data_status_checker
            else "error",
            "service_orchestrator": "ok"
            if hasattr(self, "service_orchestrator")
            else "not_initialized",
        }

        return health_info

    def __del__(self):
        """析构函数，确保资源清理"""
        try:
            if hasattr(self, "stop_task_manager_interface"):
                self.stop_task_manager_interface()
        except Exception:
            # 忽略析构时的异常，避免影响程序退出
            pass


_DATA_OPERATION_SERVICE: "DataOperationService | None" = None


def get_data_operation_service(
    config: dict[str, Any] | None = None,
    config_manager=None,
) -> DataOperationService:
    """获取 DataOperationService 的单例实例。"""
    global _DATA_OPERATION_SERVICE
    _ = config_manager  # reserved for backward-compatible call sites
    if _DATA_OPERATION_SERVICE is None:
        _DATA_OPERATION_SERVICE = DataOperationService(config=config)
    return _DATA_OPERATION_SERVICE
