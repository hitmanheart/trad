#!/usr/bin/env python3
"""
股票数据处理器

整合现有的UnifiedDataDownloader功能，提供股票数据的下载、验证、缺口分析。
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from core.data.data_validation_framework import DataValidationFramework, ValidationLevel
from services.gap_analysis_service import GapAnalysisService, GateDecision
from services.unified_data_download_service import DataCoverageStatus
from services.unified_data_downloader import UnifiedDataDownloader
from trad_data.data_type_definitions import DataType as GapDataType


class StockDataHandler:
    """股票数据处理器

    整合现有的股票数据下载、验证、缺口分析功能。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # 初始化核心组件
        self.downloader = UnifiedDataDownloader()
        self.gap_analysis_service = GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)

        # 数据目录配置
        self.stock_data_dir = Path("/app/trad_data/unified/raw/stock/daily")

        self.logger.info("股票数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            self.logger.info(f"开始下载股票数据: {len(symbols)} 只股票, {start_date} 到 {end_date}")

            # 使用现有的UnifiedDataDownloader
            result = await self.downloader.download_stock_data(
                symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )

            self.logger.info(f"股票数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证股票数据

        Args:
            data_path: 数据路径（可选，默认使用配置的路径）

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定路径
            target_dir = Path(data_path) if data_path else self.stock_data_dir

            self.logger.info(f"开始验证股票数据: {target_dir}")

            # 使用数据验证框架
            validation_report = self.validation_framework.validate_stock_data_directory(target_dir)

            # 转换为字典格式
            result = {
                "total_files": validation_report.total_files,
                "passed_files": validation_report.passed_files,
                "warning_files": validation_report.warning_files,
                "error_files": validation_report.error_files,
                "success_rate": validation_report.success_rate,
                "has_errors": validation_report.has_errors,
                "has_warnings": validation_report.has_warnings,
                "is_valid": validation_report.is_valid,
                "quality_score": validation_report.quality_score,
                "issues": [
                    {
                        "level": issue.level.value,
                        "category": issue.category,
                        "message": issue.message,
                        "file_path": issue.file_path,
                        "details": issue.details,
                    }
                    for issue in validation_report.issues
                ],
                "summary": validation_report.summary,
            }

            self.logger.info(f"股票数据验证完成: 成功率 {validation_report.success_rate:.2%}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据验证失败: {e}")
            return {
                "total_files": 0,
                "passed_files": 0,
                "warning_files": 0,
                "error_files": 0,
                "success_rate": 0.0,
                "has_errors": True,
                "has_warnings": False,
                "is_valid": False,
                "quality_score": 0.0,
                "issues": [
                    {
                        "level": "error",
                        "category": "validation",
                        "message": f"验证过程失败: {str(e)}",
                        "file_path": None,
                        "details": None,
                    }
                ],
                "summary": {"error": str(e)},
            }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取股票数据缺口

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每个股票的缺口列表 (start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析股票数据缺口: {len(symbols)} 只股票")

            # 使用GapAnalysisService分析缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.STOCK_DAILY
            )

            # 转换为标准格式
            gaps = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []

                # GapInfo对象直接使用属性访问
                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"股票数据缺口分析完成: 发现 {total_gaps} 个缺口")

            return gaps

        except Exception as e:
            self.logger.error(f"股票数据缺口分析失败: {e}")
            # 返回空缺口，表示无法分析
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """获取股票数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Dict[str, Any]]: 每个股票的覆盖状态
        """
        try:
            self.logger.info(f"开始检查股票数据覆盖状态: {len(symbols)} 只股票")

            coverage_status = {}

            for symbol in symbols:
                try:
                    # 使用GapAnalysisService检查覆盖状态
                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.STOCK_DAILY
                    )

                    # 从缺口分析结果计算覆盖状态
                    symbol_gaps = [gap for gap in gap_result.gaps if gap["symbol"] == symbol]
                    gaps_count = len(symbol_gaps)

                    # 修复逻辑：不能仅凭缺口数量判断数据完整性
                    # 需要检查分析是否成功以及Gate决策状态
                    analysis_successful = (
                        gap_result.gate_decision != GateDecision.BLOCK
                        and gap_result.diagnosis.get("status") != "error"
                    )
                    has_data = analysis_successful and gaps_count == 0

                    symbol_coverage = {
                        "has_data": has_data,
                        "coverage_days": 0,  # 需要从实际数据计算
                        "total_trading_days": 0,  # 需要从交易日历计算
                        "coverage_rate": 1.0 if has_data else 0.0,
                        "first_date": None,  # 需要从实际数据获取
                        "last_date": None,  # 需要从实际数据获取
                        "gaps": symbol_gaps,
                    }

                    coverage_status[symbol] = {
                        "has_data": symbol_coverage.get("has_data", False),
                        "coverage_days": symbol_coverage.get("coverage_days", 0),
                        "total_trading_days": symbol_coverage.get("total_trading_days", 0),
                        "coverage_rate": symbol_coverage.get("coverage_rate", 0.0),
                        "first_date": symbol_coverage.get("first_date"),
                        "last_date": symbol_coverage.get("last_date"),
                        "gaps_count": len(symbol_coverage.get("gaps", [])),
                    }

                except Exception as e:
                    self.logger.warning(f"检查股票 {symbol} 覆盖状态失败: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                    }

            self.logger.info("股票数据覆盖状态检查完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"股票数据覆盖状态检查失败: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_trading_days": 0,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "gaps_count": 0,
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> dict[str, Any]:
        """获取股票数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取股票数据概要")

            # 检查数据目录
            if not self.stock_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            # 统计CSV文件
            csv_files = list(self.stock_data_dir.glob("*.csv"))
            total_files = len(csv_files)

            # 计算数据大小
            total_size = sum(f.stat().st_size for f in csv_files if f.exists())

            # 提取股票代码
            symbols = [f.stem for f in csv_files]

            summary = {
                "total_files": total_files,
                "total_symbols": len(symbols),
                "data_size": total_size,
                "data_size_mb": round(total_size / (1024 * 1024), 2),
                "latest_date": None,
                "earliest_date": None,
                "status": "available" if total_files > 0 else "empty",
            }

            # 如果有数据文件，尝试获取日期范围
            if csv_files:
                try:
                    import pandas as pd

                    # 读取第一个文件获取日期范围
                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)

                    if "date" in df.columns and not df.empty:
                        df["date"] = pd.to_datetime(df["date"])
                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")

                except Exception as e:
                    self.logger.warning(f"获取日期范围失败: {e}")

            self.logger.info(
                f"股票数据概要获取完成: {total_files} 个文件, {summary['data_size_mb']} MB"
            )
            return summary

        except Exception as e:
            self.logger.error(f"获取股票数据概要失败: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
            }

    def get_data_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> DataCoverageStatus:
        """获取股票数据覆盖状态（标准化返回）"""

        existing_status = self.get_coverage_status(symbols, start_date, end_date)

        # 标准化计算
        total_symbols = len(symbols)
        covered_symbols = sum(1 for s in existing_status if existing_status[s]["has_data"])
        coverage_percentage = (covered_symbols / total_symbols * 100) if total_symbols > 0 else 0.0
        gaps = []  # 聚合所有gaps，简化示例
        for s in existing_status:
            gaps.extend(
                [
                    (
                        datetime.strptime(g["start"], "%Y-%m-%d"),
                        datetime.strptime(g["end"], "%Y-%m-%d"),
                    )
                    for g in existing_status[s].get("gaps", [])
                ]
            )

        status = (
            "complete"
            if coverage_percentage == 100
            else "partial"
            if coverage_percentage > 0
            else "missing"
        )
        last_updated = datetime.now()

        return DataCoverageStatus(
            coverage_percentage=coverage_percentage,
            gaps=gaps,
            status=status,
            total_symbols=total_symbols,
            covered_symbols=covered_symbols,
            last_updated=last_updated,
        )
