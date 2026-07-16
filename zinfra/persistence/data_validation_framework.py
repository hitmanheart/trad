"""数据验证框架
提供全面的数据质量检查和连续性验证功能，确保下载的数据资产符合质量标准。
"""

import logging
from pathlib import Path

import pandas as pd

# 导入系统唯一权威的验证结果类型
from share.types import ValidationIssue, ValidationLevel, ValidationReport, ValidationSeverity

JsonDict = dict[str, object]


class DataValidationFramework:
    """数据验证框架主类"""

    def __init__(self, validation_level: ValidationLevel = ValidationLevel.NORMAL) -> None:
        self.validation_level = validation_level
        self.logger = logging.getLogger(__name__)

        # 验证规则配置
        self.validation_rules: JsonDict = {
            "min_rows": 1,
            "max_missing_ratio": 0.1,  # 最大缺失数据比例
            "price_range": (0.01, 10000),  # 价格合理范围
            "volume_range": (0, float("inf")),  # 成交量合理范围
        }

    def validate_stock_data_directory(self, data_dir: Path) -> ValidationReport:
        """验证股票数据目录"""
        return self.validate_data_directory(data_dir)

    def validate_data_directory(self, data_dir: Path) -> ValidationReport:
        """验证存储目录的文件存在性、可读性与空文件状态。

        不在此处假定 OHLC 字段；DataFrame 业务语义由共享 Pandera 契约层负责。
        """
        if not data_dir.exists():
            missing_directory_issues = [
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="数据目录不存在",
                    file_path=str(data_dir),
                )
            ]
            return ValidationReport(
                total_files=0,
                passed_files=0,
                warning_files=0,
                error_files=1,
                issues=missing_directory_issues,
            )

        files = sorted(data_dir.rglob("*.csv"))
        issues: list[ValidationIssue] = []
        passed_files = 0
        for file_path in files:
            file_issues = self._validate_storage_file(file_path)
            issues.extend(file_issues)
            if not any(issue.severity == ValidationSeverity.ERROR for issue in file_issues):
                passed_files += 1
        return ValidationReport(
            total_files=len(files),
            passed_files=passed_files,
            warning_files=sum(1 for issue in issues if issue.severity == ValidationSeverity.WARNING),
            error_files=sum(1 for issue in issues if issue.severity == ValidationSeverity.ERROR),
            issues=issues,
        )

    def _validate_storage_file(self, file_path: Path) -> list[ValidationIssue]:
        if file_path.stat().st_size == 0:
            return [ValidationIssue(severity=ValidationSeverity.ERROR, message="文件为空", file_path=str(file_path))]
        try:
            df = pd.read_csv(file_path)
        except (OSError, UnicodeError, pd.errors.ParserError, ValueError) as exc:
            return [ValidationIssue(severity=ValidationSeverity.ERROR, message=f"读取文件失败: {exc!s}", file_path=str(file_path))]
        if df.empty:
            return [ValidationIssue(severity=ValidationSeverity.WARNING, message="数据文件无记录", file_path=str(file_path))]
        return []

    def validate_dataframe_report(
        self,
        df: pd.DataFrame,
        *,
        file_path: str = "",
        validation_level: ValidationLevel | None = None,
    ) -> ValidationReport:
        """验证 DataFrame 并返回统一 ValidationReport（供上层服务复用）"""
        level = validation_level or self.validation_level
        path = Path(file_path) if file_path else Path("<dataframe>")

        issues: list[ValidationIssue] = []
        issues.extend(self._validate_basic_structure(df, path))

        if level in [ValidationLevel.COMPREHENSIVE, ValidationLevel.STRICT]:
            issues.extend(self._validate_data_quality(df, path))
        if level == ValidationLevel.COMPREHENSIVE:
            issues.extend(self._validate_data_continuity(df, path))

        has_error = any(issue.severity == ValidationSeverity.ERROR for issue in issues)
        has_warning = any(issue.severity == ValidationSeverity.WARNING for issue in issues)

        return ValidationReport(
            total_files=1,
            passed_files=0 if has_error else 1,
            warning_files=1 if (not has_error and has_warning) else 0,
            error_files=1 if has_error else 0,
            issues=issues,
        )

    def _validate_single_file(self, file_path: Path) -> list[ValidationIssue]:
        """验证单个文件"""
        issues = []

        try:
            # 检查文件是否存在
            if not file_path.exists():
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="文件不存在",
                        file_path=str(file_path),
                    )
                )
                return issues

            # 检查文件大小
            if file_path.stat().st_size == 0:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="文件为空",
                        file_path=str(file_path),
                    )
                )
                return issues

            # 读取数据
            try:
                df = pd.read_csv(file_path)
            except (OSError, UnicodeError, pd.errors.ParserError, ValueError) as e:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message=f"读取文件失败: {e!s}",
                        file_path=str(file_path),
                    )
                )
                return issues

            # 基础验证
            issues.extend(self._validate_basic_structure(df, file_path))

            # 根据验证级别进行更深入的验证
            if self.validation_level in [ValidationLevel.COMPREHENSIVE, ValidationLevel.STRICT]:
                issues.extend(self._validate_data_quality(df, file_path))

            if self.validation_level == ValidationLevel.COMPREHENSIVE:
                issues.extend(self._validate_data_continuity(df, file_path))

        except (
            OSError,
            UnicodeError,
            pd.errors.ParserError,
            TypeError,
            ValueError,
            AttributeError,
            KeyError,
        ) as e:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=f"验证过程出错: {e!s}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _validate_basic_structure(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证基础结构"""
        issues: list[ValidationIssue] = []

        # 检查行数
        min_rows = self._rule_int("min_rows", default=1)
        if len(df) < min_rows:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    message="数据行数过少",
                    file_path=str(file_path),
                )
            )

        # 检查必需列
        required_columns = ["date", "open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="缺少必需列",
                    file_path=str(file_path),
                    details={"missing_columns": missing_columns},
                )
            )

        # 检查数据类型
        numeric_columns = ["open", "high", "low", "close", "volume"]
        for col in numeric_columns:
            if col in df.columns and not pd.api.types.is_numeric_dtype(df[col]):
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        message=f"列 {col} 不是数值类型",
                        file_path=str(file_path),
                        details={"column": col},
                    )
                )

        return issues

    def _validate_data_quality(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证数据质量"""
        issues: list[ValidationIssue] = []

        # 实现数据质量验证逻辑
        return issues

    def _validate_data_continuity(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """验证数据连续性"""
        issues: list[ValidationIssue] = []

        if "date" not in df.columns:
            return issues

        try:
            # 转换日期列
            df = df.copy()
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.sort_values("date")

            # 检查日期重复
            duplicate_dates = df[df["date"].duplicated()]
            if not duplicate_dates.empty:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        message="发现重复日期",
                        file_path=str(file_path),
                        details={"duplicate_count": len(duplicate_dates)},
                    )
                )

            # 检查日期间隔
            date_diff_days = df["date"].diff().dt.days
            large_gaps = date_diff_days[date_diff_days > 7]  # 超过7天的间隔
            if not large_gaps.empty:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        message="发现较大日期间隔",
                        file_path=str(file_path),
                        details={"max_gap": large_gaps.max()},
                    )
                )

        except (TypeError, ValueError, AttributeError, KeyError) as e:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=f"日期连续性验证失败: {e!s}",
                    file_path=str(file_path),
                )
            )

        return issues

    def validate_dataframe(self, df: pd.DataFrame) -> JsonDict:
        """验证DataFrame (兼容旧接口)"""
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as temp_file:
            temp_path = Path(temp_file.name)

        try:
            df.to_csv(temp_path, index=False)
            issues = self._validate_single_file(temp_path)

            # 转换为旧格式
            missing_values: JsonDict = {}
            validation_issues: list[str] = []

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

    def _rule_int(self, key: str, *, default: int) -> int:
        value = self.validation_rules.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
