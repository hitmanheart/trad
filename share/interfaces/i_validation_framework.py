"""数据验证框架接口定义

定义统一的数据验证抽象接口，支持多级验证和质量检查。
通过接口抽象实现验证层与业务层的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

# 导入系统唯一权威的验证结果类型


class ValidationLevel(Enum):
    """验证级别枚举"""

    BASIC = "basic"
    NORMAL = "normal"
    COMPREHENSIVE = "comprehensive"
    STRICT = "strict"


class ValidationSeverity(Enum):
    """数据验证问题严重性级别枚举

    注意：本枚举专门用于标记数据质量框架中的单个验证问题严重程度。
    不要与 share.types.validation_types.ValidationResult (dataclass) 混淆。
    """

    PASSED = "passed"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class ValidationIssue:
    """验证问题数据类"""

    severity: ValidationSeverity
    message: str
    file_path: str
    details: dict[str, Any] | None = None


@dataclass
class ValidationReport:
    """验证报告数据类"""

    total_files: int
    passed_files: int
    warning_files: int
    error_files: int
    issues: list[ValidationIssue]
    success_rate: float = 0.0

    def __post_init__(self):
        """计算成功率"""
        if self.total_files > 0:
            self.success_rate = self.passed_files / self.total_files
        else:
            self.success_rate = 0.0


class IValidationFramework(ABC):
    """数据验证框架接口

    定义统一的数据验证接口，支持:
    - 多级验证策略
    - 数据质量检查
    - 连续性验证
    - 验证报告生成
    """

    @abstractmethod
    def validate_file(
        self,
        file_path: Path,
        level: ValidationLevel = ValidationLevel.NORMAL,
    ) -> ValidationReport:
        """验证单个文件

        Args:
            file_path: 文件路径
            level: 验证级别

        Returns:
            验证报告

        """

    @abstractmethod
    def validate_directory(
        self,
        directory: Path,
        level: ValidationLevel = ValidationLevel.NORMAL,
    ) -> ValidationReport:
        """验证目录下所有文件

        Args:
            directory: 目录路径
            level: 验证级别

        Returns:
            验证报告

        """

    @abstractmethod
    def validate_data(
        self,
        data: Any,
        data_type: str,
        level: ValidationLevel = ValidationLevel.NORMAL,
    ) -> ValidationReport:
        """验证数据对象

        Args:
            data: 数据对象
            data_type: 数据类型标识
            level: 验证级别

        Returns:
            验证报告

        """

    @abstractmethod
    def register_validator(self, data_type: str, validator_func: Callable[..., bool]) -> bool:
        """注册自定义验证器

        Args:
            data_type: 数据类型标识
            validator_func: 验证函数

        Returns:
            是否注册成功

        """

    @abstractmethod
    def get_validation_rules(self, data_type: str) -> list[str]:
        """获取数据类型的验证规则

        Args:
            data_type: 数据类型标识

        Returns:
            验证规则列表

        """

    @abstractmethod
    def set_validation_level(self, level: ValidationLevel) -> None:
        """设置默认验证级别

        Args:
            level: 验证级别

        """

    @abstractmethod
    def generate_report(self, reports: list[ValidationReport]) -> str:
        """生成汇总验证报告

        Args:
            reports: 验证报告列表

        Returns:
            格式化的报告字符串

        """
