#!/usr/bin/env python3
"""UnifiedDataDownloader 治理适配器
将现有的UnifiedDataDownloader包装为符合ServiceGovernanceBase标准的治理服务
提供统一的配置管理、审计日志和健康检查能力

设计原则:
1. 最小入侵: 不修改原有UnifiedDataDownloader代码
2. 向后兼容: 保持原有接口不变
3. 治理增强: 添加标准化的治理能力
4. 性能优化: 避免重复初始化和资源浪费
"""

from datetime import datetime
from typing import TypedDict

from share.types import DataType, ServiceHealthStatus
from zcore.rules.governance.service_base import (
    ServiceGovernanceBase,
    _AuditServiceLike,
    _ConfigManagerLike,
)
from zinfra.base.audit import generate_trace_id
from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir
from zservices.data.download_facade import DataDownloadFacade


class _DownloadMetrics(TypedDict):
    total_downloads: int
    successful_downloads: int
    failed_downloads: int
    last_download_time: str | None
    average_download_time: float
    total_download_time: float


JsonDict = dict[str, object]
from zservices.monitoring.data_status_checker import DataStatusChecker

ADAPTER_OPERATION_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class UnifiedDataDownloaderAdapter(ServiceGovernanceBase):
    """UnifiedDataDownloader 治理适配器
    将UnifiedDataDownloader包装为标准化的治理服务, 提供:
    - 统一配置管理
    - 标准化审计日志
    - 健康状态监控
    - 服务生命周期管理
    """

    def __init__(
        self,
        service_name: str = "unified_data_downloader",
        config_manager: _ConfigManagerLike | None = None,
        *,
        audit_service: _AuditServiceLike | None = None,
    ) -> None:
        """初始化适配器
        Args:
            service_name: 服务名称
            config_manager: 配置管理器
        """
        super().__init__(service_name, config_manager, audit_service=audit_service)

        # 延迟初始化 Facade（新下载管道入口）, 避免循环依赖
        self._facade: DataDownloadFacade | None = None
        self._initialization_error: Exception | None = None
        self._status_checker: DataStatusChecker | None = None

        # 服务特定配置
        self._service_config = {
            "health_check_interval": self.get_config(
                "services.unified_data_downloader.health_check_interval",
                300,
            ),
            "max_retry_attempts": self.get_config(
                "services.unified_data_downloader.max_retry_attempts",
                3,
            ),
            "timeout_seconds": self.get_config(
                "services.unified_data_downloader.timeout_seconds",
                3600,
            ),
            "enable_validation": self.get_config(
                "services.unified_data_downloader.enable_validation",
                True,
            ),
        }

        # 性能监控指标
        self._metrics: _DownloadMetrics = {
            "total_downloads": 0,
            "successful_downloads": 0,
            "failed_downloads": 0,
            "last_download_time": None,
            "average_download_time": 0.0,
            "total_download_time": 0.0,
        }

        self.logger.info("UnifiedDataDownloader适配器初始化完成: %s", service_name)

    def get_config(self, key: str, default: object | None = None) -> object:
        """获取配置值"""
        if self.config_manager:
            return self.config_manager.get_config(key, default)
        return default

    def _get_facade(self) -> DataDownloadFacade:
        """获取 DataDownloadFacade 实例（延迟初始化）
        Returns:
            DataDownloadFacade 实例

        Raises:
            RuntimeError: 如果初始化失败

        """
        if self._facade is None and self._initialization_error is None:
            try:
                self.logger.info("正在初始化 DataDownloadFacade...")
                self._facade = DataDownloadFacade()

                # 审计服务初始化
                self.audit_operation(
                    operation="service_initialization",
                    data={
                        "service_type": "DataDownloadFacade",
                        "initialization_time": datetime.now().isoformat(),
                        "config_keys": list(self._service_config.keys()),
                    },
                )

                self.logger.info("DataDownloadFacade 初始化成功")

            except ADAPTER_OPERATION_EXCEPTIONS as e:
                self._initialization_error = e
                self.logger.error("DataDownloadFacade 初始化失败: %s", e)

                # 审计初始化失败
                self.audit_exception(
                    exception=e,
                    operation="service_initialization",
                    additional_data={"service_type": "DataDownloadFacade"},
                )

                raise RuntimeError(f"DataDownloadFacade 初始化失败: {e}") from e

        if self._initialization_error:
            raise RuntimeError(f"DataDownloadFacade 初始化失败: {self._initialization_error}")

        if self._facade is None:
            raise RuntimeError("DataDownloadFacade 未初始化")

        return self._facade

    def _get_status_checker(self) -> DataStatusChecker:
        if self._status_checker is None:
            data_dir = resolve_data_dir(default=DEFAULT_DATA_DIR)
            self._status_checker = DataStatusChecker(
                data_dir=data_dir, config_manager=self.config_manager
            )
        return self._status_checker

    def _perform_health_check(self) -> JsonDict:
        """执行具体的健康检查逻辑

        Returns:
            健康状态信息字典

        """
        try:
            # 检查 Facade 是否可用
            downloader = self._get_facade()

            # 基本健康检查
            health_info: JsonDict = {
                "status": ServiceHealthStatus.HEALTHY,
                "downloader_available": downloader is not None,
                "metrics": self._metrics.copy(),
                "config": self._service_config.copy(),
                "check_time": datetime.now().isoformat(),
                "details": {
                    "service_name": self.service_name,
                    "initialized": self._initialized,
                    "downloader_type": type(downloader).__name__ if downloader else None,
                },
            }

            return health_info

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            return {
                "status": ServiceHealthStatus.UNHEALTHY,
                "error": str(e),
                "check_time": datetime.now().isoformat(),
                "details": {
                    "service_name": self.service_name,
                    "initialized": self._initialized,
                    "error_type": type(e).__name__,
                },
            }

    def download_stock_data(
        self,
        symbols: list[str],
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        **kwargs: object,
    ) -> JsonDict:
        """下载股票数据（带治理增强）
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            下载结果

        """
        trace_id = generate_trace_id()
        start_time = datetime.now()

        try:
            # 参数验证
            if not symbols:
                raise ValueError("股票代码列表不能为空")

            # 审计下载开始
            self.audit_operation(
                operation="download_stock_data_start",
                data={
                    "symbols_count": len(symbols),
                    "start_date": start_date.isoformat() if start_date else None,
                    "end_date": end_date.isoformat() if end_date else None,
                    "additional_params": list(kwargs.keys()),
                },
                trace_id=trace_id,
            )

            if start_date is not None or end_date is not None:
                raise ValueError(
                    "Date-range download is not supported in the new download pipeline facade; "
                    "use UnifiedDataDownloadService APIs instead.",
                )

            facade = self._get_facade()
            raw = facade.download_stock_data(
                symbols=symbols,
                use_full_market=False,
                dry_run=bool(kwargs.get("dry_run", False)),
                trace_id=trace_id,
            )
            status = raw.get("status", "unknown")
            result: JsonDict = {
                "success": status in {"completed", "dry_run"},
                "status": status,
                "symbols_count": len(symbols),
                "errors": [raw.get("error_message")] if raw.get("error_message") else [],
                "result": raw,
            }

            # 更新性能指标
            download_time = (datetime.now() - start_time).total_seconds()
            success_raw = result.get("success", False)
            self._update_metrics(
                success=success_raw if isinstance(success_raw, bool) else False,
                download_time=download_time,
            )

            # 审计下载结果
            self.audit_operation(
                operation="download_stock_data_complete",
                data={
                    "success": result.get("success", False),
                    "symbols_count": result.get("symbols_count", 0),
                    "download_time_seconds": download_time,
                    "errors": result.get("errors", []),
                },
                trace_id=trace_id,
            )

            return result

        except ADAPTER_OPERATION_EXCEPTIONS as e:
            # 更新失败指标
            download_time = (datetime.now() - start_time).total_seconds()
            self._update_metrics(success=False, download_time=download_time)

            # 审计异常
            self.audit_exception(
                exception=e,
                operation="download_stock_data",
                trace_id=trace_id,
                additional_data={
                    "symbols_count": len(symbols) if symbols else 0,
                    "download_time_seconds": download_time,
                },
            )

            return {
                "success": False,
                "message": f"股票数据下载失败: {e!s}",
                "symbols_count": len(symbols) if symbols else 0,
                "errors": [str(e)],
            }

    def analyze_data_gaps(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        data_type: str = "stock",
    ) -> JsonDict:
        """分析数据缺口（带治理增强）
        Args:
            symbols: 股票代码列表
            use_full_market: 是否使用全量市场数据
            data_type: 数据类型

        Returns:
            缺口分析结果

        """
        trace_id = generate_trace_id()

        try:
            # 审计缺口分析开始
            self.audit_operation(
                operation="analyze_data_gaps_start",
                data={
                    "symbols_count": len(symbols) if symbols else 0,
                    "use_full_market": use_full_market,
                    "data_type": data_type,
                },
                trace_id=trace_id,
            )

            data_type_key = (data_type or "stock").lower()
            mapping: dict[str, DataType] = {
                "stock": DataType.STOCK,
                "stock_daily": DataType.STOCK,
                "fund": DataType.FUND_DATA,
                "fund_data": DataType.FUND_DATA,
                "index": DataType.INDEX_DAILY,
            }
            if data_type_key not in mapping:
                raise ValueError(f"Unsupported data_type: {data_type!r}")

            facade = self._get_facade()
            result = facade.analyze_data_gaps(
                data_type=mapping[data_type_key],
                symbols=symbols,
                use_full_market=use_full_market,
                trace_id=trace_id,
            )
            result_payload: JsonDict = {str(key): value for key, value in result.items()}
            diagnosis = result_payload.get("diagnosis")
            diagnosis_status = (
                str(diagnosis.get("status", "unknown")) if isinstance(diagnosis, dict) else "unknown"
            )

            # 审计分析结果
            self.audit_operation(
                operation="analyze_data_gaps_complete",
                data={
                    "total_symbols": result_payload.get("total_symbols", 0),
                    "total_gaps": result_payload.get("total_gaps", 0),
                    "estimated_time": result_payload.get("estimated_time", 0),
                    "diagnosis_status": diagnosis_status,
                },
                trace_id=trace_id,
            )

            return result_payload

        except ADAPTER_OPERATION_EXCEPTIONS as e:
            # 审计异常
            self.audit_exception(
                exception=e,
                operation="analyze_data_gaps",
                trace_id=trace_id,
                additional_data={"data_type": data_type, "use_full_market": use_full_market},
            )

            raise

    def get_data_status(self) -> JsonDict:
        """获取数据状态（带治理增强）

        Returns:
            数据状态信息

        """
        try:
            raw = self._get_status_checker().check()
            status: JsonDict = {
                "total_files": raw.get("file_count", 0),
                "latest_date": raw.get("latest_update", raw.get("last_check", "unknown")),
                "details": raw,
            }

            # 审计状态查询
            self.audit_operation(
                operation="get_data_status",
                data={
                    "total_files": status.get("total_files", 0),
                    "latest_date": status.get("latest_date", "unknown"),
                    "has_error": "error" in status,
                },
            )

            return status

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.audit_exception(exception=e, operation="get_data_status")
            raise

    def _update_metrics(self, success: bool, download_time: float) -> None:
        """更新性能指标

        Args:
            success: 是否成功
            download_time: 下载耗时（秒）

        """
        self._metrics["total_downloads"] += 1
        self._metrics["last_download_time"] = datetime.now().isoformat()
        self._metrics["total_download_time"] += float(download_time)

        if success:
            self._metrics["successful_downloads"] += 1
        else:
            self._metrics["failed_downloads"] += 1

        # 计算平均下载时间
        total_downloads = self._metrics["total_downloads"]
        if total_downloads > 0:
            self._metrics["average_download_time"] = self._metrics["total_download_time"] / total_downloads

    def get_metrics(self) -> JsonDict:
        """获取服务性能指标

        Returns:
            性能指标字典

        """
        return dict(self._metrics.copy())

    def shutdown(self) -> None:
        """关闭服务"""
        self._perform_shutdown()

    def _perform_shutdown(self) -> None:
        """执行具体的关闭逻辑"""
        try:
            if self._facade:
                # facade 不维护可取消任务ID；保留向后兼容行为（无任务可取消）
                _ = False

                # 审计服务关闭
                self.audit_operation(
                    operation="service_shutdown",
                    data={
                        "shutdown_time": datetime.now().isoformat(),
                        "final_metrics": self._metrics.copy(),
                    },
                )

            self.logger.info("服务 %s 已关闭", self.service_name)

        except ADAPTER_OPERATION_EXCEPTIONS as e:
            self.logger.error("关闭服务时出错: %s", e)
            self.audit_exception(exception=e, operation="service_shutdown")
