#!/usr/bin/env python3
"""
DataOperationService 具体实现适配器

提供DataOperationServiceAdapter的具体实现，解决抽象类实例化问题。
"""

from datetime import datetime
from typing import Any

from core.governance.adapters.data_operation_service_adapter import DataOperationServiceAdapter
from services.data_operation_service import DataOperationService


class ConcreteDataOperationServiceAdapter(DataOperationServiceAdapter):
    """
    DataOperationService 具体实现适配器

    实现所有抽象方法，提供完整的治理功能。
    """

    def _perform_health_check(self) -> dict[str, Any]:
        """执行健康检查"""
        try:
            # 检查服务是否可用
            if self._service is None:
                self._ensure_service_initialized()

            # 基本健康检查
            health_info = {
                "status": "healthy",
                "service_initialized": self._service is not None,
                "last_check": datetime.now().isoformat(),
                "metrics": self._metrics.copy(),
            }

            # 如果有初始化错误，标记为不健康
            if self._initialization_error:
                health_info.update(
                    {"status": "unhealthy", "error": str(self._initialization_error)}
                )

            return health_info

        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
                "last_check": datetime.now().isoformat(),
            }

    def _perform_shutdown(self) -> bool:
        """执行关闭操作"""
        try:
            # 清理资源
            if self._service:
                # 如果服务有关闭方法，调用它
                if hasattr(self._service, "shutdown"):
                    self._service.shutdown()
                self._service = None

            # 重置指标
            self._metrics = {
                "total_operations": 0,
                "successful_operations": 0,
                "failed_operations": 0,
                "last_operation_time": None,
                "average_operation_time": 0.0,
                "total_operation_time": 0.0,
            }

            self.logger.info(f"DataOperationService适配器已关闭: {self.service_name}")
            return True

        except Exception as e:
            self.logger.error(f"关闭DataOperationService适配器失败: {e}")
            return False

    def _ensure_service_initialized(self):
        """确保服务已初始化"""
        if self._service is None and self._initialization_error is None:
            try:
                self._service = DataOperationService(self.config_manager)
                self.logger.info("DataOperationService初始化成功")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"DataOperationService初始化失败: {e}")
                raise

    def get_service(self) -> DataOperationService:
        """获取服务实例"""
        self._ensure_service_initialized()
        return self._service
