"""UnifiedDataDownloader 管理适配器

将现有的UnifiedDataDownloader 包装为标准ServiceGovernanceBase 服务
提供统一配置管理和审计日志、健康检查等功能
设计原则:
1. 轻量接入:不修改原有UnifiedDataDownloader代码
2. 向后兼容:保持原有接口不变
3. 管理增强:添加标准的管理能力
4. 优雅优化:支持适配器初始化和资源管理
"""

import importlib
from datetime import datetime
from typing import Any

# 修复导入路径
from zinfra.base.audit import generate_trace_id

# 使用动态导入避免架构违规
try:
    unified_data_downloader_module = importlib.import_module(
        "zservices.service_interfaces.unified_data_downloader",
    )
    UnifiedDataDownloader = unified_data_downloader_module.UnifiedDataDownloader
except ImportError as e:
    raise ImportError(
        "Missing dependency: zservices.service_interfaces.unified_data_downloader. "
        "This adapter requires the UnifiedDataDownloader shim to be importable (no silent downgrade).",
    ) from e

try:
    service_base_module = importlib.import_module("zservices.governance.service_base")
    ServiceGovernanceBase = service_base_module.ServiceGovernanceBase
    ServiceHealthStatus = service_base_module.ServiceHealthStatus
except ImportError as e:
    raise ImportError(
        "Missing dependency: zservices.governance.service_base. "
        "This adapter requires governance base types to be importable (no silent downgrade).",
    ) from e


