#!/usr/bin/env python3
"""数据验证服务实现
实现IDataValidationService接口并包装统一验证服务以提供标准化的验证接口
"""

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from share.interfaces import IUnifiedDataValidationService
from share.types import DataType
from share.types.validation_types import ValidationResult
from zservices.interfaces.i_data_orchestrator import IDataValidationService
from zservices.validation.validation_service_factory import validation_service_factory


class DataValidationServiceImpl(IDataValidationService):
    """数据验证服务实现"""

    def __init__(self, unified_service: IUnifiedDataValidationService | None = None):
        """初始化数据验证服务
        Args:
            unified_service: 统一验证服务实例,如果为None则使用默认服务
        """
        self.logger = logging.getLogger(__name__)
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
            return self._unified_service.health_check()["status"] == "healthy"
        except Exception as e:
            self.logger.error(f"健康检查失败: {e}")
            return False

    def validate_data(self, data_type: DataType, data_path: str, **kwargs) -> dict[str, Any]:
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
                result = self._unified_service.validate_file(data_path, data_type_str, **kwargs)
            elif path.is_dir():
                result = self._unified_service.validate_directory(
                    data_path,
                    data_type_str,
                    **kwargs,
                )
            else:
                result = ValidationResult(
                    is_valid=False,
                    errors=[f"路径不存在: {data_path}"],
                    warnings=[],
                    metadata={"data_type": data_type_str},
                )
            return self._convert_validation_result(result)
        except Exception as e:
            self.logger.error(f"数据验证失败: {e}")
            return {
                "is_valid": False,
                "errors": [f"验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": str(data_type), "exception": str(e)},
            }

    def validate_dataframe(self, data: pd.DataFrame, data_type: str, **kwargs) -> dict[str, Any]:
        """验证DataFrame数据
        Args:
            data: 要验证的DataFrame
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            result = self._unified_service.validate_dataframe(data, data_type, **kwargs)
            return self._convert_validation_result(result)
        except Exception as e:
            self.logger.error(f"DataFrame验证失败: {e}")
            return {
                "is_valid": False,
                "errors": [f"DataFrame验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": data_type, "exception": str(e)},
            }

    def validate_file(self, file_path: str, data_type: str, **kwargs) -> dict[str, Any]:
        """验证文件数据
        Args:
            file_path: 文件路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            result = self._unified_service.validate_file(file_path, data_type, **kwargs)
            return self._convert_validation_result(result)
        except Exception as e:
            self.logger.error(f"文件验证失败: {e}")
            return {
                "is_valid": False,
                "errors": [f"文件验证过程异常: {e!s}"],
                "warnings": [],
                "metadata": {"data_type": data_type, "exception": str(e)},
            }

    def validate_directory(self, directory_path: str, data_type: str, **kwargs) -> dict[str, Any]:
        """验证目录数据
        Args:
            directory_path: 目录路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数
        Returns:
            验证结果字典
        """
        try:
            result = self._unified_service.validate_directory(directory_path, data_type, **kwargs)
            return self._convert_validation_result(result)
        except Exception as e:
            self.logger.error(f"目录验证失败: {e}")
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
        # DataType枚举值到字符串映射
        type_mapping = {
            DataType.STOCK: "stock",
            DataType.FUND: "fund",
            DataType.INDEX: "index",
            DataType.MONEYFLOW: "moneyflow",
            DataType.MARGIN: "margin",
            DataType.BLOCK_TRADE: "block_trade",
            DataType.HSGT_FLOW: "hsgt_flow",
        }
        return type_mapping.get(data_type, str(data_type).lower())

    def _convert_validation_result(self, result: ValidationResult) -> dict[str, Any]:
        """转换ValidationResult到字典格式
        Args:
            result: ValidationResult对象
        Returns:
            验证结果字典
        """
        return {
            "is_valid": result.is_valid,
            "errors": result.errors,
            "warnings": result.warnings,
            "metadata": result.metadata,
        }

    def get_unified_service(self) -> IUnifiedDataValidationService:
        """获取底层统一验证服务实例"""
        return self._unified_service

    def set_unified_service(self, service: IUnifiedDataValidationService) -> None:
        """设置统一验证服务实例"""
        self._unified_service = service
        self.logger.info("统一验证服务实例已更新")

    def register_validation_rule(self, rule, data_types: list[str], priority: int = 100) -> None:
        """注册验证规则
        Args:
            rule: 验证规则实例
            data_types: 适用数据类型列表
            priority: 规则优先级
        """
        self._unified_service.register_validation_rule(rule, data_types, priority)
        self.logger.info(f"注册验证规则: {rule.__class__.__name__}")

    def unregister_validation_rule(self, rule_name: str, data_types: list[str]) -> None:
        """注销验证规则
        Args:
            rule_name: 规则名称
            data_types: 适用数据类型列表
        """
        self._unified_service.unregister_validation_rule(rule_name, data_types)
        self.logger.info(f"注销验证规则: {rule_name}")

    def clear_cache(self) -> None:
        """清空验证结果缓存"""
        self._unified_service.clear_cache()
        self.logger.info("验证结果缓存已清空")

    def get_performance_metrics(self) -> dict[str, Any]:
        """获取性能指标"""
        return self._unified_service.get_performance_metrics()
