"""验证类型定义 (Validation Types)

系统唯一权威的验证结果类型定义。

本模块定义了验证结果的标准数据结构，作为系统中所有验证功能的统一契约。
所有需要表示验证结果的模块都应该从此处导入 ValidationResult，确保类型一致性。

设计原则:
1. 类型安全: 使用dataclass和类型注解
2. 不可变性: 使用frozen dataclass确保数据不被意外修改
3. 验证完整: 提供完整的验证结果信息
4. 扩展性: 支持自定义验证规则和错误信息

Author: System Architecture
Date: 2025-10-12
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from share.utils.utc_time import utc_now


@dataclass(frozen=True)
class ValidationResult:
    """验证结果 - 系统唯一权威定义

    封装数据验证的结果信息, 包括是否通过验证、错误信息、警告信息等.
    使用frozen=True确保结果不可变, 提高数据安全性.

    本类型是系统中所有验证功能的统一契约，用于:
    - 契约级验证 (zcore.kernel.contracts)
    - 服务验证 (zservices.validation)
    - 数据验证 (通过适配转换)
    - 自动验证辅助 (zcore.kernel.auto_validation)

    Examples:
        >>> # 创建有效的验证结果
        >>> result = ValidationResult.create_valid()
        >>> assert result.is_valid

        >>> # 创建带错误的验证结果
        >>> result = ValidationResult.create_invalid(
        ...     errors=["字段缺失"],
        ...     warnings=["建议补充"]
        ... )
        >>> assert not result.is_valid
        >>> assert result.has_errors

    """

    # 基本验证信息
    is_valid: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    # 详细信息
    validation_time: datetime = field(default_factory=utc_now)
    validator_name: str | None = None
    context: dict[str, object] = field(default_factory=dict)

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

    def add_warning(self, warning: str) -> None:
        """添加警告（注意: frozen=True, 这里仅用于文档说明）"""
        # 由于dataclass是frozen的, 实际使用时需要创建新实例

    @classmethod
    def create_valid(
        cls,
        validator_name: str | None = None,
        context: Mapping[str, object] | None = None,
    ) -> "ValidationResult":
        """创建有效的验证结果"""
        return cls(is_valid=True, validator_name=validator_name, context=dict(context or {}))

    @classmethod
    def create_invalid(
        cls,
        errors: list[str],
        warnings: list[str] | None = None,
        validator_name: str | None = None,
        context: Mapping[str, object] | None = None,
    ) -> "ValidationResult":
        """创建无效的验证结果"""
        return cls(
            is_valid=False,
            errors=errors,
            warnings=warnings or [],
            validator_name=validator_name,
            context=dict(context or {}),
        )

    def to_dict(self) -> dict[str, object]:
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


__all__ = ["ValidationResult"]
