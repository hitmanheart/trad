"""共享内核 - 数据契约定义

定义系统中的数据契约，确保数据传输的一致性和可靠性.

设计原则:
1. 类型安全: 使用dataclass和类型注解
2. 不可变性: 使用frozen dataclass确保数据不被意外修改
3. 验证完整: 提供完整的验证结果信息
4. 扩展性: 支持自定义验证规则和错误信息

注意：ValidationResult 已迁移到 share.types.validation_types 作为系统唯一权威定义。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

# 导入系统唯一权威的验证结果类型
from share.types.validation_types import ValidationResult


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
                errors.append(f"필수 필드 누락: {field_name}")
            elif data[field_name] is None:
                errors.append(f"필수 필드가 None인 경우: {field_name}")

        # 检查未知字段
        known_fields = set(self.all_fields)
        data_fields = set(data.keys())
        unknown_fields = data_fields - known_fields

        if unknown_fields:
            warnings.append(f"알 수 없는 필드: {', '.join(sorted(unknown_fields))}")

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

    def _validate_field(self, field_name: str, value: object, rules: dict[str, Any]) -> list[str]:
        """验证单个字段"""
        errors = []

        # 类型检查
        if "type" in rules:
            expected_type = rules["type"]
            if not isinstance(value, expected_type):
                errors.append(
                    f"필드 {field_name} 타입 오류: "
                    f"expected={expected_type.__name__}, actual={type(value).__name__}",
                )

        # 长度检查
        if "min_length" in rules and hasattr(value, "__len__"):
            if len(value) < rules["min_length"]:
                errors.append(f"필드 {field_name} 길이 부족: 최소 길이 {rules['min_length']}")

        if "max_length" in rules and hasattr(value, "__len__"):
            if len(value) > rules["max_length"]:
                errors.append(f"필드 {field_name} 길이 초과: 최대 길이 {rules['max_length']}")

        # 数值范围检查
        if "min_value" in rules and isinstance(value, int | float):
            if value < rules["min_value"]:
                errors.append(f"필드 {field_name} 값이 작음: 최소값 {rules['min_value']}")

        if "max_value" in rules and isinstance(value, int | float):
            if value > rules["max_value"]:
                errors.append(f"필드 {field_name} 값이 큼: 최대값 {rules['max_value']}")

        # 枚举值检查
        if "allowed_values" in rules:
            if value not in rules["allowed_values"]:
                errors.append(f"값이 허용 값에 포함되지 않음: {field_name}")

        return errors

    def _validate_constraints(self, data: dict[str, Any]) -> list[str]:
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

                if constraint_name == "unique_fields":
                    # 唯一字段验证
                    unique_fields = constraint_config.get("fields", [])
                    existing_data = constraint_config.get("existing_data", [])
                    errors.extend(
                        validator.validate_unique_fields(data, unique_fields, existing_data),
                    )

                elif constraint_name == "conditional_required_fields":
                    # 条件必需字段验证
                    conditional_rules = (
                        [constraint_config]
                        if isinstance(constraint_config, dict)
                        else constraint_config
                    )
                    errors.extend(
                        validator.validate_conditional_required_fields(data, conditional_rules),
                    )

                elif constraint_name == "cross_field_validation":
                    # 跨字段验证
                    validation_rules = constraint_config.get("rules", [])
                    errors.extend(
                        validator.validate_cross_field_constraints(data, validation_rules),
                    )

                elif constraint_name == "business_rules":
                    # 业务规则验证
                    business_rules = constraint_config.get("rules", [])
                    errors.extend(validator.validate_business_rules(data, business_rules))

            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                errors.append(f"제약 검증 예외 {constraint_name}: {e}")

        return errors

    def _evaluate_constraint(self, data: dict[str, Any], constraint_rule: object) -> bool:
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
                validator_name=f"ServiceContract:{self.full_name}:input",
            )

        return self.input_contract.validate_data(input_data)

    def validate_output(self, output_data: dict[str, Any]) -> ValidationResult:
        """验证输出数据"""
        if self.output_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:output",
            )

        return self.output_contract.validate_data(output_data)

    def validate_error(self, error_data: dict[str, Any]) -> ValidationResult:
        """验证错误数据"""
        if self.error_contract is None:
            return ValidationResult.create_valid(
                validator_name=f"ServiceContract:{self.full_name}:error",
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
