#!/usr/bin/env python3
"""DataOperationService 治理适配器
将现有的DataOperationService包装为符合ServiceGovernanceBase标准的治理服务
提供统一的配置管理、审计日志和健康检查能力

设计原则:
1. 最小入侵: 不修改原有DataOperationService代码
2. 向后兼容: 保持原有接口不变
3. 治理增强: 添加标准化的治理能力
4. 性能优化: 避免重复初始化和资源浪费
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol, TypedDict, TypeVar, cast, overload

from zinfra.base.audit import generate_trace_id
from zservices.governance.service_base import (
    JsonDict,
    ServiceGovernanceBase,
    ServiceHealthStatus,
    _ConfigManagerLike,
)

DATA_OPERATION_SERVICE_ADAPTER_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
_T = TypeVar("_T")
_GovernedResult = TypeVar("_GovernedResult", bool, JsonDict)


class _OperationMetrics(TypedDict):
    total_operations: int
    successful_operations: int
    failed_operations: int
    last_operation_time: str | None
    average_operation_time: float
    total_operation_time: float
    operations_by_type: dict[str, int]


class _DataOperationServiceLike(Protocol):
    def __init__(self, config_manager: _ConfigManagerLike | None = None) -> None: ...

    is_initialized: bool

    def check_data_status(self) -> JsonDict: ...

    def check_task_status(self) -> JsonDict: ...

    def stop_task_manager(self) -> None: ...

    def trigger_full_load_async(self, years: int = 3) -> bool: ...

    def trigger_incremental_update_async(
        self,
        data_status: JsonDict | None = None,
    ) -> bool: ...

    def trigger_unified_download(
        self,
        dry_run: bool,
        trace_id: str | None = None,
    ) -> JsonDict: ...


def _json_dict(payload: Mapping[str, object]) -> JsonDict:
    return {str(key): value for key, value in payload.items()}


def _load_data_operation_service_class() -> type[_DataOperationServiceLike]:
    """Load the wrapped service at first use while keeping a patchable test seam."""
    from zservices.data.data_operation_service import DataOperationService

    return cast(type[_DataOperationServiceLike], DataOperationService)


class DataOperationServiceAdapter(ServiceGovernanceBase):
    """DataOperationService 治理适配器
    将DataOperationService包装为标准化的治理服务, 提供:
    - 统一配置管理
    - 标准化审计日志
    - 健康状态监控
    - 服务生命周期管理
    - 操作性能监控
    """

    def __init__(
        self,
        service_name: str = "data_operation_service",
        config_manager: _ConfigManagerLike | None = None,
    ) -> None:
        """初始化适配器
        Args:
            service_name: 服务名称
            config_manager: 配置管理器
        """
        super().__init__(service_name, config_manager)

        # 延迟初始化原始服务，避免适配器构造时触发重依赖。
        self._service: _DataOperationServiceLike | None = None
        self._initialization_error: Exception | None = None

        # 服务特定配置
        self._service_config = {
            "health_check_interval": self.get_config(
                "services.data_operation_service.health_check_interval",
                300,
            ),
            "max_retry_attempts": self.get_config(
                "services.data_operation_service.max_retry_attempts",
                3,
            ),
            "timeout_seconds": self.get_config(
                "services.data_operation_service.timeout_seconds",
                1800,
            ),
            "enable_performance_monitoring": self.get_config(
                "services.data_operation_service.enable_performance_monitoring",
                True,
            ),
        }

        # 操作性能监控指标
        self._metrics: _OperationMetrics = {
            "total_operations": 0,
            "successful_operations": 0,
            "failed_operations": 0,
            "last_operation_time": None,
            "average_operation_time": 0.0,
            "total_operation_time": 0.0,
            "operations_by_type": {
                "full_load": 0,
                "incremental_update": 0,
                "unified_download": 0,
                "status_check": 0,
            },
        }

        self.logger.info("DataOperationService适配器初始化完成: %s", service_name)

    @staticmethod
    def _start_governed_operation(trace_id: str | None = None) -> tuple[str, datetime]:
        actual_trace_id = trace_id or generate_trace_id()
        return actual_trace_id, datetime.now()

    def _handle_governed_operation_exception(
        self,
        *,
        operation_type: str,
        operation: str,
        start_time: datetime,
        exception: Exception,
        trace_id: str | None = None,
        additional_data: Mapping[str, object] | None = None,
    ) -> None:
        operation_time = (datetime.now() - start_time).total_seconds()
        self._update_metrics(operation_type, success=False, operation_time=operation_time)
        payload: JsonDict = {"operation_time_seconds": operation_time}
        if additional_data:
            payload.update(additional_data)
        self.audit_exception(
            exception=exception,
            operation=operation,
            trace_id=trace_id,
            additional_data=payload,
        )

    def _execute_lightweight_service_call(
        self,
        operation_name: str,
        action: Callable[[_DataOperationServiceLike], _T],
    ) -> _T:
        service = self._get_service()
        try:
            return action(service)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.audit_exception(exception=e, operation=operation_name)
            raise

    def _execute_monitored_service_call(
        self,
        *,
        operation_name: str,
        operation_type: str,
        action: Callable[[_DataOperationServiceLike], _T],
        audit_success: Callable[[_T, float], None] | None = None,
    ) -> _T:
        start_time = datetime.now()

        try:
            service = self._get_service()
            result = action(service)

            operation_time = (datetime.now() - start_time).total_seconds()
            self._update_metrics(operation_type, success=True, operation_time=operation_time)

            if audit_success is not None:
                audit_success(result, operation_time)

            return result

        except DATA_OPERATION_SERVICE_ADAPTER_EXCEPTIONS as e:
            operation_time = (datetime.now() - start_time).total_seconds()
            self._update_metrics(operation_type, success=False, operation_time=operation_time)
            self.audit_exception(
                exception=e,
                operation=operation_name,
                additional_data={"operation_time_seconds": operation_time},
            )
            raise

    @overload
    def _execute_governed_operation(
        self,
        *,
        operation_name: str,
        operation_type: str,
        start_audit_operation: str,
        start_audit_data: Mapping[str, object],
        success_audit_operation: str,
        success_audit_data_builder: Callable[[bool, float], JsonDict],
        action: Callable[[_DataOperationServiceLike, str], bool],
        trace_id: str | None = None,
        exception_data: Mapping[str, object] | None = None,
    ) -> bool: ...

    @overload
    def _execute_governed_operation(
        self,
        *,
        operation_name: str,
        operation_type: str,
        start_audit_operation: str,
        start_audit_data: Mapping[str, object],
        success_audit_operation: str,
        success_audit_data_builder: Callable[[JsonDict, float], JsonDict],
        action: Callable[[_DataOperationServiceLike, str], JsonDict],
        trace_id: str | None = None,
        exception_data: Mapping[str, object] | None = None,
    ) -> JsonDict: ...

    def _execute_governed_operation(
        self,
        *,
        operation_name: str,
        operation_type: str,
        start_audit_operation: str,
        start_audit_data: Mapping[str, object],
        success_audit_operation: str,
        success_audit_data_builder: Callable[[_GovernedResult, float], JsonDict],
        action: Callable[[_DataOperationServiceLike, str], _GovernedResult],
        trace_id: str | None = None,
        exception_data: Mapping[str, object] | None = None,
    ) -> _GovernedResult:
        trace_id, start_time = self._start_governed_operation(trace_id)

        try:
            self.audit_operation(
                operation=start_audit_operation,
                data=start_audit_data,
                trace_id=trace_id,
            )

            service = self._get_service()
            result = action(service, trace_id)

            operation_time = (datetime.now() - start_time).total_seconds()
            success = bool(result) if isinstance(result, bool) else bool(result.get("success", False))
            self._update_metrics(operation_type, success=success, operation_time=operation_time)

            self.audit_operation(
                operation=success_audit_operation,
                data=success_audit_data_builder(result, operation_time),
                trace_id=trace_id,
            )
            return result

        except DATA_OPERATION_SERVICE_ADAPTER_EXCEPTIONS as e:
            self._handle_governed_operation_exception(
                operation_type=operation_type,
                operation=operation_name,
                start_time=start_time,
                exception=e,
                trace_id=trace_id,
                additional_data=exception_data,
            )
            raise

    @staticmethod
    def _build_health_check_status_details(
        data_status: JsonDict,
        task_status: JsonDict,
    ) -> tuple[ServiceHealthStatus, JsonDict]:
        if "error" in data_status or task_status.get("status") == "error":
            return (
                ServiceHealthStatus.DEGRADED,
                {
                    "data_status_error": data_status.get("error"),
                    "task_status": task_status.get("status", "unknown"),
                    "task_error": task_status.get("error"),
                },
            )

        return (
            ServiceHealthStatus.HEALTHY,
            {
                "data_status": "正常",
                "task_status": task_status.get("status", "idle"),
                "data_summary": {
                    "total_files": data_status.get("total_files", 0),
                    "latest_date": data_status.get("latest_date", "unknown"),
                    "coverage_days": data_status.get("coverage_days", 0),
                },
            },
        )

    def _initialize_service(self) -> bool:
        """初始化DataOperationService实例

        Returns:
            bool: 初始化是否成功

        """
        try:
            # 确保DataOperationService已初始化
            service = self._get_service()
            # BaseManager/UnifiedManager 的初始化状态是属性（bool），不是可调用方法
            return bool(getattr(service, "is_initialized", False))
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("DataOperationService适配器初始化失败: %s", e)
            return False

    def get_config(self, key: str, default: object | None = None) -> object:
        """获取配置值"""
        if self.config_manager:
            return self.config_manager.get_config(key, default)
        return default

    def _get_service(self) -> _DataOperationServiceLike:
        """获取DataOperationService实例（延迟初始化）
        Returns:
            DataOperationService实例

        Raises:
            RuntimeError: 如果初始化失败

        """
        if self._service is None and self._initialization_error is None:
            try:
                DataOperationService = _load_data_operation_service_class()
                self.logger.info("正在初始化DataOperationService...")
                self._service = DataOperationService(config_manager=self.config_manager)

                # 确保DataOperationService已正确初始化
                # 统一口径：BaseManager/UnifiedManager 使用 `is_initialized: bool` 属性
                if not bool(getattr(self._service, "is_initialized", False)):
                    raise RuntimeError("DataOperationService初始化状态异常")

                # 审计服务初始化
                self.audit_operation(
                    operation="service_initialization",
                    data={
                        "service_type": "DataOperationService",
                        "initialization_time": datetime.now().isoformat(),
                        "config_keys": list(self._service_config.keys()),
                        "service_initialized": bool(
                            getattr(self._service, "is_initialized", False)
                        ),
                    },
                )

                self.logger.info("DataOperationService初始化成功")

            except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                self._initialization_error = e
                self.logger.error("DataOperationService初始化失败: %s", e)

                # 审计初始化失败
                self.audit_exception(
                    exception=e,
                    operation="service_initialization",
                    additional_data={"service_type": "DataOperationService"},
                )

                raise RuntimeError(f"DataOperationService初始化失败: {e}") from e

        if self._initialization_error:
            raise RuntimeError(f"DataOperationService初始化失败: {self._initialization_error}")

        if self._service is None:
            raise RuntimeError("DataOperationService未初始化")

        return self._service

    def _perform_health_check(self) -> JsonDict:
        """执行具体的健康检查逻辑

        Returns:
            健康状态信息

        """
        health_info: JsonDict = {
            "status": ServiceHealthStatus.UNKNOWN,
            "check_time": datetime.now().isoformat(),
            "details": {},
            "metrics": dict(self._metrics.copy()),
        }

        try:
            # 检查服务初始化状态
            if self._initialization_error:
                health_info.update(
                    {
                        "status": ServiceHealthStatus.UNHEALTHY,
                        "details": {
                            "error": "服务初始化失败",
                            "error_message": str(self._initialization_error),
                        },
                    },
                )
                return health_info

            # 尝试获取服务实例
            service = self._get_service()

            # 检查数据状态
            data_status = _json_dict(service.check_data_status())

            # 检查任务状态
            task_status = _json_dict(service.check_task_status())

            # 评估健康状态
            status, details = self._build_health_check_status_details(data_status, task_status)

            health_info.update({"status": status, "details": details})

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            health_info.update(
                {
                    "status": ServiceHealthStatus.UNHEALTHY,
                    "details": {"error": "健康检查失败", "error_message": str(e)},
                },
            )

            self.logger.error("健康检查失败 %s", e)

        return health_info

    def trigger_full_load_async(self, years: int = 3) -> bool:
        """触发全量数据加载（带治理增强）
        Args:
            years: 加载年数

        Returns:
            是否成功启动

        """
        return self._execute_governed_operation(
            operation_name="trigger_full_load",
            operation_type="full_load",
            start_audit_operation="trigger_full_load_start",
            start_audit_data={"years": years, "operation_type": "full_load"},
            success_audit_operation="trigger_full_load_complete",
            success_audit_data_builder=lambda result, operation_time: {
                "success": result,
                "years": years,
                "operation_time_seconds": operation_time,
            },
            action=lambda service, _trace_id: service.trigger_full_load_async(years),
            exception_data={"years": years},
        )

    def trigger_incremental_update_async(self, data_status: JsonDict | None = None) -> bool:
        """触发增量数据更新（带治理增强）
        Args:
            data_status: 数据状态信息
        Returns:
            是否成功启动
        """
        return self._execute_governed_operation(
            operation_name="trigger_incremental_update",
            operation_type="incremental_update",
            start_audit_operation="trigger_incremental_update_start",
            start_audit_data={
                "has_data_status": data_status is not None,
                "operation_type": "incremental_update",
            },
            success_audit_operation="trigger_incremental_update_complete",
            success_audit_data_builder=lambda result, operation_time: {
                "success": result,
                "operation_time_seconds": operation_time,
            },
            action=lambda service, _trace_id: service.trigger_incremental_update_async(data_status),
        )

    def trigger_unified_download(
        self,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> JsonDict:
        """触发统一下载（带治理增强）
        Args:
            dry_run: 是否为试运行模式
            trace_id: 跟踪ID

        Returns:
            下载结果

        """
        return self._execute_governed_operation(
            operation_name="trigger_unified_download",
            operation_type="unified_download",
            start_audit_operation="trigger_unified_download_start",
            start_audit_data={"dry_run": dry_run, "operation_type": "unified_download"},
            success_audit_operation="trigger_unified_download_complete",
            success_audit_data_builder=lambda result, operation_time: {
                "success": result.get("success", False),
                "dry_run": dry_run,
                "operation_time_seconds": operation_time,
                "total_gaps": result.get("total_gaps", 0),
                "estimated_time": result.get("estimated_time", 0),
            },
            action=lambda service, actual_trace_id: service.trigger_unified_download(
                dry_run, actual_trace_id
            ),
            trace_id=trace_id,
            exception_data={"dry_run": dry_run},
        )

    def check_data_status(self) -> JsonDict:
        """检查数据状态（带治理增强）

        Returns:
            数据状态信息

        """
        def _action(service: _DataOperationServiceLike) -> JsonDict:
            return _json_dict(service.check_data_status())

        def _audit_success(status: JsonDict, operation_time: float) -> None:
            self.audit_operation(
                operation="check_data_status",
                data={
                    "total_files": status.get("total_files", 0),
                    "latest_date": status.get("latest_date", "unknown"),
                    "coverage_days": status.get("coverage_days", 0),
                    "operation_time_seconds": operation_time,
                },
            )

        return self._execute_monitored_service_call(
            operation_name="check_data_status",
            operation_type="status_check",
            action=_action,
            audit_success=_audit_success,
        )

    def check_task_status(self) -> JsonDict:
        """检查任务状态（带治理增强）

        Returns:
            任务状态信息

        """
        def _action(service: _DataOperationServiceLike) -> JsonDict:
            status = _json_dict(service.check_task_status())

            # 审计任务状态检查
            self.audit_operation(
                operation="check_task_status",
                data={
                    "task_status": status.get("status", "unknown"),
                    "has_error": "error" in status,
                },
            )

            return status

        return self._execute_lightweight_service_call("check_task_status", _action)

    def stop_task_manager(self) -> None:
        """停止任务管理器（带治理增强）"""
        def _action(service: _DataOperationServiceLike) -> None:
            service.stop_task_manager()

            # 审计任务停止
            self.audit_operation(
                operation="stop_task_manager",
                data={"stop_time": datetime.now().isoformat()},
            )

        return self._execute_lightweight_service_call("stop_task_manager", _action)

    def _update_metrics(self, operation_type: str, success: bool, operation_time: float) -> None:
        """更新性能指标

        Args:
            operation_type: 操作类型
            success: 是否成功
            operation_time: 操作耗时（秒）

        """
        self._metrics["total_operations"] += 1
        self._metrics["last_operation_time"] = datetime.now().isoformat()
        self._metrics["total_operation_time"] += float(operation_time)

        if success:
            self._metrics["successful_operations"] += 1
        else:
            self._metrics["failed_operations"] += 1

        # 更新操作类型统计
        self._metrics["operations_by_type"].setdefault(operation_type, 0)
        self._metrics["operations_by_type"][operation_type] += 1

        # 计算平均操作时间
        total_ops = self._metrics["total_operations"]
        if total_ops > 0:
            self._metrics["average_operation_time"] = self._metrics["total_operation_time"] / total_ops

    def get_metrics(self) -> JsonDict:
        """获取服务性能指标

        Returns:
            性能指标字典

        """
        return dict(self._metrics.copy())

    def shutdown(self) -> None:
        """关闭服务"""
        try:
            if self._service:
                # 停止任务管理器
                self._service.stop_task_manager()

                # 审计服务关闭
                self.audit_operation(
                    operation="service_shutdown",
                    data={
                        "shutdown_time": datetime.now().isoformat(),
                        "final_metrics": self._metrics.copy(),
                    },
                )

            self.logger.info("服务 %s 已关闭", self.service_name)

        except DATA_OPERATION_SERVICE_ADAPTER_EXCEPTIONS as e:
            self.logger.error("关闭服务时出错 %s", e)
            self.audit_exception(exception=e, operation="service_shutdown")

    def _perform_shutdown(self) -> None:
        """执行具体的关闭逻辑（治理框架要求的抽象方法）。"""
        try:
            if self._service is not None:
                # DataOperationService 当前不提供显式 stop/shutdown API；
                # 这里仅释放引用，避免再次复用旧实例。
                self._service = None
            self.audit_operation(
                operation="service_shutdown",
                data={
                    "shutdown_time": datetime.now().isoformat(),
                    "final_metrics": self._metrics.copy(),
                },
            )
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("关闭服务时出错: %s", e)
            self.audit_exception(exception=e, operation="service_shutdown")
