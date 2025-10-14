#!/usr/bin/env python3
"""
News data processor with compatible news data download and validation functionality
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.news_data_downloader import NewsDataDownloader


class NewsDataProcessor:
    """News data processor"""
    """Compatible version of news data download and validation functionality"""

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        # Use new adapter to replace original implementation
        self.downloader = NewsDataDownloader()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)
        # Data directory configuration
        self.news_data_dir = Path("/app/trad_data/unified/raw/news")
        # Supported news data types
        self.news_data_types = {
            "company_news": "Company news",
            "market_news": "Market news",
            "industry_news": "Industry news",
            "announcement": "Announcement information",
        }
        self.logger.info("News data processor initialized")

    def _import_pandas(self) -> tuple[Any | None, bool]:
        """Lazy import pandas to avoid import errors"""
        try:
            import pandas as pd
            return pd, True
        except ImportError:
            return None, False

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """Download news data

        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters, including news_types (list of news data types)
        Returns:
            Dict[str, Any]: Download result
        """
        try:
            # Get news data types to download
            news_types = kwargs.get("news_types", list(self.news_data_types.keys()))
            self.logger.info(
                f"Starting news data download: {len(symbols)} stocks, {len(news_types)} types, time range: {start_date} to {end_date}"
            )
            # Use original NewsDataDownloader
            result = await self.downloader.download_news_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                news_types=news_types,
                **kwargs,
            )
            self.logger.info(f"News data download completed: {result.get('status', 'unknown')}")
            return result
        except Exception as e:
            self.logger.error(f"News data download failed: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """Validate news data

        Args:
            data_path: Data path (optional, uses configured path by default)
        Returns:
            Dict[str, Any]: Validation result
        """
        try:
            # Use configured data directory as default path
            target_dir = Path(data_path) if data_path else self.news_data_dir
            self.logger.info(f"Starting news data validation: {target_dir}")
            # Simple coverage check for news data validation logic
            if not target_dir.exists():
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
                            "category": "directory",
                            "message": f"News data directory does not exist: {target_dir}",
                            "file_path": str(target_dir),
                            "details": None,
                        }
                    ],
                    "summary": {"error": "Data directory does not exist"},
                }
            # Count files
            csv_files = list(target_dir.glob("**/*.csv"))
            json_files = list(target_dir.glob("**/*.json"))
            all_files = csv_files + json_files
            total_files = len(all_files)
            passed_files = 0
            warning_files = 0
            error_files = 0
            issues = []
            # Validate each file
            for file_path in all_files:
                try:
                    if file_path.stat().st_size == 0:
                        error_files += 1
                        issues.append(
                            {
                                "level": "error",
                                "category": "file_size",
                                "message": "File is empty",
                                "file_path": str(file_path),
                                "details": None,
                            }
                        )
                    elif file_path.stat().st_size < 100:  # Files smaller than 100 bytes may have issues
                        warning_files += 1
                        issues.append(
                            {
                                "level": "warning",
                                "category": "file_size",
                                "message": "File is too small, data may be incomplete",
                                "file_path": str(file_path),
                                "details": {"size": file_path.stat().st_size},
                            }
                        )
                    else:
                        passed_files += 1
                except Exception as e:
                    error_files += 1
                    issues.append(
                        {
                            "level": "error",
                            "category": "file_access",
                            "message": f"Cannot access file: {str(e)}",
                            "file_path": str(file_path),
                            "details": None,
                        }
                    )
            # Calculate results
            success_rate = passed_files / total_files if total_files > 0 else 0.0
            has_errors = error_files > 0
            has_warnings = warning_files > 0
            is_valid = not has_errors and total_files > 0
            quality_score = success_rate * 100
            result = {
                "total_files": total_files,
                "passed_files": passed_files,
                "warning_files": warning_files,
                "error_files": error_files,
                "success_rate": success_rate,
                "has_errors": has_errors,
                "has_warnings": has_warnings,
                "is_valid": is_valid,
                "quality_score": quality_score,
                "issues": issues,
                "summary": {
                    "total_files": total_files,
                    "csv_files": len(csv_files),
                    "json_files": len(json_files),
                    "validation_status": "passed"
                    if is_valid
                    else ("warning" if not has_errors else "error"),
                },
            }
            self.logger.info(f"News data validation completed: success, pass rate: {success_rate:.2%}")
            return result
        except Exception as e:
            self.logger.error(f"News data validation failed: {e}")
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
                        "message": f"News data validation failed: {str(e)}",
                        "file_path": None,
                        "details": None,
                    }
                ],
                "summary": {"error": str(e)},
            }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """Get news data gaps

        News data usually doesn't need strict gap detection, here provides a simple gap detection implementation
        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date
        Returns:
            Dict[str, List[tuple]]: Gap list for each stock (start_date, end_date)
        """
        try:
            self.logger.info(f"Starting news data gap retrieval: {len(symbols)} stocks")
            gaps = {}
            # Try to import pandas
            pd, pandas_available = self._import_pandas()
            for symbol in symbols:
                symbol_gaps = []
                # Check files for each news type
                for news_type in self.news_data_types.keys():
                    news_file = self.news_data_dir / news_type / f"{symbol}.csv"
                    if not news_file.exists():
                        # If file doesn't exist, entire time period may be a gap
                        symbol_gaps.append((start_date, end_date))
                    else:
                        try:
                            # Check if pandas is available
                            if not pandas_available or pd is None:
                                self.logger.warning("pandas not available, skipping detailed date check")
                                symbol_gaps.append((start_date, end_date))
                                continue
                            # Read file to check date range
                            df = pd.read_csv(news_file)
                            if df.empty or "date" not in df.columns:
                                symbol_gaps.append((start_date, end_date))
                            else:
                                df["date"] = pd.to_datetime(df["date"])
                                file_start = df["date"].min()
                                file_end = df["date"].max()
                                # Check if time range is missing
                                if file_start > start_date:
                                    symbol_gaps.append((start_date, min(file_start, end_date)))
                                if file_end < end_date:
                                    symbol_gaps.append((max(file_end, start_date), end_date))
                        except Exception as e:
                            self.logger.warning(
                                f"Failed to analyze gaps for stock {symbol} news type {news_type}: {e}"
                            )
                            symbol_gaps.append((start_date, end_date))
                # Merge overlapping gaps
                if symbol_gaps:
                    symbol_gaps = self._merge_gaps(symbol_gaps)
                gaps[symbol] = symbol_gaps
            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"News data gap analysis completed: found {total_gaps} gaps")
            return gaps
        except Exception as e:
            self.logger.error(f"News data gap analysis failed: {e}")
            # Return empty gaps, indicating unable to analyze
            return {symbol: [] for symbol in symbols}

    def _merge_gaps(self, gaps: list[tuple]) -> list[tuple]:
        """Merge overlapping gaps

        Args:
            gaps: List of gaps
        Returns:
            List[tuple]: Merged gap list
        """
        if not gaps:
            return []
        # Sort by start time
        sorted_gaps = sorted(gaps, key=lambda x: x[0])
        merged = [sorted_gaps[0]]
        for current_start, current_end in sorted_gaps[1:]:
            last_start, last_end = merged[-1]
            # If current gap overlaps with previous gap
            if current_start <= last_end:
                # Merge gaps
                merged[-1] = (last_start, max(last_end, current_end))
            else:
                # Add new gap
                merged.append((current_start, current_end))
        return merged

    def get_coverage_status(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        news_type: str = "company_news",
    ) -> dict[str, dict[str, Any]]:
        """Get news data coverage status

        Args:
            symbols: List of stock symbols
            start_date: Start date
            end_date: End date
            news_type: News data type
        Returns:
            Dict[str, Dict[str, Any]]: Coverage status for each stock
        """
        try:
            self.logger.info(f"Starting news data coverage retrieval: {len(symbols)} stocks, type: {news_type}")
            coverage_status = {}
            # Try to import pandas
            pd, pandas_available = self._import_pandas()
            for symbol in symbols:
                try:
                    news_file = self.news_data_dir / news_type / f"{symbol}.csv"
                    if not news_file.exists():
                        coverage_status[symbol] = {
                            "has_data": False,
                            "coverage_days": 0,
                            "total_days": (end_date - start_date).days + 1,
                            "coverage_rate": 0.0,
                            "first_date": None,
                            "last_date": None,
                            "news_count": 0,
                            "news_type": news_type,
                        }
                        continue
                    # Check if pandas is available
                    if not pandas_available or pd is None:
                        self.logger.warning("pandas not available, returning default coverage status")
                        coverage_status[symbol] = {
                            "has_data": True,
                            "coverage_days": 0,
                            "total_days": (end_date - start_date).days + 1,
                            "coverage_rate": 1.0,
                            "first_date": None,
                            "last_date": None,
                            "news_count": 0,
                            "news_type": news_type,
                        }
                        continue
                    # Read news data
                    df = pd.read_csv(news_file)
                    if df.empty or "date" not in df.columns:
                        coverage_status[symbol] = {
                            "has_data": False,
                            "coverage_days": 0,
                            "total_days": (end_date - start_date).days + 1,
                            "coverage_rate": 0.0,
                            "first_date": None,
                            "last_date": None,
                            "news_count": 0,
                            "news_type": news_type,
                        }
                        continue
                    # Process dates
                    df["date"] = pd.to_datetime(df["date"])
                    # Filter data within time range
                    mask = (df["date"] >= start_date) & (df["date"] <= end_date)
                    filtered_df = df[mask]
                    # Calculate coverage
                    total_days = (end_date - start_date).days + 1
                    coverage_days = (
                        len(filtered_df["date"].dt.date.unique()) if not filtered_df.empty else 0
                    )
                    coverage_rate = coverage_days / total_days if total_days > 0 else 0.0
                    coverage_status[symbol] = {
                        "has_data": not filtered_df.empty,
                        "coverage_days": coverage_days,
                        "total_days": total_days,
                        "coverage_rate": coverage_rate,
                        "first_date": filtered_df["date"].min().strftime("%Y-%m-%d")
                        if not filtered_df.empty
                        else None,
                        "last_date": filtered_df["date"].max().strftime("%Y-%m-%d")
                        if not filtered_df.empty
                        else None,
                        "news_count": len(filtered_df),
                        "news_type": news_type,
                    }
                except Exception as e:
                    self.logger.warning(f"Failed to get news data coverage for stock {symbol}: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_days": (end_date - start_date).days + 1,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "news_count": 0,
                        "news_type": news_type,
                    }
            self.logger.info("News data coverage retrieval completed")
            return coverage_status
        except Exception as e:
            self.logger.error(f"News data coverage retrieval failed: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_days": (end_date - start_date).days + 1,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "news_count": 0,
                    "news_type": news_type,
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> dict[str, Any]:
        """Get news data summary information

        Returns:
            Dict[str, Any]: Data summary
        """
        try:
            self.logger.info("Starting news data summary retrieval")
            # Check data directory
            if not self.news_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "news_types": {},
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }
            summary = {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "news_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "available",
            }
            # Count news data types
            all_symbols = set()
            total_size = 0
            # Try to import pandas
            pd, pandas_available = self._import_pandas()
            for news_type, type_name in self.news_data_types.items():
                type_dir = self.news_data_dir / news_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    json_files = list(type_dir.glob("*.json"))
                    all_files = csv_files + json_files
                    type_size = sum(f.stat().st_size for f in all_files if f.exists())
                    type_symbols = [f.stem for f in all_files]
                    summary["news_types"][news_type] = {
                        "name": type_name,
                        "files": len(all_files),
                        "csv_files": len(csv_files),
                        "json_files": len(json_files),
                        "symbols": len(type_symbols),
                        "size": type_size,
                        "size_mb": round(type_size / (1024 * 1024), 2),
                    }
                    all_symbols.update(type_symbols)
                    total_size += type_size
                    summary["total_files"] += len(all_files)
                else:
                    summary["news_types"][news_type] = {
                        "name": type_name,
                        "files": 0,
                        "csv_files": 0,
                        "json_files": 0,
                        "symbols": 0,
                        "size": 0,
                        "size_mb": 0,
                    }
            summary["total_symbols"] = len(all_symbols)
            summary["data_size"] = total_size
            summary["data_size_mb"] = round(total_size / (1024 * 1024), 2)
            # Try to get date range
            if summary["total_files"] > 0:
                try:
                    # Check if pandas is available
                    if pandas_available and pd is not None:
                        # Find a sample file to get date range
                        for news_type in self.news_data_types.keys():
                            type_dir = self.news_data_dir / news_type
                            if type_dir.exists():
                                csv_files = list(type_dir.glob("*.csv"))
                                if csv_files:
                                    sample_file = csv_files[0]
                                    df = pd.read_csv(sample_file)
                                    if "date" in df.columns and not df.empty:
                                        df["date"] = pd.to_datetime(df["date"])
                                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")
                                        break
                except Exception as e:
                    self.logger.warning(f"Failed to get date range: {e}")
            self.logger.info(
                f"News data summary retrieval completed: {summary['total_files']} files, {summary['data_size_mb']} MB"
            )
            return summary
        except Exception as e:
            self.logger.error(f"News data summary retrieval failed: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "news_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
            }

    def get_supported_news_types(self) -> dict[str, str]:
        """Get supported news data types

        Returns:
            Dict[str, str]: News data type mapping
        """
        return self.news_data_types.copy()
