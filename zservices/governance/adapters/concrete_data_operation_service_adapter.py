"""具体数据操作服务适配器实现"""

import logging
from datetime import datetime
from typing import Any

from zservices.governance.adapters.base_data_operation_service_adapter import (
    BaseDataOperationServiceAdapter,
)
from zservices.service_interfaces.data_operation_service import DataOperationService

from zinfra.interfaces.i_config_manager import IConfigManager


class ConcreteDataOperationServiceAdapter(BaseDataOperationServiceAdapter):
    """具体数据操作服务适配器"""

    def __init__(self, config_manager: IConfigManager, service_name: str = "data_operation"):
        super().__init__(config_manager, service_name)
        self.logger = logging.getLogger(__name__)
        self._service: DataOperationService | None = None
        self._initialization_error: Exception | None = None

    def _collect_detailed_health_info(self) -> dict[str, Any]:
        """收集详细的健康信息"""
        try:
            # 尝试获取服务状态
            if self._service and hasattr(self._service, "get_status"):
                service_status = self._service.get_status()
            else:
                service_status = "unavailable"

            return {
                "service_status": service_status,
                "initialization_error": (
                    str(self._initialization_error) if self._initialization_error else None
                ),
                "metrics": self._metrics,
                "last_check": datetime.now().isoformat(),
            }
        except Exception as e:
            return {
                "service_status": "error",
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
                self.logger.info("DataOperationService初始化完成")
            except Exception as e:
                self._initialization_error = e
                self.logger.error(f"DataOperationService初始化失败: {e}")
                raise

    def get_service(self) -> DataOperationService:
        """获取服务实例"""
        self._ensure_service_initialized()
        return self._service
