#!/usr/bin/env python3
"""
数据编排器治理适配器

将DataOrchestrator包装为符合ServiceGovernanceBase标准的服务，
提供统一的配置管理、审计日志、健康检查等治理能力。

设计原则：
1. 最小入侵：不修改原有DataOrchestrator实现
2. 向后兼容：保持原有接口不变
3. 统一治理：提供标准化的服务治理能力
4. 职责分离：适配器只负责治理功能，不改变业务逻辑
"""

from datetime import date
from typing import Any

from config.unified_config import UnifiedConfigManager
from core.audit import audit_logger, generate_trace_id
from core.data.data_orchestrator import DataOrchestrator
from core.data.data_service_registry import data_service_registry
from core.governance.service_base import ServiceGovernanceBase, ServiceHealthStatus
from trad_data.data_type_definitions import DataType


class DataOrchestratorAdapter(ServiceGovernanceBase):
    """
    数据编排器治理适配器

    将DataOrchestrator包装为标准的治理服务，提供：
    1. 统一配置管理
    2. 审计日志记录
    3. 健康状态检查
    4. 服务生命周期管理
    5. 错误处理和恢复
    """

    def __init__(
        self,
        service_name: str = "data_orchestrator",
        config_manager: UnifiedConfigManager | None = None,
        service_config: dict[str, Any] | None = None,
    ):
        """
        初始化数据编排器适配器

        Args:
            service_name: 服务名称，用于日志和审计标识
            config_manager: 统一配置管理器
            service_config: 服务特定配置
        """
        super().__init__(
            service_name=service_name,
            config_manager=config_manager,
        )

        # 存储服务配置
        self.service_config = service_config or {}

        self._orchestrator: DataOrchestrator | None = None
        self._initialization_error: str | None = None

        # 配置参数
        self._config = {
            "enabled": True,
            "auto_initialize": True,
            "health_check_interval": 60,  # 秒
            "max_retry_attempts": 3,
            "retry_delay": 5,  # 秒
            **self.service_config,
        }

        # 如果启用自动初始化，则立即初始化
        if self._config.get("auto_initialize", True):
            self._initialize_orchestrator()

    def _initialize_orchestrator(self) -> bool:
        """
        初始化数据编排器实例

        Returns:
            bool: 初始化是否成功
        """
        trace_id = generate_trace_id()

        try:
            audit_logger.log(
                stage="initialization",
                event="start",
                data={
                    "service_name": self.service_name,
                    "trace_id": trace_id,
                    "action": "start",
                },
                trace_id=trace_id,
            )

            # 创建数据编排器实例
            self._orchestrator = DataOrchestrator(registry=data_service_registry)
            self._initialization_error = None

            audit_logger.log(
                stage="initialization",
                event="success",
                data={
                    "service_name": self.service_name,
                    "trace_id": trace_id,
                    "action": "success",
                },
                trace_id=trace_id,
            )

            return True

        except Exception as e:
            error_msg = f"数据编排器初始化失败: {e}"
            self._initialization_error = error_msg
            self.logger.error(error_msg, exc_info=True)

            audit_logger.log(
                stage="initialization",
                event="error",
                data={
                    "service_name": self.service_name,
                    "trace_id": trace_id,
                    "action": "error",
                    "error": str(e),
                },
                trace_id=trace_id,
                level="ERROR",
            )

            return False

    def _perform_health_check(self) -> ServiceHealthStatus:
        """
        执行健康检查

        Returns:
            ServiceHealthStatus: 健康状态
        """
        if not self._config.get("enabled", True):
            return ServiceHealthStatus.DISABLED

        if self._orchestrator is None:
            if self._initialization_error:
                return ServiceHealthStatus.UNHEALTHY
            return ServiceHealthStatus.INITIALIZING

        try:
            # 检查数据编排器的基本功能
            # 这里可以添加更具体的健康检查逻辑
            if hasattr(self._orchestrator, "registry") and self._orchestrator.registry:
                return ServiceHealthStatus.HEALTHY
            else:
                return ServiceHealthStatus.DEGRADED

        except Exception as e:
            self.logger.error(f"健康检查失败: {e}", exc_info=True)
            return ServiceHealthStatus.UNHEALTHY

    def get_orchestrator(self) -> DataOrchestrator | None:
        """
        获取数据编排器实例

        Returns:
            Optional[DataOrchestrator]: 数据编排器实例，如果未初始化则返回None
        """
        if self._orchestrator is None and self._config.get("auto_initialize", True):
            self._initialize_orchestrator()

        return self._orchestrator

    def orchestrate_data_download(
        self,
        data_types: list[DataType],
        symbols: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """
        编排数据下载流程（带治理功能）

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        trace_id = generate_trace_id()

        # 审计日志记录开始
        audit_logger.log(
            stage="data_download",
            event="start",
            data={
                "service_name": self.service_name,
                "trace_id": trace_id,
                "action": "start",
                "data_types": [dt.value for dt in data_types],
                "symbols_count": len(symbols) if symbols else 0,
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
            },
            trace_id=trace_id,
        )

        try:
            orchestrator = self.get_orchestrator()
            if not orchestrator:
                raise RuntimeError("数据编排器未初始化")

            # 执行数据下载编排
            result = orchestrator.orchestrate_data_download(
                data_types=data_types,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )

            # 审计日志记录结果
            audit_logger.log(
                stage="data_download",
                event="success",
                data={
                    "service_name": self.service_name,
                    "trace_id": trace_id,
                    "action": "success",
                    "success": result.get("success", False),
                    "errors_count": len(result.get("errors", [])),
                    "download_results_count": len(result.get("download_results", {})),
                },
                trace_id=trace_id,
            )

            return result

        except Exception as e:
            error_msg = f"数据下载编排失败: {e}"
            self.logger.error(error_msg, exc_info=True)

            # 审计日志记录错误
            audit_logger.log(
                stage="data_download",
                event="error",
                data={
                    "service_name": self.service_name,
                    "trace_id": trace_id,
                    "action": "error",
                    "error": str(e),
                },
                trace_id=trace_id,
                level="ERROR",
            )

            return {
                "success": False,
                "error": error_msg,
                "data_types": [dt.value for dt in data_types],
                "download_results": {},
                "errors": [error_msg],
            }

    def get_supported_data_types(self) -> list[str]:
        """
        获取支持的数据类型

        Returns:
            List[str]: 支持的数据类型列表
        """
        try:
            orchestrator = self.get_orchestrator()
            if orchestrator and hasattr(orchestrator, "get_supported_data_types"):
                return orchestrator.get_supported_data_types()
            else:
                # 返回默认支持的数据类型
                return [dt.value for dt in DataType]
        except Exception as e:
            self.logger.error(f"获取支持的数据类型失败: {e}", exc_info=True)
            return []

    def get_orchestrator_status(self) -> dict[str, Any]:
        """
        获取编排器状态信息

        Returns:
            Dict[str, Any]: 状态信息
        """
        try:
            orchestrator = self.get_orchestrator()
            base_status = {
                "service_name": self.service_name,
                "health_status": self.get_health_status().value,
                "initialized": orchestrator is not None,
                "config": self._config,
                "initialization_error": self._initialization_error,
            }

            if orchestrator and hasattr(orchestrator, "get_orchestrator_status"):
                orchestrator_status = orchestrator.get_orchestrator_status()
                base_status.update(orchestrator_status)

            return base_status

        except Exception as e:
            self.logger.error(f"获取编排器状态失败: {e}", exc_info=True)
            return {
                "service_name": self.service_name,
                "health_status": ServiceHealthStatus.UNHEALTHY.value,
                "initialized": False,
                "error": str(e),
            }

    def reload_config(self) -> bool:
        """
        重新加载配置

        Returns:
            bool: 重新加载是否成功
        """
        try:
            # 重新加载基础配置
            super().reload_config()

            # 更新服务特定配置
            self._config.update(self.service_config)

            # 如果配置发生变化，可能需要重新初始化编排器
            if self._config.get("auto_initialize", True) and self._orchestrator is None:
                return self._initialize_orchestrator()

            return True

        except Exception as e:
            self.logger.error(f"重新加载配置失败: {e}", exc_info=True)
            return False

    def _perform_shutdown(self) -> None:
        """
        执行具体的关闭逻辑

        实现ServiceGovernanceBase的抽象方法，清理数据编排器资源
        """
        try:
            # 清理数据编排器实例
            if self._orchestrator:
                # 如果编排器有特定的关闭方法，可以在这里调用
                self._orchestrator = None

            # 清理初始化错误状态
            self._initialization_error = None

            self.logger.info("数据编排器适配器关闭完成")

        except Exception as e:
            self.logger.error(f"数据编排器适配器关闭时发生错误: {e}", exc_info=True)
            # 不重新抛出异常，确保关闭过程能够完成

    def stop(self) -> bool:
        """
        停止服务

        Returns:
            bool: 停止是否成功
        """
        try:
            audit_logger.log(
                stage="shutdown",
                event="start",
                data={
                    "service_name": self.service_name,
                    "action": "shutdown",
                },
            )

            # 清理资源
            self._orchestrator = None
            self._initialization_error = None

            audit_logger.info(
                "数据编排器服务已停止",
                extra={"service_name": self.service_name, "stage": "shutdown", "action": "success"},
            )

            return True

        except Exception as e:
            error_msg = f"停止数据编排器服务失败: {e}"
            self.logger.error(error_msg, exc_info=True)

            audit_logger.error(
                error_msg,
                extra={
                    "service_name": self.service_name,
                    "stage": "shutdown",
                    "action": "error",
                    "error": str(e),
                },
            )

            return False
