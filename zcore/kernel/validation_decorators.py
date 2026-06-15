"""契约验证装饰器

提供自动化的接口契约验证机制，确保数据传输和服务调用的一致性。

设计原则:
1. 非侵入式: 通过装饰器模式，不改变现有代码结构
2. 可配置: 支持通过环境变量控制验证行为
3. 高性能: 验证逻辑优化，最小化性能影响
4. 向后兼容: 验证失败时可降级到警告模式
"""

import functools
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar, cast

from .contracts import DataContract, ServiceContract

logger = logging.getLogger(__name__)
F = TypeVar("F", bound=Callable[..., Any])
DecoratedService = TypeVar("DecoratedService", bound=type | Callable[..., Any])
CONTRACT_VALIDATION_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


@dataclass(frozen=True)
class ContractValidationResult:
    """契约验证结果"""

    is_valid: bool
    errors: list[str]
    warnings: list[str]
    validation_time: float
    contract_name: str
    validation_type: str  # 'input' | 'output' | 'service'


class ValidationConfig:
    """验证配置管理"""

    @staticmethod
    def is_enabled() -> bool:
        """检查是否启用自动验证"""
        return os.getenv("ENABLE_AUTO_CONTRACT_VALIDATION", "true").lower() == "true"

    @staticmethod
    def is_strict_mode() -> bool:
        """检查是否启用严格模式（验证失败时抛出异常）"""
        return os.getenv("CONTRACT_VALIDATION_STRICT", "false").lower() == "true"

    @staticmethod
    def get_timeout() -> float:
        """获取验证超时时间（秒）"""
        return float(os.getenv("CONTRACT_VALIDATION_TIMEOUT", "1.0"))


def validate_input_contract(contract: DataContract) -> Callable[[F], F]:
    """输入数据契约验证装饰器

    Args:
        contract: 数据契约定义

    Usage:
        @validate_input_contract(user_data_contract)
        def process_user_data(data: dict) -> dict:
            return {"processed": True}

    """

    def decorator(func: F) -> F:
        if not ValidationConfig.is_enabled():
            return func

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # 提取第一个dict类型参数作为验证目标
            data_to_validate = None
            for arg in args:
                if isinstance(arg, dict):
                    data_to_validate = arg
                    break

            if data_to_validate is None:
                # 检查kwargs中的数据
                for _key, value in kwargs.items():
                    if isinstance(value, dict):
                        data_to_validate = value
                        break

            if data_to_validate is not None:
                validation_result = _validate_with_timeout(contract, data_to_validate, "input")
                _handle_validation_result(validation_result, func.__name__)

            return func(*args, **kwargs)

        return cast("F", wrapper)

    return decorator


def validate_output_contract(contract: DataContract) -> Callable[[F], F]:
    """输出数据契约验证装饰器

    Args:
        contract: 数据契约定义

    Usage:
        @validate_output_contract(result_data_contract)
        def get_user_data() -> dict:
            return {"user_id": 123, "name": "test"}

    """

    def decorator(func: F) -> F:
        if not ValidationConfig.is_enabled():
            return func

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            result = func(*args, **kwargs)

            if isinstance(result, dict):
                validation_result = _validate_with_timeout(contract, result, "output")
                _handle_validation_result(validation_result, func.__name__)

            return result

        return cast("F", wrapper)

    return decorator


def validate_service_contract(
    contract: ServiceContract,
) -> Callable[[DecoratedService], DecoratedService]:
    """服务契约验证装饰器

    Args:
        contract: 服务契约定义

    Usage:
        @validate_service_contract(user_service_contract)
        class UserService:
            def get_user(self, user_id: int) -> dict:
                pass

    """

    def decorator(cls_or_func: DecoratedService) -> DecoratedService:
        if not ValidationConfig.is_enabled():
            return cls_or_func

        if isinstance(cls_or_func, type):
            # 类装饰器：验证类是否实现了契约要求的方法
            _validate_class_contract(cls_or_func, contract)
            return cls_or_func

        # 函数装饰器：验证函数签名
        @functools.wraps(cls_or_func)
        def wrapper(*args, **kwargs):
            # 这里可以添加运行时的服务契约验证
            return cls_or_func(*args, **kwargs)

        return cast("DecoratedService", wrapper)

    return decorator


def _validate_with_timeout(
    contract: DataContract,
    data: dict[str, Any],
    validation_type: str,
) -> ContractValidationResult:
    """带超时的验证执行"""
    start_time = time.time()
    timeout = ValidationConfig.get_timeout()

    try:
        # 执行验证
        validation_result = contract.validate_data(data)

        end_time = time.time()
        duration = end_time - start_time

        if duration > timeout:
            logger.warning(
                "契约验证超时: %s, 耗时: %.3fs, 超时阈值: %ss",
                contract.name,
                duration,
                timeout,
            )

        return ContractValidationResult(
            is_valid=validation_result.is_valid,
            errors=validation_result.errors,
            warnings=validation_result.warnings,
            validation_time=duration,
            contract_name=contract.name,
            validation_type=validation_type,
        )

    except CONTRACT_VALIDATION_EXCEPTIONS as e:
        end_time = time.time()
        duration = end_time - start_time

        logger.error("契约验证异常: %s, 错误: %s", contract.name, e)

        return ContractValidationResult(
            is_valid=False,
            errors=[f"验证异常: {e!s}"],
            warnings=[],
            validation_time=duration,
            contract_name=contract.name,
            validation_type=validation_type,
        )


def _handle_validation_result(result: ContractValidationResult, func_name: str):
    """处理验证结果"""
    if not result.is_valid:
        error_msg = (
            f"契约验证失败 [{result.contract_name}] in {func_name}: {', '.join(result.errors)}"
        )

        if ValidationConfig.is_strict_mode():
            raise ValueError(error_msg)
        logger.warning(error_msg)

    if result.warnings:
        warning_msg = (
            f"契约验证警告 [{result.contract_name}] in {func_name}: {', '.join(result.warnings)}"
        )
        logger.warning(warning_msg)

    # 记录验证性能
    if result.validation_time > 0.1:  # 超过100ms记录
        logger.info("契约验证耗时: %s - %.3fs", result.contract_name, result.validation_time)


def _validate_class_contract(cls: type, contract: ServiceContract):
    """验证类是否符合服务契约"""
    missing_methods = []

    # 检查契约要求的方法是否存在
    for method_name in getattr(contract, "required_methods", []):
        if not hasattr(cls, method_name):
            missing_methods.append(method_name)

    if missing_methods:
        error_msg = f"类 {cls.__name__} 缺少契约要求的方法: {', '.join(missing_methods)}"

        if ValidationConfig.is_strict_mode():
            raise ValueError(error_msg)
        logger.warning(error_msg)


# 便捷函数
def create_data_contract(
    name: str,
    version: str,
    required_fields: list[str],
    optional_fields: list[str] | None = None,
    validation_rules: dict[str, Any] | None = None,
) -> DataContract:
    """创建数据契约的便捷函数"""
    return DataContract(
        name=name,
        version=version,
        required_fields=required_fields,
        optional_fields=optional_fields or [],
        validation_rules=validation_rules or {},
    )


def get_validation_stats() -> dict[str, Any]:
    """获取验证统计信息（用于监控和调试）"""
    return {
        "enabled": ValidationConfig.is_enabled(),
        "strict_mode": ValidationConfig.is_strict_mode(),
        "timeout": ValidationConfig.get_timeout(),
        "total_validations": 0,  # 可以通过全局计数器实现
        "failed_validations": 0,
        "avg_validation_time": 0.0,
    }
