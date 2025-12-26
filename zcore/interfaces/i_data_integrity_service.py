#!/usr/bin/env python3
"""数据完整性服务接口"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any


class IntegrityLevel(Enum):
    """数据完整性检查级别"""

    BASIC = "basic"  # 基础检查: 文件存在性
    STANDARD = "standard"  # 标准检查: 文件存在性 + 基础数据验证
    STRICT = "strict"  # 严格检查: 完整的数据质量验证


@dataclass
class IntegrityIssue:
    """完整性问题"""

    level: str  # error, warning, info
    category: str  # file_missing, data_invalid, metadata_inconsistent, quality_low
    message: str  # 问题描述
    symbol: str | None = None  # 相关股票代码
    file_path: str | None = None  # 相关文件路径
    details: dict[str, Any] | None = None  # 详细信息


@dataclass
class IntegrityReport:
    """完整性检查报告"""

    timestamp: str
    check_level: IntegrityLevel
    total_symbols: int
    passed_symbols: int
    failed_symbols: int
    issues: list[IntegrityIssue]
    summary: dict[str, Any]
    recommendations: list[str]


class IDataIntegrityService(ABC):
    """数据完整性服务接口"""

    @abstractmethod
    def check_data_integrity(
        self,
        symbols: list[str],
        data_type: str = "stock",
        level: IntegrityLevel = IntegrityLevel.STANDARD,
        data_dir: str | None = None,
    ) -> IntegrityReport:
        """检查数据完整性

        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            level: 检查级别
            data_dir: 数据目录

        Returns:
            完整性检查报告

        """
        raise NotImplementedError
    @abstractmethod
    def validate_before_display_no_download(
        self,
        symbols: list[str],
        data_type: str = "stock",
    ) -> dict[str, Any]:
        """显示前验证（不下载）

        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            验证结果字典

        """
        raise NotImplementedError
