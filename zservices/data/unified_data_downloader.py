#!/usr/bin/env python3
"""
⚠️ DEPRECATED - 此模块已废弃，将在调用方迁移完成后移除（目标：2026-06-30）

请迁移到新的分层架构:
- 简单使用: from zservices.data.download_facade import DataDownloadFacade
- 高级使用: from zservices.data.unified_download_service import UnifiedDataDownloadService

迁移示例:
    # 旧代码
    downloader = UnifiedDataDownloader()
    result = downloader.analyze_data_gaps(use_full_market=True)

    # 新代码
    from zservices.data.download_facade import DataDownloadFacade
    facade = DataDownloadFacade()
    result = facade.download_stock_data(use_full_market=True)

查看 DOWNLOADER_REFACTORING_PLAN.md 获取完整迁移指南.

---

统一数据下载服务 (LEGACY)
统一的数据下载和管理服务，支持股票、资金等多种数据类型的下载。主要功能：
- 多数据类型支持：股票数据、资金数据等
- 批量数据获取：调用数据API(Tushare/Akshare/Baostock)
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
from pathlib import Path
from typing import TYPE_CHECKING

# 注意：此 legacy 模块仍有消费者，禁止直接删除；迁移完成后再移除。
#
# 为避免在 import 阶段产生副作用（例如触发 warning / 修改 sys.path），这里仅做最小化的
# “确保可导入”，并把弃用告警延迟到实例初始化阶段（第一次真正使用时）。
import warnings

# 确保项目根目录在 sys.path 中
_project_root = str(Path(__file__).resolve().parents[2])
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


def _emit_deprecation_warning() -> None:
    warnings.warn(
        "UnifiedDataDownloader is deprecated and will be removed after callers are migrated. "
        "Please migrate to DataDownloadFacade or UnifiedDataDownloadService. "
        "See DOWNLOADER_REFACTORING_PLAN.md for migration guide.",
        DeprecationWarning,
        stacklevel=3,
    )

from config.path_manager import get_path_manager
from share.types import DataType as GapDataType
from trad_data.stock_pool_manager import StockPoolManager
from zcore.interfaces.i_data_download_service import (
    IDataDownloadService,
)
from zinfra.base.audit import audit_logger
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.persistence.catalog_service import CatalogService
from zinfra.persistence.data_validation_framework import DataValidationFramework

# from zservices.governance.service_orchestrator import ServiceOrchestrator  # 延迟导入避免循环依赖
from zinfra.persistence.unified_data_manager import get_unified_data_manager
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
from zservices.data.gap_analysis_service import GapAnalysisService
from zservices.data.unified_downloader.gap_download_mixin import GapDownloadMixin
from zservices.data.unified_downloader.validation import DataValidator
from zservices.utils.data_status_checker import DataStatusChecker

if TYPE_CHECKING:
    pass

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager

class UnifiedDataDownloader(UnifiedBaseManager, IDataDownloadService, GapDownloadMixin):
    """统一数据下载服务

    支持多种数据类型的统一下载管理：
    - stock: 股票数据
    - fund: 资金数据
    - 未来可扩展：news(新闻)、policy(政策)、financial(财报)

    继承BaseManager以统一配置管理和初始化模式
    """

    def _initialize(self, **kwargs) -> None:
        """股票数据下载服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        _emit_deprecation_warning()
        # 延迟导入避免循环依赖
        self.service_orchestrator = None

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "/app/data")

        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)
        self.gap_analysis_service = GapAnalysisService()
        # ✅ 初始化并启动缺口分析服务
        try:
            if not self.gap_analysis_service.is_initialized:
                self.gap_analysis_service.initialize()
            if not self.gap_analysis_service.is_started:
                self.gap_analysis_service.start()
        except Exception as e:
            self.logger.warning(f"启动缺口分析服务失败: {e}，将在首次使用时重试")

        # 初始化核心组件 - 延迟初始化以避免循环依赖
        self.dsm = None  # 延迟初始化
        self.spm = StockPoolManager(self.config_manager)
        self.data_loader = get_unified_data_manager_factory().get_instance().get_loader()

        # 初始化数据验证框架
        self.data_validator = DataValidationFramework()

        # 初始化统一数据验证器(需传入 config_manager)
        self.unified_validator = DataValidator(self.config_manager)

        # 初始化路径管理器
        self.path_manager = get_path_manager()

        # 初始化Catalog服务
        self.catalog_service = CatalogService()

        # 双向注入，避免初始化问题
        # self.dsm延迟初始化，在_get_dsm()方法中处理
        self.spm.set_data_loader(self.data_loader)

        # 任务管理器
        self.task_manager = None

        # 错误处理配置
        self.fail_fast = self.get_config_value("downloader.fail_fast", True)  # 部分股票失败时是否立即停止
        # 资金数据配置
        self.fund_data_types = self.get_config_value(
            "fund_data.fund_data_types", [
                "margin", "block_trade", "moneyflow", "hsgt_flow",
                "dragon_tiger_list", "enhanced_money_flow", "institutional_flow"
            ]
        )

        # 资金数据存储目录
        data_dir = self.get_config_value("data_dir", "/app/data")
        self.fund_data_dir = Path(data_dir) / "trad_data" / "unified" / "raw" / "fund"
        self.fund_data_dir.mkdir(parents=True, exist_ok=True)

    def _get_dsm(self):
        """延迟初始化数据管理器以避免循环依赖
        """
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
        self, symbols: list[str] = None, use_full_market: bool = True, data_type: str = "stock"
    ) -> dict:
        """分析数据缺口，返回需要下载的股票和日期范围

        Args:
            symbols: 股票代码列表，如果为None则根据use_full_market参数决定使用范围
            use_full_market: 是否使用全量市场数据：
                True时获取所有A股(3000+只)
                False时使用基础股票池(仅用于选股筛选)
            data_type: 数据类型："stock"为股票数据，"fund"为资金数据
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

            # 对于指数数据，从缓存获取指数清单
            elif data_type == "index":
                if symbols is None:
                    from cache.index.index_list_cache import IndexListCache
                    index_cache = IndexListCache()
                    cached_data = index_cache.get_cached_index_list()
                    if cached_data and "data" in cached_data:
                        symbols = [item["code"] for item in cached_data["data"] if "code" in item]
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
            from zinfra.base.audit import generate_trace_id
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
                    symbols=symbols, data_type=GapDataType.STOCK, trace_id=trace_id
                )

            gaps = gap_result.gaps

            # 估算下载时间和数据量(改为使用集中估算结果)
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
            return {
                "gaps": [],
                "total_symbols": len(symbols) if symbols else 0,
                "total_gaps": 0,
                "estimated_time": 0,
                "estimated_volume": 0,
                "diagnosis": {"status": "error", "message": str(e), "suggestions": []},
                "trace_id": trace_id if "trace_id" in locals() else None,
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
            diagnosis["message"] += ". 本地股票基本信息文件不存在"
            diagnosis["suggestions"].extend(
                [
                    "1. 首先下载股票基本信息: 在数据管理页面选择'批量更新'→'股票基本信息'",
                    "2. 或者使用在线数据: 检查网络连接，确保可以访问Tushare/AKShare等数据源",
                    "3. 检查DataLoader配置: 确认数据配置正确",
                ]
            )
        else:
            diagnosis["message"] += ". 本地文件存在但可能格式不正确或为空"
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
        self, symbols: list[str] = None, use_full_market: bool = True, data_type: str = "stock"
    ) -> dict:
        """Dry-run模式: 分析将要执行的操作但不实际执行

        Args:
            symbols: 指定股票代码列表，如果为None则根据use_full_market参数决定范围
            use_full_market: 是否使用全量市场数据
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据

        Returns:
            包含分析结果的字典
        """
        try:
            # 分析数据缺口
            gap_analysis = self.analyze_data_gaps(symbols=symbols, use_full_market=use_full_market, data_type=data_type)

            # 获取股票池信息
            if data_type == "fund":
                # 资金数据使用全量市场数据
                all_stocks = self.spm.get_all_stocks_full()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "资金数据"
            elif data_type == "index":
                # 指数数据从缓存获取指数清单
                from cache.index.index_list_cache import IndexListCache
                index_cache = IndexListCache()
                cached_data = index_cache.get_cached_index_list()
                stock_count = len(cached_data.get("data", [])) if cached_data else 0
                data_type_desc = "指数数据"
            else:
                all_stocks = self.spm.get_stock_pool()
                stock_count = len(all_stocks) if not all_stocks.empty else 0
                data_type_desc = "股票数据"

            # 格式化估算时间和数据量
            estimated_minutes = gap_analysis["estimated_time"]
            estimated_mb = gap_analysis["estimated_volume"]
            time_str = f"约{estimated_minutes:.1f} 分钟" if estimated_minutes > 0 else "无需下载"
            volume_str = (
                f"约{estimated_mb / 1024:.1f} GB"
                if estimated_mb > 1024
                else f"约{estimated_mb} MB" if estimated_mb > 0 else "0 MB"
            )

            result = {
                "gap_analysis": gap_analysis,
                "stock_count": stock_count,
                "estimated_time": time_str,
                "data_volume": volume_str,
                "action": "incremental" if gap_analysis["total_gaps"] > 0 else "noop",
                "message": (
                    f"发现 {gap_analysis['total_gaps']} 个{data_type_desc}缺口"
                    if gap_analysis["total_gaps"] > 0
                    else f"{data_type_desc}完整，无需更新"
                ),
            }
            return result
        except Exception as e:
            return {"error": str(e), "message": f"Dry-run分析失败: {e}"}

    def _estimate_download_time_from_gaps(self, gaps) -> float:
        """基于缺口数据估算下载时间(分钟)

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
                # 字典格式(向后兼容)
                date_range = gap.get("date_range", {})
                start_date = date_range.get("start")
                end_date = date_range.get("end")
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
        """基于缺口数据估算数据量(MB)

        Args:
            gaps: 缺口列表，可以是GapInfo对象列表或字典列表
            data_type: 数据类型，"stock"为股票数据，"fund"为资金数据
        根据数据类型和历史经验优化估算：
        - 股票数据: 每个交易日约50KB(价格、成交量等基础数据)
        - 资金数据: 每个交易日约200KB(融资融券、大宗交易、资金流向等多维数据)
        """
        total_mb = 0

        # 根据数据类型设置每日数据量估算
        if data_type == "fund":
            kb_per_day = 200  # 资金数据: 融资融券、大宗交易、资金流向等
        else:
            kb_per_day = 50  # 股票数据: 价格、成交量等基础数据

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
                # 字典格式(向后兼容)
                date_range = gap.get("date_range", {})
                start_date = date_range.get("start")
                end_date = date_range.get("end")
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
        print(f"错误处理模式设置: {'快速失败' if fail_fast else '容错继续'}")

    def _handle_download_error(self, symbol: str, error: Exception) -> bool:
        """处理下载错误

        Args:
            symbol: 出错的股票代码
            error: 错误信息

        Returns:
            bool: 是否应该继续处理其他股票
        """
        error_msg = f"股票 {symbol} 下载失败: {error}"
        print(f"{error_msg}")

        # 提供详细的错误分析和调试建议
        error_str = str(error)
        if "缺口数据不完整" in error_str:
            print("   📋 错误分析: 缺口数据格式问题")
            print("   🔍 调试建议: 检查数据文件是否存在且格式正确")
            print(f"   📁 数据路径: {self.cm.get_config().get('data_dir', '/app/data')}/stocks/{symbol}.csv")
            if "date_range={}" in error_str:
                print("   ⚠️  具体问题: 日期范围为空，可能是数据文件缺少date列或文件为空")
        elif "date_range" in error_str:
            print("   📋 错误分析: 日期范围参数问题")
            print("   🔍 调试建议: 检查缺口分析逻辑和数据覆盖状态")
        else:
            print(f"   📋 错误类型: {type(error).__name__}")
            print("   🔍 调试建议: 检查网络连接、数据配置或文件权限")

        # 记录审计日志
        audit_logger.log(
            stage="stock_data_download",
            action="download_error",
            data={
                "symbol": symbol,
                "error": str(error),
                "error_type": type(error).__name__,
                "fail_fast_mode": self.fail_fast,
            },
        )

        if self.fail_fast:
            print("⚠️ 快速失败模式: 停止处理其他股票，请先解决此问题")
            print("   💡 提示: 可在配置中设置fail_fast=false以启用容错模式")
            return False
        else:
            print("⚠️ 容错模式: 继续处理其他股票")
            return True
