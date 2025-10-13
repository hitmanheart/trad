#!/usr/bin/env python3
"""股票数据处理�?
提供股票数据的下载、验证、缺口分析等核心功能
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.types.data_types import DataType as GapDataType
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.data_download_adapter import DataDownloadAdapter
from zservices.data.gap_analysis_service import GapAnalysisService, GateDecision


class StockDataHandler:
    """股票数据处理�?    
    提供股票数据的下载、验证、缺口分析等核心功能
    """
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        # 核心组件初始�?        # 统一使用异步适配器避免直接await方法导致的错�?        self.adapter = DataDownloadAdapter()
        self.gap_analysis_service = GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)
        # 数据目录位置
        self.stock_data_dir = Path("/app/trad_data/unified/raw/stock/daily")
        self.logger.info("股票数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载股票数据
        
        Args:
            symbols: 股票代码列表
            start_date: 开始日�?            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            self.logger.info(f"开始下载股票数�? {len(symbols)} 只股�? {start_date} �?{end_date}")
            # 使用异步适配器的股票下载接口返回awaitable避免TypeError
            result = await self.adapter.download_stock_data(
                symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )
            # 兼容旧格式：适配器返回success/message，这里统一为status字段
            if "status" not in result:
                result["status"] = "completed" if result.get("success") else "failed"
            self.logger.info(f"股票数据下载完成: {result.get('status', 'unknown')}")
            return result
        except Exception as e:
            self.logger.error(f"股票数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证股票数据
        
        Args:
            data_path: 数据路径 (可选，默认使用配置的路�?
            
        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定的路�?            target_dir = Path(data_path) if data_path else self.stock_data_dir
            self.logger.info(f"开始验证股票数�? {target_dir}")
            # 使用统一验证服务
            from zservices.validation.validation_service_factory import validation_service_factory
            validation_service = validation_service_factory.create_stock_service()
            result = validation_service.validate_directory(str(target_dir), "stock")
            # 转换为字典格�?            result_dict = {
                "total_files": result.total_files,
                "passed_files": result.passed_files,
                "warning_files": result.warning_files,
                "error_files": result.error_files,
                "success_rate": result.success_rate,
                "has_errors": result.has_errors,
                "has_warnings": result.has_warnings,
                "is_valid": result.is_valid,
                "quality_score": result.quality_score,
                "issues": [
                    {
                        "level": issue.level.value,
                        "category": issue.category,
                        "message": issue.message,
                        "file_path": issue.file_path,
                        "details": issue.details,
                    }
                    for issue in result.issues
                ],
                "summary": result.summary,
            }
            self.logger.info(f"股票数据验证完成: 成功�?{result.success_rate:.2%}")
            return result_dict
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
            start_date: 开始日�?            end_date: 结束日期
            
        Returns:
            Dict[str, List[tuple]]: 每只股票的缺口列表，格式�?start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析股票数据缺�? {len(symbols)} 只股�?)
            # 使用GapAnalysisService分析缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.STOCK
            )
            # 转换为标准格�?            gaps = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []
                # GapInfo对象直接使用属�?                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))
            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"股票数据缺口分析完成: 发现 {total_gaps} 个缺�?)
            return gaps
        except Exception as e:
            self.logger.error(f"股票数据缺口分析失败: {e}")
            # 返回空缺口列表表示无法分�?            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """获取股票数据覆盖状�?        
        Args:
            symbols: 股票代码列表
            start_date: 开始日�?            end_date: 结束日期
            
        Returns:
            Dict[str, Dict[str, Any]]: 每只股票的覆盖状�?        """
        try:
            self.logger.info(f"开始获取股票数据覆盖状�? {len(symbols)} 只股�?)
            coverage_status = {}
            for symbol in symbols:
                try:
                    # 使用GapAnalysisService获取覆盖状�?                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.STOCK
                    )
                    # 从缺口分析结果获取缺口列表判断覆盖状�?                    symbol_gaps = [gap for gap in gap_result.gaps if gap["symbol"] == symbol]
                    gaps_count = len(symbol_gaps)
                    # 逻辑：不能仅凭缺口的数量判断数据实际完整�?                    # 需要基于实际的日期范围判断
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
                    self.logger.warning(f"获取股票 {symbol} 覆盖状态失�? {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                    }
            self.logger.info("股票数据覆盖状态获取完�?)
            return coverage_status
        except Exception as e:
            self.logger.error(f"股票数据覆盖状态获取失�? {e}")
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
            self.logger.info("开始获取股票数据概�?)
            # 检查数据目�?            if not self.stock_data_dir.exists():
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
            # 获取股票代码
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
                    # 读取第一个文件获取日期范围示�?                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)
                    if "date" in df.columns and not df.empty:
                        df["date"] = pd.to_datetime(df["date"])
                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")
                except Exception as e:
                    self.logger.warning(f"获取日期范围失败: {e}")
            self.logger.info(
                f"股票数据概要获取完成: {total_files} 个文�? {summary['data_size_mb']} MB"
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
