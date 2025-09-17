#!/usr/bin/env python3
"""
数据编排器实现

纯编排层实现，负责协调各种数据服务的调用，不包含具体的业务逻辑。
通过服务注册表获取服务实例，实现松耦合的架构设计。
"""

import logging

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from core.data.data_service_registry import data_service_registry
from core.interfaces import (
    IDataDownloadService,
    IDataOrchestrator,
    IDataServiceRegistry,
)
from trad_data.data_type_definitions import DataType


class DataOrchestrator(IDataOrchestrator):
    """数据编排器实现

    纯编排层，负责协调各种数据服务的调用。
    不包含具体的业务逻辑，只负责服务间的协调和流程控制。
    """

    def __init__(self, registry: Optional[IDataServiceRegistry] = None):
        self.logger = logging.getLogger(__name__)
        self.registry = registry or data_service_registry

        self.logger.info("数据编排器初始化完成")

    def orchestrate_data_download(
        self,
        data_types: List[DataType],
        symbols: Optional[List[str]] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """编排数据下载流程"""
        self.logger.info(f"开始编排数据下载: {[dt.value for dt in data_types]}")

        results = {
            "success": True,
            "data_types": [dt.value for dt in data_types],
            "download_results": {},
            "errors": [],
            "summary": {},
        }

        try:
            for data_type in data_types:
                self.logger.info(f"处理数据类型: {data_type.value}")

                # 获取下载服务
                download_service = self.registry.get_service(service_type="data_download", data_type=data_type)

                if not download_service:
                    error_msg = f"未找到 {data_type.value} 的下载服务"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["download_results"][data_type.value] = {"success": False, "error": error_msg}
                    continue

                # 执行下载
                try:
                    download_result = download_service.download_data(
                        data_type=data_type, symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
                    )

                    results["download_results"][data_type.value] = download_result

                    if not download_result.get("success", False):
                        results["success"] = False
                        if "error" in download_result:
                            results["errors"].append(f"{data_type.value}: {download_result['error']}")

                except Exception as e:
                    error_msg = f"下载 {data_type.value} 数据时出错: {e}"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["download_results"][data_type.value] = {"success": False, "error": str(e)}
                    results["success"] = False

            # 生成汇总信息
            results["summary"] = self._generate_download_summary(results["download_results"])

            self.logger.info(f"数据下载编排完成，成功: {results['success']}")
            return results

        except Exception as e:
            self.logger.error(f"数据下载编排失败: {e}")
            results["success"] = False
            results["errors"].append(f"编排过程出错: {e}")
            return results

    def orchestrate_data_validation(
        self, data_types: List[DataType], symbols: Optional[List[str]] = None, **kwargs
    ) -> Dict[str, Any]:
        """编排数据验证流程"""
        self.logger.info(f"开始编排数据验证: {[dt.value for dt in data_types]}")

        results = {
            "success": True,
            "data_types": [dt.value for dt in data_types],
            "validation_results": {},
            "errors": [],
            "summary": {},
        }

        try:
            for data_type in data_types:
                self.logger.info(f"验证数据类型: {data_type.value}")

                # 获取验证服务
                validation_service = self.registry.get_service(service_type="data_validation", data_type=data_type)

                if not validation_service:
                    error_msg = f"未找到 {data_type.value} 的验证服务"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["validation_results"][data_type.value] = {"success": False, "error": error_msg}
                    continue

                # 执行验证
                try:
                    validation_result = validation_service.validate_data(data_type=data_type, symbols=symbols, **kwargs)

                    results["validation_results"][data_type.value] = validation_result

                    if not validation_result.get("success", False):
                        results["success"] = False
                        if "error" in validation_result:
                            results["errors"].append(f"{data_type.value}: {validation_result['error']}")

                except Exception as e:
                    error_msg = f"验证 {data_type.value} 数据时出错: {e}"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["validation_results"][data_type.value] = {"success": False, "error": str(e)}
                    results["success"] = False

            # 生成汇总信息
            results["summary"] = self._generate_validation_summary(results["validation_results"])

            self.logger.info(f"数据验证编排完成，成功: {results['success']}")
            return results

        except Exception as e:
            self.logger.error(f"数据验证编排失败: {e}")
            results["success"] = False
            results["errors"].append(f"编排过程出错: {e}")
            return results

    def orchestrate_gap_analysis(
        self, data_types: List[DataType], symbols: Optional[List[str]] = None, **kwargs
    ) -> Dict[str, Any]:
        """编排数据缺口分析流程"""
        self.logger.info(f"开始编排缺口分析: {[dt.value for dt in data_types]}")

        results = {
            "success": True,
            "data_types": [dt.value for dt in data_types],
            "gap_analysis_results": {},
            "errors": [],
            "summary": {},
        }

        try:
            for data_type in data_types:
                self.logger.info(f"分析数据类型: {data_type.value}")

                # 获取缺口分析服务
                gap_service = self.registry.get_service(service_type="gap_analysis", data_type=data_type)

                if not gap_service:
                    error_msg = f"未找到 {data_type.value} 的缺口分析服务"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["gap_analysis_results"][data_type.value] = {"success": False, "error": error_msg}
                    continue

                # 执行缺口分析
                try:
                    gap_result = gap_service.analyze_data_gaps(data_type=data_type, symbols=symbols, **kwargs)

                    results["gap_analysis_results"][data_type.value] = gap_result

                    if not gap_result.get("success", False):
                        results["success"] = False
                        if "error" in gap_result:
                            results["errors"].append(f"{data_type.value}: {gap_result['error']}")

                except Exception as e:
                    error_msg = f"分析 {data_type.value} 数据缺口时出错: {e}"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["gap_analysis_results"][data_type.value] = {"success": False, "error": str(e)}
                    results["success"] = False

            # 生成汇总信息
            results["summary"] = self._generate_gap_analysis_summary(results["gap_analysis_results"])

            self.logger.info(f"缺口分析编排完成，成功: {results['success']}")
            return results

        except Exception as e:
            self.logger.error(f"缺口分析编排失败: {e}")
            results["success"] = False
            results["errors"].append(f"编排过程出错: {e}")
            return results

    def orchestrate_coverage_check(
        self,
        data_types: List[DataType],
        symbols: List[str],
        start_date: datetime,
        end_date: datetime,
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """编排数据覆盖状态检查流程

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 跟踪ID

        Returns:
            覆盖状态结果字典
        """
        self.logger.info(f"开始编排覆盖状态检查: {[dt.value for dt in data_types]}")

        results = {
            "success": True,
            "data_types": [dt.value for dt in data_types],
            "coverage_results": {},
            "errors": [],
            "summary": {},
            "trace_id": trace_id,
        }

        try:
            for data_type in data_types:
                self.logger.info(f"检查数据类型覆盖状态: {data_type.value}")

                # 获取覆盖检查服务
                coverage_service = self.registry.get_service(service_type="coverage_check", data_type=data_type)

                if not coverage_service:
                    # 如果没有专门的覆盖检查服务，尝试使用数据验证服务
                    coverage_service = self.registry.get_service(service_type="data_validation", data_type=data_type)

                if not coverage_service:
                    error_msg = f"未找到 {data_type.value} 的覆盖检查服务"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["coverage_results"][data_type.value] = {"success": False, "error": error_msg}
                    continue

                # 执行覆盖状态检查
                try:
                    if hasattr(coverage_service, "check_coverage"):
                        coverage_result = coverage_service.check_coverage(
                            data_type=data_type,
                            symbols=symbols,
                            start_date=start_date,
                            end_date=end_date,
                            trace_id=trace_id,
                        )
                    else:
                        # 使用验证服务的方法作为覆盖检查的替代
                        coverage_result = coverage_service.validate_data(
                            data_type=data_type,
                            symbols=symbols,
                            start_date=start_date,
                            end_date=end_date,
                            trace_id=trace_id,
                        )

                    results["coverage_results"][data_type.value] = coverage_result

                    if not coverage_result.get("success", False):
                        results["success"] = False
                        if "error" in coverage_result:
                            results["errors"].append(f"{data_type.value}: {coverage_result['error']}")

                except Exception as e:
                    error_msg = f"检查 {data_type.value} 数据覆盖状态时出错: {e}"
                    self.logger.error(error_msg)
                    results["errors"].append(error_msg)
                    results["coverage_results"][data_type.value] = {"success": False, "error": str(e)}
                    results["success"] = False

            # 生成汇总信息
            results["summary"] = self._generate_coverage_summary(results["coverage_results"])

            self.logger.info(f"覆盖状态检查编排完成，成功: {results['success']}")
            return results

        except Exception as e:
            self.logger.error(f"覆盖状态检查编排失败: {e}")
            results["success"] = False
            results["errors"].append(f"编排过程出错: {e}")
            return results

    def orchestrate_comprehensive_data_flow(
        self,
        data_types: List[DataType],
        symbols: Optional[List[str]] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        include_validation: bool = True,
        include_gap_analysis: bool = True,
        **kwargs,
    ) -> Dict[str, Any]:
        """编排综合数据流程（下载 -> 验证 -> 缺口分析）"""
        self.logger.info(f"开始编排综合数据流程: {[dt.value for dt in data_types]}")

        comprehensive_results = {
            "success": True,
            "data_types": [dt.value for dt in data_types],
            "download_results": {},
            "validation_results": {},
            "gap_analysis_results": {},
            "errors": [],
            "summary": {},
            "execution_order": [],
        }

        try:
            # 1. 数据下载
            self.logger.info("执行数据下载阶段")
            comprehensive_results["execution_order"].append("download")

            download_results = self.orchestrate_data_download(
                data_types=data_types, symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )

            comprehensive_results["download_results"] = download_results["download_results"]
            comprehensive_results["errors"].extend(download_results["errors"])

            if not download_results["success"]:
                comprehensive_results["success"] = False
                self.logger.warning("数据下载阶段失败，跳过后续步骤")
                return comprehensive_results

            # 2. 数据验证（可选）
            if include_validation:
                self.logger.info("执行数据验证阶段")
                comprehensive_results["execution_order"].append("validation")

                validation_results = self.orchestrate_data_validation(data_types=data_types, symbols=symbols, **kwargs)

                comprehensive_results["validation_results"] = validation_results["validation_results"]
                comprehensive_results["errors"].extend(validation_results["errors"])

                if not validation_results["success"]:
                    comprehensive_results["success"] = False
                    self.logger.warning("数据验证阶段失败")

            # 3. 缺口分析（可选）
            if include_gap_analysis:
                self.logger.info("执行缺口分析阶段")
                comprehensive_results["execution_order"].append("gap_analysis")

                gap_results = self.orchestrate_gap_analysis(data_types=data_types, symbols=symbols, **kwargs)

                comprehensive_results["gap_analysis_results"] = gap_results["gap_analysis_results"]
                comprehensive_results["errors"].extend(gap_results["errors"])

                if not gap_results["success"]:
                    comprehensive_results["success"] = False
                    self.logger.warning("缺口分析阶段失败")

            # 生成综合汇总
            comprehensive_results["summary"] = self._generate_comprehensive_summary(comprehensive_results)

            self.logger.info(f"综合数据流程编排完成，成功: {comprehensive_results['success']}")
            return comprehensive_results

        except Exception as e:
            self.logger.error(f"综合数据流程编排失败: {e}")
            comprehensive_results["success"] = False
            comprehensive_results["errors"].append(f"编排过程出错: {e}")
            return comprehensive_results

    def get_available_services(self) -> Dict[str, Any]:
        """获取可用服务信息"""
        return {
            "service_types": self.registry.get_service_types(),
            "supported_data_types": [dt.value for dt in self.registry.get_supported_data_types()],
            "registry_status": self.registry.get_registry_status(),
        }

    def check_service_availability(
        self, service_type: str, data_types: Optional[List[DataType]] = None
    ) -> Dict[str, Any]:
        """检查服务可用性"""
        availability = {"service_type": service_type, "available": False, "services": [], "data_type_coverage": {}}

        if data_types:
            for data_type in data_types:
                service = self.registry.get_service(service_type, data_type)
                availability["data_type_coverage"][data_type.value] = service is not None
                if service:
                    availability["available"] = True
        else:
            services = self.registry.get_services(service_type)
            availability["available"] = len(services) > 0
            availability["services"] = [
                {"service_id": getattr(service, "service_id", "unknown"), "healthy": service.is_healthy()}
                for service in services
            ]

        return availability

    def _generate_download_summary(self, download_results: Dict[str, Any]) -> Dict[str, Any]:
        """生成下载结果汇总"""
        total = len(download_results)
        successful = sum(1 for result in download_results.values() if result.get("success", False))

        return {
            "total_data_types": total,
            "successful_downloads": successful,
            "failed_downloads": total - successful,
            "success_rate": successful / total if total > 0 else 0,
            "timestamp": datetime.now().isoformat(),
        }

    def _generate_validation_summary(self, validation_results: Dict[str, Any]) -> Dict[str, Any]:
        """生成验证结果汇总"""
        total = len(validation_results)
        successful = sum(1 for result in validation_results.values() if result.get("success", False))

        return {
            "total_data_types": total,
            "successful_validations": successful,
            "failed_validations": total - successful,
            "success_rate": successful / total if total > 0 else 0,
            "timestamp": datetime.now().isoformat(),
        }

    def _generate_gap_analysis_summary(self, gap_results: Dict[str, Any]) -> Dict[str, Any]:
        """生成缺口分析结果汇总"""
        total = len(gap_results)
        successful = sum(1 for result in gap_results.values() if result.get("success", False))

        total_gaps = 0
        for result in gap_results.values():
            if result.get("success") and "gaps" in result:
                total_gaps += len(result["gaps"])

        return {
            "total_data_types": total,
            "successful_analyses": successful,
            "failed_analyses": total - successful,
            "total_gaps_found": total_gaps,
            "success_rate": successful / total if total > 0 else 0,
            "timestamp": datetime.now().isoformat(),
        }

    def _generate_comprehensive_summary(self, comprehensive_results: Dict[str, Any]) -> Dict[str, Any]:
        """生成综合流程汇总"""
        summary = {
            "execution_order": comprehensive_results["execution_order"],
            "total_errors": len(comprehensive_results["errors"]),
            "overall_success": comprehensive_results["success"],
            "timestamp": datetime.now().isoformat(),
        }

        # 添加各阶段的汇总
        if comprehensive_results["download_results"]:
            download_summary = self._generate_download_summary(comprehensive_results["download_results"])
            summary["download_summary"] = download_summary

        if comprehensive_results["validation_results"]:
            validation_summary = self._generate_validation_summary(comprehensive_results["validation_results"])
            summary["validation_summary"] = validation_summary

        if comprehensive_results["gap_analysis_results"]:
            gap_summary = self._generate_gap_analysis_summary(comprehensive_results["gap_analysis_results"])
            summary["gap_analysis_summary"] = gap_summary

        return summary

    def _generate_coverage_summary(self, coverage_results: Dict[str, Any]) -> Dict[str, Any]:
        """生成覆盖状态检查结果汇总"""
        total = len(coverage_results)
        successful = sum(1 for result in coverage_results.values() if result.get("success", False))

        # 统计覆盖率信息
        total_coverage_rate = 0.0
        coverage_count = 0

        for result in coverage_results.values():
            if result.get("success") and "coverage_rate" in result:
                total_coverage_rate += result["coverage_rate"]
                coverage_count += 1

        average_coverage_rate = total_coverage_rate / coverage_count if coverage_count > 0 else 0.0

        return {
            "total_data_types": total,
            "successful_checks": successful,
            "failed_checks": total - successful,
            "success_rate": successful / total if total > 0 else 0,
            "average_coverage_rate": average_coverage_rate,
            "timestamp": datetime.now().isoformat(),
        }

    def get_supported_data_types(self) -> List[DataType]:
        """获取支持的数据类型"""
        try:
            # 从所有注册的数据下载服务中收集支持的数据类型
            supported_types = set()

            download_services = self.registry.get_services_by_interface(IDataDownloadService)
            for _, service_instance in download_services.items():
                if hasattr(service_instance, "get_supported_data_types"):
                    service_types = service_instance.get_supported_data_types()
                    supported_types.update(service_types)

            return list(supported_types)

        except Exception as e:
            self.logger.error(f"获取支持的数据类型失败: {e}")
            return []

    def get_orchestrator_status(self) -> Dict[str, Any]:
        """获取编排器状态"""
        try:
            # 获取注册的服务信息
            all_services = self.registry.get_all_services()
            service_health = {}

            # 检查各服务健康状态
            for service_name, service_info in all_services.items():
                try:
                    if hasattr(service_info.service_instance, "is_healthy"):
                        is_healthy = service_info.service_instance.is_healthy()
                    else:
                        is_healthy = True  # 假设健康

                    service_health[service_name] = {
                        "healthy": is_healthy,
                        "interface": service_info.service_interface.__name__,
                        "lifecycle_state": service_info.lifecycle_state.value,
                        "metadata": service_info.metadata,
                    }
                except Exception as e:
                    service_health[service_name] = {
                        "healthy": False,
                        "error": str(e),
                        "interface": service_info.service_interface.__name__,
                        "lifecycle_state": service_info.lifecycle_state.value,
                    }

            # 计算整体健康状态
            total_services = len(service_health)
            healthy_services = sum(1 for status in service_health.values() if status.get("healthy", False))

            return {
                "orchestrator_healthy": True,
                "total_services": total_services,
                "healthy_services": healthy_services,
                "unhealthy_services": total_services - healthy_services,
                "health_rate": healthy_services / total_services if total_services > 0 else 1.0,
                "service_details": service_health,
                "supported_data_types_count": len(self.get_supported_data_types()),
                "timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"获取编排器状态失败: {e}")
            return {"orchestrator_healthy": False, "error": str(e), "timestamp": datetime.now().isoformat()}


# 注意：全局实例在 orchestration_globals.py 中创建，避免循环导入
