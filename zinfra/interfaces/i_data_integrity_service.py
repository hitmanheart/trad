"""数据完整性服务接口"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

JsonMapping = Mapping[str, object]


def _summary_int(summary: Mapping[str, object], key: str, default: int) -> int:
    value = summary.get(key, default)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return default


class IntegrityLevel(Enum):
    """数据完整性检查级别"""

    BASIC = "basic"  # 基础检查：文件存在性
    STANDARD = "standard"  # 标准检查：文件存在性 + 基础数据验证
    COMPREHENSIVE = "comprehensive"  # 全面检查：完整的数据质量检查
    STRICT = "strict"  # 严格检查：最严格的数据质量验证


@dataclass
class IntegrityIssue:
    """完整性问题"""

    symbol: str  # 股票代码
    issue_type: str  # 问题类型：missing_file, empty_data, invalid_data_type等
    level: str  # error, warning, info
    message: str  # 问题描述
    details: JsonMapping | None = None  # 详细信息

    def __str__(self) -> str:
        return f"[{self.level.upper()}] {self.symbol}: {self.message}"


@dataclass
class IntegrityReport:
    """完整性检查报告"""

    timestamp: datetime
    symbols: list[str]
    data_type: str
    level: IntegrityLevel
    issues: list[IntegrityIssue]
    summary: JsonMapping
    recommendations: list[str]

    def has_errors(self) -> bool:
        """是否有错误"""
        return any(issue.level == "error" for issue in self.issues)

    def has_warnings(self) -> bool:
        """是否有警告"""
        return any(issue.level == "warning" for issue in self.issues)

    def get_issues_by_level(self, level: str) -> list[IntegrityIssue]:
        """按级别获取问题"""
        return [issue for issue in self.issues if issue.level == level]

    def get_issues_by_symbol(self, symbol: str) -> list[IntegrityIssue]:
        """按股票代码获取问题"""
        return [issue for issue in self.issues if issue.symbol == symbol]

    @property
    def quality_issues(self) -> int:
        """数据质量问题数量（兼容契约）"""
        return _summary_int(self.summary, "quality_issues", len(self.issues))

    @property
    def validation_results(self) -> object:
        """验证规则执行结果（兼容契约）"""
        return self.summary.get("validation_results")

    @property
    def total_files(self) -> int:
        """总文件数（兼容属性）"""
        return _summary_int(self.summary, "total_files", len(self.symbols))

    @property
    def invalid_files(self) -> int:
        """无效文件数（兼容属性）"""
        return _summary_int(self.summary, "invalid_files", 0)

    @property
    def check_level(self) -> IntegrityLevel:
        """检查级别（兼容属性）"""
        return self.level


class IDataIntegrityService(ABC):
    """数据完整性服务接口"""

    @abstractmethod
    def check_integrity(
        self,
        symbols: list[str],
        data_type: str = "stock",
        level: IntegrityLevel = IntegrityLevel.BASIC,
        data_dir: str | None = None,
    ) -> IntegrityReport:
        """检查数据完整性

        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            level: 检查级别
            data_dir: 数据目录

        Returns:
            IntegrityReport: 完整性检查报告

        """

    @abstractmethod
    def validate_before_display_no_download(
        self,
        symbols: list[str],
        data_type: str = "stock",
    ) -> JsonMapping:
        """验证数据完整性以确定是否需要下载

        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            dict: 验证结果

        """

    @abstractmethod
    def fix_integrity_issues(
        self,
        report: IntegrityReport,
        auto_fix: bool = False,
    ) -> JsonMapping:
        """修复完整性问题

        Args:
            report: 完整性检查报告
            auto_fix: 是否自动修复

        Returns:
            dict: 修复结果

        """

    @abstractmethod
    def generate_integrity_summary(
        self,
        symbols: list[str],
        data_type: str = "stock",
    ) -> JsonMapping:
        """生成完整性摘要

        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            dict: 完整性摘要

        """
