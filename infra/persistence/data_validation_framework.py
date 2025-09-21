"""数据验证框架

提供全面的数据质量检查和连续性验证功能, 确保新下载的股票和资金数据符合质量标准.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd


class ValidationLevel(Enum):
    """验证级别"""

    BASIC = "basic"  # 基础验证: 基本格式和结构检查
    COMPREHENSIVE = "comprehensive"  # 全面验证: 包含数据质量和连续性检查
    STRICT = "strict"  # 严格模式: 任何问题都报错
    NORMAL = "normal"  # 正常模式: 重要问题报错, 轻微问题警告
    LOOSE = "loose"  # 宽松模式: 只对严重问题报错


class ValidationResult(Enum):
    """验证结果"""

    PASS = "pass"  # 通过
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误


@dataclass
class ValidationIssue:
    """验证问题"""

    level: ValidationResult
    category: str
    message: str
    file_path: str | None = None
    details: dict[str, Any] | None = None


@dataclass
class ValidationReport:
    """验证报告"""

    total_files: int
    passed_files: int
    warning_files: int
    error_files: int
    issues: list[ValidationIssue]
    summary: dict[str, Any]
    is_valid: bool = None  # 添加便于访问的属性
    quality_score: float = None  # 添加便于访问的属性

    def __post_init__(self):
        """初始化后处理"""
        if self.is_valid is None:
            self.is_valid = not self.has_errors
        if self.quality_score is None:
            self.quality_score = self.success_rate

    @property
    def success_rate(self) -> float:
        """成功率"""
        return self.passed_files / self.total_files if self.total_files > 0 else 0.0

    @property
    def has_errors(self) -> bool:
        """是否有错误"""
        return self.error_files > 0

    @property
    def has_warnings(self) -> bool:
        """是否有警告"""
        return self.warning_files > 0


class DataValidationFramework:
    """数据验证框架

    提供股票和资金数据的全面质量检查功能.
    """

    def __init__(self, validation_level: ValidationLevel = ValidationLevel.NORMAL):
        self.logger = logging.getLogger(__name__)
        self.validation_level = validation_level

        # 股票数据必需字段
        self.stock_required_fields = {"date", "open", "high", "low", "close", "volume"}

        # 资金数据必需字段(根据数据类型)
        self.fund_required_fields = {
            "moneyflow": {"date", "symbol", "buy_sm_vol", "sell_sm_vol"},
            "margin": {"date", "symbol", "rzye", "rqye"},
            "block_trade": {"date", "symbol", "vol", "amount"},
            "hsgt_flow": {"date", "symbol", "buy_vol", "sell_vol"},
        }

    def validate_stock_data_directory(self, data_dir: Path) -> ValidationReport:
        """验证股票数据目录

        Args:
            data_dir: 股票数据目录路径

        Returns:
            ValidationReport: 验证报告
        """
        self.logger.info(f"开始验证股票数据目录: {data_dir}")

        issues = []
        file_stats = {"total": 0, "passed": 0, "warning": 0, "error": 0}

        if not data_dir.exists():
            issues.append(
                ValidationIssue(
                    level=ValidationResult.ERROR,
                    category="directory",
                    message=f"股票数据目录不存在: {data_dir}",
                )
            )
            return self._create_report(file_stats, issues)

        # 获取所有CSV文件
        csv_files = list(data_dir.glob("*.csv"))
        file_stats["total"] = len(csv_files)

        if len(csv_files) == 0:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.WARNING, category="files", message="股票数据目录为空"
                )
            )
            return self._create_report(file_stats, issues)

        # 验证每个文件
        for csv_file in csv_files:
            file_issues = self._validate_stock_file(csv_file)
            issues.extend(file_issues)

            # 统计文件状态
            if any(issue.level == ValidationResult.ERROR for issue in file_issues):
                file_stats["error"] += 1
            elif any(issue.level == ValidationResult.WARNING for issue in file_issues):
                file_stats["warning"] += 1
            else:
                file_stats["passed"] += 1

        # 检查数据连续性
        continuity_issues = self._check_stock_data_continuity(csv_files)
        issues.extend(continuity_issues)

        return self._create_report(file_stats, issues)

    def validate_fund_data_directory(self, data_dir: Path) -> ValidationReport:
        """验证资金数据目录

        Args:
            data_dir: 资金数据目录路径

        Returns:
            ValidationReport: 验证报告
        """
        self.logger.info(f"开始验证资金数据目录: {data_dir}")

        issues = []
        file_stats = {"total": 0, "passed": 0, "warning": 0, "error": 0}

        if not data_dir.exists():
            issues.append(
                ValidationIssue(
                    level=ValidationResult.ERROR,
                    category="directory",
                    message=f"资金数据目录不存在: {data_dir}",
                )
            )
            return self._create_report(file_stats, issues)

        # 获取所有CSV文件
        csv_files = list(data_dir.glob("*.csv"))
        file_stats["total"] = len(csv_files)

        if len(csv_files) == 0:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.WARNING, category="files", message="资金数据目录为空"
                )
            )
            return self._create_report(file_stats, issues)

        # 验证每个文件
        for csv_file in csv_files:
            file_issues = self._validate_fund_file(csv_file)
            issues.extend(file_issues)

            # 统计文件状态
            if any(issue.level == ValidationResult.ERROR for issue in file_issues):
                file_stats["error"] += 1
            elif any(issue.level == ValidationResult.WARNING for issue in file_issues):
                file_stats["warning"] += 1
            else:
                file_stats["passed"] += 1

        return self._create_report(file_stats, issues)

    def _validate_stock_file(self, file_path: Path) -> list[ValidationIssue]:
        """验证单个股票数据文件"""
        issues = []

        try:
            # 检查文件命名格式
            naming_issues = self._check_stock_file_naming(file_path)
            issues.extend(naming_issues)

            # 读取文件内容
            df = pd.read_csv(file_path)

            # 检查必需字段
            field_issues = self._check_required_fields(df, self.stock_required_fields, file_path)
            issues.extend(field_issues)

            # 检查数据质量
            quality_issues = self._check_stock_data_quality(df, file_path)
            issues.extend(quality_issues)

            # 检查日期连续性
            date_issues = self._check_date_continuity(df, file_path)
            issues.extend(date_issues)

        except Exception as e:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.ERROR,
                    category="file_read",
                    message=f"无法读取文件: {e}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _validate_fund_file(self, file_path: Path) -> list[ValidationIssue]:
        """验证单个资金数据文件"""
        issues = []

        try:
            # 检查文件命名格式
            naming_issues = self._check_fund_file_naming(file_path)
            issues.extend(naming_issues)

            # 从文件名提取数据类型
            fund_type = self._extract_fund_type_from_filename(file_path.name)

            # 读取文件内容
            df = pd.read_csv(file_path)

            # 检查必需字段
            if fund_type in self.fund_required_fields:
                required_fields = self.fund_required_fields[fund_type]
                field_issues = self._check_required_fields(df, required_fields, file_path)
                issues.extend(field_issues)

            # 检查数据质量
            quality_issues = self._check_fund_data_quality(df, file_path, fund_type)
            issues.extend(quality_issues)

        except Exception as e:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.ERROR,
                    category="file_read",
                    message=f"无法读取文件: {e}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_stock_file_naming(self, file_path: Path) -> list[ValidationIssue]:
        """检查股票文件命名格式"""
        issues = []
        filename = file_path.name

        # 期望格式: SYMBOL_STARTDATE_ENDDATE_daily.csv
        if not filename.endswith("_daily.csv"):
            issues.append(
                ValidationIssue(
                    level=ValidationResult.WARNING,
                    category="naming",
                    message=f"股票文件命名不符合标准格式: {filename}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_fund_file_naming(self, file_path: Path) -> list[ValidationIssue]:
        """检查资金文件命名格式"""
        issues = []
        filename = file_path.name

        # 期望格式: SYMBOL_TYPE_DATE.csv
        parts = filename.replace(".csv", "").split("_")
        if len(parts) < 3:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.WARNING,
                    category="naming",
                    message=f"资金文件命名不符合标准格式: {filename}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_required_fields(
        self, df: pd.DataFrame, required_fields: set, file_path: Path
    ) -> list[ValidationIssue]:
        """检查必需字段"""
        issues = []
        missing_fields = required_fields - set(df.columns)

        if missing_fields:
            level = (
                ValidationResult.ERROR
                if self.validation_level == ValidationLevel.STRICT
                else ValidationResult.WARNING
            )
            issues.append(
                ValidationIssue(
                    level=level,
                    category="fields",
                    message=f"缺少必需字段: {missing_fields}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_stock_data_quality(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """检查股票数据质量"""
        issues = []

        # 检查空值
        null_counts = df.isnull().sum()
        critical_nulls = null_counts[null_counts > 0]

        if len(critical_nulls) > 0:
            level = ValidationResult.WARNING
            if self.validation_level == ValidationLevel.STRICT:
                level = ValidationResult.ERROR

            issues.append(
                ValidationIssue(
                    level=level,
                    category="data_quality",
                    message=f"存在空值: {dict(critical_nulls)}",
                    file_path=str(file_path),
                )
            )

        # 检查价格数据合理性
        if "close" in df.columns and "open" in df.columns:
            price_issues = (df["close"] <= 0) | (df["open"] <= 0)
            if price_issues.any():
                issues.append(
                    ValidationIssue(
                        level=ValidationResult.ERROR,
                        category="data_quality",
                        message=f"存在非正价格数据, 行数: {price_issues.sum()}",
                        file_path=str(file_path),
                    )
                )

        return issues

    def _check_fund_data_quality(
        self, df: pd.DataFrame, file_path: Path, fund_type: str
    ) -> list[ValidationIssue]:
        """检查资金数据质量"""
        issues = []

        # 检查空值
        null_counts = df.isnull().sum()
        critical_nulls = null_counts[null_counts > 0]

        if len(critical_nulls) > 0:
            level = ValidationResult.WARNING
            if self.validation_level == ValidationLevel.STRICT:
                level = ValidationResult.ERROR

            issues.append(
                ValidationIssue(
                    level=level,
                    category="data_quality",
                    message=f"存在空值: {dict(critical_nulls)}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_date_continuity(self, df: pd.DataFrame, file_path: Path) -> list[ValidationIssue]:
        """检查日期连续性"""
        issues = []

        if "date" not in df.columns:
            return issues

        try:
            # 转换日期格式
            df["date"] = pd.to_datetime(df["date"])
            df_sorted = df.sort_values("date")

            # 检查日期排序
            if not df["date"].equals(df_sorted["date"]):
                issues.append(
                    ValidationIssue(
                        level=ValidationResult.WARNING,
                        category="date_order",
                        message="日期未按顺序排列",
                        file_path=str(file_path),
                    )
                )

            # 检查重复日期
            duplicates = df["date"].duplicated().sum()
            if duplicates > 0:
                issues.append(
                    ValidationIssue(
                        level=ValidationResult.ERROR,
                        category="date_duplicates",
                        message=f"存在重复日期: {duplicates}条",
                        file_path=str(file_path),
                    )
                )

        except Exception as e:
            issues.append(
                ValidationIssue(
                    level=ValidationResult.WARNING,
                    category="date_format",
                    message=f"日期格式错误: {e}",
                    file_path=str(file_path),
                )
            )

        return issues

    def _check_stock_data_continuity(self, csv_files: list[Path]) -> list[ValidationIssue]:
        """检查股票数据整体连续性"""
        issues = []

        # 按股票代码分组检查
        symbol_files = {}
        for file_path in csv_files:
            # 从文件名提取股票代码
            symbol = file_path.name.split("_")[0]
            if symbol not in symbol_files:
                symbol_files[symbol] = []
            symbol_files[symbol].append(file_path)

        # 检查每个股票的数据连续性
        for symbol, files in symbol_files.items():
            if len(files) > 1:
                issues.append(
                    ValidationIssue(
                        level=ValidationResult.WARNING,
                        category="data_continuity",
                        message=f"股票 {symbol} 有多个数据文件, 可能存在数据分片",
                        details={"symbol": symbol, "file_count": len(files)},
                    )
                )

        return issues

    def _extract_fund_type_from_filename(self, filename: str) -> str:
        """从文件名提取资金数据类型"""
        if "moneyflow" in filename:
            return "moneyflow"
        elif "margin" in filename:
            return "margin"
        elif "block_trade" in filename:
            return "block_trade"
        elif "hsgt_flow" in filename:
            return "hsgt_flow"
        else:
            return "unknown"

    def _create_report(
        self, file_stats: dict[str, int], issues: list[ValidationIssue]
    ) -> ValidationReport:
        """创建验证报告"""
        summary = {
            "validation_level": self.validation_level.value,
            "timestamp": datetime.now().isoformat(),
            "issue_categories": {},
        }

        # 统计问题类别
        for issue in issues:
            category = issue.category
            if category not in summary["issue_categories"]:
                summary["issue_categories"][category] = {"error": 0, "warning": 0, "pass": 0}
            summary["issue_categories"][category][issue.level.value] += 1

        return ValidationReport(
            total_files=file_stats["total"],
            passed_files=file_stats["passed"],
            warning_files=file_stats["warning"],
            error_files=file_stats["error"],
            issues=issues,
            summary=summary,
        )

    def validate_stock_data_file(
        self, file_path: Path, validation_level: ValidationLevel = None
    ) -> ValidationReport:
        """验证单个股票数据文件

        Args:
            file_path: 股票数据文件路径
            validation_level: 验证级别, 如果为None则使用实例默认级别

        Returns:
            ValidationReport: 验证报告
        """
        if validation_level is None:
            validation_level = self.validation_level

        issues = self._validate_stock_file(file_path)

        # 统计文件状态
        file_stats = {"total": 1, "passed": 0, "warning": 0, "error": 0}

        if any(issue.level == ValidationResult.ERROR for issue in issues):
            file_stats["error"] = 1
        elif any(issue.level == ValidationResult.WARNING for issue in issues):
            file_stats["warning"] = 1
        else:
            file_stats["passed"] = 1

        report = self._create_report(file_stats, issues)

        # 添加便于访问的属性
        report.is_valid = not report.has_errors
        report.quality_score = report.success_rate

        return report

    def validate_fund_data_file(
        self, file_path: Path, validation_level: ValidationLevel = None
    ) -> ValidationReport:
        """验证单个资金数据文件

        Args:
            file_path: 资金数据文件路径
            validation_level: 验证级别, 如果为None则使用实例默认级别

        Returns:
            ValidationReport: 验证报告
        """
        if validation_level is None:
            validation_level = self.validation_level

        issues = self._validate_fund_file(file_path)

        # 统计文件状态
        file_stats = {"total": 1, "passed": 0, "warning": 0, "error": 0}

        if any(issue.level == ValidationResult.ERROR for issue in issues):
            file_stats["error"] = 1
        elif any(issue.level == ValidationResult.WARNING for issue in issues):
            file_stats["warning"] = 1
        else:
            file_stats["passed"] = 1

        report = self._create_report(file_stats, issues)

        # 添加便于访问的属性
        report.is_valid = not report.has_errors
        report.quality_score = report.success_rate

        return report

    def print_report(self, report: ValidationReport) -> None:
        """打印验证报告"""
        print("\n=== 数据验证报告 ===")
        print(f"总文件数: {report.total_files}")
        print(f"通过: {report.passed_files} ({report.success_rate:.1%})")
        print(f"警告: {report.warning_files}")
        print(f"错误: {report.error_files}")

        if report.issues:
            print("\n=== 问题详情 ===")
            for issue in report.issues:
                print(f"[{issue.level.value.upper()}] {issue.category}: {issue.message}")
                if issue.file_path:
                    print(f"  文件: {issue.file_path}")

        print("\n=== 问题统计 ===")
        for category, counts in report.summary["issue_categories"].items():
            print(f"{category}: 错误={counts['error']}, 警告={counts['warning']}")
