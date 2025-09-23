"""共享内核 - 数据契约定义

定义系统中的数据契约和验证结果, 确保数据传输的一致性和可靠性.

设计原则:
1. 类型安全: 使用dataclass和类型注解
2. 不可变性: 使用frozen dataclass确保数据不被意外修改
3. 验证完整: 提供完整的验证结果信息
4. 扩展性: 支持自定义验证规则和错误信息
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class ValidationLevel(Enum):
    """验证级别枚举"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class ContractStatus(Enum):
    """契约状态枚举"""

    VALID = "valid"
    INVALID = "invalid"
    PENDING = "pending"
    EXPIRED = "expired"


@dataclass(frozen=True)
class ValidationResult:
    """验证结果

    封装数据验证的结果信息, 包括是否通过验证、错误信息、警告信息等.
    使用frozen=True确保结果不可变, 提高数据安全性.
    """

    # 基本验证信息
    is_valid: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    # 详细信息
    validation_time: datetime = field(default_factory=datetime.utcnow)
    validator_name: str | None = None
    context: dict[str, Any] = field(default_factory=dict)

    # 性能信息
    validation_duration_ms: float | None = None

    @property
    def has_errors(self) -> bool:
        """是否有错误"""
        return len(self.errors) > 0

    @property
    def has_warnings(self) -> bool:
        """是否有警告"""
        return len(self.warnings) > 0

    def add_error(self, error: str) -> None:
        """添加错误（注意: frozen=True, 这里仅用于文档说明）"""
        # 由于dataclass是frozen的, 实际使用时需要创建新实例
        pass

    def add_warning(self, warning: str) -> None:
        """添加警告（注意: frozen=True, 这里仅用于文档说明）"""
        # 由于dataclass是frozen的, 实际使用时需要创建新实例
        pass

    @classmethod
    def create_valid(
        cls, validator_name: str | None = None, context: dict[str, Any] | None = None
    ) -> "ValidationResult":
        """创建有效的验证结果"""
        return cls(is_valid=True, validator_name=validator_name, context=context or {})

    @classmethod
    def create_invalid(
        cls,
        errors: list[str],
        warnings: list[str] | None = None,
        validator_name: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> "ValidationResult":
        """创建无效的验证结果"""
        return cls(
            is_valid=False,
            errors=errors,
            warnings=warnings or [],
            validator_name=validator_name,
            context=context or {},
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "is_valid": self.is_valid,
            "errors": self.errors,
            "warnings": self.warnings,
            "validation_time": self.validation_time.isoformat(),
            "validator_name": self.validator_name,
            "context": self.context,
            "validation_duration_ms": self.validation_duration_ms,
        }


@dataclass(frozen=True)
class DataContract:
    """数据契约

    定义数据的结构、约束和验证规则.
    用于确保数据在系统间传输时的一致性和完整性.
    """

    # 基本信息
    name: str
    version: str
    description: str | None = None

    # 契约定义
    schema: dict[str, Any] = field(default_factory=dict)
    required_fields: list[str] = field(default_factory=list)
    optional_fields: list[str] = field(default_factory=list)

    # 验证规则
    validation_rules: dict[str, Any] = field(default_factory=dict)
    constraints: dict[str, Any] = field(default_factory=dict)

    # 元数据
    created_at: datetime = field(default_factory=datetime.utcnow)
    created_by: str | None = None
    tags: list[str] = field(default_factory=list)

    # 状态信息
    status: ContractStatus = ContractStatus.VALID
    expires_at: datetime | None = None

    @property
    def is_expired(self) -> bool:
        """是否已过期"""
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    @property
    def all_fields(self) -> list[str]:
        """所有字段（必需+可选）"""
        return self.required_fields + self.optional_fields

    def validate_data(self, data: dict[str, Any]) -> ValidationResult:
        """验证数据是否符合契约"""
        errors = []
        warnings = []

        # 检查必需字段
        for field_name in self.required_fields:
            if field_name not in data:
                errors.append(f"缺少必需字段: {field_name}")
            elif data[field_name] is None:
                errors.append(f"必需字段不能为空: {field_name}")

        # 检查未知字段
        known_fields = set(self.all_fields)
        data_fields = set(data.keys())
        unknown_fields = data_fields - known_fields

        if unknown_fields:
            warnings.append(f"发现未知字段: {', '.join(unknown_fields)}")

        # 应用验证规则
        for field_name, rules in self.validation_rules.items():
            if field_name in data:
                field_errors = self._validate_field(field_name, data[field_name], rules)
                errors.extend(field_errors)

        # 应用约束条件
        constraint_errors = self._validate_constraints(data)
        errors.extend(constraint_errors)

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            validator_name=f"DataContract:{self.name}",
            context={"contract_version": self.version},
        )

    def _validate_field(self, field_name: str, value: Any, rules: dict[str, Any]) -> list[str]:
        """验证单个字段"""
        errors = []

        # 类型检查
        if "type" in rules:
            expected_type = rules["type"]
            if not isinstance(value, expected_type):
                errors.append(
                    f"字段 {field_name} 类型错误, 期望 {expected_type.__name__}, "
                    f"实际 {type(value).__name__}"
                )

        # 长度检查
        if "min_length" in rules and hasattr(value, "__len__"):
            if len(value) < rules["min_length"]:
                errors.append(f"字段 {field_name} 长度不足, 最小长度 {rules['min_length']}")

        if "max_length" in rules and hasattr(value, "__len__"):
            if len(value) > rules["max_length"]:
                errors.append(f"字段 {field_name} 长度超限, 最大长度 {rules['max_length']}")

        # 数值范围检查
        if "min_value" in rules and isinstance(value, int | float):
            if value < rules["min_value"]:
                errors.append(f"字段 {field_name} 值过小, 最小值 {rules['min_value']}")

        if "max_value" in rules and isinstance(value, int | float):
            if value > rules["max_value"]:
                errors.append(f"字段 {field_name} 值过大, 最大值 {rules['max_value']}")

        # 枚举值检查
        if "allowed_values" in rules:
            if value not in rules["allowed_values"]:
                errors.append(f"字段 {field_name} 值不在允许范围内: {rules['allowed_values']}")

        return errors

    def _validate_constraints(self, data: dict[str, Any]) -> list[str]:
        """验证约束条件"""
        errors = []

        for constraint_name, constraint_config in self.constraints.items():
            try:
                if constraint_name == "unique_fields":
                    # 检查字段值的唯一性（需要外部数据源支持）
                    pass
                elif constraint_name == "conditional_required":
                    # 条件必需字段
                    condition_field = constraint_config.get("condition_field")
                    condition_value = constraint_config.get("condition_value")
                    required_fields = constraint_config.get("required_fields", [])

                    if condition_field in data and data[condition_field] == condition_value:
                        for field in required_fields:
                            if field not in data or data[field] is None:
                                errors.append(
                                    f"条件必需字段缺失: {field} "
                                    f"(当 {condition_field}={condition_value} 时)"
                                )
                elif constraint_name == "cross_field_validation":
                    # 跨字段验证
                    validation_rules = constraint_config.get("rules", [])
                    for rule in validation_rules:
                        rule_type = rule.get("type")
                        if rule_type == "field_comparison":
                            field1 = rule.get("field1")
                            field2 = rule.get("field2")
                            operator = rule.get("operator", "==")

                            if field1 in data and field2 in data:
                                val1, val2 = data[field1], data[field2]
                                if not self._compare_values(val1, val2, operator):
                                    errors.append(f"跨字段验证失败: {field1} {operator} {field2}")
                        elif rule_type == "sum_validation":
                            fields = rule.get("fields", [])
                            expected_sum = rule.get("expected_sum")
                            tolerance = rule.get("tolerance", 0)

                            if all(field in data for field in fields):
                                actual_sum = sum(
                                    data[field]
                                    for field in fields
                                    if isinstance(data[field], int | float)
                                )
                                if abs(actual_sum - expected_sum) > tolerance:
                                    errors.append(
                                        f"字段求和验证失败: 期望 {expected_sum}, 实际 {actual_sum}"
                                    )
                elif constraint_name == "business_rules":
                    # 业务规则验证
                    rules = constraint_config.get("rules", [])
                    for rule in rules:
                        rule_name = rule.get("name", "未命名规则")
                        rule_errors = self._validate_business_rule(data, rule)
                        if rule_errors:
                            errors.extend([f"{rule_name}: {err}" for err in rule_errors])

            except Exception as e:
                errors.append(f"约束验证异常 {constraint_name}: {e}")

        return errors

    def _compare_values(self, val1: Any, val2: Any, operator: str) -> bool:
        """比较两个值"""
        try:
            if operator == "==":
                return val1 == val2
            elif operator == "!=":
                return val1 != val2
            elif operator == ">":
                return val1 > val2
            elif operator == ">=":
                return val1 >= val2
            elif operator == "<":
                return val1 < val2
            elif operator == "<=":
                return val1 <= val2
            else:
                return False
        except (TypeError, ValueError):
            return False

    def _validate_business_rule(self, data: dict[str, Any], rule: dict[str, Any]) -> list[str]:
        """验证业务规则"""
        errors = []
        rule_type = rule.get("type")

        if rule_type == "range_check":
            field = rule.get("field")
            min_val = rule.get("min_value")
            max_val = rule.get("max_value")

            if field in data and isinstance(data[field], int | float):
                value = data[field]
                if min_val is not None and value < min_val:
                    errors.append(f"字段 {field} 值 {value} 小于最小值 {min_val}")
                if max_val is not None and value > max_val:
                    errors.append(f"字段 {field} 值 {value} 大于最大值 {max_val}")

        elif rule_type == "pattern_match":
            field = rule.get("field")
            pattern = rule.get("pattern")

            if field in data and isinstance(data[field], str):
                import re

                if not re.match(pattern, data[field]):
                    errors.append(f"字段 {field} 不匹配模式 {pattern}")

        elif rule_type == "custom_function":
            function_name = rule.get("function")
            # 这里可以扩展为支持自定义验证函数
            errors.append(f"自定义函数验证暂未实现: {function_name}")

        return errors

    def _evaluate_constraint(self, data: dict[str, Any], constraint_rule: Any) -> bool:
        """评估约束条件（简化实现）"""
        # 这里可以实现更复杂的约束评估逻辑
        # 例如: 字段间的依赖关系、条件验证等
        return True

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "schema": self.schema,
            "required_fields": self.required_fields,
            "optional_fields": self.optional_fields,
            "validation_rules": self.validation_rules,
            "constraints": self.constraints,
            "created_at": self.created_at.isoformat(),
            "created_by": self.created_by,
            "tags": self.tags,
            "status": self.status.value,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }


