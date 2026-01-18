#!/usr/bin/env python3
"""Stock data handler
Provides core functionality for stock data download, validation, and gap analysis
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.types import DataType as GapDataType
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.data_download_service_impl import UnifiedDataDownloadService
from zservices.data.gap_analysis_service import GapAnalysisService, GateDecision


class StockDataHandler:
    """Stock data handler
    Provides core functionality for stock data download, validation, and gap analysis
    """
    def __init__(
        self,
        download_service: UnifiedDataDownloadService | None = None,
        gap_analysis_service: GapAnalysisService | None = None,
        validation_framework: DataValidationFramework | None = None,
    ):
        self.logger = logging.getLogger(__name__)
        # Core component initialization - use dependency injection with fallback
        self.download_service = download_service or UnifiedDataDownloadService()
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()
        self.validation_framework = validation_framework or DataValidationFramework(ValidationLevel.NORMAL)
        # Data directory location
        self.stock_data_dir = Path("/app/trad_data/unified/raw/stock")
        # Supported stock data types
        self.stock_data_types = {
            "daily": "Daily data",
            "minute": "Minute data",
            "tick": "Tick data",
            "fundamental": "Fundamental data",
        }
        self.logger.info("Stock data handler initialized")

    async def download_data(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs,
    ) -> dict[str, Any]:
        """Download stock data

        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            # 避免在 UnifiedDataDownloadService 内部调用时形成递归：
            # start_download -> handler.download_data -> download_service.download_data -> start_download...
            # 通过 internal_call 标记让 handler 执行“轻量成功占位”，不再委托回 download_service。
            if kwargs.pop("internal_call", False):
                self.logger.info(
                    "Stock data handler internal_call: skip unified delegation to prevent recursion"
                )
                return {
                    "status": "completed",
                    "success": True,
                    "download_results": {"stock": {"total": len(symbols), "completed": len(symbols), "failed": 0}},
                    "symbols_count": len(symbols),
                    "completed_count": len(symbols),
                    "errors": [],
                }

            self.logger.info(f"Starting stock data download: {len(symbols)} stocks, {start_date} to {end_date}")
            # Use download service directly instead of adapter
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            stock_type = unified_data_type_manager.get_storage_key(GapDataType.STOCK)

            result = await self.download_service.download_data(
                data_types=[stock_type],
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Compatibility with old format
            if "success" not in result:
                result["success"] = result.get("status") == "completed"
            if "status" not in result:
                result["status"] = "completed" if result.get("success") else "failed"
            self.logger.info(f"Stock data download completed: {result.get('status', 'unknown')}")
            return result
        except Exception as e:
            self.logger.error(f"Stock data download failed: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """Validate stock data

        Args:
            data_path: Data path (optional, uses configured path by default)

        Returns:
            Dict[str, Any]: Validation result
        """
        try:
            # Use configured data directory or specified path
            target_dir = Path(data_path) if data_path else self.stock_data_dir
            self.logger.info(f"Starting stock data validation: {target_dir}")
            # Use unified validation service
            from zservices.validation.validation_service_factory import validation_service_factory
            validation_service = validation_service_factory.create_default_service()
            result = validation_service.validate_directory(str(target_dir), "stock")
            # Convert to dictionary format
            result_dict = {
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
            self.logger.info(f"Stock data validation completed: success rate {result.success_rate:.2%}")
            return result_dict
        except Exception as e:
            self.logger.error(f"Stock data validation failed: {e}")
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
                        "message": f"Validation process failed: {str(e)}",
                        "file_path": None,
                        "details": None,
                    }
                ],
                "summary": {"error": str(e)},
            }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """Get stock data gaps

        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date

        Returns:
            Dict[str, List[tuple]]: Gap list for each stock, format (start_date, end_date)
        """
        try:
            self.logger.info(f"Starting stock data gap analysis: {len(symbols)} stocks")
            # Use GapAnalysisService to analyze gaps
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.STOCK
            )
            # Convert to standard format
            gaps: dict[str, list[tuple[str, str]]] = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []
                # GapInfo object uses attributes directly
                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))
            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"Stock data gap analysis completed: found {total_gaps} gaps")
            return gaps
        except Exception as e:
            self.logger.error(f"Stock data gap analysis failed: {e}")
            # Return empty gap list indicating unable to analyze
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """Get stock data coverage status
        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date

        Returns:
            Dict[str, Dict[str, Any]]: Coverage status for each stock
        """
        try:
            self.logger.info(f"Starting stock data coverage status retrieval: {len(symbols)} stocks")
            coverage_status: dict[str, dict[str, Any]] = {}
            for symbol in symbols:
                try:
                    # Use GapAnalysisService to get coverage status
                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.STOCK
                    )
                    # Get gap list from gap analysis result to determine coverage status
                    symbol_gaps = [gap for gap in gap_result.gaps if gap.symbol == symbol]
                    gaps_count = len(symbol_gaps)
                    # Logic: Cannot judge actual data integrity based solely on gap count
                    # Need to judge based on actual date range
                    analysis_successful = (
                        gap_result.gate_decision != GateDecision.BLOCK
                        and gap_result.diagnosis.get("status") != "error"
                    )
                    has_data = analysis_successful and gaps_count == 0
                    symbol_coverage = {
                        "has_data": has_data,
                        "coverage_days": 0,  # Need to calculate from actual data
                        "total_trading_days": 0,  # Need to calculate from trading calendar
                        "coverage_rate": 1.0 if has_data else 0.0,
                        "first_date": None,  # Need to get from actual data
                        "last_date": None,  # Need to get from actual data
                        "gaps": symbol_gaps,
                    }
                    coverage_status[symbol] = {
                        "has_data": symbol_coverage.get("has_data", False),
                        "coverage_days": symbol_coverage.get("coverage_days", 0),
                        "total_trading_days": symbol_coverage.get("total_trading_days", 0),
                        "coverage_rate": symbol_coverage.get("coverage_rate", 0.0),
                        "first_date": symbol_coverage.get("first_date"),
                        "last_date": symbol_coverage.get("last_date"),
                        "gaps_count": gaps_count,
                    }
                except Exception as e:
                    self.logger.warning(f"Failed to get coverage status for stock {symbol}: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                    }
            self.logger.info("Stock data coverage status retrieval completed")
            return coverage_status
        except Exception as e:
            self.logger.error(f"Stock data coverage status retrieval failed: {e}")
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
        """Get stock data summary information

        Returns:
            Dict[str, Any]: Data summary
        """
        try:
            self.logger.info("Starting stock data summary retrieval")
            # Check data directory
            if not self.stock_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }
            # Count CSV files
            csv_files = list(self.stock_data_dir.glob("*.csv"))
            total_files = len(csv_files)
            # Calculate data size
            total_size = sum(f.stat().st_size for f in csv_files if f.exists())
            # Get stock symbols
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
            # If there are data files, try to get date range
            if csv_files:
                try:
                    import pandas as pd
                    # Read first file to get date range example
                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)
                    if "date" in df.columns and not df.empty:
                        df["date"] = pd.to_datetime(df["date"])
                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")
                except Exception as e:
                    self.logger.warning(f"Failed to get date range: {e}")
            self.logger.info(
                f"Stock data summary retrieval completed: {total_files} files, {summary['data_size_mb']} MB"
            )
            return summary
        except Exception as e:
            self.logger.error(f"Stock data summary retrieval failed: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
                "processed_count": 0,
                "failed_count": 0,
                "total_count": 0,
                "results": []
            }
