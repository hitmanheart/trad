#!/usr/bin/env python3
"""
DataServiceCoordinator 向后兼容适配器

为了保持向后兼容性，提供与原有 DataServiceCoordinator 相同的接口。
内部使用新的编排层架构，但对外保持原有的 API 不变。
"""

import logging

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from core.interfaces import IDataServiceCoordinator
from trad_data.data_type_definitions import DataType

# 延迟导入全局实例以避免循环导入


class DataServiceCoordinatorAdapter(IDataServiceCoordinator):
    """DataServiceCoordinator 向后兼容适配器

    提供与原有 DataServiceCoordinator 相同的接口，
    内部委托给新的编排层实现。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._orchestrator = None
        self._registry = None

        self.logger.info("DataServiceCoordinator 适配器初始化完成")

    @property
    def orchestrator(self):
        """延迟获取编排器实例"""
        if self._orchestrator is None:
            from . import orchestration_globals

            self._orchestrator = orchestration_globals.data_orchestrator
        return self._orchestrator

    @property
    def registry(self):
        """延迟获取注册表实例"""
        if self._registry is None:
            from . import orchestration_globals

            self._registry = orchestration_globals.data_service_registry
        return self._registry

    def coordinate_data_download_interface(
        self,
        data_types: List[DataType],
        symbols: Optional[List[str]] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """协调数据下载接口（适配器方法）"""
        self.logger.info(f"适配器：协调数据下载 {[dt.value for dt in data_types]}")

        try:
            # 委托给新的编排器
            result = self.orchestrator.orchestrate_data_download(
                data_types=data_types, symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )

            # 转换结果格式以保持向后兼容
            return self._adapt_download_result(result)

        except Exception as e:
            self.logger.error(f"适配器：数据下载协调失败: {e}")
            return {
                "success": False,
                "error": str(e),
                "data_types": [dt.value for dt in data_types],
                "timestamp": datetime.now().isoformat(),
            }

    def validate_data_interface(
        self, data_types: List[DataType], symbols: Optional[List[str]] = None, **kwargs
    ) -> Dict[str, Any]:
        """验证数据接口（适配器方法）"""
        self.logger.info(f"适配器：验证数据 {[dt.value for dt in data_types]}")

        try:
            # 委托给新的编排器
            result = self.orchestrator.orchestrate_data_validation(data_types=data_types, symbols=symbols, **kwargs)

            # 转换结果格式以保持向后兼容
            return self._adapt_validation_result(result)

        except Exception as e:
            self.logger.error(f"适配器：数据验证失败: {e}")
            return {
                "success": False,
                "error": str(e),
                "data_types": [dt.value for dt in data_types],
                "timestamp": datetime.now().isoformat(),
            }

    def get_data_gaps_interface(
        self, data_types: List[DataType], symbols: Optional[List[str]] = None, **kwargs
    ) -> Dict[str, Any]:
        """获取数据缺口接口（适配器方法）"""
        self.logger.info(f"适配器：获取数据缺口 {[dt.value for dt in data_types]}")

        try:
            # 委托给新的编排器
            result = self.orchestrator.orchestrate_gap_analysis(data_types=data_types, symbols=symbols, **kwargs)

            # 转换结果格式以保持向后兼容
            return self._adapt_gap_analysis_result(result)

        except Exception as e:
            self.logger.error(f"适配器：数据缺口分析失败: {e}")
            return {
                "success": False,
                "error": str(e),
                "data_types": [dt.value for dt in data_types],
                "timestamp": datetime.now().isoformat(),
            }

    def get_service_status_interface(self) -> Dict[str, Any]:
        """获取服务状态接口（适配器方法）"""
        self.logger.info("适配器：获取服务状态")

        try:
            # 获取注册表状态
            registry_status = self.registry.get_registry_status()

            # 获取可用服务信息
            available_services = self.orchestrator.get_available_services()

            # 转换为原有格式
            return {
                "success": True,
                "total_services": registry_status["total_services"],
                "service_types": registry_status["service_types"],
                "supported_data_types": registry_status["supported_data_types"],
                "health_status": registry_status["health_status"],
                "services_by_state": registry_status["services_by_state"],
                "available_services": available_services,
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：获取服务状态失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    def check_service_health_interface(self, service_type: Optional[str] = None) -> Dict[str, Any]:
        """检查服务健康状态接口（适配器方法）"""
        self.logger.info(f"适配器：检查服务健康状态 {service_type or 'all'}")

        try:
            if service_type:
                # 检查特定类型服务的健康状态
                services = self.registry.list_services(service_type=service_type)
                health_status = {}

                for service_info in services:
                    health_status[service_info.service_id] = self.registry.check_service_health(service_info.service_id)
            else:
                # 检查所有服务的健康状态
                health_status = self.registry.check_all_services_health()

            return {
                "success": True,
                "service_type": service_type,
                "health_status": health_status,
                "healthy_services": sum(1 for healthy in health_status.values() if healthy),
                "total_services": len(health_status),
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：检查服务健康状态失败: {e}")
            return {
                "success": False,
                "error": str(e),
                "service_type": service_type,
                "timestamp": datetime.now().isoformat(),
            }

    def get_supported_data_types_interface(self) -> List[DataType]:
        """获取支持的数据类型接口（适配器方法）"""
        self.logger.info("适配器：获取支持的数据类型")

        try:
            return self.registry.get_supported_data_types()
        except Exception as e:
            self.logger.error(f"适配器：获取支持的数据类型失败: {e}")
            return []

    def initialize_services_interface(self) -> Dict[str, Any]:
        """初始化服务接口（适配器方法）"""
        self.logger.info("适配器：初始化服务")

        try:
            initialization_results = self.registry.initialize_services()

            return {
                "success": all(initialization_results.values()),
                "initialization_results": initialization_results,
                "successful_services": sum(1 for success in initialization_results.values() if success),
                "total_services": len(initialization_results),
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：初始化服务失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    def shutdown_services_interface(self) -> Dict[str, Any]:
        """关闭服务接口（适配器方法）"""
        self.logger.info("适配器：关闭服务")

        try:
            shutdown_results = self.registry.shutdown_services()

            return {
                "success": all(shutdown_results.values()),
                "shutdown_results": shutdown_results,
                "successful_shutdowns": sum(1 for success in shutdown_results.values() if success),
                "total_services": len(shutdown_results),
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：关闭服务失败: {e}")
            return {"success": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    def _adapt_download_result(self, orchestrator_result: Dict[str, Any]) -> Dict[str, Any]:
        """适配下载结果格式"""
        return {
            "success": orchestrator_result["success"],
            "data_types": orchestrator_result["data_types"],
            "results": orchestrator_result["download_results"],
            "errors": orchestrator_result["errors"],
            "summary": orchestrator_result["summary"],
            "timestamp": datetime.now().isoformat(),
        }

    def _adapt_validation_result(self, orchestrator_result: Dict[str, Any]) -> Dict[str, Any]:
        """适配验证结果格式"""
        return {
            "success": orchestrator_result["success"],
            "data_types": orchestrator_result["data_types"],
            "validation_results": orchestrator_result["validation_results"],
            "errors": orchestrator_result["errors"],
            "summary": orchestrator_result["summary"],
            "timestamp": datetime.now().isoformat(),
        }

    def _adapt_gap_analysis_result(self, orchestrator_result: Dict[str, Any]) -> Dict[str, Any]:
        """适配缺口分析结果格式"""
        return {
            "success": orchestrator_result["success"],
            "data_types": orchestrator_result["data_types"],
            "gap_analysis": orchestrator_result["gap_analysis_results"],
            "errors": orchestrator_result["errors"],
            "summary": orchestrator_result["summary"],
            "timestamp": datetime.now().isoformat(),
        }

    # 为了完全兼容，提供一些额外的便利方法
    def coordinate_comprehensive_data_flow(
        self,
        data_types: List[DataType],
        symbols: Optional[List[str]] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        include_validation: bool = True,
        include_gap_analysis: bool = True,
        **kwargs,
    ) -> Dict[str, Any]:
        """协调综合数据流程（新增便利方法）"""
        self.logger.info(f"适配器：协调综合数据流程 {[dt.value for dt in data_types]}")

        try:
            result = self.orchestrator.orchestrate_comprehensive_data_flow(
                data_types=data_types,
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                include_validation=include_validation,
                include_gap_analysis=include_gap_analysis,
                **kwargs,
            )

            # 保持原有格式
            return {
                "success": result["success"],
                "data_types": result["data_types"],
                "execution_order": result["execution_order"],
                "download_results": result["download_results"],
                "validation_results": result["validation_results"],
                "gap_analysis_results": result["gap_analysis_results"],
                "errors": result["errors"],
                "summary": result["summary"],
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：综合数据流程协调失败: {e}")
            return {
                "success": False,
                "error": str(e),
                "data_types": [dt.value for dt in data_types],
                "timestamp": datetime.now().isoformat(),
            }

    def get_orchestrator(self):
        """获取底层编排器实例（用于高级用法）"""
        return self.orchestrator

    def get_registry(self):
        """获取服务注册表实例（用于高级用法）"""
        return self.registry

    def get_orchestrator_status(self) -> Dict[str, Any]:
        """获取编排器状态（向后兼容方法）"""
        self.logger.info("适配器：获取编排器状态")

        try:
            # 委托给编排器获取状态
            orchestrator_status = self.orchestrator.get_orchestrator_status()

            # 添加适配器层的状态信息
            return {
                "adapter_healthy": True,
                "orchestrator_status": orchestrator_status,
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"适配器：获取编排器状态失败: {e}")
            return {"adapter_healthy": False, "error": str(e), "timestamp": datetime.now().isoformat()}

    def get_coverage_status_interface(
        self, data_types: List[DataType], symbols: List[str], start_date: date, end_date: date
    ) -> Dict[str, Any]:
        """获取覆盖状态接口（适配器方法）"""
        self.logger.info(f"适配器：获取覆盖状态 {[dt.value for dt in data_types]}")

        try:
            # 委托给新的编排器
            result = self.orchestrator.orchestrate_coverage_check(
                data_types=data_types, symbols=symbols, start_date=start_date, end_date=end_date
            )

            self.logger.info("适配器：覆盖状态查询完成")
            return result

        except Exception as e:
            self.logger.error(f"适配器：覆盖状态查询失败: {e}")
            return {"success": False, "error": str(e), "coverage_status": {}}

    def register_data_service_interface(self, data_type: DataType, service_config: Dict[str, Any]) -> bool:
        """注册数据服务接口（适配器方法）"""
        self.logger.info(f"适配器：注册数据服务 {data_type.value}")

        try:
            # 委托给服务注册表
            success = self.registry.register_service(
                service_id=f"{data_type.value}_service",
                service_type="data_service",
                data_types=[data_type],
                service_factory=lambda: service_config.get("service_instance"),
                config=service_config.get("metadata", {}),
            )

            self.logger.info(f"适配器：数据服务注册{'成功' if success else '失败'}")
            return success

        except Exception as e:
            self.logger.error(f"适配器：数据服务注册失败: {e}")
            return False

    def get_supported_data_types(self) -> List[DataType]:
        """获取支持的数据类型（适配器方法）"""
        self.logger.info("适配器：获取支持的数据类型")

        try:
            # 委托给编排器
            supported_types = self.orchestrator.get_supported_data_types()
            self.logger.info(f"适配器：找到 {len(supported_types)} 种支持的数据类型")
            return supported_types

        except Exception as e:
            self.logger.error(f"适配器：获取支持的数据类型失败: {e}")
            return []


# 创建全局实例以保持向后兼容
data_service_coordinator_adapter = DataServiceCoordinatorAdapter()

# 为了完全向后兼容，提供原有的全局实例名称
data_service_coordinator = data_service_coordinator_adapter
