#!/usr/bin/env python3
"""
Data download adapter providing unified implementation interface for external use,
adapting to legacy UI layer implementation while maintaining unified data download service state.
"""

import logging
from datetime import datetime
from typing import Any

# To avoid module dependency import failures during testing, special handling for unified data download service import
# Key: Tests will mock objects through patch('services.data_download_adapter.UnifiedDataDownloadService')
# But need to ensure actual imports exist in module to avoid test failures
try:
    from zservices.data.data_download_service_impl import UnifiedDataDownloadService  # type: ignore
except Exception as _import_err:  # Actual possible import exceptions in any directory
    # Save exception info for use in class
    _saved_import_err = _import_err

    class UnifiedDataDownloadService:  # type: ignore
        def __init__(self, *args, **kwargs):
            raise RuntimeError(
                f"UnifiedDataDownloadService unavailable during import: {_saved_import_err}"
            )

        def download_data(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def get_task_status(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def pause_download(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def start_download(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def cancel_download(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def get_service_status(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def list_resumable_tasks(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def cleanup_completed_tasks(self, *args, **kwargs):
            raise RuntimeError("UnifiedDataDownloadService not available")

        def close(self, *args, **kwargs):
            pass

        @property
        def data_type_registry(self):
            class MockRegistry:
                def get_handler(self, *args, **kwargs):
                    return None
            return MockRegistry()

        @property
        def gap_analysis_service(self):
            class MockGapService:
                def analyze_gaps(self, *args, **kwargs):
                    class MockResult:
                        gaps = []
                        estimated_time_minutes = 0.0
                        estimated_volume_mb = 0.0
                        gate_decision = None
                    return MockResult()
            return MockGapService()

class DataDownloadAdapter:
    """Data download adapter
    Provides interface with legacy UI layer implementation, internally calls unified data download service.
    """

    def __init__(self, mongo_uri: str = "mongodb://mongo:27017", database_name: str = "trad_data"):
        self.logger = logging.getLogger(__name__)
        # Initialize unified data download service
        self.unified_service = UnifiedDataDownloadService(mongo_uri, database_name)
        self.logger.info("Data download adapter initialization completed")

    # ==================== Stock data download interface ====================
    async def download_stock_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """Download stock data (actual specification)

        Args:
            symbols: Stock symbol list
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            self.logger.info(f"Starting download for {len(symbols)} stocks")
            # Use unified data type manager to get standard type
            from share.types.data_types import DataType
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            stock_type = unified_data_type_manager.get_storage_key(DataType.STOCK)
            result = await self.unified_service.download_data(
                data_types=[stock_type],
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Adapt return format
            adapted_result = {
                "success": result["status"] in ["completed", "partial_success"],
                "message": f"Stock data download {result['status']}",
                "task_id": result.get("task_id"),
                "symbols_count": result["symbols_count"],
                "errors": result.get("errors", []),
                "details": result.get("download_results", {}).get("stock", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Stock data download failed: {e}")
            return {"success": False, "message": f"Stock data download failed: {str(e)}", "errors": [str(e)]}

    def get_stock_data_status(self, symbols: list[str] | None = None) -> dict[str, Any]:
        """Get stock data status (public interface)
        Args:
            symbols: Stock symbol list (optional)

        Returns:
            Dict[str, Any]: Data status information
        """
        try:
            # Get stock data handler
            from share.types.data_types import DataType
            handler = self.unified_service.data_type_registry.get_handler(DataType.STOCK)
            if not handler:
                return {"success": False, "message": "Stock data handler not registered"}
            # Get data coverage status (Note: This requires calling handler methods)
            # For DataHandler without actual get_data_coverage_status method, special handling needed
            if hasattr(handler, "get_coverage_status"):
                # Call handler's get_coverage_status method if exists
                # Use type conversion to avoid type errors
                coverage_status = handler.get_coverage_status(symbols or [], datetime.now(), datetime.now())
            else:
                # If handler doesn't have get_coverage_status method, return empty status
                coverage_status = {}
            return {
                "success": True,
                "coverage_status": coverage_status,
                "total_symbols": len(coverage_status) if coverage_status else 0,
            }
        except Exception as e:
            self.logger.error(f"Get stock data status failed: {e}")
            return {"success": False, "message": f"Get stock data status failed: {str(e)}"}

    # ==================== Fund data download interface ====================
    async def download_fund_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """Download fund data (actual specification)

        Args:
            symbols: Stock symbol list
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            self.logger.info(f"Starting download for {len(symbols)} fund data")
            # Use unified data type manager to get standard type
            from share.types.data_types import DataType
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            fund_type = unified_data_type_manager.get_storage_key(DataType.FUND_DATA)
            result = await self.unified_service.download_data(
                data_types=[fund_type],
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Adapt return format
            adapted_result = {
                "success": result["status"] in ["completed", "partial_success"],
                "message": f"Fund data download {result['status']}",
                "task_id": result.get("task_id"),
                "symbols_count": result["symbols_count"],
                "errors": result.get("errors", []),
                "details": result.get("download_results", {}).get("fund", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Fund data download failed: {e}")
            return {"success": False, "message": f"Fund data download failed: {str(e)}", "errors": [str(e)]}

    def get_fund_data_status(self, symbols: list[str] | None = None) -> dict[str, Any]:
        """Get fund data status (public interface)
        Args:
            symbols: Stock symbol list (optional)

        Returns:
            Dict[str, Any]: Data status information
        """
        try:
            # Get fund data handler
            from share.types.data_types import DataType
            handler = self.unified_service.data_type_registry.get_handler(DataType.FUND_DATA)
            if not handler:
                return {"success": False, "message": "Fund data handler not registered"}
            # Get data coverage information
            if hasattr(handler, "get_coverage_status"):
                coverage_status = handler.get_coverage_status(symbols or [], datetime.now(), datetime.now())
            else:
                coverage_status = {}
            return {
                "success": True,
                "coverage_status": coverage_status,
                "total_symbols": len(coverage_status) if coverage_status else 0,
            }
        except Exception as e:
            self.logger.error(f"Get fund data status failed: {e}")
            return {"success": False, "message": f"Get fund data status failed: {str(e)}"}

    # ==================== Index data download interface ====================
    async def download_index_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """Download index data (actual specification)

        Args:
            symbols: Index symbol list
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            self.logger.info(f"Starting download for {len(symbols)} index data")
            # Use unified data type manager to get standard type
            from share.types.data_types import DataType
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            index_type = unified_data_type_manager.get_storage_key(DataType.INDEX_DAILY)
            result = await self.unified_service.download_data(
                data_types=[index_type],
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Adapt return format
            adapted_result = {
                "success": result["status"] in ["completed", "partial_success"],
                "message": f"Index data download {result['status']}",
                "task_id": result.get("task_id"),
                "symbols_count": result["symbols_count"],
                "errors": result.get("errors", []),
                "details": result.get("download_results", {}).get("index", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Index data download failed: {e}")
            return {"success": False, "message": f"Index data download failed: {str(e)}", "errors": [str(e)]}

    def get_index_data_status(self, symbols: list[str] | None = None) -> dict[str, Any]:
        """Get index data status (public interface)
        Args:
            symbols: Index symbol list (optional)

        Returns:
            Dict[str, Any]: Data status information
        """
        try:
            # Get index data handler
            from share.types.data_types import DataType
            handler = self.unified_service.data_type_registry.get_handler(DataType.INDEX_DAILY)
            if not handler:
                return {"success": False, "message": "Index data handler not registered"}
            # Get data coverage information
            if hasattr(handler, "get_coverage_status"):
                coverage_status = handler.get_coverage_status(symbols or [], datetime.now(), datetime.now())
            else:
                coverage_status = {}
            return {
                "success": True,
                "coverage_status": coverage_status,
                "total_symbols": len(coverage_status) if coverage_status else 0,
            }
        except Exception as e:
            self.logger.error(f"Get index data status failed: {e}")
            return {"success": False, "message": f"Get index data status failed: {str(e)}"}

    # ==================== News data download interface ====================
    async def download_news_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """Download news data (actual specification)

        Args:
            symbols: Stock symbol list
            start_date: Start date
            end_date: End date
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            self.logger.info(f"Starting download for {len(symbols)} news data")
            # Use unified data type manager to get standard type
            from share.types.data_types import DataType
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            news_type = unified_data_type_manager.get_storage_key(DataType.NEWS)
            result = await self.unified_service.download_data(
                data_types=[news_type],
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Adapt return format
            adapted_result = {
                "success": result["status"] in ["completed", "partial_success"],
                "message": f"News data download {result['status']}",
                "task_id": result.get("task_id"),
                "symbols_count": result["symbols_count"],
                "errors": result.get("errors", []),
                "details": result.get("download_results", {}).get("news", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"News data download failed: {e}")
            return {"success": False, "message": f"News data download failed: {str(e)}", "errors": [str(e)]}

    def get_news_data_status(self, symbols: list[str] | None = None) -> dict[str, Any]:
        """Get news data status (public interface)
        Args:
            symbols: Stock symbol list (optional)
        Returns:
            Dict[str, Any]: Data status information
        """
        try:
            # Get news data handler
            from share.types.data_types import DataType
            handler = self.unified_service.data_type_registry.get_handler(DataType.NEWS)
            if not handler:
                return {"success": False, "message": "News data handler not registered"}
            # Get data coverage information
            if hasattr(handler, "get_coverage_status"):
                coverage_status = handler.get_coverage_status(symbols or [], datetime.now(), datetime.now())
            else:
                coverage_status = {}
            return {
                "success": True,
                "coverage_status": coverage_status,
                "total_symbols": len(coverage_status) if coverage_status else 0,
            }
        except Exception as e:
            self.logger.error(f"Get news data status failed: {e}")
            return {"success": False, "message": f"Get news data status failed: {str(e)}"}

    # ==================== Unified interface ====================
    async def download_all_data(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        data_types: list[str] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """Download all data (public interface)

        Args:
            symbols: Stock symbol list
            start_date: Start date
            end_date: End date
            data_types: Data type list (optional)
            **kwargs: Other parameters

        Returns:
            Dict[str, Any]: Download result
        """
        try:
            # Use unified data type manager to get standard type
            if data_types is None:
                from share.types.data_types import DataType
                from zinfra.config.unified_data_type_manager import unified_data_type_manager
                # Get default data type list
                default_types = [DataType.STOCK, DataType.FUND_DATA, DataType.NEWS]
                data_types = [unified_data_type_manager.get_storage_key(dt) for dt in default_types]
            self.logger.info(f"Starting download for {len(symbols)} symbols with {len(data_types)} types")
            result = await self.unified_service.download_data(
                data_types=data_types,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )
            # Adapt return format
            adapted_result = {
                "success": result["status"] in ["completed", "partial_success"],
                "message": f"Data download {result['status']}",
                "task_id": result.get("task_id"),
                "symbols_count": result["symbols_count"],
                "data_types": result["data_types"],
                "download_order": result.get("download_order", []),
                "errors": result.get("errors", []),
                "details": result.get("download_results", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Data download failed: {e}")
            return {"success": False, "message": f"Data download failed: {str(e)}", "errors": [str(e)]}

    def validate_all_data(self, data_types: list[str] | None = None) -> dict[str, Any]:
        """Validate all data (public interface)
        Args:
            data_types: Data type list to validate (optional)
        Returns:
            Dict[str, Any]: Validation result
        """
        try:
            # Call unified service validation method
            # result = self.unified_service.validate_all_data(data_types)
            # Return default success
            return {
                "success": True,
                "status": "validation_not_implemented",
                "overall_quality_score": 0.0,
                "success_rate": 0.0,
                "summary": {
                    "total_files": 0,
                    "passed_files": 0,
                    "warning_files": 0,
                    "error_files": 0,
                },
                "details": {},
            }
        except Exception as e:
            self.logger.error(f"Data validation failed: {e}")
            return {"success": False, "message": f"Data validation failed: {str(e)}"}

    # ==================== Task management interface ====================
    async def get_task_progress(self, task_id: str) -> dict[str, Any]:
        """Get task progress (actual specification)

        Args:
            task_id: Task ID
        Returns:
            Dict[str, Any]: Progress information
        """
        try:
            result = await self.unified_service.get_task_status(task_id)
            # Adapt return format
            if result is None:
                return {"success": False, "message": "Task not found"}
            # Following result is DownloadTask object attributes
            adapted_result = {
                "success": True,
                "task_id": result.task_id,
                "status": result.status.value,
                "progress": result.progress,
                "symbols_count": result.symbols_count,
                "data_types": result.data_types,
                "start_time": result.start_time.isoformat() if result.start_time else None,
                "end_time": result.end_time.isoformat() if result.end_time else None,
                "errors": result.errors,
                "current_symbol": result.current_symbol,
                "current_data_type": result.current_data_type,
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Get task progress failed: {e}")
            return {"success": False, "message": f"Get task progress failed: {str(e)}"}

    async def pause_task(self, task_id: str) -> dict[str, Any]:
        """Pause task (actual specification)

        Args:
            task_id: Task ID
        Returns:
            Dict[str, Any]: Operation result
        """
        try:
            result = await self.unified_service.pause_download(task_id)
            return {
                "success": result,
                "message": "Task paused successfully" if result else "Failed to pause task",
            }
        except Exception as e:
            self.logger.error(f"Pause task failed: {e}")
            return {"success": False, "message": f"Pause task failed: {str(e)}"}

    async def resume_task(self, task_id: str) -> dict[str, Any]:
        """Resume task (actual specification)

        Args:
            task_id: Task ID
        Returns:
            Dict[str, Any]: Operation result
        """
        try:
            result = await self.unified_service.start_download(task_id)
            return {
                "success": result,
                "message": "Task resumed successfully" if result else "Failed to resume task",
            }
        except Exception as e:
            self.logger.error(f"Resume task failed: {e}")
            return {"success": False, "message": f"Resume task failed: {str(e)}"}

    async def cancel_task(self, task_id: str) -> dict[str, Any]:
        """Cancel task (actual specification)

        Args:
            task_id: Task ID
        Returns:
            Dict[str, Any]: Operation result
        """
        try:
            result = await self.unified_service.cancel_download(task_id)
            return {
                "success": result,
                "message": "Task cancelled successfully" if result else "Failed to cancel task",
            }
        except Exception as e:
            self.logger.error(f"Cancel task failed: {e}")
            return {"success": False, "message": f"Cancel task failed: {str(e)}"}

    # ==================== Service status interface ====================
    async def get_service_status(self) -> dict[str, Any]:
        """Get service status (public interface)

        Returns:
            Dict[str, Any]: Service status information
        """
        try:
            result = await self.unified_service.get_service_status()
            # Adapt return format
            adapted_result = {
                "success": True,
                "status": result["status"],
                "active_tasks": result.get("active_tasks", 0),
                "total_tasks": result.get("total_tasks", 0),
                "system_load": result.get("system_load", {}),
                "data_handlers": result.get("data_handlers", {}),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Get service status failed: {e}")
            return {"success": False, "message": f"Get service status failed: {str(e)}"}

    async def list_tasks(self) -> dict[str, Any]:
        """List all tasks (public interface)

        Returns:
            Dict[str, Any]: Task list
        """
        try:
            result = await self.unified_service.list_resumable_tasks()
            # Adapt return format
            adapted_result = {
                "success": True,
                "tasks": [
                    {
                        "task_id": task.task_id,
                        "status": task.status.value,
                        "progress": task.progress,
                        "symbols_count": task.symbols_count,
                        "data_types": task.data_types,
                        "start_time": task.start_time.isoformat() if task.start_time else None,
                        "end_time": task.end_time.isoformat() if task.end_time else None,
                    }
                    for task in result
                ],
                "total_count": len(result),
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"List tasks failed: {e}")
            return {"success": False, "message": f"List tasks failed: {str(e)}"}

    async def cleanup_completed_tasks(self) -> dict[str, Any]:
        """Clean up completed tasks (public interface)

        Returns:
            Dict[str, Any]: Cleanup result
        """
        try:
            result = await self.unified_service.cleanup_completed_tasks()
            return {
                "success": True,
                "cleaned_count": result,
                "message": f"Cleaned up {result} completed tasks",
            }
        except Exception as e:
            self.logger.error(f"Cleanup completed tasks failed: {e}")
            return {"success": False, "message": f"Cleanup completed tasks failed: {str(e)}"}

    # ==================== Gap analysis interface ====================
    async def analyze_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime, data_types: list[str] | None = None
    ) -> dict[str, Any]:
        """Analyze data gaps (public interface)

        Args:
            symbols: Stock symbol list
            start_date: Start date
            end_date: End date
            data_types: Data type list (optional)

        Returns:
            Dict[str, Any]: Gap analysis result
        """
        try:
            # Use unified data type manager to get standard type
            if data_types is None:
                from share.types.data_types import DataType
                from zinfra.config.unified_data_type_manager import unified_data_type_manager
                # Get default data type list
                default_types = [DataType.STOCK, DataType.FUND_DATA, DataType.NEWS]
                data_types = [unified_data_type_manager.get_storage_key(dt) for dt in default_types]

            result = await self.unified_service.gap_analysis_service.analyze_gaps(
                symbols=symbols, start_date=start_date, end_date=end_date, data_types=data_types
            )
            # Adapt return format
            adapted_result = {
                "success": True,
                "gaps": [
                    {
                        "symbol": gap.symbol,
                        "data_type": gap.data_type,
                        "start_date": gap.start_date.isoformat(),
                        "end_date": gap.end_date.isoformat(),
                        "missing_days": gap.missing_days,
                    }
                    for gap in result.gaps
                ],
                "estimated_time_minutes": result.estimated_time_minutes,
                "estimated_volume_mb": result.estimated_volume_mb,
                "gate_decision": result.gate_decision.value if result.gate_decision else None,
            }
            return adapted_result
        except Exception as e:
            self.logger.error(f"Analyze data gaps failed: {e}")
            return {"success": False, "message": f"Analyze data gaps failed: {str(e)}"}

    # ==================== Resource management ====================
    async def close(self):
        """Close adapter and release resources"""
        try:
            await self.unified_service.close()
            self.logger.info("Data download adapter closed")
        except Exception as e:
            self.logger.error(f"Close adapter failed: {e}")

    # ==================== Unified download interface ====================
    def trigger_unified_download(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        use_full_market: bool = False,
        dry_run: bool = False,
        trace_id: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """触发指定数据类型的统一下载

        Args:
            data_type: 要下载的数据类型
            symbols: 符号列表（如果 use_full_market=True 则可选）
            use_full_market: 是否使用全市场符号
            dry_run: 是否执行试运行分析
            trace_id: 审计日志跟踪ID
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 包含详细信息的下载结果
        """
        # Generate trace_id if not provided
        if trace_id is None:
            from zinfra.base.audit import generate_trace_id
            trace_id = generate_trace_id()

        # Store original data type for audit logging
        original_data_type = data_type

        # Normalize data type using unified data type manager
        try:
            from zinfra.config.unified_data_type_manager import unified_data_type_manager
            normalized_type = unified_data_type_manager.normalize_type(data_type, trace_id=trace_id)
            if normalized_type:
                # Convert to storage key
                data_type = unified_data_type_manager.get_storage_key(normalized_type)
            else:
                self.logger.warning(f"无法转换的数据类型: {data_type}, 使用默认值")
        except ImportError:
            # Fallback to manual normalization if unified manager not available
            if isinstance(data_type, str):
                if data_type.lower() == "fund":
                    data_type = "fund_data"
                elif data_type.lower() == "index":
                    data_type = "index_daily"
            normalized_type = None

        # Enhanced audit logging for download trigger
        from zinfra.base.audit import audit_logger
        audit_logger.log(
            action="trigger_unified_download_start",
            resource="unified_data",
            details={
                "original_data_type": str(original_data_type),
                "normalized_data_type": normalized_type.name if normalized_type else None,
                "storage_key": data_type,
                "dry_run": dry_run,
                "use_full_market": use_full_market,
                "kwargs_keys": list(kwargs.keys()),
                "trace_id": trace_id,
                "stage": "start"
            }
        )

        try:
            from datetime import datetime, timedelta

            # Set date range
            end_date = datetime.now()
            start_date = end_date - timedelta(days=1095)  # 3 years

            # Get symbols based on data type and use_full_market flag
            if use_full_market:
                symbols = self._get_symbols_by_data_type(data_type, use_full_market=True)
            else:
                symbols = kwargs.get("symbols", [])

            # Remove symbols from kwargs to avoid duplication
            kwargs_without_symbols = {k: v for k, v in kwargs.items() if k != "symbols"}

            if dry_run:
                # Perform enhanced analysis
                analysis_result = self._analyze_download_requirements(
                    data_type=data_type,
                    symbols=symbols,
                    start_date=start_date,
                    end_date=end_date,
                    trace_id=trace_id,
                    **kwargs_without_symbols
                )

                # Audit log for analysis completion
                audit_logger.log(
                    action="trigger_unified_download_analysis_complete",
                    resource="unified_data",
                    details={
                        "analysis_result": analysis_result,
                        "trace_id": trace_id,
                        "stage": "analysis_complete"
                    }
                )

                # Add trace_id to dry_run result
                if isinstance(analysis_result, dict):
                    analysis_result["trace_id"] = trace_id
                return analysis_result
            else:
                # Perform actual download
                import asyncio

                # Map data types to download methods
                download_method_mapping = {
                    "stock": self.download_stock_data,
                    "fund_data": self.download_fund_data,
                    "index_daily": self.download_index_data,
                    "news": self.download_news_data,
                }

                download_method = download_method_mapping.get(data_type)
                if download_method:
                    result = asyncio.run(
                        download_method(symbols, start_date, end_date, **kwargs_without_symbols)
                    )

                    # Add metadata to result
                    if isinstance(result, dict):
                        result["data_type"] = data_type
                        result["original_input_type"] = str(original_data_type)
                        result["normalized_type"] = normalized_type.name if normalized_type else None
                        result["download_success_by_type"] = {data_type: result.get("success", False)}
                        result["trace_id"] = trace_id

                    # Audit log for download completion
                    audit_logger.log(
                        action="trigger_unified_download_complete",
                        resource="unified_data",
                        details={
                            "result": result,
                            "trace_id": trace_id,
                            "stage": "download_complete"
                        }
                    )

                    return result
                else:
                    # For unsupported data types, raise ValueError directly
                    raise ValueError(
                        f"不支持的数据类型 {data_type}，可用类型: {list(download_method_mapping.keys())}"
                    )

        except ValueError as ve:
            # ValueError should be raised directly without catching
            raise ve
        except Exception as e:
            # Enhanced error handling with audit logging
            from zinfra.base.audit import audit_logger
            audit_logger.log(
                action="trigger_unified_download_error",
                resource="unified_data",
                details={
                    "error": str(e),
                    "trace_id": trace_id,
                    "stage": "error"
                }
            )

            self.logger.error(f"触发统一下载失败: {e}")
            return {
                "error": str(e),
                "success": False,
                "message": f"下载失败: {str(e)}",
                "trace_id": trace_id,
            }

    def trigger_news_download(
        self,
        sources: list[str] | None = None,
        days_back: int = 1095,
        dry_run: bool = False,
        trace_id: str | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """触发新闻数据下载 (NewsDataDownloader 方法)

        Args:
            sources: 数据源列表
            days_back: 回溯天数
            dry_run: 是否执行试运行
            trace_id: 审计日志跟踪ID
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 包含详细信息的下载结果
        """
        # Generate trace_id if not provided
        if trace_id is None:
            from zinfra.base.audit import generate_trace_id
            trace_id = generate_trace_id()

        # Enhanced audit logging
        from zinfra.base.audit import audit_logger
        audit_logger.log(
            action="trigger_news_download_start",
            resource="news_data",
            details={
                "sources": sources,
                "days_back": days_back,
                "dry_run": dry_run,
                "trace_id": trace_id,
                "stage": "start"
            }
        )

        try:
            from datetime import datetime, timedelta

            # Set date range
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days_back)

            # Use market default symbols for news data
            symbols = ["market"]  # Use market default for news data

            if dry_run:
                # Perform enhanced analysis
                analysis_result = self._analyze_news_download_requirements(sources, start_date, end_date, trace_id)

                # Audit log for analysis completion
                audit_logger.log(
                    action="trigger_news_download_analysis_complete",
                    resource="news_data",
                    details={
                        "analysis_result": analysis_result,
                        "trace_id": trace_id,
                        "stage": "analysis_complete"
                    }
                )

                return analysis_result
            else:
                # Perform actual download
                import asyncio
                result = asyncio.run(
                    self.download_news_data(
                        symbols, start_date, end_date, sources=sources, **kwargs
                    )
                )

                # Add trace_id to result
                if isinstance(result, dict):
                    result["trace_id"] = trace_id

                # Audit log for download completion
                audit_logger.log(
                    action="trigger_news_download_complete",
                    resource="news_data",
                    details={
                        "result": result,
                        "trace_id": trace_id,
                        "stage": "download_complete"
                    }
                )

                return result

        except Exception as e:
            # Enhanced error handling with audit logging
            from zinfra.base.audit import audit_logger
            audit_logger.log(
                action="trigger_news_download_error",
                resource="news_data",
                details={
                    "error": str(e),
                    "trace_id": trace_id,
                    "stage": "error"
                }
            )

            self.logger.error(f"触发新闻下载失败: {e}")
            return {
                "error": str(e),
                "success": False,
                "message": f"新闻下载失败: {str(e)}",
                "trace_id": trace_id,
            }

    def _analyze_news_download_requirements(
        self,
        sources: list[str] | None,
        start_date: datetime,
        end_date: datetime,
        trace_id: str | None = None
    ) -> dict[str, Any]:
        """分析新闻下载需求

        Args:
            sources: 数据源列表
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 审计日志跟踪ID

        Returns:
            Dict[str, Any]: 分析结果
        """
        try:
            source_count = len(sources) if sources else 1
            days_count = (end_date - start_date).days

            return {
                "success": True,
                "message": f"需要下载 {source_count} 个源 {days_count} 天的新闻数据",
                "estimated_time": f"{source_count * 5} 分钟",
                "data_volume": f"{source_count * days_count} 篇文章",
                "trace_id": trace_id,
                "gap_analysis": {
                    "total_gaps": source_count,
                    "gaps": [
                        {
                            "source": source or "default",
                            "date_range": {
                                "start": start_date.strftime("%Y-%m-%d"),
                                "end": end_date.strftime("%Y-%m-%d"),
                            },
                        }
                        for source in (sources or ["default"])
                    ],
                },
            }
        except Exception as e:
            self.logger.error(f"分析新闻下载需求失败: {e}")
            return {
                "error": str(e),
                "success": False,
                "message": f"分析失败: {str(e)}",
                "trace_id": trace_id,
            }

    def _get_symbols_by_data_type(self, data_type: str, use_full_market: bool = True) -> list[str]:
        """根据数据类型获取符号列表

        Args:
            data_type: 数据类型，如 stock, fund_data, index_daily
            use_full_market: 是否使用全市场数据

        Returns:
            List[str]: 符号列表
        """
        try:
            from contracts.symbol_service_contracts import SymbolServiceConfig
            from zservices.data.unified_symbol_service import UnifiedSymbolService

            symbol_service = UnifiedSymbolService()
            config = SymbolServiceConfig(
                lightweight_mode=not use_full_market,  # 全市场模式是否开启
                filter_st_stocks=not use_full_market,  # 全市场模式是否过滤ST股票
                config_manager=getattr(self, "config_manager", None),
            )

            # 根据数据类型获取规则
            if data_type in ["stock", "fund_data"]:
                # 股票和基金数据可以使用股票符号
                result = symbol_service.get_stock_symbols(config)
                symbol_type_desc = "股票"
            elif data_type in ["index_daily", "index"]:
                # 指数数据使用指数符号
                result = symbol_service.get_index_symbols(config)
                symbol_type_desc = "指数"
            else:
                # 其他数据类型默认使用股票符号
                self.logger.warning(f"未知的数据类型: {data_type}, 使用股票符号")
                result = symbol_service.get_stock_symbols(config)
                symbol_type_desc = "股票（默认）"

            if not result.symbols:
                self.logger.warning(f"获取的{symbol_type_desc}列表为空")
                return []

            self.logger.info(f"获取了{result.total_count}个{symbol_type_desc}符号用于{data_type}")
            return result.symbols

        except Exception as e:
            self.logger.error(f"获取{data_type}数据类型符号列表失败: {e}")
            return []

    def _get_full_market_symbols(self) -> list[str]:
        """获取全市场符号列表

        Returns:
            List[str]: 股票符号列表
        """
        return self._get_symbols_by_data_type("stock", use_full_market=True)

    def _analyze_download_requirements(
        self,
        data_type: str,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        trace_id: str | None = None,
        **kwargs
    ) -> dict[str, Any]:
        """分析下载需求，调用catalog服务的方法

        Args:
            data_type: 数据类型
            symbols: 股票符号列表
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 追踪ID，用于审计
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 分析结果
        """
        try:

            from zinfra.base.audit import audit_logger, generate_trace_id

            # 生成追踪ID
            if trace_id is None:
                trace_id = generate_trace_id()

            # 审计日志记录分析开始
            audit_logger.log(
                action="download_requirements_analysis_start",
                resource="gap_analysis",
                details={
                    "data_type": data_type,
                    "symbols_count": len(symbols),
                    "date_range": {
                        "start": start_date.strftime("%Y-%m-%d"),
                        "end": end_date.strftime("%Y-%m-%d"),
                    },
                    "trace_id": trace_id,
                    "stage": "gap_analysis_start"
                }
            )

            # 使用Gap分析服务
            if hasattr(self, 'gap_analysis_service') and self.gap_analysis_service:
                gap_result = self.gap_analysis_service.analyze_gaps(
                    data_type=data_type,
                    symbols=symbols,
                    start_date=start_date,
                    end_date=end_date,
                    **kwargs
                )

                # 审计日志记录Gap分析完成
                audit_logger.log(
                    action="gap_analysis_complete",
                    resource="gap_analysis",
                    details={
                        "gap_result": gap_result,
                        "trace_id": trace_id,
                        "stage": "gap_analysis_complete"
                    }
                )

                # 构建分析结果
                analysis_result = {
                    "success": True,
                    "message": f"分析完成，数据类型: {data_type}",
                    "data_type": data_type,
                    "symbols_count": len(symbols),
                    "date_range": {
                        "start": start_date.strftime("%Y-%m-%d"),
                        "end": end_date.strftime("%Y-%m-%d"),
                    },
                    "gap_analysis": gap_result,
                    "trace_id": trace_id,
                    "dry_run": True,
                }

                return analysis_result
            else:
                # 如果没有Gap分析服务，返回基本分析结果
                self.logger.warning("Gap分析服务不可用，返回基本分析结果")
                return {
                    "success": True,
                    "message": f"基本分析完成，数据类型: {data_type}",
                    "data_type": data_type,
                    "symbols_count": len(symbols),
                    "date_range": {
                        "start": start_date.strftime("%Y-%m-%d"),
                        "end": end_date.strftime("%Y-%m-%d"),
                    },
                    "gap_analysis": {"warning": "Gap分析服务不可用"},
                    "trace_id": trace_id,
                    "dry_run": True,
                }

        except Exception as e:
            # 审计日志记录分析错误
            from zinfra.base.audit import audit_logger
            audit_logger.log(
                action="download_requirements_analysis_error",
                resource="gap_analysis",
                details={
                    "error": str(e),
                    "trace_id": trace_id,
                    "stage": "analysis_error"
                }
            )

            self.logger.error(f"分析下载需求失败: {e}")
            return {
                "error": str(e),
                "success": False,
                "message": f"分析失败: {str(e)}",
                "trace_id": trace_id,
            }


# ==================== Global adapter instance ====================
_global_adapter: DataDownloadAdapter | None = None


def get_global_adapter() -> DataDownloadAdapter | None:
    """Get global adapter instance
    Returns:
        DataDownloadAdapter | None: Adapter instance
    """
    return _global_adapter


def set_global_adapter(adapter: DataDownloadAdapter):
    """Set global adapter instance
    Args:
        adapter: Adapter instance
    """
    global _global_adapter
    _global_adapter = adapter
