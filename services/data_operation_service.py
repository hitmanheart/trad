#!/usr/bin/env python3
"""
统一数据操作服务

整合 trigger_unified_download.py 和数据管理页面的重复功能,
提供统一的数据获取、更新和管理接口.

功能特性:
- 批量数据获取
- 并发控制
- 断点续传
- 进度跟踪
- 错误处理
- 智能决策（全量/增量）
- 数据状态检查
- Dry-run 模式支持
"""

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from core.base.unified_base_manager import UnifiedBaseManager
from core.data_manager_factory import get_loader
from core.data_source_helper import get_preferred_data_source
from core.interfaces import IDataOperationService, OperationType, TaskStatus
from core.system_status import SystemStatus, TaskManager

# DataSourceManager已废弃, 使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from core.unified_data_manager import UnifiedDataManager, get_unified_data_manager
from trad_data.stock_pool_manager import StockPoolManager
from ui.utils.data_status_checker import DataStatusChecker

if TYPE_CHECKING:
    from trad_data.loader.base_loader import BaseLoader as DataLoader
else:
    DataLoader = Any  # 运行时使用Any类型

logger = logging.getLogger(__name__)


class DataOperationService(UnifiedBaseManager, IDataOperationService):
    """
    统一数据操作服务类

    提供数据获取、更新、状态检查等核心功能,
    支持Web界面和命令行两种调用方式.
    继承BaseManager以统一配置管理和初始化模式.
    """

    def _initialize(self, **kwargs) -> None:
        """
        数据操作服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        self.system_status = SystemStatus()

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "data")
        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)
        self.task_manager: TaskManager | None = None

        # 组件实例缓存
        self._dsm: UnifiedDataManager | None = None
        self._spm: StockPoolManager | None = None
        self._data_loader: DataLoader | None = None

        self.logger.info("数据操作服务初始化完成")

    def _initialize_components(self) -> tuple[UnifiedDataManager, StockPoolManager, DataLoader]:
        """
        初始化核心组件（延迟初始化模式）

        Returns:
            Tuple[EnhancedDataManager, StockPoolManager, DataLoader]: 初始化的组件实例
        """
        if not self._dsm:
            self._dsm = get_unified_data_manager()
            self._spm = StockPoolManager(self.config_manager)
            # 从配置中获取首选数据, 避免硬编码
            preferred_source = get_preferred_data_source("stock_basic")
            self._data_loader = get_loader(singleton=True, source=preferred_source)
            self.logger.info(f"DataOperationService使用数据: {preferred_source}")

            # 双向注入, 避免 _data_loader 未初始化
            self._dsm.set_data_loader(self._data_loader)
            self._spm.set_data_loader(self._data_loader)

            logger.debug("核心组件初始化完成")

        return self._dsm, self._spm, self._data_loader

    def _ensure_task_manager(self) -> TaskManager:
        """
        确保任务管理器已初始化并启动

        Returns:
            TaskManager: 任务管理器实例
        """
        if not self.task_manager:
            self.task_manager = TaskManager(self.system_status)
            self.task_manager.start()
            logger.debug("任务管理器启动完成")

        return self.task_manager

    def check_data_status(self) -> dict[str, Any]:
        """
        检查当前数据状态

        Returns:
            Dict[str, Any]: 数据状态信息
        """
        try:
            status = self.data_status_checker.check()
            logger.info(f"数据状态检查完成: {status.get('message', '未知状态')}")
            return status
        except Exception as e:
            logger.error(f"数据状态检查失败: {e}")
            return {
                "has_data": False,
                "message": f"状态检查失败: {str(e)}",
                "latest_date": None,
                "error": str(e),
            }

    def get_stock_symbols(self) -> list[str]:
        """
        获取股票代码列表

        Returns:
            List[str]: 股票代码列表
        """
        try:
            # 使用统一符号服务获取股票列表
            from contracts.symbol_service_contracts import SymbolServiceConfig
            from services.unified_symbol_service import UnifiedSymbolService

            config = SymbolServiceConfig(
                use_lightweight_mode=True,
                include_st_stocks=False,
                config_manager=self.config_manager
            )
            symbol_service = UnifiedSymbolService()
            result = symbol_service.get_stock_symbols(config)

            logger.info(f"获取股票代码列表成功: {result.total_count} 只股票")
            return result.symbols

        except Exception as e:
            logger.error(f"获取股票代码列表失败: {e}")
            return []

    def trigger_full_load_async(self, years: int = 3) -> bool:
        """
        触发异步全量数据加载

        Args:
            years: 获取数据的年数, 默认3年

        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info(f"开始触发{years}年全量数据加载")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票池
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

            logger.info(f"全量数据加载任务已启动: {len(symbols)}只股票, {start_date}到{end_date}")
            return True

        except Exception as e:
            logger.error(f"全量数据加载失败: {e}")
            return False

    def trigger_incremental_update_async(self, data_status: dict[str, Any] | None = None) -> bool:
        """
        触发异步增量数据更新

        Args:
            data_status: 数据状态信息, 如果为None则自动检查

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
                logger.error("无法确定最新数据日期, 请考虑全量更新")
                return False

            # 检查是否需要更新
            latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")
            today = datetime.now()

            if latest_date.date() >= today.date():
                logger.info("数据已是最新, 无需更新")
                return True

            # 计算增量更新时间范围
            start_date = (latest_date + timedelta(days=1)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票池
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

            logger.info(f"增量数据更新任务已启动: {len(symbols)}只股票, {start_date}到{end_date}")
            return True

        except Exception as e:
            logger.error(f"增量数据更新失败: {e}")
            return False

    def trigger_unified_download(
        self, dry_run: bool = False, trace_id: str | None = None
    ) -> dict[str, Any]:
        """
        统一触发数据下载（基于缺口分析的增量更新）

        使用UnifiedDataDownloader的缺口分析逻辑, 统一进行增量更新

        Args:
            dry_run: 是否为预演模式, 仅返回计划不执行
            trace_id: 追踪ID, 用于审计日志贯通, 如果为None则自动生成

        Returns:
            Dict[str, Any]: 执行结果信息
        """
        # 导入审计相关模块
        from core.audit import audit_logger, generate_trace_id

        # 生成或使用传入的trace_id
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            logger.info(f"开始统一数据下载触发（基于缺口分析）, trace_id: {trace_id}")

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

            # 导入UnifiedDataDownloader
            from services.unified_data_downloader import UnifiedDataDownloader

            # 初始化下载器
            downloader = UnifiedDataDownloader(self.config_manager)

            result = {
                "success": False,
                "action": "gap_based_download",
                "message": "",
                "dry_run": dry_run,
            }

            # 使用缺口分析进行股票数据下载
            stock_result = downloader.trigger_unified_download(
                symbols=None, dry_run=dry_run, use_full_market=True, data_type="stock"
            )

            # 使用缺口分析进行资金数据下载
            fund_result = downloader.trigger_unified_download(
                symbols=None, dry_run=dry_run, use_full_market=True, data_type="fund"
            )

            # 使用缺口分析进行指数数据下载
            index_result = downloader.trigger_unified_download(
                symbols=None, dry_run=dry_run, use_full_market=True, data_type="index"
            )

            if dry_run:
                # 干运行模式, 返回分析结果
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

                # 记录干运行完成的审计日志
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
                stock_success = (
                    stock_result
                    if isinstance(stock_result, bool)
                    else stock_result.get("success", False)
                )
                fund_success = (
                    fund_result
                    if isinstance(fund_result, bool)
                    else fund_result.get("success", False)
                )
                index_success = (
                    index_result
                    if isinstance(index_result, bool)
                    else index_result.get("success", False)
                )

                overall_success = stock_success and fund_success and index_success

                result.update(
                    {
                        "success": overall_success,
                        "message": (
                            f"数据下载{'成功' if overall_success else '部分失败'}: "
                            f"股票数据{'成功' if stock_success else '失败'}, "
                            f"资金数据{'成功' if fund_success else '失败'}, "
                            f"指数数据{'成功' if index_success else '失败'}"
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

    def check_task_status(self) -> dict[str, Any]:
        """
        检查当前任务状态

        Returns:
            Dict[str, Any]: 任务状态信息
        """
        try:
            status = self.system_status.get_data_loading_status()
            if not status or status.get("status") == "idle":
                return {"has_task": False, "message": "未找到正在运行的数据加载任务"}

            return {
                "has_task": True,
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_stocks": status.get("total_stocks", 0),
                "completed_stocks": status.get("completed_stocks", 0),
                "current_stock": status.get("current_stock", "N/A"),
                "start_date": status.get("start_date"),
                "end_date": status.get("end_date"),
            }

        except Exception as e:
            logger.error(f"检查任务状态失败: {e}")
            return {"has_task": False, "message": f"状态检查失败: {str(e)}", "error": str(e)}

    def stop_task_manager(self) -> None:
        """
        停止任务管理器

        主要用于命令行模式下的资清理
        """
        if self.task_manager:
            try:
                self.task_manager.stop_worker_pool()
                logger.info("任务管理器已停止")
            except Exception as e:
                logger.error(f"停止任务管理器失败: {e}")
            finally:
                self.task_manager = None

    def orchestrate_unified_data_analysis_and_download(
        self,
        stock_symbols: list[str],
        index_symbols: list[str],
        enable_integrity_check: bool = True,
        use_cache: bool = False,
    ) -> dict[str, Any]:
        """
        统一编排数据分析和下载流程

        这是方案B2.1的核心编排器, 复用现有3年窗口和指数清单实现,
        统一处理UI按钮点击后的数据状态分析和下载触发逻辑.

        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存

        Returns:
            Dict包含分析结果和下载状态
        """
        try:
            from core.config.unified_data_type_manager import unified_data_type_manager
            from services.unified_data_status_service import unified_data_status_service
            from trad_data.data_type_definitions import DataType

            logger.info(
                f"开始统一数据编排 - 股票:{len(stock_symbols)}只, 指数:{len(index_symbols)}只"
            )

            # 使用统一类型管理器实例
            unified_type_manager = unified_data_type_manager

            # 获取标准化的数据类型字符串
            stock_type = unified_type_manager.get_storage_key(DataType.STOCK_DAILY)
            fund_type = unified_type_manager.get_storage_key(DataType.FUND_DATA)
            index_type = unified_type_manager.get_storage_key(DataType.INDEX_DAILY)

            # 统一分析各类数据状态（复用现有3年窗口逻辑）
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

            # 统计缺口情况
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

            logger.info(f"统一数据编排完成 - 总缺口:{total_gaps}, 需下载:{total_gaps > 0}")
            return result

        except Exception as e:
            logger.error(f"统一数据编排失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    # ========== IDataOperationService 接口实现 ==========

    def check_data_status_interface(self) -> dict[str, Any]:
        """IDataOperationService接口实现: 检查数据状态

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
        """IDataOperationService接口实现: 触发统一下载

        Args:
            operation_type: 操作类型
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            操作结果字典
        """
        return self.trigger_unified_download(dry_run=dry_run, trace_id=trace_id)

    def get_stock_symbols_interface(self) -> list[str]:
        """IDataOperationService接口实现: 获取股票代码列表

        Returns:
            股票代码列表
        """
        return self.get_stock_symbols()

    def check_task_status_interface(self) -> dict[str, Any]:
        """IDataOperationService接口实现: 检查任务状态

        Returns:
            任务状态信息字典
        """
        task_status = self.check_task_status()

        # 转换为接口定义的状态格式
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
        """IDataOperationService接口实现: 停止任务管理器

        Returns:
            是否成功停止
        """
        try:
            self.stop_task_manager()
            return True
        except Exception as e:
            logger.error(f"停止任务管理器失败: {e}")
            return False

    def orchestrate_data_analysis_interface(
        self,
        stock_symbols: list[str],
        index_symbols: list[str] = None,
        enable_integrity_check: bool = True,
        use_cache: bool = False,
    ) -> dict[str, Any]:
        """IDataOperationService接口实现: 编排数据分析和下载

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
        operation_type: str = None,
        start_date: str = None,
        end_date: str = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """
        获取操作历史记录

        Args:
            operation_type: 操作类型过滤
            start_date: 开始日期 (YYYY-MM-DD)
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
            client = MongoClient("mongodb://mongo:27017")
            db = client["trad_test"]  # 使用测试数据库
            collection = db["audit_logs"]

            # 构建查询条件
            query = {}

            # 操作类型过滤
            if operation_type:
                query["operation"] = {"$regex": operation_type, "$options": "i"}

            # 日期范围过滤
            if start_date or end_date:
                date_filter = {}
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
            # 如果有任务管理器, 停止它
            if self.task_manager:
                self.task_manager.stop()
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
            验证结果字典, 包含is_valid和error_messages
        """
        error_messages = []

        # 基本参数验证
        if operation_type == OperationType.FULL_LOAD:
            years = parameters.get("years", 3)
            if not isinstance(years, int) or years <= 0:
                error_messages.append("years参数必须是正整数")

        elif operation_type == OperationType.INCREMENTAL:
            # 增量更新暂无特殊参数要求
            pass

        elif operation_type == OperationType.UNIFIED_DOWNLOAD:
            dry_run = parameters.get("dry_run", False)
            if not isinstance(dry_run, bool):
                error_messages.append("dry_run参数必须是布尔值")

        return {"is_valid": len(error_messages) == 0, "error_messages": error_messages}

    def __del__(self):
        """
        析构函数, 确保资清理
        """
        self.stop_task_manager()
