#!/usr/bin/env python3
"""
统一数据下载服务
统一的数据下载和管理服务，支持股票、资金等多种数据类型的下载

主要功能：
- 多数据类型支持：股票数据、资金数据等
- 批量数据获取：调用数据源API（Tushare/Akshare/Baostock）
- 并发控制：多线程并行处理，避免API限流
- 断点续传：支持任务中断后从断点恢复
- 进度跟踪：实时更新SystemStatus中的加载进度
- 错误处理：失败重试机制和错误日志记录
- 数据存储：清洗后的数据存储到本地文件系统
- 智能决策：根据数据状态自动选择全量/增量更新
- 完整的状态检查和反馈
- 支持dry-run模式
"""

import sys
from datetime import datetime
from typing import TYPE_CHECKING, Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.audit import audit_logger
from core.base.unified_base_manager import UnifiedBaseManager
from core.data.data_validation_framework import DataValidationFramework
from core.data_manager_factory import get_loader

# 新增导入
# 使用events包中的数据更新通知器
from core.events.data_update_notifier import DataUpdateNotifier
from core.interfaces import DataTypeEnum, DownloadMode, IDataDownloadService
from core.interfaces.data_catalog_service import IDataCatalogService
from core.system_status import SystemStatus

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from core.unified_data_manager import get_unified_data_manager
from services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType as GapDataType
from trad_data.stock_pool_manager import StockPoolManager
from ui.utils.data_status_checker import DataStatusChecker
from utils.error_handler import error_handler

if TYPE_CHECKING:
    # 已在上方导入
    pass


