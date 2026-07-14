"""数据下载门面 (Facade层)

为用户提供最简单的接口,隐藏复杂性,向后兼容现有代码.
"""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock

from zinfra.logging import get_logger

from share.types import DataType
from zservices.data.core.download_types import DownloadResult, GapAnalysisResult, JsonDict
from zservices.data.unified_download_service import UnifiedDataDownloadService

_DOWNLOAD_SERVICE_LOCK = RLock()
_configured_download_service_provider: "Callable[[], UnifiedDataDownloadService] | None" = None


class DataDownloadFacade:
    """数据下载门面

    为用户提供最简单的接口,隐藏复杂性.
    向后兼容现有代码.

    使用示例:
        # 使用门面 (最简单)
        facade = DataDownloadFacade()

        # 下载股票数据
        result = facade.download_stock_data(use_full_market=True)

        # Dry-run模式
        result = facade.download_stock_data(dry_run=True)

        # 下载资金数据
        result = facade.download_fund_data()

    设计原则:
    - 简单易用的API
    - 向后兼容
    - 隐藏内部复杂性
    - 提供合理的默认配置
    """

    def __init__(
        self,
        enable_task_management: bool = True,
        enable_progress_tracking: bool = True,
        enable_breakpoint_resume: bool = False,
        enable_async: bool = False,
        service: UnifiedDataDownloadService | None = None,
    ):
        """初始化门面

        Args:
            enable_task_management: 启用任务管理 (默认True)
            enable_progress_tracking: 启用进度跟踪 (默认True)
            enable_breakpoint_resume: 启用断点续传 (默认False)
            enable_async: 启用异步下载 (默认False)
        """
        self.logger = get_logger(__name__)

        # 默认服务只能由组合根拥有；非默认扩展开关委托 factory 创建隔离实例。
        if service is not None:
            self.service = service
        elif (
            enable_task_management is True
            and enable_progress_tracking is True
            and enable_breakpoint_resume is False
            and enable_async is False
        ):
            self.service = get_unified_data_download_service()
        else:
            from zservices.data.unified_data_downloader_factory import (
                create_isolated_unified_data_download_service,
            )

            self.service = create_isolated_unified_data_download_service(
                enable_task_management=enable_task_management,
                enable_progress_tracking=enable_progress_tracking,
                enable_breakpoint_resume=enable_breakpoint_resume,
                enable_async=enable_async,
            )

        self.logger.info("DataDownloadFacade initialized")

    # ==================== 简化接口 (面向用户) ====================

    def download_stock_data(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """下载股票数据 (简化接口)

        向后兼容 UnifiedDataDownloader.analyze_data_gaps()

        Args:
            symbols: 股票代码列表,None则自动获取
            use_full_market: 是否使用全量市场数据
            dry_run: 是否仅分析不下载
            trace_id: 追踪ID

        Returns:
            dict: 下载结果
                {
                    "status": "completed" | "failed",
                    "data_type": "stock",
                    "total_symbols": 100,
                    "completed_symbols": 95,
                    "failed_symbols": ["000001.SH", ...],
                    "gaps": [...],
                    "duration_seconds": 123.45,
                }
        """
        self.logger.info("Download stock data: use_full_market=%s, dry_run=%s", use_full_market, dry_run)

        # 1. 分析缺口
        gaps = self.service.analyze_gaps(
            data_type=DataType.STOCK,
            symbols=symbols,
            use_full_market=use_full_market,
            trace_id=trace_id,
        )

        if dry_run:
            return self._format_dry_run_result(gaps)

        # 2. 下载数据
        result = self.service.download_data(
            data_type=DataType.STOCK,
            symbols=gaps.symbols,
        )

        return self._format_download_result(result, gaps)

    def download_fund_data(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """下载资金数据 (简化接口)

        Args:
            symbols: 股票代码列表
            dry_run: 是否仅分析不下载
            trace_id: 追踪ID

        Returns:
            dict: 下载结果
        """
        self.logger.info("Download fund data: dry_run=%s", dry_run)

        # 1. 分析缺口
        gaps = self.service.analyze_gaps(
            data_type=DataType.FUND_DATA,
            symbols=symbols,
            use_full_market=True,  # 资金数据总是使用全量
            trace_id=trace_id,
        )

        if dry_run:
            return self._format_dry_run_result(gaps)

        # 2. 下载数据
        result = self.service.download_data(
            data_type=DataType.FUND_DATA,
            symbols=gaps.symbols,
        )

        return self._format_download_result(result, gaps)

    def download_index_data(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """下载指数数据 (简化接口)

        Args:
            symbols: 指数代码列表
            dry_run: 是否仅分析不下载
            trace_id: 追踪ID

        Returns:
            dict: 下载结果
        """
        self.logger.info("Download index data: dry_run=%s", dry_run)

        # 1. 分析缺口
        gaps = self.service.analyze_gaps(
            data_type=DataType.INDEX_DAILY,
            symbols=symbols,
            use_full_market=False,
            trace_id=trace_id,
        )

        if dry_run:
            return self._format_dry_run_result(gaps)

        # 2. 下载数据
        result = self.service.download_data(
            data_type=DataType.INDEX_DAILY,
            symbols=gaps.symbols,
        )

        return self._format_download_result(result, gaps)

    def download_technical_data(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """下载技术指标数据 (简化接口)

        Args:
            symbols: 股票代码列表
            use_full_market: 是否使用全量市场数据
            dry_run: 是否仅分析不下载
            trace_id: 追踪ID

        Returns:
            dict: 下载结果
        """
        self.logger.info("Download technical data: use_full_market=%s, dry_run=%s", use_full_market, dry_run)

        # 1. 分析缺口
        gaps = self.service.analyze_gaps(
            data_type=DataType.STOCK_TECHNICAL,
            symbols=symbols,
            use_full_market=use_full_market,
            trace_id=trace_id,
        )

        if dry_run:
            return self._format_dry_run_result(gaps)

        # 2. 下载数据
        result = self.service.download_data(
            data_type=DataType.STOCK_TECHNICAL,
            symbols=gaps.symbols,
        )

        return self._format_download_result(result, gaps)

    # ==================== 向后兼容方法 ====================

    def analyze_data_gaps(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        **kwargs: str | None,
    ) -> JsonDict:
        """分析数据缺口 (向后兼容)

        向后兼容 UnifiedDataDownloader.analyze_data_gaps()

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            use_full_market: 是否使用全量市场数据
            **kwargs: 其他参数

        Returns:
            dict: 缺口分析结果
        """
        gaps = self.service.analyze_gaps(
            data_type=data_type,
            symbols=symbols,
            use_full_market=use_full_market,
            **kwargs
        )

        return self._format_gap_result(gaps)

    def dry_run_analysis(
        self,
        data_type: DataType,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        **kwargs: str | None,
    ) -> JsonDict:
        """Dry-run分析 (向后兼容)

        向后兼容 UnifiedDataDownloader.dry_run_analysis()

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            use_full_market: 是否使用全量市场数据
            **kwargs: 其他参数

        Returns:
            dict: Dry-run结果
        """
        gaps = self.service.analyze_gaps(
            data_type=data_type,
            symbols=symbols,
            use_full_market=use_full_market,
            **kwargs
        )

        return self._format_dry_run_result(gaps)

    # ==================== 结果格式化 ====================

    def _format_download_result(self, result: DownloadResult, gaps: GapAnalysisResult) -> JsonDict:
        """格式化下载结果

        Args:
            result: DownloadResult
            gaps: GapAnalysisResult

        Returns:
            dict: 格式化的结果
        """
        return {
            "status": result.status.value,
            "data_type": result.data_type,
            "total_symbols": result.total_symbols,
            "completed_symbols": result.completed_symbols,
            "failed_symbols": result.failed_symbols,
            "duration_seconds": result.duration_seconds,
            "error_message": result.error_message,
            # 附加缺口信息
            "gaps": [
                {
                    "symbol": gap.symbol,
                    "start_date": gap.start_date,
                    "end_date": gap.end_date,
                    "gap_days": gap.gap_days,
                }
                for gap in gaps.gaps
            ],
            "total_gaps": gaps.total_gaps,
            "estimated_time_minutes": gaps.estimated_time_minutes,
            "estimated_volume_mb": gaps.estimated_volume_mb,
        }

    def _format_dry_run_result(self, gaps: GapAnalysisResult) -> JsonDict:
        """格式化dry-run结果

        Args:
            gaps: GapAnalysisResult

        Returns:
            dict: 格式化的结果
        """
        return {
            "status": "dry_run",
            "data_type": gaps.data_type,
            "total_symbols": len(gaps.symbols),
            "gaps": [
                {
                    "symbol": gap.symbol,
                    "start_date": gap.start_date,
                    "end_date": gap.end_date,
                    "gap_days": gap.gap_days,
                }
                for gap in gaps.gaps
            ],
            "total_gaps": gaps.total_gaps,
            "estimated_time_minutes": gaps.estimated_time_minutes,
            "estimated_volume_mb": gaps.estimated_volume_mb,
            "diagnosis": gaps.diagnosis,
        }

    def _format_gap_result(self, gaps: GapAnalysisResult) -> JsonDict:
        """格式化缺口分析结果

        Args:
            gaps: GapAnalysisResult

        Returns:
            dict: 格式化的结果
        """
        return {
            "data_type": gaps.data_type,
            "total_symbols": len(gaps.symbols),
            "gaps": [
                {
                    "symbol": gap.symbol,
                    "start_date": gap.start_date,
                    "end_date": gap.end_date,
                    "gap_days": gap.gap_days,
                    "metadata": gap.metadata,
                }
                for gap in gaps.gaps
            ],
            "total_gaps": gaps.total_gaps,
            "estimated_time_minutes": gaps.estimated_time_minutes,
            "estimated_volume_mb": gaps.estimated_volume_mb,
            "diagnosis": gaps.diagnosis,
            "trace_id": gaps.trace_id,
        }

    # ==================== 访问底层服务 ====================

    def get_service(self) -> UnifiedDataDownloadService:
        """获取底层服务实例

        高级用户可以直接访问底层服务以使用扩展功能.

        Returns:
            UnifiedDataDownloadService: 底层服务
        """
        return self.service


def configure_unified_data_download_service(
    provider: Callable[[], UnifiedDataDownloadService],
) -> None:
    """由组合根配置默认 UnifiedDataDownloadService provider。"""
    global _configured_download_service_provider

    with _DOWNLOAD_SERVICE_LOCK:
        _configured_download_service_provider = provider


def clear_configured_unified_data_download_service_for_tests() -> None:
    """仅供测试隔离下载 facade 的组合根 provider。"""
    global _configured_download_service_provider

    with _DOWNLOAD_SERVICE_LOCK:
        _configured_download_service_provider = None


def get_unified_data_download_service() -> UnifiedDataDownloadService:
    """返回组合根拥有的默认下载服务，不在门面内构造或缓存。"""
    with _DOWNLOAD_SERVICE_LOCK:
        provider = _configured_download_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "UnifiedDataDownloadService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )
