"""自动化验证机制

提供全局的契约验证管理，包括验证注册、批量验证、性能监控等功能。

设计原则:
1. 集中管理: 统一管理所有契约验证
2. 性能优化: 缓存验证结果，避免重复验证
3. 监控友好: 提供详细的验证指标和日志
4. 灵活配置: 支持动态启用/禁用验证
"""

import logging
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TypedDict

from share.types.validation_types import ValidationResult

from .contracts import DataContract, ServiceContract
from .validation_decorators import ContractValidationResult, ValidationConfig

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


class ContractValidationStats(TypedDict):
    total: int
    successful: int
    failed: int
    avg_time: float
    last_validation: float | None


@dataclass
class ValidationMetrics:
    """验证指标"""

    total_validations: int = 0
    successful_validations: int = 0
    failed_validations: int = 0
    total_validation_time: float = 0.0
    max_validation_time: float = 0.0
    min_validation_time: float = float("inf")

    # 按契约分组的统计
    contract_stats: dict[str, ContractValidationStats] = field(default_factory=dict)

    def add_validation_result(self, result: ContractValidationResult) -> None:
        """添加验证结果到统计"""
        self.total_validations += 1
        self.total_validation_time += result.validation_time

        if result.is_valid:
            self.successful_validations += 1
        else:
            self.failed_validations += 1

        # 更新时间统计
        self.max_validation_time = max(self.max_validation_time, result.validation_time)
        self.min_validation_time = min(self.min_validation_time, result.validation_time)

        # 更新契约级别统计
        contract_name = result.contract_name
        if contract_name not in self.contract_stats:
            self.contract_stats[contract_name] = {
                "total": 0,
                "successful": 0,
                "failed": 0,
                "avg_time": 0.0,
                "last_validation": None,
            }

        stats = self.contract_stats[contract_name]
        stats["total"] += 1
        stats["last_validation"] = time.time()

        if result.is_valid:
            stats["successful"] += 1
        else:
            stats["failed"] += 1

        # 更新平均时间
        stats["avg_time"] = (
            stats["avg_time"] * (stats["total"] - 1) + result.validation_time
        ) / stats["total"]

    @property
    def success_rate(self) -> float:
        """成功率"""
        if self.total_validations == 0:
            return 0.0
        return self.successful_validations / self.total_validations

    @property
    def avg_validation_time(self) -> float:
        """平均验证时间"""
        if self.total_validations == 0:
            return 0.0
        return self.total_validation_time / self.total_validations


