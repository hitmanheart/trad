"""共享内核 - 数据契约定义

定义系统中的数据契约，确保数据传输的一致性和可靠性.

设计原则:
1. 类型安全: 使用dataclass和类型注解
2. 不可变性: 使用frozen dataclass确保数据不被意外修改
3. 验证完整: 提供完整的验证结果信息
4. 扩展性: 支持自定义验证规则和错误信息

注意：ValidationResult 已迁移到 share.types.validation_types 作为系统唯一权威定义。
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

# 导入系统唯一权威的验证结果类型
from share.types.validation_types import ValidationResult
from share.utils.utc_time import utc_now

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
ExpectedType = type | tuple[type, ...]


def _string_list(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _mapping_list(value: object) -> list[Mapping[str, object]]:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def _mapping_value(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _expected_type(value: object) -> ExpectedType | None:
    if isinstance(value, type):
        return value
    if isinstance(value, tuple):
        expected_items = tuple(item for item in value if isinstance(item, type))
        return expected_items if len(expected_items) == len(value) else None
    return None


def _expected_type_name(value: ExpectedType) -> str:
    if isinstance(value, tuple):
        return "|".join(item.__name__ for item in value)
    return value.__name__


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
    schema: JsonDict = field(default_factory=dict)
    required_fields: list[str] = field(default_factory=list)
    optional_fields: list[str] = field(default_factory=list)

    # 验证规则
    validation_rules: dict[str, JsonDict] = field(default_factory=dict)
    constraints: JsonDict = field(default_factory=dict)

    # 元数据
    created_at: datetime = field(default_factory=utc_now)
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
        expires_at = self.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return utc_now() > expires_at.astimezone(timezone.utc)

    @property
    def all_fields(self) -> list[str]:
        """所有字段（必需+可选）"""
        return self.required_fields + self.optional_fields

    def validate_data(self, data: Mapping[str, object]) -> ValidationResult:
        """验证数据是否符合契约"""
        errors = []
        warnings = []

        # 检查必需字段
        for field_name in self.required_fields:
            if field_name not in data:
                errors.append(f"缺少必填字段: {field_name}")
            elif data[field_name] is None:
                errors.append(f"必填字段不能为 None: {field_name}")

        # 检查未知字段
        known_fields = set(self.all_fields)
        data_fields = set(data.keys())
        unknown_fields = data_fields - known_fields

        if unknown_fields:
            warnings.append(f"存在未声明字段: {', '.join(sorted(unknown_fields))}")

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

    def _validate_field(self, field_name: str, value: object, rules: Mapping[str, object]) -> list[str]:
        """验证单个字段"""
        errors = []

        # 类型检查
        if "type" in rules:
            expected_type = _expected_type(rules["type"])
            if expected_type is not None and not isinstance(value, expected_type):
                errors.append(
                    f"字段 {field_name} 类型错误: "
                    f"expected={_expected_type_name(expected_type)}, actual={type(value).__name__}",
                )

        # 长度检查
        if "min_length" in rules and hasattr(value, "__len__"):
            min_length = rules["min_length"]
            if isinstance(min_length, int) and len(value) < min_length:
                errors.append(f"字段 {field_name} 长度不足: 最小长度 {rules['min_length']}")

        if "max_length" in rules and hasattr(value, "__len__"):
            max_length = rules["max_length"]
            if isinstance(max_length, int) and len(value) > max_length:
                errors.append(f"字段 {field_name} 长度超出限制: 最大长度 {rules['max_length']}")

        # 数值范围检查
        if "min_value" in rules and isinstance(value, int | float):
            min_value = rules["min_value"]
            if isinstance(min_value, int | float) and value < min_value:
                errors.append(f"字段 {field_name} 值过小: 最小值 {rules['min_value']}")

        if "max_value" in rules and isinstance(value, int | float):
            max_value = rules["max_value"]
            if isinstance(max_value, int | float) and value > max_value:
                errors.append(f"字段 {field_name} 值过大: 最大值 {rules['max_value']}")

        # 枚举值检查
        if "allowed_values" in rules:
            allowed_values = rules["allowed_values"]
            if isinstance(allowed_values, list) and value not in allowed_values:
                errors.append(f"字段值不在允许范围内: {field_name}")

        return errors

    def _validate_constraints(self, data: Mapping[str, object]) -> list[str]:
        """验证约束条件

        使用约束验证器处理复杂的验证逻辑，降低认知复杂度。
        """
        from .contracts_validation import ConstraintValidator

        errors = []
        validator = ConstraintValidator()

        for constraint_name, constraint_config in self.constraints.items():
            try:
                # 配置兼容：测试中使用的简写名称
                if constraint_name == "conditional_required":
                    constraint_name = "conditional_required_fields"

                constraint_mapping = _mapping_value(constraint_config)

                if constraint_name == "unique_fields":
                    # 唯一字段验证
                    unique_fields = _string_list(constraint_mapping.get("fields", []))
                    existing_data = _mapping_list(constraint_mapping.get("existing_data", []))
                    errors.extend(
                        validator.validate_unique_fields(data, unique_fields, existing_data),
                    )

                elif constraint_name == "conditional_required_fields":
                    # 条件必需字段验证
                    conditional_rules = (
                        [constraint_mapping]
                        if isinstance(constraint_config, Mapping)
                        else _mapping_list(constraint_config)
                    )
                    errors.extend(
                        validator.validate_conditional_required_fields(data, conditional_rules),
                    )

                elif constraint_name == "cross_field_validation":
                    # 跨字段验证
                    validation_rules = _mapping_list(constraint_mapping.get("rules", []))
                    errors.extend(
                        validator.validate_cross_field_constraints(data, validation_rules),
                    )

                elif constraint_name == "business_rules":
                    # 业务规则验证
                    business_rules = _mapping_list(constraint_mapping.get("rules", []))
                    errors.extend(validator.validate_business_rules(data, business_rules))

            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                errors.append(f"约束校验异常 {constraint_name}: {e}")

        return errors

    def _evaluate_constraint(self, data: Mapping[str, object], constraint_rule: object) -> bool:
        """评估约束条件（简化实现）"""
        # 这里可以实现更复杂的约束评估逻辑
        # 例如: 字段间的依赖关系、条件验证等
        return True

    def to_dict(self) -> JsonDict:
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
    created_at: datetime = field(default_factory=utc_now)
    tags: list[str] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        """完整的服务方法名"""
        return f"{self.service_name}.{self.method_name}"

    def validate_input(self, input_data: Mapping[str, object]) -> ValidationResult:
        """验证输入数据"""
        if self.input_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:input",
            )

        return self.input_contract.validate_data(input_data)

    def validate_output(self, output_data: Mapping[str, object]) -> ValidationResult:
        """验证输出数据"""
        if self.output_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:output",
            )

        return self.output_contract.validate_data(output_data)

    def validate_error(self, error_data: Mapping[str, object]) -> ValidationResult:
        """验证错误数据"""
        if self.error_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:error",
            )

        return self.error_contract.validate_data(error_data)

    def to_dict(self) -> JsonDict:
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
