#!/usr/bin/env python3
"""
数据完整性服务接口
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any


class IntegrityCheckLevel(Enum):
    """数据完整性检查级别"""

    BASIC = "basic"  # 基础检查: 文件存在性
    STANDARD = "standard"  # 标准检查: 文件存在性 + 基础数据验证
    STRICT = "strict"  # 严格检查: 完整的数据质量验证


@dataclass
class IntegrityIssue:
    """完整性问题"""

    issue_type: str
    severity: str
    description: str
    symbol: str | None = None
    data_type: str | None = None
    file_path: str | None = None
    details: dict[str, Any] | None = None


@dataclass
class IntegrityCheckReport:
    """完整性检查报告"""

    check_level: IntegrityCheckLevel
    total_files: int
    valid_files: int
    invalid_files: int
    issues: list[IntegrityIssue]
    check_duration: float
    timestamp: str
    summary: dict[str, Any]


class IDataIntegrityService(ABC):
    """数据完整性服务接口"""

    @abstractmethod
    def check_data_integrity(
        self,
        data_dir: str,
        level: IntegrityCheckLevel = IntegrityCheckLevel.STANDARD,
        data_types: list[str] | None = None,
        symbols: list[str] | None = None,
    ) -> IntegrityCheckReport:
        """检查数据完整性

        Args:
            data_dir: 数据目录
            level: 检查级别
            data_types: 数据类型列表
            symbols: 标的代码列表

        Returns:
            完整性检查报告
        """
        pass
