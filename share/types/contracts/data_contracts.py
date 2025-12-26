"""数据契约定义

定义数据传输、存储和处理的契约规范。
"""

from dataclasses import dataclass, field
from datetime import datetime

from ..business.data_types import DataType
from ..core.base_enums import ValidationLevel
from .field_contracts import EntityContract


@dataclass
class DataContract(EntityContract):
    """数据契约定义"""

    data_type: DataType | None = field(default=None)
    version: str = "1.0"
    schema_version: str = "1.0"
    validation_level: ValidationLevel = ValidationLevel.NORMAL
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: datetime | None = None

    def is_expired(self) -> bool:
        """检查契约是否过期"""
        if self.expires_at is None:
            return False
        return datetime.now() > self.expires_at
