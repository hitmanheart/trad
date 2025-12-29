"""数据下载核心层

提供最基础的数据下载功能:
- 缺口分析
- 数据下载
- 数据验证
- 错误处理

不包含任务管理、断点续传等高级功能.
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.types import DataType
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.base.unified_base_manager import UnifiedManager
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zinfra.persistence.unified_data_manager import get_unified_data_manager
from zservices.data.core.download_types import (
    DownloadResult,
    DownloadStatus,
    GapAnalysisError,
    GapAnalysisResult,
    GapInfo,
    ValidationReport,
)
from zservices.data.gap_analysis_service import GapAnalysisService

# 新架构组件
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler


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

    def _initialize_impl(self, **kwargs) -> None:
        """初始化核心下载器"""
        # logger 由基类 UnifiedManager 提供，不需要重新赋值

        # 添加 config_manager 属性（指向 _config）
        self.config_manager = self._config

        # 核心组件
        self.gap_analysis_service = GapAnalysisService()
        self.stock_pool_manager = StockPoolManager(self.config_manager)
        self.data_manager = get_unified_data_manager()
        self.validation_framework = DataValidationFramework()

        # 新架构组件
        self.metadata_manager = MetadataManager(metadata_root="trad_data/unified/metadata")
        self.tushare_handler = TushareDownloadHandler()

        # 数据存储根目录
        self.data_root = Path("trad_data/unified/raw")
        self.data_root.mkdir(parents=True, exist_ok=True)

        # 错误处理配置
        self.fail_fast = self.get_config_value("downloader.fail_fast", True)

        self.logger.info("UnifiedDataDownloadCore initialized")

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

        except Exception as e:
            self.logger.error(f"Gap analysis failed: {e}")
            raise GapAnalysisError(f"缺口分析失败: {e}") from e

    # ==================== 数据下载 ====================

    def download_data(
        self,
        data_type: DataType,
        symbols: list[str],
        date_range: tuple[datetime, datetime] | None = None,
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
                try:
                    self._download_single_symbol(
                        data_type, symbol, date_range, **kwargs
                    )
                    completed.append(symbol)

                    if (i + 1) % 10 == 0:
                        self.logger.info(
                            f"Progress: {i + 1}/{len(symbols)} "
                            f"({(i + 1) / len(symbols) * 100:.1f}%)"
                        )

                except Exception as e:
                    self.logger.error(f"Failed to download {symbol}: {e}")
                    failed.append(symbol)

                    if self.fail_fast:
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

        except Exception as e:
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

    def _download_single_symbol(
        self,
        data_type: DataType,
        symbol: str,
        date_range: tuple[datetime, datetime] | None,
        **kwargs
    ):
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
            start_date = date_range[0].strftime("%Y%m%d") if date_range else None
            end_date = date_range[1].strftime("%Y%m%d") if date_range else None
            trade_date = kwargs.get("trade_date")

            # 2. 调用 TushareDownloadHandler 下载数据
            df = self.tushare_handler.download(
                data_type=data_type,
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                trade_date=trade_date
            )

            # 3. 处理下载结果
            if df is None or df.empty:
                # 无数据：记录元数据（downloaded=true, record_count=0）
                # ===== 临时调试日志 START =====
                self.logger.info(
                    f"⚠️ [DOWNLOAD-SINGLE] 无数据: {data_type.value}/{symbol} "
                    f"(业务层面无数据，非下载失败)"
                )
                # ===== 临时调试日志 END =====
                self._update_metadata_no_data(data_type, symbol, start_date, end_date)
                return

            # 4. 保存数据到文件
            file_path = self._save_data(data_type, symbol, df, trade_date)

            # 5. 更新元数据
            self._update_metadata_with_data(
                data_type, symbol, df, file_path, start_date, end_date
            )

            # ===== 临时调试日志 START =====
            self.logger.info(
                f"✅ [DOWNLOAD-SINGLE] 下载成功: {data_type.value}/{symbol} - "
                f"{len(df)} records, saved to {file_path}"
            )
            # ===== 临时调试日志 END =====

        except Exception as e:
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
        df,
        trade_date: str | None
    ) -> str:
        """保存数据到文件

        Args:
            data_type: 数据类型
            symbol: 标的代码或日期
            df: DataFrame
            trade_date: 交易日期（用于date-based数据）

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

        if storage_mode == "symbol_based":
            # Symbol-based: stock/daily/{symbol}_daily.csv
            subdir = self._get_subdir(data_type)
            file_name = f"{symbol}_{self._get_file_suffix(data_type)}.csv"
            rel_path = f"{subdir}/{file_name}"

        elif storage_mode == "date_based":
            # Date-based: fund/flow/{trade_date}_flow.csv
            subdir = self._get_subdir(data_type)
            file_name = f"{trade_date}_{self._get_file_suffix(data_type)}.csv"
            rel_path = f"{subdir}/{file_name}"

        elif storage_mode == "global_versioned":
            # Global Versioned: stock/basic/stock_basic_{version}.csv
            subdir = self._get_subdir(data_type)
            version = datetime.now().strftime("%Y%m%d")
            file_name = f"stock_basic_{version}.csv"
            rel_path = f"{subdir}/{file_name}"

        else:  # event_based
            # Event-based: fund/institutional/{symbol}_holdertrade.csv
            subdir = self._get_subdir(data_type)
            file_name = f"{symbol}_{self._get_file_suffix(data_type)}.csv"
            rel_path = f"{subdir}/{file_name}"

        # 保存文件
        full_path = self.data_root / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(full_path, index=False, encoding="utf-8")

        # ===== 临时调试日志 START =====
        file_size_kb = full_path.stat().st_size / 1024
        self.logger.debug(
            f"✅ [FILE-SAVE] 文件保存成功: {rel_path}, "
            f"size={file_size_kb:.2f}KB, storage_mode={storage_mode}"
        )
        # ===== 临时调试日志 END =====

        return rel_path

    def _update_metadata_no_data(
        self,
        data_type: DataType,
        symbol: str,
        start_date: str | None,
        end_date: str | None
    ):
        """更新元数据（无数据场景）"""
        self.metadata_manager.update_metadata(
            data_type=data_type,
            key=symbol,
            file_path=None,
            start_date=start_date,
            end_date=end_date,
            record_count=0,
            file_size_kb=0,
            downloaded=True
        )
        self.metadata_manager.save(data_type)

    def _update_metadata_with_data(
        self,
        data_type: DataType,
        symbol: str,
        df,
        file_path: str,
        start_date: str | None,
        end_date: str | None
    ):
        """更新元数据（有数据场景）"""
        import pandas as pd

        # 计算文件大小
        full_path = self.data_root / file_path
        file_size_kb = full_path.stat().st_size / 1024 if full_path.exists() else 0

        # 从 DataFrame 获取实际日期范围（转换为 YYYYMMDD 格式字符串）
        if "trade_date" in df.columns:
            min_date = pd.to_datetime(df["trade_date"].min())
            max_date = pd.to_datetime(df["trade_date"].max())
            actual_start = min_date.strftime("%Y%m%d")
            actual_end = max_date.strftime("%Y%m%d")
        elif "date" in df.columns:
            min_date = pd.to_datetime(df["date"].min())
            max_date = pd.to_datetime(df["date"].max())
            actual_start = min_date.strftime("%Y%m%d")
            actual_end = max_date.strftime("%Y%m%d")
        else:
            actual_start = start_date
            actual_end = end_date

        self.metadata_manager.update_metadata(
            data_type=data_type,
            key=symbol,
            file_path=file_path,
            start_date=actual_start,
            end_date=actual_end,
            record_count=len(df),
            file_size_kb=round(file_size_kb, 2),
            downloaded=True
        )
        self.metadata_manager.save(data_type)

    def _get_subdir(self, data_type: DataType) -> str:
        """获取子目录名称"""
        mapping = {
            DataType.STOCK: "stock/daily",
            DataType.INDEX_DAILY: "index/daily",
            DataType.FUND_DATA: "fund/flow",
            DataType.ENHANCED_MONEY_FLOW: "fund/moneyflow",  # 个股资金流（统一到 SSOT 枚举名）
            DataType.STOCK_TECHNICAL: "stock/technical",
            DataType.DRAGON_TIGER_LIST: "dragon_tiger",  # 修复：实际存储在顶级目录
            DataType.INSTITUTIONAL_FLOW: "fund/institutional_flow",  # 修复：实际目录名
            DataType.STOCK_FUNDAMENTAL: "stock/fundamental",
            DataType.STOCK_BASIC: "stock/basic",
            DataType.SHARE_CAPITAL: "stock/share_capital",
            DataType.MACRO: "macro",  # 新增：宏观数据目录
        }
        return mapping.get(data_type, "unknown")

    def _get_file_suffix(self, data_type: DataType) -> str:
        """获取文件后缀名称"""
        mapping = {
            DataType.STOCK: "daily",
            DataType.INDEX_DAILY: "daily",
            DataType.FUND_DATA: "flow",
            DataType.ENHANCED_MONEY_FLOW: "moneyflow",  # 个股资金流文件后缀（统一到 SSOT 枚举名）
            DataType.STOCK_TECHNICAL: "technical",
            DataType.DRAGON_TIGER_LIST: "dragon_tiger",
            DataType.INSTITUTIONAL_FLOW: "institutional_flow",  # 修复：实际文件后缀
            DataType.STOCK_FUNDAMENTAL: "fundamental",
            DataType.STOCK_BASIC: "basic",
            DataType.SHARE_CAPITAL: "share_capital",
            DataType.MACRO: "macro",  # 新增：宏观数据文件后缀
        }
        return mapping.get(data_type, "data")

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
            framework_report = self.validation_framework.validate_stock_data_directory(data_dir)

            validation_errors: list[dict[str, Any]] = []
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

        except Exception as e:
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

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值或默认值
        """
        return self._config.get(key, default)