class UnifiedDataDownloader(UnifiedBaseManager, IDataDownloadService):
    """统一数据下载服务类

    支持多种数据类型的统一下载管理：
    - stock: 股票数据
    - fund: 资金数据
    - 未来可扩展：news（新闻）、policy（政策）、financial（财报）等

    继承BaseManager以统一配置管理和初始化模式
    """

    def _initialize(self, catalog_service: IDataCatalogService = None, **kwargs) -> None:
        """股票数据下载服务特定的初始化逻辑

        Args:
            catalog_service: 数据目录服务实例（可选，支持依赖注入）
            **kwargs: 其他初始化参数
        """
        self.system_status = SystemStatus()

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "/app/data")
        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)
        self.gap_analysis_service = GapAnalysisService()

        # 初始化核心组件 - 延迟初始化以避免循环依赖
        self.dsm = None  # 延迟初始化
        self.spm = StockPoolManager(self.config_manager)
        self.data_loader = get_loader(singleton=True)

        # 初始化数据验证框架
        self.data_validator = DataValidationFramework()

        # 初始化路径管理器
        from config.path_manager import get_path_manager

        self.path_manager = get_path_manager()

        # 初始化Catalog服务 - 支持依赖注入
        if catalog_service is not None:
            self.catalog_service = catalog_service
            self.logger.info("使用注入的数据目录服务")
        else:
            # 向后兼容：使用适配器包装传统服务
            self._initialize_default_catalog_service()

        # 双向注入，避免初始化问题
        # self.dsm延迟初始化，在_get_dsm()方法中处理
        self.spm.set_data_loader(self.data_loader)

        # 任务管理器
        self.task_manager: Any | None = None

        # 错误处理配置
        self.fail_fast = self.get_config_value("downloader.fail_fast", True)

    def _initialize_default_catalog_service(self) -> None:
        """初始化默认的目录服务（向后兼容）

        使用适配器模式包装传统CatalogService或统一数据访问服务。
        """
        try:
            # 优先尝试使用统一数据访问服务
            migration_mode = self.get_config_value("migration.use_unified_service", False)

            if migration_mode:
                # 使用统一数据访问服务的适配器
                from core.data.catalog_service_adapter import CatalogServiceAdapter
                from core.data.unified_data_access_service import UnifiedDataAccessService

                unified_service = UnifiedDataAccessService()
                self.catalog_service = CatalogServiceAdapter(unified_service)
                self.logger.info("使用统一数据访问服务适配器")
            else:
                # 向后兼容：使用传统CatalogService
                from core.data.catalog_service import CatalogService

                self.catalog_service = CatalogService()
                self.logger.info("使用传统CatalogService")

        except Exception as e:
            self.logger.error(f"初始化默认目录服务失败: {e}")
            # 创建一个空的适配器作为fallback
            from core.data.catalog_service_adapter import CatalogServiceAdapter
            from core.data.unified_data_access_service import UnifiedDataAccessService

            try:
                unified_service = UnifiedDataAccessService()
                self.catalog_service = CatalogServiceAdapter(unified_service)
                self.logger.warning("使用fallback目录服务适配器")
            except Exception as fallback_error:
                self.logger.error(f"Fallback目录服务初始化也失败: {fallback_error}")
                self.catalog_service = None

        # 资金数据配置
        self.fund_data_types = self.get_config_value(
            "fund_data.fund_data_types", ["margin", "block_trade", "moneyflow", "hsgt_flow"]
        )

        # 资金数据存储目录
        data_dir = self.get_config_value("data_dir", "/app/data")
        from pathlib import Path

        self.fund_data_dir = Path(data_dir) / "trad_data" / "unified" / "raw" / "fund"
        self.fund_data_dir.mkdir(parents=True, exist_ok=True)

        # 初始化数据更新通知器（使用DI容器）
        from core.di.service_container import get_container

        container = get_container()
        self.data_update_notifier = container.get(DataUpdateNotifier, "DataUpdateNotifier")

    def _get_dsm(self):
        """延迟初始化数据管理器以避免循环依赖"""
        if self.dsm is None:
            self.dsm = get_unified_data_manager()
            self.dsm.set_data_loader(self.data_loader)
        return self.dsm

    def get_data_status(self) -> dict:
        """获取当前数据状态

        Returns:
            包含数据状态信息的字典
        """
        return self.data_status_checker.check()

    def analyze_data_gaps(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        data_type: str = "stock",
    ) -> dict:
        """分析数据缺口，返回需要下载的股票和日期范围

        Args:
            symbols: 股票代码列表，如果为None则根据use_full_market参数决定使用范围
            use_full_market: 是否使用全量市场数据，
            True时获取所有A股（约4000+只），
            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            Dict: {
                'gaps': List[Dict],  # 缺口列表，每个包含symbol和date_range
                'total_symbols': int,
                'total_gaps': int,
                'estimated_time': float,
                'estimated_volume': int,
                'diagnosis': Dict  # 诊断信息，包含问题原因和建议
            }
        """
        try:
            # 获取股票池
            diagnosis = {"status": "success", "message": "", "suggestions": []}

            # 对于资金数据，始终使用全量市场数据，忽略传入的symbols参数
            if data_type == "fund":
                all_stocks = self.spm.get_all_stocks_full()
                symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                if not symbols:
                    diagnosis = self._diagnose_empty_stock_pool("full_market")
            elif data_type == "index":
                # 对于指数数据，从缓存获取指数清单
                if symbols is None:
                    from cache.index.index_list_cache import IndexListCache

                    index_cache = IndexListCache()
                    cached_data = index_cache.get_cached_index_list()

                    if cached_data and isinstance(cached_data, dict) and "data" in cached_data:
                        # 安全地访问cached_data["data"]
                        data_list = cached_data["data"]
                        if isinstance(data_list, list):
                            symbols = [
                                item["code"]
                                for item in data_list
                                if isinstance(item, dict) and "code" in item
                            ]
                        else:
                            symbols = []
                    else:
                        symbols = []
                        diagnosis = {
                            "status": "warning",
                            "message": "无法获取指数清单",
                            "suggestions": ["检查指数清单缓存是否可用"],
                        }
            elif symbols is None:
                if use_full_market:
                    # 使用全量市场数据
                    all_stocks = self.spm.get_all_stocks_full()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                    if not symbols:
                        diagnosis = self._diagnose_empty_stock_pool("full_market")
                else:
                    # 使用过滤后的股票池
                    all_stocks = self.spm.get_stock_pool()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                    if not symbols:
                        diagnosis = self._diagnose_empty_stock_pool("filtered")
            # 如果是股票数据且传入了symbols，则直接使用传入的symbols

            if not symbols:
                return {
                    "gaps": [],
                    "total_symbols": 0,
                    "total_gaps": 0,
                    "estimated_time": 0,
                    "estimated_volume": 0,
                    "diagnosis": diagnosis,
                }

            # 生成trace_id用于贯通缺口分析和下载执行
            from core.audit import generate_trace_id

            trace_id = generate_trace_id()

            # 根据数据类型使用GapAnalysisService分析缺口
            if data_type == "fund":
                gap_result = self.gap_analysis_service.analyze_gaps(
                    symbols=symbols, data_type=GapDataType.FUND_DATA, trace_id=trace_id
                )
            elif data_type == "index":
                gap_result = self.gap_analysis_service.analyze_gaps(
                    symbols=symbols, data_type=GapDataType.INDEX_DAILY, trace_id=trace_id
                )
            else:
                gap_result = self.gap_analysis_service.analyze_gaps(
                    symbols=symbols, data_type=GapDataType.STOCK_DAILY, trace_id=trace_id
                )

            gaps = gap_result.gaps

            # 估算下载时间和数据量（改为使用集中估算结果）
            total_gaps = len(gaps)
            estimated_time = getattr(gap_result, "estimated_time_minutes", 0.0)
            estimated_volume = getattr(gap_result, "estimated_volume_mb", 0)

            return {
                "gaps": gaps,
                "total_symbols": len(symbols),
                "total_gaps": total_gaps,
                "estimated_time": estimated_time,
                "estimated_volume": estimated_volume,
                "diagnosis": diagnosis,
                "trace_id": trace_id,
            }

        except Exception as e:
            print(f"分析数据缺口时出错: {e}")
            # 确保trace_id已定义
            trace_id_local = None
            if "trace_id" in locals():
                trace_id_local = trace_id
            return {
                "gaps": [],
                "total_symbols": len(symbols) if symbols else 0,
                "total_gaps": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
                "diagnosis": {"status": "error", "message": str(e), "suggestions": []},
                "trace_id": trace_id_local,
            }

    def _diagnose_empty_stock_pool(self, pool_type: str) -> dict:
        """诊断股票池为空的原因并提供建议

        Args:
            pool_type: 股票池类型，"full_market"或"filtered"

        Returns:
            Dict: 包含诊断状态、消息和建议的字典
        """
        import os

        diagnosis = {
            "status": "warning",
            "message": "股票池为空，无法进行数据缺口分析",
            "suggestions": [],
        }

        # 检查本地股票基本信息文件是否存在
        local_stock_dir = "/app/trad_data/unified/raw/stock/basic"
        has_local_files = False

        if os.path.exists(local_stock_dir):
            csv_files = [f for f in os.listdir(local_stock_dir) if f.endswith(".csv")]
            has_local_files = len(csv_files) > 0

        if not has_local_files:
            diagnosis["message"] += "。本地股票基本信息文件不存在"
            diagnosis["suggestions"].extend(
                [
                    "1. 首先下载股票基本信息：在数据管理页面选择'批量更新'→'股票基本信息'",
                    "2. 或者使用在线数据源：检查网络连接，确保可以访问Tushare/AKShare等数据源",
                    "3. 检查DataLoader配置：确认数据源配置正确",
                ]
            )
        else:
            diagnosis["message"] += "。本地文件存在但可能格式不正确或为空"
            diagnosis["suggestions"].extend(
                [
                    "1. 检查本地股票基本信息文件格式和内容",
                    "2. 重新下载股票基本信息数据",
                    "3. 检查StockPoolManager的过滤条件是否过于严格",
                ]
            )

        if pool_type == "filtered":
            diagnosis["suggestions"].append("4. 尝试使用'全量市场数据'选项，避免过滤条件影响")

        return diagnosis

    def dry_run_analysis(
        self,
        symbols: list[str] | None = None,
        data_type: DataTypeEnum = DataTypeEnum.STOCK,
        use_full_market: bool = True,
        **kwargs,
    ) -> dict:
        """Dry-run模式：分析将要执行的操作但不实际执行

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            data_type: 数据类型
            use_full_market: 是否使用全量市场数据
            **kwargs: 其他参数

        Returns:
            包含分析结果的字典
        """
        try:
            # 转换DataTypeEnum为字符串
            data_type_str = (
                data_type.value.lower() if isinstance(data_type, DataTypeEnum) else "stock"
            )

            # 分析数据缺口
            gap_analysis = self.analyze_data_gaps(
                symbols=symbols, use_full_market=use_full_market, data_type=data_type_str
            )

            # 获取股票池信息
            if data_type_str == "fund":
                # 资金数据使用全量市场数据
                all_stocks = self.spm.get_all_stocks_full()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "资金数据"
            elif data_type_str == "index":
                # 指数数据从缓存获取指数清单
                from cache.index.index_list_cache import IndexListCache

                index_cache = IndexListCache()
                cached_data = index_cache.get_cached_index_list()
                if cached_data and isinstance(cached_data, dict) and "data" in cached_data:
                    # 安全地访问cached_data["data"]
                    data_list = cached_data["data"]
                    if isinstance(data_list, list):
                        stock_count = len(data_list)
                    else:
                        stock_count = 0
                else:
                    stock_count = 0
                data_type_desc = "指数数据"
            else:
                all_stocks = self.spm.get_stock_pool()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "股票数据"

            # 格式化估算时间和数据量
            estimated_minutes = gap_analysis["estimated_time"]
            estimated_mb = gap_analysis["estimated_volume"]

            time_str = f"约 {estimated_minutes:.1f} 分钟" if estimated_minutes > 0 else "无需下载"
            volume_str = (
                f"约 {estimated_mb / 1024:.1f} GB"
                if estimated_mb > 1024
                else f"约 {estimated_mb} MB"
                if estimated_mb > 0
                else "0 MB"
            )

            result = {
                "gap_analysis": gap_analysis,
                "stock_count": stock_count,
                "estimated_time": time_str,
                "data_volume": volume_str,
                "action": "incremental" if gap_analysis["total_gaps"] > 0 else "noop",
                "message": f"发现 {gap_analysis['total_gaps']} 个{data_type_desc}缺口"
                if gap_analysis["total_gaps"] > 0
                else f"{data_type_desc}完整，无需更新",
            }

            return result
        except Exception as e:
            return {"error": str(e), "message": f"Dry-run分析失败: {e}"}

    def _estimate_download_time_from_gaps(self, gaps) -> float:
        """基于缺口数据估算下载时间（分钟）

        Args:
            gaps: 缺口列表，可以是GapInfo对象列表或字典列表
        """
        total_seconds = 0
        for gap in gaps:
            # 兼容处理GapInfo对象和字典
            if hasattr(gap, "start_date") and hasattr(gap, "end_date"):
                # GapInfo对象
                start_date = gap.start_date
                end_date = gap.end_date
                if isinstance(start_date, str):
                    start = datetime.strptime(start_date, "%Y-%m-%d")
                else:
                    start = start_date
                if isinstance(end_date, str):
                    end = datetime.strptime(end_date, "%Y-%m-%d")
                else:
                    end = end_date
                days = (end - start).days + 1
            else:
                # 字典格式（向后兼容）
                date_range = gap.get("date_range", {}) if isinstance(gap, dict) else {}
                start_date = date_range.get("start") if isinstance(date_range, dict) else None
                end_date = date_range.get("end") if isinstance(date_range, dict) else None
                if start_date and end_date:
                    start = datetime.strptime(start_date, "%Y-%m-%d")
                    end = datetime.strptime(end_date, "%Y-%m-%d")
                    days = (end - start).days + 1
                else:
                    continue

            # 假设交易日约为总天数的70%
            trading_days = int(days * 0.7)
            total_seconds += trading_days * 2

        return total_seconds / 60  # 转换为分钟

    def _estimate_data_volume_from_gaps(self, gaps, data_type: str = "stock") -> int:
        """基于缺口数据估算数据量（MB）

        Args:
            gaps: 缺口列表，可以是GapInfo对象列表或字典列表
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        根据数据类型和历史经验优化估算：
        - 股票数据：每个交易日约50KB（价格、成交量等基础数据）
        - 资金数据：每个交易日约200KB（融资融券、大宗交易、资金流向等多维数据）
        """
        total_mb = 0

        # 根据数据类型设置每日数据量估算
        if data_type == "fund":
            kb_per_day = 200  # 资金数据：融资融券、大宗交易、资金流向等
        else:
            kb_per_day = 50  # 股票数据：价格、成交量等基础数据

        for gap in gaps:
            # 兼容处理GapInfo对象和字典
            if hasattr(gap, "start_date") and hasattr(gap, "end_date"):
                # GapInfo对象
                start_date = gap.start_date
                end_date = gap.end_date
                if isinstance(start_date, str):
                    start = datetime.strptime(start_date, "%Y-%m-%d")
                else:
                    start = start_date
                if isinstance(end_date, str):
                    end = datetime.strptime(end_date, "%Y-%m-%d")
                else:
                    end = end_date
                days = (end - start).days + 1
            else:
                # 字典格式（向后兼容）
                date_range = gap.get("date_range", {}) if isinstance(gap, dict) else {}
                start_date = date_range.get("start") if isinstance(date_range, dict) else None
                end_date = date_range.get("end") if isinstance(date_range, dict) else None
                if start_date and end_date:
                    start = datetime.strptime(start_date, "%Y-%m-%d")
                    end = datetime.strptime(end_date, "%Y-%m-%d")
                    days = (end - start).days + 1
                else:
                    continue

            # 假设交易日约为总天数的70%
            trading_days = int(days * 0.7)
            total_mb += trading_days * (kb_per_day / 1024)  # 转换为MB

        return int(total_mb)

    def set_error_handling_mode(self, fail_fast: bool = True):
        """设置错误处理模式

        Args:
            fail_fast: True表示遇到错误立即停止，False表示继续处理其他股票
        """
        self.fail_fast = fail_fast
        print(f"✅ 错误处理模式设置为: {'快速失败' if fail_fast else '容错继续'}")

    def _handle_download_error(self, symbol: str, error: Exception) -> bool:
        """处理下载错误

        Args:
            symbol: 出错的股票代码
            error: 错误信息

        Returns:
            bool: 是否应该继续处理其他股票
        """
        error_msg = f"股票 {symbol} 下载失败: {error}"
        print(f"❌ {error_msg}")

        # 提供详细的错误分析和调试建议
        error_str = str(error)
        if "缺口数据不完整" in error_str:
            print("   📋 错误分析: 缺口数据格式问题")
            print("   🔍 调试建议: 检查数据文件是否存在且格式正确")
            # 安全地访问配置
            config_data = {}
            if hasattr(self.config_manager, "__dict__") and "get_config" in dir(
                self.config_manager
            ):
                try:
                    config_data = self.config_manager.get_config()
                except Exception:
                    pass
            elif isinstance(self.config_manager, dict):
                config_data = self.config_manager

            data_dir = "/app/data"
            if isinstance(config_data, dict):
                data_dir = config_data.get("data_dir", "/app/data")
            print(f"   📁 数据路径: {data_dir}/stocks/{symbol}.csv")
            if "date_range={}" in error_str:
                print("   ⚠️  具体问题: 日期范围为空，可能是数据文件缺少date列或文件为空")
        elif "date_range" in error_str:
            print("   📋 错误分析: 日期范围参数问题")
            print("   🔍 调试建议: 检查缺口分析逻辑和数据覆盖状态")
        else:
            print(f"   📋 错误类型: {type(error).__name__}")
            print("   🔍 调试建议: 检查网络连接、数据源配置或文件权限")

        # 记录审计日志
        audit_logger.log(
            stage="stock_data_download",
            event="download_error",
            data={
                "symbol": symbol,
                "error": str(error),
                "error_type": type(error).__name__,
                "fail_fast_mode": self.fail_fast,
            },
        )

        if self.fail_fast:
            print("⚠️ 快速失败模式：停止处理其他股票，请先解决此问题")
            print("   💡 提示: 可在配置中设置fail_fast=false以启用容错模式")
            return False
        else:
            print("⚠️ 容错模式：继续处理其他股票")
            return True

    @error_handler
    def trigger_gap_based_download(self, gaps: list[dict], trace_id: str | None = None) -> bool:
        """基于缺口数据触发下载

        Args:
            gaps: 数据缺口列表（可能是GapInfo对象列表或字典列表）
            trace_id: 可选的跟踪ID，用于审计日志贯通

        Returns:
            bool: 是否成功启动
        """
        try:
            # 使用传入的trace_id或生成新的trace_id用于贯通整个下载流程
            from core.audit import generate_trace_id

            if trace_id is None:
                trace_id = generate_trace_id()

            if not gaps:
                print("✅ 无数据缺口，无需下载")
                audit_logger.log(
                    stage="rebalance_signals",
                    event="no_gaps_found",
                    data={"message": "数据完整，无需下载"},
                    trace_id=trace_id,
                )
                return True

            # 转换GapInfo对象为字典格式（兼容性处理）
            converted_gaps = []
            for gap in gaps:
                if hasattr(gap, "symbol"):  # GapInfo对象
                    converted_gap = {
                        "symbol": gap.symbol,
                        "date_range": {"start": gap.start_date, "end": gap.end_date},
                        "missing_days": gap.gap_days,
                        "priority": gap.priority,
                        "data_type": gap.data_type,
                    }
                    converted_gaps.append(converted_gap)
                else:  # 已经是字典格式
                    converted_gaps.append(gap)

            gaps = converted_gaps  # 使用转换后的字典格式

            # 记录开始审计日志 - 使用rebalance_signals stage
            audit_logger.log(
                stage="rebalance_signals",
                event="gap_analysis_complete",
                data={
                    "before": {"total_gaps": len(gaps), "status": "gaps_detected"},
                    "after": {"download_initiated": True, "fail_fast_mode": self.fail_fast},
                    "parameters": {
                        "gaps_summary": [
                            {
                                "symbol": gap.get("symbol") if isinstance(gap, dict) else None,
                                "start_date": gap.get("date_range", {}).get("start")
                                if isinstance(gap, dict)
                                and isinstance(gap.get("date_range", {}), dict)
                                else None,
                                "end_date": gap.get("date_range", {}).get("end")
                                if isinstance(gap, dict)
                                and isinstance(gap.get("date_range", {}), dict)
                                else None,
                            }
                            for gap in gaps[:10]
                        ],  # 只记录前10个，避免日志过长
                    },
                },
                trace_id=trace_id,
            )

            # 启动任务管理器
            if not self.task_manager:
                try:
                    # 延迟导入TaskManager以避免循环依赖
                    from services import task_manager

                    self.task_manager = task_manager.TaskManager(self.system_status)
                    self.task_manager.start()
                except (ImportError, AttributeError):
                    # 如果无法导入TaskManager，使用基本实现
                    print("⚠️ 无法导入TaskManager，使用基本实现")
                    self.task_manager = None
                    return False

            successful_tasks = 0
            failed_tasks = 0

            # 为每个缺口添加任务
            for gap in gaps:
                symbol = gap.get("symbol") if isinstance(gap, dict) else None
                date_range = gap.get("date_range", {}) if isinstance(gap, dict) else {}
                start_date = date_range.get("start") if isinstance(date_range, dict) else None
                end_date = date_range.get("end") if isinstance(date_range, dict) else None

                if symbol and start_date and end_date:
                    try:
                        self.task_manager.add_task(
                            "batch_data_loading",
                            symbols=[symbol],
                            start_date=start_date,
                            end_date=end_date,
                        )
                        successful_tasks += 1
                        print(f"✅ 已添加任务: {symbol} ({start_date} 到 {end_date})")

                    except Exception as task_error:
                        failed_tasks += 1
                        should_continue = self._handle_download_error(symbol, task_error)
                        if not should_continue:
                            break
                else:
                    failed_tasks += 1
                    error_msg = f"缺口数据不完整: symbol={symbol}, date_range={date_range}"
                    should_continue = self._handle_download_error(
                        symbol or "unknown", Exception(error_msg)
                    )
                    if not should_continue:
                        break

            # 记录完成审计日志 - 使用相同的trace_id
            audit_logger.log(
                stage="rebalance_signals",
                event="download_execute",
                data={
                    "before": {"gaps_to_process": len(gaps)},
                    "after": {"successful_tasks": successful_tasks, "failed_tasks": failed_tasks},
                    "parameters": {"total_gaps": len(gaps), "fail_fast_mode": self.fail_fast},
                },
                trace_id=trace_id,
            )

            if successful_tasks > 0:
                print(f"✅ 成功启动 {successful_tasks} 个缺口数据下载任务")
                if failed_tasks > 0:
                    print(f"⚠️ {failed_tasks} 个任务添加失败")

                # 等待下载任务完成后进行数据验证
                self._schedule_post_download_validation(gaps)
                return True
            else:
                print("❌ 没有成功添加任何下载任务")
                return False

        except Exception as e:
            print(f"❌ 基于缺口的下载失败: {e}")
            audit_logger.log(
                stage="stock_data_download", event="download_failed", data={"error": str(e)}
            )
            return False

    def trigger_full_market_download(self, dry_run: bool = False) -> bool | dict:
        """触发全量市场数据下载

        下载所有A股数据，不进行垃圾股过滤

        Args:
            dry_run: 是否为dry-run模式，只分析不执行

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        return self.trigger_unified_download(symbols=None, dry_run=dry_run, use_full_market=True)

    @error_handler
    def trigger_fund_data_download(
        self, symbols: list[str] | None = None, dry_run: bool = False, use_full_market: bool = True
    ) -> bool | dict:
        """触发资金数据下载（使用配置化时间窗口）

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            dry_run: 是否为dry-run模式，只分析不执行
            use_full_market: 是否使用全量市场数据，True时获取所有A股（约4000+只），False时使用基础股票池

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        try:
            from datetime import datetime, timedelta

            from config.time_window_config import calculate_date_range

            # 获取股票池
            if symbols is None:
                if use_full_market:
                    # 使用全量市场数据
                    all_stocks = self.spm.get_all_stocks_full()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []
                else:
                    # 使用基础股票池
                    all_stocks = self.spm.get_stock_pool()
                    symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []

            if not symbols:
                if dry_run:
                    return {"error": "股票池为空", "message": "无法获取资金数据"}
                return False

            # 使用配置化时间窗口计算日期范围
            try:
                start_date, end_date = calculate_date_range("fund_data_download")
                audit_logger.log(
                    stage="fund_data_download",
                    event="time_window_config_used",
                    data={
                        "config_name": "fund_data_download",
                        "start_date": start_date.strftime("%Y-%m-%d"),
                        "end_date": end_date.strftime("%Y-%m-%d"),
                    },
                )
            except Exception as e:
                # 向后兼容：配置加载失败时使用默认值
                end_date = datetime.now()
                start_date = end_date - timedelta(days=3 * 365)  # 默认近3年
                audit_logger.log(
                    stage="fund_data_download",
                    event="time_window_fallback",
                    data={
                        "error": str(e),
                        "fallback_start_date": start_date.strftime("%Y-%m-%d"),
                        "fallback_end_date": end_date.strftime("%Y-%m-%d"),
                    },
                )

            if dry_run:
                # Dry-run模式：分析将要执行的操作
                estimated_time = len(symbols) * 0.5  # 每只股票约0.5分钟
                estimated_volume = len(symbols) * 2  # 每只股票约2MB

                return {
                    "symbols_count": len(symbols),
                    "date_range": {
                        "start": start_date.strftime("%Y-%m-%d"),
                        "end": end_date.strftime("%Y-%m-%d"),
                    },
                    "estimated_time": f"约 {estimated_time:.1f} 分钟",
                    "data_volume": f"约 {estimated_volume} MB",
                    "action": "fund_data_download",
                    "message": f"将获取 {len(symbols)} 只股票的近3年资金数据",
                }

            # 实际执行资金数据下载
            audit_logger.log(
                stage="fund_data_download",
                event="download_started",
                data={
                    "symbols_count": len(symbols),
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "symbols_sample": symbols[:10],  # 只记录前10个样本
                },
            )

            success_count = 0
            failed_count = 0

            # 逐个获取资金数据
            for symbol in symbols:
                try:
                    fund_data = self._get_dsm().get_fund_data(
                        symbol=symbol,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                    )
                    # 检查资金数据有效性
                    if fund_data is not None and isinstance(fund_data, dict):
                        # 检查字典中是否有非空的DataFrame
                        has_valid_data = False
                        for _, df in fund_data.items():
                            # 检查df是否为DataFrame类型
                            if hasattr(df, "empty") and not df.empty:
                                has_valid_data = True
                                break

                        if has_valid_data:
                            # 保存基金数据到文件系统
                            try:
                                self._save_fund_data_to_files(symbol, fund_data)
                                success_count += 1
                                print(f"✅ 成功获取并保存 {symbol} 资金数据")
                            except Exception as save_error:
                                print(f"⚠️ {symbol} 资金数据获取成功但保存失败: {save_error}")
                                success_count += 1  # 数据获取成功，即使保存失败也算成功
                        else:
                            failed_count += 1
                            print(f"⚠️ {symbol} 资金数据为空")
                    else:
                        failed_count += 1
                        print(f"⚠️ {symbol} 资金数据为空或无效")
                except Exception as symbol_error:
                    failed_count += 1
                    print(f"❌ 获取 {symbol} 资金数据失败: {symbol_error}")
                    continue

            # 记录完成审计日志
            audit_logger.log(
                stage="fund_data_download",
                event="download_completed",
                data={
                    "success_count": success_count,
                    "failed_count": failed_count,
                    "total_symbols": len(symbols),
                },
            )

            if success_count > 0:
                print(f"✅ 资金数据下载完成: 成功 {success_count}/{len(symbols)} 只股票")
                return True
            else:
                print("❌ 未能成功获取任何资金数据")
                return False

        except Exception as e:
            print(f"❌ 资金数据下载失败: {e}")
            audit_logger.log(
                stage="fund_data_download", event="download_failed", data={"error": str(e)}
            )
            return False

    @error_handler
    def _trigger_unified_download_impl(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        use_full_market: bool = True,
        data_type: str = "stock",
    ) -> bool | dict:
        """统一触发数据下载（新版本，基于缺口分析）

        根据数据缺口智能决策需要下载的股票和日期范围

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            dry_run: 是否为dry-run模式，只分析不执行
            use_full_market: 是否使用全量市场数据，
            True时下载所有A股（约4000+只），
            False时使用基础股票池（仅用于选股筛选）
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            dry_run模式返回分析结果字典，否则返回是否成功的布尔值
        """
        if dry_run:
            return self.dry_run_analysis(
                symbols=symbols, use_full_market=use_full_market, data_type=DataTypeEnum.STOCK
            )

        try:
            # 分析数据缺口
            gap_analysis = self.analyze_data_gaps(
                symbols, use_full_market=use_full_market, data_type=data_type
            )

            if gap_analysis["total_gaps"] == 0:
                market_type = "全量市场" if use_full_market else "股票池"
                print(f"✅ {market_type}数据完整，无需更新")
                return True

            market_type = "全量市场" if use_full_market else "股票池"
            print(f"📊 {market_type}发现 {gap_analysis['total_gaps']} 个数据缺口")
            print(f"⏱️ 预计下载时间: {gap_analysis['estimated_time']:.1f} 分钟")
            print(f"💾 预计数据量: {gap_analysis['estimated_volume']} MB")

            # 基于缺口执行增量下载
            if data_type == "fund":
                return self.trigger_fund_gap_based_download(gap_analysis["gaps"])
            elif data_type == "index":
                return self.trigger_index_gap_based_download(gap_analysis["gaps"])
            else:
                return self.trigger_gap_based_download(
                    gap_analysis["gaps"], gap_analysis.get("trace_id")
                )

        except Exception as e:
            print(f"❌ 统一触发失败: {e}")
            return False

    def download_specific_stocks(
        self, symbols: list[str], start_date: str | None = None, end_date: str | None = None
    ) -> bool:
        """下载指定股票的数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYY-MM-DD，如果为None则分析缺口
            end_date: 结束日期，格式YYYY-MM-DD，如果为None则到今天

        Returns:
            bool: 是否成功启动下载任务
        """
        try:
            if not symbols:
                print("❌ 股票代码列表为空")
                return False

            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [
                    {"symbol": symbol, "date_range": {"start": start_date, "end": end_date}}
                    for symbol in symbols
                ]

                print(f"📊 指定下载 {len(symbols)} 只股票，日期范围: {start_date} 到 {end_date}")
                # 为指定下载生成trace_id
                from core.audit import generate_trace_id

                trace_id = generate_trace_id()
                return self.trigger_gap_based_download(gaps, trace_id)
            else:
                # 基于缺口分析下载
                return self.trigger_unified_download(symbols)

        except Exception as e:
            print(f"资金数据下载失败: {e}")
            return False

    def _save_fund_data_to_files(self, symbol: str, fund_data: dict[str, Any]) -> None:
        """将基金数据保存到文件系统

        Args:
            symbol: 股票代码
            fund_data: 基金数据字典，包含各类型的DataFrame
        """
        from datetime import datetime
        from pathlib import Path

        # 基金数据保存目录
        fund_data_dir = Path("/app/trad_data/unified/raw/fund")
        fund_data_dir.mkdir(parents=True, exist_ok=True)

        # 当前日期用于文件命名
        current_date = datetime.now().strftime("%Y%m%d")

        # 保存各类型的基金数据
        for data_type, df in fund_data.items():
            # 检查df是否为DataFrame类型
            if hasattr(df, "empty") and not df.empty:
                # 构建文件名: {symbol}_{data_type}_{date}.csv
                filename = f"{symbol}_{data_type}_{current_date}.csv"
                file_path = fund_data_dir / filename

                try:
                    # 保存为CSV文件
                    df.to_csv(file_path, index=True, encoding="utf-8")
                    print(f"  📁 保存 {data_type} 数据到: {file_path}")
                except Exception as e:
                    print(f"  ❌ 保存 {data_type} 数据失败: {e}")
                    raise e

    def analyze_fund_data_gaps(self, symbols: list[str] | None = None) -> dict:
        """分析资金数据缺口

        Args:
            symbols: 股票代码列表，如果为None则使用股票池

        Returns:
            缺口分析结果字典
        """
        try:
            # 获取股票池
            if symbols is None:
                all_stocks = self.spm.get_stock_pool()
                symbols = all_stocks["symbol"].tolist() if not all_stocks.empty else []

            if not symbols:
                return {
                    "gaps": [],
                    "total_gaps": 0,
                    "symbols_count": 0,
                    "estimated_time": 0,
                    "estimated_volume": 0,
                    "message": "股票池为空",
                }

            # 使用缺口分析服务分析资金数据缺口
            from core.audit import generate_trace_id

            trace_id = generate_trace_id()
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.FUND_DATA, trace_id=trace_id
            )
            gaps = gap_result.gaps

            # 计算统计信息
            total_gaps = len(gaps)
            estimated_time = total_gaps * 0.5  # 每个缺口约0.5分钟
            estimated_volume = total_gaps * 2  # 每个缺口约2MB

            return {
                "gaps": gaps,
                "total_gaps": total_gaps,
                "symbols_count": len(symbols),
                "estimated_time": estimated_time,
                "estimated_volume": estimated_volume,
                "message": f"发现 {total_gaps} 个资金数据缺口",
            }

        except Exception as e:
            print(f"分析资金数据缺口失败: {e}")
            return {
                "gaps": [],
                "total_gaps": 0,
                "symbols_count": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
                "error": str(e),
            }

    def trigger_fund_gap_based_download(self, gaps: list[dict]) -> bool:
        """执行基于缺口的资金数据下载

        Args:
            gaps: 缺口列表

        Returns:
            是否成功
        """
        if not gaps:
            print("✅ 无资金数据缺口，跳过下载")
            return True

        # 记录开始审计日志
        audit_logger.log(
            stage="fund_incremental_download",
            event="download_started",
            data={
                "gaps_count": len(gaps),
                "symbols_sample": [
                    gap["symbol"] for gap in gaps[:10] if isinstance(gap, dict) and "symbol" in gap
                ],  # 前10个样本
            },
        )

        success_count = 0
        failed_count = 0

        print(f"📊 开始下载 {len(gaps)} 个资金数据缺口")

        # 逐个处理缺口
        for i, gap in enumerate(gaps, 1):
            symbol = gap["symbol"] if isinstance(gap, dict) and "symbol" in gap else None
            date_range = gap["date_range"] if isinstance(gap, dict) and "date_range" in gap else {}
            start_date = date_range.get("start") if isinstance(date_range, dict) else None
            end_date = date_range.get("end") if isinstance(date_range, dict) else None

            try:
                print(f"[{i}/{len(gaps)}] 下载 {symbol} 资金数据: {start_date} 到 {end_date}")

                # 获取资金数据
                fund_data = self._get_dsm().get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_types=self.fund_data_types,
                )

                # 验证和保存数据
                if self._validate_and_save_fund_data(symbol, fund_data, start_date, end_date):
                    success_count += 1
                    print(f"✅ {symbol} 资金数据下载成功")
                else:
                    failed_count += 1
                    print(f"⚠️ {symbol} 资金数据为空或无效")

            except Exception as e:
                failed_count += 1
                print(f"❌ {symbol} 资金数据下载失败: {e}")
                continue

        # 记录完成审计日志
        audit_logger.log(
            stage="fund_incremental_download",
            event="download_completed",
            data={
                "success_count": success_count,
                "failed_count": failed_count,
                "total_gaps": len(gaps),
            },
        )

        # 输出结果
        if success_count > 0:
            print(f"✅ 资金数据增量下载完成: 成功 {success_count}/{len(gaps)} 个缺口")
            return True
        else:
            print("❌ 未能成功下载任何资金数据")
            return False

    def _validate_and_save_fund_data(
        self, symbol: str, fund_data: dict[str, Any], start_date: str, end_date: str
    ) -> bool:
        """验证和保存资金数据

        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            是否成功
        """
        if not fund_data or not isinstance(fund_data, dict):
            return False

        # 检查是否有有效数据
        has_valid_data = False
        valid_data_types = []

        for data_type, df in fund_data.items():
            # 检查df是否为DataFrame类型
            if hasattr(df, "empty") and not df.empty:
                has_valid_data = True
                valid_data_types.append(data_type)

        if not has_valid_data:
            return False

        # 保存数据到文件
        try:
            self._save_fund_data_to_files_enhanced(symbol, fund_data, start_date, end_date)
            print(f"  📁 保存 {symbol} 资金数据: {', '.join(valid_data_types)}")
            return True
        except Exception as e:
            print(f"保存 {symbol} 资金数据失败: {e}")
            return False

    def _validate_and_save_index_data(
        self, symbol: str, index_data: Any, start_date: str, end_date: str
    ) -> bool:
        """验证和保存指数数据

        Args:
            symbol: 指数代码
            index_data: 指数数据DataFrame
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            是否成功
        """
        # 检查index_data是否为DataFrame类型
        if index_data is None or not hasattr(index_data, "empty") or index_data.empty:
            return False

        # 保存数据到文件
        try:
            # 使用UnifiedDataManager的保存方法
            self._get_dsm().save_index_data_to_files(
                symbol=symbol, data=index_data, start_date=start_date, end_date=end_date
            )
            print(f"  📈 保存 {symbol} 指数数据: {len(index_data)} 条记录")
            return True
        except Exception as e:
            print(f"保存 {symbol} 指数数据失败: {e}")
            return False

    def _save_fund_data_to_files_enhanced(
        self, symbol: str, fund_data: dict[str, Any], start_date: str, end_date: str
    ) -> None:
        """将资金数据保存到文件系统（增强版）

        Args:
            symbol: 股票代码
            fund_data: 资金数据字典
            start_date: 开始日期
            end_date: 结束日期
        """
        # 创建股票专用目录
        symbol_dir = self.fund_data_dir / symbol
        symbol_dir.mkdir(parents=True, exist_ok=True)

        # 生成文件名时间戳
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 保存各类型的资金数据
        for data_type, df in fund_data.items():
            # 检查df是否为DataFrame类型
            if hasattr(df, "empty") and not df.empty:
                # 构建文件名: {symbol}_{data_type}_{start_date}_{end_date}_{timestamp}.csv
                filename = f"{symbol}_{data_type}_{start_date.replace('-', '')}_{end_date.replace('-', '')}_{timestamp}.csv"
                file_path = symbol_dir / filename

                try:
                    # 保存为CSV文件，包含索引
                    df.to_csv(file_path, index=True, encoding="utf-8")
                    print(f"  📁 保存 {data_type} 数据到: {file_path}")
                except Exception as e:
                    print(f"  ❌ 保存 {data_type} 数据失败: {e}")
                    raise e

    def download_specific_fund_data(
        self, symbols: list[str], start_date: str | None = None, end_date: str | None = None
    ) -> bool:
        """下载指定股票的资金数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期，格式YYYY-MM-DD，如果为None则使用缺口分析
            end_date: 结束日期，格式YYYY-MM-DD，如果为None则到今天

        Returns:
            是否成功
        """
        if not symbols:
            print("❌ 股票代码列表为空")
            return False

        try:
            if start_date and end_date:
                # 直接下载指定日期范围
                gaps = [
                    {"symbol": symbol, "date_range": {"start": start_date, "end": end_date}}
                    for symbol in symbols
                ]

                print(
                    f"📊 指定下载 {len(symbols)} 只股票资金数据，日期范围: {start_date} 到 {end_date}"
                )
                return self.trigger_fund_gap_based_download(gaps)
            else:
                # 基于缺口分析下载
                return self._trigger_unified_download_impl(symbols, data_type="fund")

        except Exception as e:
            print(f"下载指定股票资金数据失败: {e}")
            return False

    def get_fund_data_summary(self) -> dict[str, Any]:
        """获取资金数据概览

        Returns:
            资金数据概览字典
        """
        try:
            # 扫描资金数据文件
            data_files = list(self.fund_data_dir.rglob("*.csv"))

            # 按股票代码分组统计
            symbol_stats = {}
            for file_path in data_files:
                try:
                    # 解析文件名获取股票代码
                    filename = file_path.name
                    parts = filename.split("_")
                    if len(parts) >= 2:
                        symbol = parts[0]
                        data_type = parts[1]

                        if symbol not in symbol_stats:
                            symbol_stats[symbol] = {}
                        if data_type not in symbol_stats[symbol]:
                            symbol_stats[symbol][data_type] = 0
                        symbol_stats[symbol][data_type] += 1
                except Exception:
                    continue

            return {
                "data_directory": str(self.fund_data_dir),
                "total_files": len(data_files),
                "symbols_count": len(symbol_stats),
                "symbol_stats": symbol_stats,
                "supported_data_types": self.fund_data_types,
                "last_updated": datetime.now().isoformat(),
            }

        except Exception as e:
            print(f"获取资金数据概览失败: {e}")
            return {"error": str(e), "data_directory": str(self.fund_data_dir), "total_files": 0}

    def download_stock_data(
        self,
        symbols: list[str],
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """下载股票数据（兼容接口）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            if not symbols:
                return {
                    "success": False,
                    "message": "股票代码列表为空",
                    "errors": ["股票代码列表为空"],
                }

            # 如果没有指定日期范围，使用缺口分析
            if start_date is None or end_date is None:
                result = self._trigger_unified_download_impl(
                    symbols=symbols, dry_run=False, data_type="stock"
                )
                return {
                    "success": result,
                    "message": "股票数据下载完成" if result else "股票数据下载失败",
                    "symbols_count": len(symbols),
                    "errors": [] if result else ["下载过程中出现错误"],
                }
            else:
                # 使用指定日期范围下载
                start_str = (
                    start_date.strftime("%Y-%m-%d")
                    if isinstance(start_date, datetime)
                    else str(start_date)
                )
                end_str = (
                    end_date.strftime("%Y-%m-%d")
                    if isinstance(end_date, datetime)
                    else str(end_date)
                )

                result = self.download_specific_stocks(symbols, start_str, end_str)
                return {
                    "success": result,
                    "message": "股票数据下载完成" if result else "股票数据下载失败",
                    "symbols_count": len(symbols),
                    "errors": [] if result else ["下载过程中出现错误"],
                }

        except Exception as e:
            return {
                "success": False,
                "message": f"股票数据下载失败: {str(e)}",
                "symbols_count": len(symbols) if symbols else 0,
                "errors": [str(e)],
            }

    def get_task_status(self) -> dict:
        """获取任务状态

        Returns:
            包含任务状态信息的字典
        """
        try:
            status = self.system_status.get_data_loading_status()
            if not status or status.get("status") == "idle":
                return {"message": "未找到正在运行的数据加载任务"}

            return {
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_stocks": status.get("total_stocks", 0),
                "completed_stocks": status.get("completed_stocks", 0),
                "current_stock": status.get("current_stock", "N/A"),
                "message": "任务正在运行",
            }
        except Exception as e:
            return {"error": str(e), "message": f"检查状态失败: {e}"}

    def stop_current_task(self) -> bool:
        """停止当前任务

        Returns:
            是否成功停止
        """
        try:
            if self.task_manager:
                self.task_manager.stop()
                return True
            return False
        except Exception as e:
            print(f"❌ 停止任务失败: {e}")
            return False

    def _schedule_post_download_validation(self, gaps: list[dict]) -> None:
        """调度下载后数据验证

        Args:
            gaps: 已下载的数据缺口列表
        """
        try:
            # 记录验证开始
            audit_logger.log(
                stage="post_download_validation",
                event="validation_scheduled",
                data={"gaps_count": len(gaps), "validation_level": "COMPREHENSIVE"},
            )

            # 启动后台验证任务
            import threading

            validation_thread = threading.Thread(
                target=self._execute_post_download_validation, args=(gaps,), daemon=True
            )
            validation_thread.start()

        except Exception as e:
            print(f"⚠️ 调度下载后验证失败: {e}")
            audit_logger.log(
                stage="post_download_validation",
                event="validation_schedule_failed",
                data={"error": str(e)},
            )

    def _execute_post_download_validation(self, gaps: list[dict]) -> None:
        """执行下载后数据验证

        Args:
            gaps: 已下载的数据缺口列表
        """
        import time

        try:
            # 等待下载任务完成（最多等待30分钟）
            max_wait_time = 30 * 60  # 30分钟
            wait_interval = 10  # 每10秒检查一次
            waited_time = 0

            print("🔍 等待下载任务完成，准备进行数据验证...")

            while waited_time < max_wait_time:
                task_status = self.get_task_status()
                if task_status.get("status") != "running":
                    break
                time.sleep(wait_interval)
                waited_time += wait_interval

            if waited_time >= max_wait_time:
                print("⚠️ 下载任务超时，跳过数据验证")
                return

            print("📊 开始执行下载后数据验证...")

            # 执行股票数据验证
            validation_results = self._validate_downloaded_stock_data(gaps)

            # 输出验证结果
            self._report_validation_results(validation_results)

        except Exception as e:
            print(f"❌ 下载后数据验证失败: {e}")
            audit_logger.log(
                stage="post_download_validation", event="validation_failed", data={"error": str(e)}
            )

    def _validate_downloaded_stock_data(self, gaps: list[dict]) -> dict[str, Any]:
        """验证已下载的股票数据

        Args:
            gaps: 已下载的数据缺口列表

        Returns:
            验证结果字典
        """
        validation_results = {
            "total_gaps": len(gaps),
            "validated_count": 0,
            "passed_count": 0,
            "failed_count": 0,
            "issues": [],
            "validated_symbols": [],  # 用于Catalog更新的已验证股票列表
            "summary": {},
        }

        try:
            # 获取股票数据目录
            data_dir = self.get_config_value("data_dir", "/app/data")
            from pathlib import Path

            stock_data_dir = Path(data_dir) / "trad_data" / "unified" / "raw" / "stock" / "daily"

            # 验证股票数据目录
            dir_validation = self.data_validator.validate_stock_data_directory(stock_data_dir)

            validation_results["directory_validation"] = {
                "is_valid": dir_validation.is_valid,
                "quality_score": dir_validation.quality_score,
                "issues": dir_validation.issues,
            }

            # 逐个验证下载的股票数据
            for gap in gaps:
                symbol = gap.get("symbol") if isinstance(gap, dict) else None
                if not symbol:
                    continue

                validation_results["validated_count"] += 1

                # 查找对应的数据文件
                stock_files = list(stock_data_dir.glob(f"{symbol}_*.csv"))

                if not stock_files:
                    validation_results["failed_count"] += 1
                    validation_results["issues"].append(f"未找到 {symbol} 的数据文件")
                    continue

                # 验证最新的数据文件
                latest_file = max(stock_files, key=lambda f: f.stat().st_mtime)
                file_validation = self.data_validator.validate_stock_data_file(latest_file)

                if file_validation.is_valid:
                    validation_results["passed_count"] += 1
                    validation_results["validated_symbols"].append(symbol)  # 添加到已验证列表
                else:
                    validation_results["failed_count"] += 1
                    validation_results["issues"].extend(
                        [f"{symbol}: {issue}" for issue in file_validation.issues]
                    )

            # 生成验证摘要
            validation_results["summary"] = {
                "success_rate": validation_results["passed_count"]
                / max(validation_results["validated_count"], 1)
                * 100,
                "directory_quality": dir_validation.quality_score * 100,
                "total_issues": len(validation_results["issues"]),
            }

        except Exception as e:
            validation_results["validation_error"] = str(e)
            print(f"❌ 数据验证过程出错: {e}")

        return validation_results

    def _report_validation_results(self, results: dict[str, Any]) -> None:
        """报告验证结果

        Args:
            results: 验证结果字典
        """
        try:
            print("\n" + "=" * 50)
            print("📊 下载后数据验证报告")
            print("=" * 50)

            # 基本统计
            print("📈 验证统计:")
            print(f"  - 总缺口数: {results['total_gaps']}")
            print(f"  - 已验证: {results['validated_count']}")
            print(f"  - 验证通过: {results['passed_count']}")
            print(f"  - 验证失败: {results['failed_count']}")

            # 质量评分
            if "summary" in results:
                summary = results["summary"]
                print("\n📊 质量评分:")
                print(f"  - 成功率: {summary.get('success_rate', 0):.1f}%")
                print(f"  - 目录质量: {summary.get('directory_quality', 0):.1f}%")
                print(f"  - 问题总数: {summary.get('total_issues', 0)}")

            # 目录验证结果
            if "directory_validation" in results:
                dir_val = results["directory_validation"]
                status = "✅ 通过" if dir_val["is_valid"] else "❌ 失败"
                print(f"\n📁 目录验证: {status} (质量评分: {dir_val['quality_score'] * 100:.1f}%)")

            # 问题列表
            if results.get("issues"):
                print("\n⚠️ 发现的问题:")
                for i, issue in enumerate(results["issues"][:10], 1):  # 只显示前10个问题
                    print(f"  {i}. {issue}")
                if len(results["issues"]) > 10:
                    print(f"  ... 还有 {len(results['issues']) - 10} 个问题")
            else:
                print("\n✅ 未发现数据质量问题")

            # 记录审计日志
            audit_data = {
                "success_rate": results.get("summary", {}).get("success_rate", 0),
                "total_issues": len(results.get("issues", [])),
                "total_gaps": results.get("total_gaps", 0),
                "validated_count": results.get("validated_count", 0),
                "passed_count": results.get("passed_count", 0),
                "failed_count": results.get("failed_count", 0),
            }

            # 添加问题摘要（只记录消息，不记录对象）
            if results.get("issues"):
                audit_data["issue_messages"] = results["issues"][:10]  # 只记录前10个问题消息

            audit_logger.log(
                stage="post_download_validation", event="validation_completed", data=audit_data
            )

            # 更新Catalog元数据 - 在验证完成后回写
            self._update_catalog_after_validation(results)

            print("=" * 50)

        except Exception as e:
            print(f"❌ 报告验证结果失败: {e}")

    def _update_catalog_after_validation(self, validation_results: dict[str, Any]) -> None:
        """在数据验证完成后更新Catalog元数据

        Args:
            validation_results: 验证结果字典
        """
        try:
            if not hasattr(self, "catalog_service") or not self.catalog_service:
                print("⚠️ Catalog服务未初始化，跳过元数据更新")
                return

            # 获取已验证通过的股票列表
            validated_symbols = validation_results.get("validated_symbols", [])
            if not validated_symbols:
                print("ℹ️ 没有需要更新Catalog的股票数据")
                return

            print(f"\n🔄 开始更新Catalog元数据，共{len(validated_symbols)}个股票...")

            updated_count = 0
            failed_count = 0

            for symbol in validated_symbols:
                try:
                    # 构建股票数据文件路径
                    stock_data_dir = self.path_manager.get_data_dir("stock_daily")
                    stock_file_path = stock_data_dir / f"{symbol}.csv"

                    if stock_file_path.exists():
                        # 更新Catalog条目
                        self.catalog_service.update_entry_after_download(
                            symbol=symbol, data_type="stock_daily", file_path=str(stock_file_path)
                        )
                        updated_count += 1
                    else:
                        print(f"⚠️ 股票数据文件不存在: {stock_file_path}")
                        failed_count += 1

                except Exception as e:
                    print(f"❌ 更新{symbol}的Catalog元数据失败: {e}")
                    failed_count += 1

            print(f"✅ Catalog元数据更新完成: 成功{updated_count}个，失败{failed_count}个")

            # 记录审计日志
            audit_logger.log(
                stage="catalog_metadata_update",
                event="post_download_catalog_update",
                data={
                    "updated_count": updated_count,
                    "failed_count": failed_count,
                    "total_symbols": len(validated_symbols),
                },
            )

            # 通知数据已更新
            self.data_update_notifier.notify_data_updated(
                data_type="stock", symbols=validated_symbols
            )

        except Exception as e:
            print(f"❌ Catalog元数据更新过程失败: {e}")
            audit_logger.log(
                stage="catalog_metadata_update",
                event="catalog_update_error",
                data={"error": str(e)},
            )

    @error_handler
    def analyze_index_data_gaps(
        self, symbols: list[str] | None = None, use_full_market: bool = True
    ) -> dict:
        """分析指数数据缺口

        Args:
            symbols: 指定指数代码列表，如果为None则获取全部指数
            use_full_market: 是否使用全量指数（当前总是True）

        Returns:
            Dict: 缺口分析结果
        """
        try:
            # 获取指数清单
            if symbols is None:
                from cache.index.index_list_cache import IndexListCache

                index_cache = IndexListCache()
                cached_data = index_cache.get_cached_index_list()

                if cached_data and isinstance(cached_data, dict) and "data" in cached_data:
                    # 安全地访问cached_data["data"]
                    data_list = cached_data["data"]
                    if isinstance(data_list, list):
                        symbols = [
                            item["code"]
                            for item in data_list
                            if isinstance(item, dict) and "code" in item
                        ]
                    else:
                        symbols = []
                    print(f"📊 从缓存获取到 {len(symbols)} 个指数代码")
                else:
                    print("⚠️ 无法获取指数清单，使用空列表")
                    symbols = []

            if not symbols:
                return {
                    "total_gaps": 0,
                    "gaps": [],
                    "estimated_time": 0,
                    "estimated_volume": "0 MB",
                    "message": "无指数数据需要分析",
                }

            # 调用缺口分析服务
            from core.audit import generate_trace_id

            trace_id = generate_trace_id()
            gaps_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.INDEX_DAILY, trace_id=trace_id
            )

            # 计算统计信息
            total_gaps = len(gaps_result.get("gaps", []))
            estimated_time = total_gaps * 0.3  # 每个指数约0.3分钟
            estimated_volume = total_gaps * 1.5  # 每个指数约1.5MB

            return {
                "total_gaps": total_gaps,
                "gaps": gaps_result.get("gaps", []),
                "estimated_time": estimated_time,
                "estimated_volume": f"{estimated_volume:.1f} MB",
                "symbols_count": len(symbols),
                "message": f"发现 {total_gaps} 个指数数据缺口",
            }

        except Exception as e:
            print(f"❌ 指数数据缺口分析失败: {e}")
            audit_logger.log(
                stage="index_gap_analysis", event="analysis_failed", data={"error": str(e)}
            )
            return {
                "total_gaps": 0,
                "gaps": [],
                "estimated_time": 0,
                "estimated_volume": "0 MB",
                "error": str(e),
            }

    @error_handler
    def trigger_index_gap_based_download(self, gaps: list[dict]) -> bool:
        """执行基于缺口的指数数据下载

        Args:
            gaps: 缺口列表，每个缺口包含symbol和date_range信息

        Returns:
            bool: 是否成功
        """
        try:
            if not gaps:
                print("✅ 无指数数据缺口，跳过下载")
                return True

            print(f"🚀 开始基于缺口的指数数据下载，共 {len(gaps)} 个缺口")

            # 记录审计日志
            audit_logger.log(
                stage="index_gap_download",
                event="download_started",
                data={
                    "gaps_count": len(gaps),
                    "gaps_sample": gaps[:5],  # 记录前5个样本
                },
            )

            success_count = 0
            failed_count = 0

            # 逐个处理缺口
            for gap in gaps:
                try:
                    symbol = gap.get("symbol") if isinstance(gap, dict) else None
                    date_range = gap.get("date_range", {}) if isinstance(gap, dict) else {}
                    start_date = date_range.get("start") if isinstance(date_range, dict) else None
                    end_date = date_range.get("end") if isinstance(date_range, dict) else None

                    if not all([symbol, start_date, end_date]):
                        print(f"⚠️ 缺口信息不完整: {gap}")
                        failed_count += 1
                        continue

                    # 获取指数数据
                    index_data = self._get_dsm().get_index_data(
                        symbol=symbol, start_date=start_date, end_date=end_date
                    )

                    # 验证并保存指数数据
                    if self._validate_and_save_index_data(symbol, index_data, start_date, end_date):
                        success_count += 1
                        print(f"✅ 成功处理指数 {symbol} 数据缺口")
                    else:
                        failed_count += 1
                        print(f"❌ 指数 {symbol} 数据验证或保存失败")

                except Exception as gap_error:
                    failed_count += 1
                    print(f"❌ 处理指数缺口失败 {gap}: {gap_error}")
                    continue

            # 记录完成审计日志
            audit_logger.log(
                stage="index_gap_download",
                event="download_completed",
                data={
                    "success_count": success_count,
                    "failed_count": failed_count,
                    "total_gaps": len(gaps),
                },
            )

            if success_count > 0:
                print(f"✅ 指数数据下载完成: 成功 {success_count}/{len(gaps)} 个缺口")
                # 通知数据已更新
                updated_symbols = [
                    gap.get("symbol") for gap in gaps if isinstance(gap, dict) and gap.get("symbol")
                ]
                self.data_update_notifier.notify_data_updated(
                    data_type="index", symbols=updated_symbols
                )
                return True
            else:
                print("❌ 未能成功处理任何指数数据缺口")
                return False

        except Exception as e:
            print(f"❌ 指数数据下载失败: {e}")
            audit_logger.log(
                stage="index_gap_download", event="download_failed", data={"error": str(e)}
            )
            return False

    def cleanup(self):
        """清理资源"""
        if self.task_manager:
            self.task_manager.stop()
            self.task_manager = None

    # ========== IDataDownloadService 接口实现 ==========

    def trigger_unified_download_interface(
        self,
        symbols: list[str] | None = None,
        mode: DownloadMode = DownloadMode.EXECUTE,
        data_types: list[DataTypeEnum] | None = None,
        dry_run: bool = False,
        **kwargs,
    ) -> bool | dict:
        """IDataDownloadService接口实现：统一触发数据下载

        Args:
            symbols: 股票代码列表
            mode: 下载模式
            data_types: 数据类型列表
            dry_run: 是否为dry-run模式
            **kwargs: 其他参数

        Returns:
            下载结果或分析结果
        """
        # 转换参数
        use_full_market = kwargs.get("use_full_market", mode == DownloadMode.FULL)

        # 处理数据类型
        if data_types:
            data_type = data_types[0]  # 保持为DataTypeEnum类型
        else:
            data_type = DataTypeEnum.STOCK  # 默认股票数据

        return self._trigger_unified_download_impl(
            symbols=symbols,
            dry_run=dry_run,
            use_full_market=use_full_market,
            data_type=data_type.value.lower(),  # 转换为字符串
        )

    def dry_run_analysis_interface(
        self,
        symbols: list[str] | None = None,
        data_types: list[DataTypeEnum] | None = None,
        **kwargs,
    ) -> dict:
        """IDataDownloadService接口实现：Dry-run分析

        Args:
            symbols: 股票代码列表
            data_types: 数据类型列表
            **kwargs: 其他参数

        Returns:
            分析结果字典
        """
        # 处理数据类型
        if data_types:
            data_type = data_types[0]  # 保持为DataTypeEnum类型
        else:
            data_type = DataTypeEnum.STOCK  # 默认股票数据

        use_full_market = kwargs.get("use_full_market", True)

        return self.dry_run_analysis(
            symbols=symbols, data_type=data_type, use_full_market=use_full_market
        )

    def download_specific_symbols_interface(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[DataTypeEnum] | None = None,
    ) -> bool:
        """IDataDownloadService接口实现：下载指定股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            data_types: 数据类型列表

        Returns:
            是否成功
        """
        return self.download_specific_stocks(
            symbols=symbols, start_date=start_date, end_date=end_date
        )

    def get_download_status_interface(self) -> dict:
        """IDataDownloadService接口实现：获取下载状态

        Returns:
            状态信息字典
        """
        # 获取任务状态
        task_status = self.get_task_status() if hasattr(self, "get_task_status") else {}

        return {
            "is_running": task_status.get("is_running", False),
            "progress": task_status.get("progress", 0),
            "current_task": task_status.get("current_task", ""),
            "total_tasks": task_status.get("total_tasks", 0),
            "completed_tasks": task_status.get("completed_tasks", 0),
            "error_count": task_status.get("error_count", 0),
            "last_update": task_status.get("last_update", ""),
        }

    def cancel_download_interface(self) -> bool:
        """IDataDownloadService接口实现：取消下载

        Returns:
            是否成功取消
        """
        # 如果有任务管理器，尝试取消任务
        if hasattr(self, "task_manager") and self.task_manager:
            try:
                self.task_manager.cancel_all_tasks()
                return True
            except Exception as e:
                print(f"取消下载任务失败: {e}")
                return False
        return True

    # ========== IDataDownloadService 抽象方法实现 ==========

    def trigger_unified_download(
        self,
        symbols: list[str] | None = None,
        data_type: DataTypeEnum = DataTypeEnum.STOCK,
        dry_run: bool = False,
        use_full_market: bool = True,
        trace_id: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """触发统一数据下载（IDataDownloadService接口实现）

        Args:
            symbols: 指定标的代码列表
            data_type: 数据类型
            dry_run: 是否为预演模式
            use_full_market: 是否使用全市场数据
            trace_id: 追踪ID
            **kwargs: 其他参数

        Returns:
            下载结果信息字典
        """
        # 调用现有的trigger_unified_download方法（第803行的实现）
        # 注意：这里需要处理参数类型转换
        data_type_str = (
            data_type.value.lower()
            if isinstance(data_type, DataTypeEnum)
            else str(data_type).lower()
        )

        try:
            # 调用重命名后的内部实现方法
            result = self._trigger_unified_download_impl(
                symbols=symbols,
                dry_run=dry_run,
                use_full_market=use_full_market,
                data_type=data_type_str,
            )

            # 直接返回原始结果，保持与测试期望一致
            return result
        except Exception as e:
            self.logger.error(f"触发统一下载失败: {e}")
            return False

    def get_download_progress(self, task_id: str | None = None) -> dict[str, Any]:
        """获取下载进度（IDataDownloadService接口实现）

        Args:
            task_id: 任务ID

        Returns:
            进度信息字典
        """
        try:
            # 调用现有的状态获取方法
            if hasattr(self, "get_task_status"):
                task_status = self.get_task_status()
                return {
                    "task_id": task_id or "current",
                    "is_running": task_status.get("is_running", False),
                    "progress": task_status.get("progress", 0),
                    "current_task": task_status.get("current_task", ""),
                    "total_tasks": task_status.get("total_tasks", 0),
                    "completed_tasks": task_status.get("completed_tasks", 0),
                    "error_count": task_status.get("error_count", 0),
                    "last_update": task_status.get("last_update", ""),
                }
            else:
                return {
                    "task_id": task_id or "current",
                    "is_running": False,
                    "progress": 0,
                    "message": "无活跃任务",
                }
        except Exception as e:
            return {"task_id": task_id, "error": str(e), "message": "获取进度失败"}

    def cancel_download(self, task_id: str | None = None) -> bool:
        """取消下载任务（IDataDownloadService接口实现）

        Args:
            task_id: 任务ID

        Returns:
            是否成功取消
        """
        try:
            # 如果有任务管理器，尝试取消任务
            if hasattr(self, "task_manager") and self.task_manager:
                if task_id:
                    # 取消特定任务
                    return self.task_manager.cancel_task(task_id)
                else:
                    # 取消所有任务
                    self.task_manager.cancel_all_tasks()
                    return True
            return True
        except Exception as e:
            self.logger.error(f"取消下载任务失败: {e}")
            return False

    def validate_symbols(
        self, symbols: list[str], data_type: DataTypeEnum = DataTypeEnum.STOCK
    ) -> dict[str, list[str]]:
        """验证标的代码有效性（IDataDownloadService接口实现）

        Args:
            symbols: 标的代码列表
            data_type: 数据类型

        Returns:
            验证结果字典，包含valid和invalid两个列表
        """
        try:
            valid_symbols = []
            invalid_symbols = []

            for symbol in symbols:
                # 简单的股票代码格式验证
                if data_type == DataTypeEnum.STOCK:
                    # 检查是否为6位数字或包含.SH/.SZ后缀
                    if (symbol.isdigit() and len(symbol) == 6) or (
                        symbol.endswith(".SH") or symbol.endswith(".SZ")
                    ):
                        valid_symbols.append(symbol)
                    else:
                        invalid_symbols.append(symbol)
                else:
                    # 其他数据类型暂时都认为有效
                    valid_symbols.append(symbol)

            return {"valid": valid_symbols, "invalid": invalid_symbols}
        except Exception as e:
            self.logger.error(f"验证标的代码失败: {e}")
            return {"valid": [], "invalid": symbols}

    def estimate_download_resources(
        self,
        symbols: list[str],
        data_type: DataTypeEnum = DataTypeEnum.STOCK,
        date_range: dict[str, str] | None = None,
    ) -> dict[str, int | float]:
        """估算下载资源需求（IDataDownloadService接口实现）

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            date_range: 日期范围

        Returns:
            资源估算字典
        """
        try:
            symbol_count = len(symbols)

            # 简单的资源估算
            if data_type == DataTypeEnum.STOCK:
                # 股票数据估算：每个股票每天约1KB数据
                days = 250  # 默认一年交易日
                if date_range:
                    # 这里可以根据日期范围计算实际天数
                    pass

                estimated_size_mb = symbol_count * days * 0.001  # MB
                estimated_time_minutes = symbol_count * 0.1  # 每个股票约6秒
            else:
                # 其他数据类型的默认估算
                estimated_size_mb = symbol_count * 0.1
                estimated_time_minutes = symbol_count * 0.05

            return {
                "symbols_count": symbol_count,
                "estimated_size_mb": round(estimated_size_mb, 2),
                "estimated_time_minutes": round(estimated_time_minutes, 2),
                "estimated_network_requests": symbol_count * 10,  # 估算API请求数
                "data_type": data_type.value,
            }
        except Exception as e:
            self.logger.error(f"估算下载资源失败: {e}")
            return {
                "symbols_count": len(symbols),
                "estimated_size_mb": 0,
                "estimated_time_minutes": 0,
                "estimated_network_requests": 0,
                "error": str(e),
            }


@error_handler
def trigger_unified_download_legacy(config_manager, task_manager: Any) -> bool:
    """向后兼容的统一触发函数

    Args:
        config_manager: 配置管理器
        task_manager: 任务管理器

    Returns:
        bool: 是否成功
    """
    downloader = UnifiedDataDownloader(config_manager)
    downloader.task_manager = task_manager
    # 使用新的基于缺口的下载逻辑
    result = downloader.trigger_unified_download()
    return result if isinstance(result, bool) else False


# 已废弃的legacy函数已删除
# 如需向后兼容，请使用 UnifiedDataDownloader 类的相应方法


# check_task_status_legacy 函数已删除
# 请直接使用 UnifiedDataDownloader().get_task_status()