@dataclass(frozen=True)
class ServiceContract:
    """服务契约

    定义服务接口的输入输出契约, 确保服务调用的一致性.
    """

    # 基本信息
    service_name: str
    method_name: str
    version: str
    description: str | None = None

    # 契约定义
    input_contract: DataContract | None = None
    output_contract: DataContract | None = None
    error_contract: DataContract | None = None

    # 服务属性
    is_async: bool = False
    timeout_seconds: int | None = None
    retry_count: int = 0

    # 元数据
    created_at: datetime = field(default_factory=datetime.utcnow)
    tags: list[str] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        """完整的服务方法名"""
        return f"{self.service_name}.{self.method_name}"

    def validate_input(self, input_data: dict[str, Any]) -> ValidationResult:
        """验证输入数据"""
        if self.input_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:input"
            )

        return self.input_contract.validate_data(input_data)

    def validate_output(self, output_data: dict[str, Any]) -> ValidationResult:
        """验证输出数据"""
        if self.output_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:output"
            )

        return self.output_contract.validate_data(output_data)

    def validate_error(self, error_data: dict[str, Any]) -> ValidationResult:
        """验证错误数据"""
        if self.error_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:error"
            )

        return self.error_contract.validate_data(error_data)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "service_name": self.service_name,
            "method_name": self.method_name,
            "version": self.version,
            "description": self.description,
            "input_contract": self.input_contract.to_dict() if self.input_contract else None,
            "output_contract": self.output_contract.to_dict() if self.output_contract else None,
            "error_contract": self.error_contract.to_dict() if self.error_contract else None,
            "is_async": self.is_async,
            "timeout_seconds": self.timeout_seconds,
            "retry_count": self.retry_count,
            "created_at": self.created_at.isoformat(),
            "tags": self.tags,
        }