class UnifiedDataDownloaderAdapter(ServiceGovernanceBase):
    """UnifiedDataDownloader 管理适配器

    将UnifiedDataDownloader 包装为标准化服务,提供:
    - 统一配置管理
    - 标准审计日志
    - 健康状态监控
    - 服务生命周期管理
    """

    def __init__(
        self,
        service_name: str = "unified_data_downloader",
        config_manager=None,
    ):
        """初始化适配器

        Args:
            service_name: 服务名称
            config_manager: 配置管理器

        """
        super().__init__(service_name, config_manager)
        # 延迟初始化原始服务,避免循环依赖
        self._downloader: UnifiedDataDownloader | None = None
        self._initialization_error: Exception | None = None
        # 服务特定配置
        self._service_config = {
            "health_check_interval": self.get_config_value(
                "services.unified_data_downloader.health_check_interval",
                300,
            ),
            "max_retry_attempts": self.get_config_value(
                "services.unified_data_downloader.max_retry_attempts",
                3,
            ),
            "timeout_seconds": self.get_config_value(
                "services.unified_data_downloader.timeout_seconds",
                3600,
            ),
            "enable_validation": self.get_config_value(
                "services.unified_data_downloader.enable_validation",
                True,
            ),
        }
        # 更新控制指标
        self._metrics = {
            "total_downloads": 0,
            "successful_downloads": 0,
            "failed_downloads": 0,
            "last_download_time": None,
            "average_download_time": 0.0,
            "total_download_time": 0.0,
        }
        self.logger.info(f"UnifiedDataDownloader 适配器初始化完成: {service_name}")

    def get_config(self, key: str, default=None):
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值

        """
        if self.config_manager:
            return self.config_manager.get_config_value(key, default)
        return default

    def _get_downloader(self) -> UnifiedDataDownloader:
        """获取UnifiedDataDownloader实例 延迟初始化

        Returns:
            UnifiedDataDownloader实例

        Raises:
            RuntimeError: 如果初始化失败

        """
        if self._downloader is None and self._initialization_error is None:
            try:
                self.logger.info("正在初始化UnifiedDataDownloader...")
                # 使用具体实现类而不是抽象类
                # 修复导入路径
                self._downloader = UnifiedDataDownloader(config_manager=self.config_manager)
                # 审计服务初始化
                self.audit_operation(
                    operation="service_initialization",
                    data={
                        "service_type": "UnifiedDataDownloader",
                        "initialization_time": datetime.now().isoformat(),
                        "config_keys": list(self._service_config.keys()),
                    },
                )
                self.logger.info("UnifiedDataDownloader 初始化成功")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"UnifiedDataDownloader 初始化失败: {e}")
                # 审计初始化失败
                self.audit_exception(
                    exception=e,
                    operation="service_initialization",
                    additional_data={"service_type": "UnifiedDataDownloader"},
                )
                raise RuntimeError(f"UnifiedDataDownloader 初始化失败: {e}") from e
        if self._initialization_error:
            raise RuntimeError(f"UnifiedDataDownloader 初始化失败: {self._initialization_error}")
        # 确保返回非None值
        if self._downloader is None:
            raise RuntimeError("UnifiedDataDownloader 未正确初始化")
        return self._downloader

    def _perform_health_check(self) -> dict[str, Any]:
        """具体健康检查逻辑

        Returns:
            健康状态信息

        """
        try:
            # 检查下载器可用性
            downloader = self._get_downloader()
            # 基本健康检查
            health_info = {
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
        except Exception as e:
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
        **kwargs,
    ) -> dict[str, Any]:
        """下载股票数据 带管理增强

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
            # 获取下载器并下载
            downloader = self._get_downloader()
            # 使用getattr安全调用方法
            download_method = getattr(downloader, "download_stock_data", None)
            if download_method is None:
                raise AttributeError("下载器不支持 download_stock_data 方法")
            result = download_method(symbols, start_date, end_date, **kwargs)
            # 更新指标
            download_time = (datetime.now() - start_time).total_seconds()
            self._update_metrics(success=result.get("success", False), download_time=download_time)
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
        except Exception as e:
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
    ) -> dict:
        """分析数据缺口 带管理增强

        Args:
            symbols: 股票代码列表
            use_full_market: 是否使用全市场数据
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
            # 缺口分析
            downloader = self._get_downloader()
            # 使用getattr安全调用方法
            analyze_method = getattr(downloader, "analyze_data_gaps", None)
            if analyze_method is None:
                raise AttributeError("下载器不支持 analyze_data_gaps 方法")
            result = analyze_method(symbols, use_full_market, data_type)
            # 审计分析结果
            self.audit_operation(
                operation="analyze_data_gaps_complete",
                data={
                    "total_symbols": result.get("total_symbols", 0),
                    "total_gaps": result.get("total_gaps", 0),
                    "estimated_time": result.get("estimated_time", 0),
                    "diagnosis_status": result.get("diagnosis", {}).get("status", "unknown"),
                },
                trace_id=trace_id,
            )
            return result
        except Exception as e:
            # 审计异常
            self.audit_exception(
                exception=e,
                operation="analyze_data_gaps",
                trace_id=trace_id,
                additional_data={"data_type": data_type, "use_full_market": use_full_market},
            )
            raise

    def get_data_status(self) -> dict:
        """获取数据状态(健康报告)

        Returns:
            数据状态信息

        """
        try:
            downloader = self._get_downloader()
            # 使用getattr安全调用方法
            status_method = getattr(downloader, "get_data_status", None)
            if status_method is None:
                raise AttributeError("下载器不支持 get_data_status 方法")
            status = status_method()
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
        except Exception as e:
            self.audit_exception(exception=e, operation="get_data_status")
            raise

    def _update_metrics(self, success: bool, download_time: float):
        """更新下载指标

        Args:
            success: 是否成功
            download_time: 下载耗时

        """
        self._metrics["total_downloads"] += 1
        self._metrics["last_download_time"] = datetime.now().isoformat()
        self._metrics["total_download_time"] += download_time
        if success:
            self._metrics["successful_downloads"] += 1
        else:
            self._metrics["failed_downloads"] += 1
        # 计算平均下载时间
        if self._metrics["total_downloads"] > 0:
            self._metrics["average_download_time"] = (
                self._metrics["total_download_time"] / self._metrics["total_downloads"]
            )

    def get_metrics(self) -> dict[str, Any]:
        """获取服务下载指标

        Returns:
            下载指标字典

        """
        return self._metrics.copy()

    def shutdown(self):
        """关闭服务"""
        try:
            if self._downloader:
                # 使用getattr安全调用方法
                stop_method = getattr(self._downloader, "stop_current_task", None)
                if stop_method:
                    stop_method()
                # 审计服务关闭
                self.audit_operation(
                    operation="service_shutdown",
                    data={
                        "shutdown_time": datetime.now().isoformat(),
                        "final_metrics": self._metrics.copy(),
                    },
                )
            self.logger.info(f"服务 {self.service_name} 已关闭")
        except Exception as e:
            self.logger.error(f"关闭服务异常: {e}")
            self.audit_exception(exception=e, operation="service_shutdown")
