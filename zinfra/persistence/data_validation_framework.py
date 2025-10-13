"""数据验证框架
提供全面的数据质量检查和连续性验证功能，确保下载的数据资产符合质量标准。
"""
import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd

# 导入系统唯一权威的验证结果类型
from share.types.validation_types import ValidationResult


class ValidationLevel(Enum):
    """验证级别枚举"""

    BASIC = "basic"  # 基础验证
    NORMAL = "normal"  # 标准验证
    COMPREHENSIVE = "comprehensive"  # 全面验证
    STRICT = "strict"  # 严格验证


class ValidationSeverity(Enum):
    """数据验证问题严重性级别枚举

    注意：本枚举专门用于标记数据质量框架中的单个验证问题严重程度。
    不要与 share.types.validation_types.ValidationResult (dataclass) 混淆。
    """

    PASSED = "passed"  # 通过
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误


@dataclass
class ValidationIssue:
    """验证问题数据类"""

    severity: ValidationSeverity
    message: str
    file_path: str
    details: dict[str, Any] = None


@dataclass
class ValidationReport:
    """验证报告数据类"""

    total_files: int
    passed_files: int
    warning_files: int
    error_files: int
    issues: list[ValidationIssue]

    @property
    def success_rate(self) -> float:
        """获取成功率"""
        if self.total_files > 0:
            return self.passed_files / self.total_files
        return 0.0

    def to_validation_result(self) -> ValidationResult:
        """转换为标准 ValidationResult

        将数据质量报告转换为系统统一的验证结果格式。
        """
        return ValidationResult(
            is_valid=(self.error_files == 0),
            errors=[
                issue.message
                for issue in self.issues
                if issue.severity == ValidationSeverity.ERROR
            ],
            warnings=[
                issue.message
                for issue in self.issues
                if issue.severity == ValidationSeverity.WARNING
            ],
            context={
                "total_files": self.total_files,
                "passed_files": self.passed_files,
                "warning_files": self.warning_files,
                "error_files": self.error_files,
                "success_rate": self.success_rate,
            },
        )


class DataValidationFramework:
    """数据验证框架主类"""

    def __init__(self, validation_level: ValidationLevel = ValidationLevel.NORMAL):
        self.validation_level = validation_level
        self.logger = logging.getLogger(__name__)

        # 验证规则配置
        self.validation_rules = {
            "min_rows": 1,
            "max_missing_ratio": 0.1,  # 最大缺失数据比例
            "price_range": (0.01, 10000),  # 价格合理范围
            "volume_range": (0, float("inf")),  # 成交量合理范围
        }

    def validate_stock_data_directory(self, data_dir: Path) -> ValidationReport:
        """验证股票数据目录"""
        if not data_dir.exists():
            issues = [ValidationIssue(
                severity=ValidationSeverity.ERROR,
                message="数据目录不存在",
                file_path=str(data_dir),
            )]
            return ValidationReport(
                total_files=0,
                passed_files=0,
                warning_files=0,
                error_files=1,
                issues=issues,
            )

        # 实现目录验证逻辑
        return ValidationReport(
            total_files=0,
            passed_files=0,
            warning_files=0,
            error_files=0,
            issues=[],
        )

    def _validate_single_file(self, file_path: Path) -> list[ValidationIssue]:
        """验证单个文件"""
        issues = []

        try:
            # 检查文件是否存在
            if not file_path.exists():
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="文件不存在",
                    file_path=str(file_path),
                ))
                return issues

            # 检查文件大小
            if file_path.stat().st_size == 0:
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="文件为空",
                    file_path=str(file_path),
                ))
                return issues

            # 读取数据
            try:
                df = pd.read_csv(file_path)
            except Exception as e:
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=f"读取文件失败: {e!s}",
                    file_path=str(file_path),
                ))
                return issues

            # 基础验证
            issues.extend(self._validate_basic_structure(df, file_path))

            # 根据验证级别进行更深入的验证
            if self.validation_level in [ValidationLevel.COMPREHENSIVE, ValidationLevel.STRICT]:
                issues.extend(self._validate_data_quality(df, file_path))

            if self.validation_level == ValidationLevel.COMPREHENSIVE:
                issues.extend(self._validate_data_continuity(df, file_path))

        except Exception as e:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                message=f"验证过程出错: {e!s}",
                file_path=str(file_path),
            ))

        return issues

    def _validate_basic_structure(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证基础结构"""
        issues = []

        # 检查行数
        if len(df) < self.validation_rules["min_rows"]:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.WARNING,
                message="数据行数过少",
                file_path=str(file_path),
            ))

        # 检查必需列
        required_columns = ["date", "open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                message="缺少必需列",
                file_path=str(file_path),
                details={"missing_columns": missing_columns},
            ))

        # 检查数据类型
        numeric_columns = ["open", "high", "low", "close", "volume"]
        for col in numeric_columns:
            if col in df.columns and not pd.api.types.is_numeric_dtype(df[col]):
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    message=f"列 {col} 不是数值类型",
                    file_path=str(file_path),
                    details={"column": col},
                ))

        return issues

    def _validate_data_quality(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证数据质量"""
        issues = []

        # 实现数据质量验证逻辑
        return issues

    def _validate_data_continuity(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证数据连续性"""
        issues = []

        if "date" not in df.columns:
            return issues

        try:
            # 转换日期列
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date")

            # 检查日期重复
            duplicate_dates = df[df["date"].duplicated()]
            if not duplicate_dates.empty:
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    message="发现重复日期",
                    file_path=str(file_path),
                    details={"duplicate_count": len(duplicate_dates)},
                ))

            # 检查日期间隔
            date_diff = df["date"].diff().dt.days
            large_gaps = date_diff[date_diff > 7]  # 超过7天的间隔
            if not large_gaps.empty:
                issues.append(ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    message="发现较大日期间隔",
                    file_path=str(file_path),
                    details={"max_gap": large_gaps.max()},
                ))

        except Exception as e:
            issues.append(ValidationIssue(
                severity=ValidationSeverity.ERROR,
                message=f"日期连续性验证失败: {e!s}",
                file_path=str(file_path),
            ))

        return issues

    def validate_dataframe(self, df: pd.DataFrame) -> dict[str, Any]:
        """验证DataFrame (兼容旧接口)"""
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as temp_file:
            temp_path = Path(temp_file.name)

        try:
            df.to_csv(temp_path, index=False)
            issues = self._validate_single_file(temp_path)

            # 转换为旧格式
            missing_values = {}
            validation_issues = []

            for issue in issues:
                if issue.severity == ValidationSeverity.ERROR:
                    missing_values.update(issue.details or {})
                validation_issues.append(issue.message)

            return {
                "missing_values": missing_values,
                "validation_issues": validation_issues,
            }

        finally:
            if temp_path.exists():
                temp_path.unlink()
