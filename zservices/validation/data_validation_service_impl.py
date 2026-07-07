#!/usr/bin/env python3
"""数据验证服务实现
实现IDataValidationService接口并包装统一验证服务以提供标准化的验证接口
"""

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from share.interfaces import IUnifiedDataValidationService
from share.interfaces.i_unified_data_validation_service import ValidationRule
from share.interfaces.i_validation_framework import ValidationReport
from share.types import DataType
from share.types.validation_types import ValidationResult
from zinfra.logging import get_logger
from zservices.interfaces.i_data_orchestrator import IDataValidationService
from zservices.validation.validation_service_factory import validation_service_factory

JsonDict = dict[str, object]


def _call_validation_report(
    method: Callable[..., ValidationReport],
    *args: object,
    **kwargs: object,
) -> ValidationReport:
    """集中封装迁移期验证服务的动态扩展参数透传。"""
    return method(*args, **kwargs)


class DataValidationServiceImpl(IDataValidationService):
    """数据验证服务实现"""

    def __init__(self, unified_service: IUnifiedDataValidationService | None = None) -> None:
        """初始化数据验证服务
        Args:
            unified_service: 统一验证服务实例,如果为None则使用默认服务
        """
        self.logger = get_logger(__name__)
        self._unified_service = (
            unified_service or validation_service_factory.create_default_service()
        )
        self._service_type = "data_validation"

    def get_service_type(self) -> str:
        """获取服务类型标识"""
        return self._service_type

    def is_healthy(self) -> bool:
        """检查服务健康状态"""
        try:
            status = self._unified_service.health_check().get("status")
            if status is None:
                return True
            return str(status).lower() in {"healthy", "ok", "true"}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("健康检查失败: %s", e)
            return False

    def validate_data(self, data_type: DataType, data_path: str, **kwargs: object) -> JsonDict:
        """验证数据(向后兼容方法)

        Args:
            data_type: 数据类型
            data_path: 数据路径
            **kwargs: 其他验证参数
        Returns:
            验证结果字典

        """
        try:
            # 转换DataType枚举到字符串
            data_type_str = self._convert_data_type(data_type)
            # 根据路径类型选择相应的验证方法
            path = Path(data_path)
            if path.is_file():
                report = _call_validation_report(
                    self._unified_service.validate_file,
                    data_path,
                    data_type_str,
                    **kwargs,
                )
                result = self._convert_validation_report(report, data_type_str)
            elif path.is_dir():
                report = _call_validation_report(
                    self._unified_service.validate_directory,
                    data_path,
                    data_type_str,
                    **kwargs,
                )
                result = self._convert_validation_report(report, data_type_str)
            else:
                result = ValidationResult.create_invalid(
                    errors=[f"路径不存在: {data_path}"],
                    context={"data_type": data_type_str},
                )
            return self._convert_validation_result(result)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("数据验证失败: %s", e)
            return {
                "is_valid": False,
                "errors": [f"验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": str(data_type), "exception": str(e)},
            }

    def validate_dataframe(self, data: pd.DataFrame, data_type: str, **kwargs: object) -> JsonDict:
        """验证DataFrame数据
        Args:
            data: 要验证的DataFrame
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            report = _call_validation_report(
                self._unified_service.validate_dataframe,
                data,
                data_type,
                **kwargs,
            )
            result = self._convert_validation_report(report, data_type)
            return self._convert_validation_result(result)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("DataFrame验证失败: %s", e)
            return {
                "is_valid": False,
                "errors": [f"DataFrame验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": data_type, "exception": str(e)},
            }

    def validate_file(self, file_path: str, data_type: str, **kwargs: object) -> JsonDict:
        """验证文件数据
        Args:
            file_path: 文件路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            report = _call_validation_report(
                self._unified_service.validate_file,
                file_path,
                data_type,
                **kwargs,
            )
            result = self._convert_validation_report(report, data_type)
            return self._convert_validation_result(result)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("文件验证失败: %s", e)
            return {
                "is_valid": False,
                "errors": [f"文件验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": data_type, "exception": str(e)},
            }

    def validate_directory(self, directory_path: str, data_type: str, **kwargs: object) -> JsonDict:
        """验证目录数据
        Args:
            directory_path: 目录路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            report = _call_validation_report(
                self._unified_service.validate_directory,
                directory_path,
                data_type,
                **kwargs,
            )
            result = self._convert_validation_report(report, data_type)
            return self._convert_validation_result(result)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("目录验证失败: %s", e)
            return {
                "is_valid": False,
                "errors": [f"目录验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": data_type, "exception": str(e)},
            }

    def _convert_data_type(self, data_type: DataType) -> str:
        """转换DataType枚举到字符串
        Args:
            data_type: DataType枚举值
        Returns:
            数据类型字符串
        """
        value = getattr(data_type, "value", None)
        if isinstance(value, str) and value:
            # 兼容历史口径：部分链路仍使用 stock/fund/index 作为 data_type 传参
            compat_map = {
                "fund_data": "fund",
                "index_daily": "index",
                "stock_basic": "stock",
                "stock_fundamental": "stock",
                "stock_technical": "stock",
            }
            return compat_map.get(value, value)

        return str(data_type).lower()

    def _convert_validation_report(self, report: ValidationReport, data_type: str) -> ValidationResult:
        """将 ValidationReport 转换为系统权威 ValidationResult（契约对齐）。"""
        errors: list[str] = []
        warnings: list[str] = []
        for issue in getattr(report, "issues", []) or []:
            severity = getattr(issue, "severity", None) or getattr(issue, "level", None)
            severity_name = getattr(severity, "name", None)
            if severity_name == "ERROR":
                errors.append(getattr(issue, "message", str(issue)))
            elif severity_name == "WARNING":
                warnings.append(getattr(issue, "message", str(issue)))

        context: JsonDict = {
            "data_type": data_type,
            "total_files": getattr(report, "total_files", 0),
            "passed_files": getattr(report, "passed_files", 0),
            "warning_files": getattr(report, "warning_files", 0),
            "error_files": getattr(report, "error_files", 0),
            "success_rate": getattr(report, "success_rate", 0.0),
            "quality_score": getattr(report, "quality_score", None),
            "summary": getattr(report, "summary", {}),
        }

        is_valid = bool(getattr(report, "is_valid", False))
        return ValidationResult(
            is_valid=is_valid,
            errors=errors,
            warnings=warnings,
            validator_name="UnifiedDataValidationService",
            context=context,
        )

    def _convert_validation_result(self, result: ValidationResult) -> JsonDict:
        """转换 ValidationResult 到字典格式（保持 IDataValidationService 兼容口径）。"""
        return {
            "is_valid": result.is_valid,
            "errors": result.errors,
            "warnings": result.warnings,
            "metadata": result.context,
        }

    def get_unified_service(self) -> IUnifiedDataValidationService:
        """获取底层统一验证服务实例"""
        return self._unified_service

    def set_unified_service(self, service: IUnifiedDataValidationService) -> None:
        """设置统一验证服务实例"""
        self._unified_service = service
        self.logger.info("统一验证服务实例已更新")

    def register_validation_rule(
        self, rule: ValidationRule, data_types: list[str], priority: int = 100
    ) -> None:
        """注册验证规则
        Args:
            rule: 验证规则实例
            data_types: 适用数据类型列表
            priority: 规则优先级
        """
        self._unified_service.register_validation_rule(rule, data_types, priority)
        self.logger.info("注册验证规则: %s", rule.__class__.__name__)

    def unregister_validation_rule(self, rule_name: str, data_types: list[str]) -> None:
        """注销验证规则
        Args:
            rule_name: 规则名称
            data_types: 适用数据类型列表
        """
        self._unified_service.unregister_validation_rule(rule_name, data_types)
        self.logger.info("注销验证规则: %s", rule_name)

    def clear_cache(self) -> None:
        """清空验证结果缓存"""
        self._unified_service.clear_cache()
        self.logger.info("验证结果缓存已清空")

    def get_performance_metrics(self) -> JsonDict:
        """获取性能指标"""
        metrics = self._unified_service.get_performance_metrics()
        return {str(key): value for key, value in metrics.items()}