class ValidationRegistry:
    """验证注册表

    管理所有已注册的契约和验证规则
    """

    def __init__(self) -> None:
        self._data_contracts: dict[str, DataContract] = {}
        self._service_contracts: dict[str, ServiceContract] = {}
        self._validation_cache: dict[str, ValidationResult] = {}
        self._cache_lock = threading.RLock()
        self._metrics = ValidationMetrics()
        self._metrics_lock = threading.RLock()

    def register_data_contract(self, contract: DataContract) -> None:
        """注册数据契约"""
        contract_key = f"{contract.name}:{contract.version}"
        self._data_contracts[contract_key] = contract
        logger.info("注册数据契约: %s", contract_key)

    def register_service_contract(self, contract: ServiceContract) -> None:
        """注册服务契约"""
        contract_key = f"{contract.full_name}:{contract.version}"
        self._service_contracts[contract_key] = contract
        logger.info("注册服务契约: %s", contract_key)

    def get_data_contract(self, name: str, version: str = "latest") -> DataContract | None:
        """获取数据契约"""
        if version == "latest":
            # 查找最新版本
            matching_contracts = [
                (key, contract)
                for key, contract in self._data_contracts.items()
                if key.startswith(f"{name}:")
            ]
            if matching_contracts:
                # 按版本排序，返回最新的
                latest = max(matching_contracts, key=lambda x: x[1].version)
                return latest[1]
        else:
            contract_key = f"{name}:{version}"
            return self._data_contracts.get(contract_key)

        return None

    def get_service_contract(self, name: str, version: str = "latest") -> ServiceContract | None:
        """获取服务契约"""
        if version == "latest":
            matching_contracts = [
                (key, contract)
                for key, contract in self._service_contracts.items()
                if key.startswith(f"{name}:")
            ]
            if matching_contracts:
                latest = max(matching_contracts, key=lambda x: x[1].version)
                return latest[1]
        else:
            contract_key = f"{name}:{version}"
            return self._service_contracts.get(contract_key)

        return None

    def validate_data_with_cache(
        self,
        contract_name: str,
        data: Mapping[str, object],
        version: str = "latest",
    ) -> ContractValidationResult:
        """带缓存的数据验证"""
        contract = self.get_data_contract(contract_name, version)
        if not contract:
            return ContractValidationResult(
                is_valid=False,
                errors=[f"未找到契约: {contract_name}:{version}"],
                warnings=[],
                validation_time=0.0,
                contract_name=contract_name,
                validation_type="data",
            )

        # 生成缓存键
        cache_key = self._generate_cache_key(contract, data)

        with self._cache_lock:
            if cache_key in self._validation_cache:
                cached_result = self._validation_cache[cache_key]
                logger.debug("使用缓存的验证结果: %s", contract_name)
                return ContractValidationResult(
                    is_valid=cached_result.is_valid,
                    errors=cached_result.errors,
                    warnings=cached_result.warnings,
                    validation_time=0.0,  # 缓存命中，验证时间为0
                    contract_name=contract_name,
                    validation_type="data_cached",
                )

        # 执行验证
        start_time = time.time()
        validation_result = contract.validate_data(dict(data))
        end_time = time.time()

        result = ContractValidationResult(
            is_valid=validation_result.is_valid,
            errors=validation_result.errors,
            warnings=validation_result.warnings,
            validation_time=end_time - start_time,
            contract_name=contract_name,
            validation_type="data",
        )

        # 缓存结果（仅缓存成功的验证）
        if result.is_valid:
            with self._cache_lock:
                self._validation_cache[cache_key] = validation_result
                # 限制缓存大小
                if len(self._validation_cache) > 1000:
                    # 删除最旧的缓存项
                    oldest_key = next(iter(self._validation_cache))
                    del self._validation_cache[oldest_key]

        # 更新指标
        with self._metrics_lock:
            self._metrics.add_validation_result(result)

        return result

    def clear_cache(self) -> None:
        """清空验证缓存"""
        with self._cache_lock:
            self._validation_cache.clear()
        logger.info("验证缓存已清空")

    def get_metrics(self) -> ValidationMetrics:
        """获取验证指标"""
        with self._metrics_lock:
            return self._metrics

    def reset_metrics(self) -> None:
        """重置验证指标"""
        with self._metrics_lock:
            self._metrics = ValidationMetrics()
        logger.info("验证指标已重置")

    def _generate_cache_key(self, contract: DataContract, data: Mapping[str, object]) -> str:
        """生成缓存键"""
        # 简单的哈希策略：契约名称+版本+数据键的排序字符串
        data_keys = sorted(data.keys())
        return f"{contract.name}:{contract.version}:{':'.join(data_keys)}"

    def list_contracts(self) -> dict[str, list[str]]:
        """列出所有已注册的契约"""
        return {
            "data_contracts": list(self._data_contracts.keys()),
            "service_contracts": list(self._service_contracts.keys()),
        }


# 全局验证注册表实例
_global_registry = ValidationRegistry()


def get_validation_registry() -> ValidationRegistry:
    """获取全局验证注册表"""
    return _global_registry


def register_data_contract(contract: DataContract) -> None:
    """注册数据契约到全局注册表"""
    _global_registry.register_data_contract(contract)


def register_service_contract(contract: ServiceContract) -> None:
    """注册服务契约到全局注册表"""
    _global_registry.register_service_contract(contract)


def validate_data(
    contract_name: str,
    data: Mapping[str, object],
    version: str = "latest",
    use_cache: bool = True,
) -> ContractValidationResult:
    """验证数据（全局函数）"""
    if use_cache:
        return _global_registry.validate_data_with_cache(contract_name, data, version)
    contract = _global_registry.get_data_contract(contract_name, version)
    if not contract:
        return ContractValidationResult(
            is_valid=False,
            errors=[f"未找到契约: {contract_name}:{version}"],
            warnings=[],
            validation_time=0.0,
            contract_name=contract_name,
            validation_type="data",
        )

    start_time = time.time()
    validation_result = contract.validate_data(dict(data))
    end_time = time.time()

    return ContractValidationResult(
        is_valid=validation_result.is_valid,
        errors=validation_result.errors,
        warnings=validation_result.warnings,
        validation_time=end_time - start_time,
        contract_name=contract_name,
        validation_type="data",
    )


def get_validation_metrics() -> JsonDict:
    """获取验证指标（字典格式，便于序列化）"""
    metrics = _global_registry.get_metrics()
    return {
        "total_validations": metrics.total_validations,
        "successful_validations": metrics.successful_validations,
        "failed_validations": metrics.failed_validations,
        "success_rate": metrics.success_rate,
        "avg_validation_time": metrics.avg_validation_time,
        "max_validation_time": metrics.max_validation_time,
        "min_validation_time": (
            metrics.min_validation_time if metrics.min_validation_time != float("inf") else 0.0
        ),
        "contract_stats": metrics.contract_stats,
        "config": {
            "enabled": ValidationConfig.is_enabled(),
            "strict_mode": ValidationConfig.is_strict_mode(),
            "timeout": ValidationConfig.get_timeout(),
        },
    }


def clear_validation_cache() -> None:
    """清空验证缓存"""
    _global_registry.clear_cache()


def reset_validation_metrics() -> None:
    """重置验证指标"""
    _global_registry.reset_metrics()
