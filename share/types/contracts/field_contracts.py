"""字段契约定义

定义字段的验证规则、约束条件和契约规范。
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from ..core.base_enums import ValidationLevel


@dataclass
class FieldContract:
    """字段契约定义"""

    name: str
    field_type: type
    required: bool = True
    validation_level: ValidationLevel = ValidationLevel.NORMAL
    validators: list[Callable[[object], bool]] = field(default_factory=list)
    constraints: dict[str, object] = field(default_factory=dict)
    description: str | None = None


@dataclass
class EntityContract:
    """实体契约定义"""

    name: str
    fields: list[FieldContract] = field(default_factory=list)
    validation_rules: dict[str, object] = field(default_factory=dict)
    metadata: dict[str, object] = field(default_factory=dict)
