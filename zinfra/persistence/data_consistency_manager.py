"""数据一致性管理器

提供数据一致性检查、验证和同步功能，确保不同数据源之间的数据一致性。
设计原则:
1. 统一标准: 定义统一的数据标准和验证规则
2. 多源验证: 支持多个数据源的一致性检查
3. 审计追踪: 记录所有一致性检查和同步操作
4. 可扩展性: 支持自定义数据标准和验证规则
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol, TypedDict, cast

from zinfra.base.audit import audit_logger, generate_trace_id

JsonDict = dict[str, object]


class ConsistencyReportDetail(TypedDict):
    required_columns: list[str]
    consistency_level: str
    validation_rules_count: int


class ConsistencyReport(TypedDict):
    timestamp: str
    registered_standards: int
    service_mappings: int
    details: dict[str, ConsistencyReportDetail]
    trace_id: str


class DataType(Enum):
    """数据类型枚举"""

    STOCK_DATA = "stock_data"
    INDEX_DATA = "index_data"
    FINANCIAL_DATA = "financial_data"
    MARKET_DATA = "market_data"


@dataclass
class DataStandard:
    """数据标准定义"""

    data_type: DataType
    required_columns: list[str]
    validation_rules: JsonDict
    consistency_level: str = "standard"  # strict, standard, loose


@dataclass
class ConsistencyCheckResult:
    """一致性检查结果"""

    is_consistent: bool
    issues: list[str]
    data_type: DataType
    checked_services: list[str]
    timestamp: str
    trace_id: str | None = None


class DataConsistencyManagerLike(Protocol):
    def check_consistency(
        self,
        data_type: DataType,
        data_samples: Mapping[str, object],
        trace_id: str | None = None,
    ) -> ConsistencyCheckResult:
        ...

    def get_consistency_report(
        self,
        data_types: list[DataType] | None = None,
        trace_id: str | None = None,
    ) -> ConsistencyReport:
        ...


class DataConsistencyManager:
    """数据一致性管理器"""

    def __init__(self) -> None:
        self.logger = logging.getLogger(__name__)
        self._data_standards: dict[DataType, DataStandard] = {}
        self._service_type_mappings: dict[str, JsonDict] = {}

    def check_consistency(
        self,
        data_type: DataType,
        data_samples: Mapping[str, object],
        trace_id: str | None = None,
    ) -> ConsistencyCheckResult:
        """检查数据一致性"""
        if trace_id is None:
            trace_id = generate_trace_id()

        # 记录审计日志
        audit_logger.info(
            "consistency_validation",
            "consistency_check_start",
            data={
                "data_type": data_type.value,
                "services_count": len(data_samples),
                "trace_id": trace_id,
            },
        )

        issues = []

        # 基本格式验证
        for service_name, data in data_samples.items():
            if not isinstance(data, dict):
                issues.append(f"服务 {service_name} 返回的数据格式不正确")

        # 检查数据标准
        standard = self._get_data_standard(data_type)
        if standard:
            for service_name, data in data_samples.items():
                if not isinstance(data, Mapping):
                    continue
                service_issues = self._validate_against_standard(data, standard, service_name)
                issues.extend(service_issues)

        is_consistent = len(issues) == 0

        result = ConsistencyCheckResult(
            is_consistent=is_consistent,
            issues=issues,
            data_type=data_type,
            checked_services=list(data_samples.keys()),
            timestamp=datetime.now().isoformat(),
            trace_id=trace_id,
        )

        # 记录检查结果
        audit_logger.info(
            "consistency_validation",
            "consistency_check_complete",
            data={
                "is_consistent": is_consistent,
                "issues_count": len(issues),
                "trace_id": trace_id,
            },
        )

        return result

    def _validate_against_standard(
        self,
        data: Mapping[str, object],
        standard: DataStandard,
        service_name: str,
    ) -> list[str]:
        """根据标准验证数据"""
        issues = []

        # 检查必需字段
        for column in standard.required_columns:
            if column not in data:
                issues.append(f"服务 {service_name} 缺少必需字段: {column}")

        # 应用验证规则
        for rule_name, rule_config in standard.validation_rules.items():
            if not self._apply_validation_rule(data, rule_name, rule_config):
                issues.append(f"服务 {service_name} 违反验证规则: {rule_name}")

        return issues

    def _apply_validation_rule(
        self,
        data: Mapping[str, object],
        rule_name: str,
        rule_config: object,
    ) -> bool:
        """应用验证规则"""
        # 这里可以实现具体的验证规则逻辑
        # 例如：数据类型检查、范围检查、格式检查等
        return True

    def _get_data_standard(self, data_type: DataType) -> DataStandard | None:
        """获取数据标准"""
        return self._data_standards.get(data_type)

    def register_data_standard(self, standard: DataStandard) -> None:
        """注册数据标准"""
        self._data_standards[standard.data_type] = standard
        self.logger.info("注册数据标准: %s", standard.data_type.value)

    def get_consistency_report(
        self,
        data_types: list[DataType] | None = None,
        trace_id: str | None = None,
    ) -> ConsistencyReport:
        """获取一致性报告"""
        if trace_id is None:
            trace_id = generate_trace_id()

        report: ConsistencyReport = {
            "timestamp": datetime.now().isoformat(),
            "registered_standards": len(self._data_standards),
            "service_mappings": len(self._service_type_mappings),
            "details": {},
            "trace_id": trace_id,
        }

        # 添加详细信息
        if data_types:
            for data_type in data_types:
                standard = self._get_data_standard(data_type)
                if standard:
                    report["details"][data_type.value] = {
                        "required_columns": standard.required_columns,
                        "consistency_level": standard.consistency_level,
                        "validation_rules_count": len(standard.validation_rules),
                    }

        # 记录审计日志
        audit_logger.info(
            "report_generated",
            "consistency_report_generated",
            data={
                "report_size": len(report["details"]),
                "trace_id": trace_id,
            },
        )

        return report


_data_consistency_manager: DataConsistencyManager | None = None


def get_data_consistency_manager() -> DataConsistencyManager:
    """获取全局数据一致性管理器实例"""
    global _data_consistency_manager

    if _data_consistency_manager is None:
        _data_consistency_manager = DataConsistencyManager()
    return _data_consistency_manager


def resolve_data_consistency_manager(
    data_consistency_manager: DataConsistencyManagerLike | None = None,
    *,
    owner: object | None = None,
) -> DataConsistencyManagerLike:
    """Resolve data-consistency manager: injected, owner, then legacy singleton getter."""
    if data_consistency_manager is not None:
        return data_consistency_manager

    if owner is not None:
        injected = getattr(owner, "data_consistency_manager", None)
        if injected is not None:
            return cast(DataConsistencyManagerLike, injected)
        injected_private = getattr(owner, "_data_consistency_manager", None)
        if injected_private is not None:
            return cast(DataConsistencyManagerLike, injected_private)

    return get_data_consistency_manager()
