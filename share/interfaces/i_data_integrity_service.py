"""数据完整性服务接口定义

定义统一的数据完整性检查抽象接口，支持数据验证、完整性检查和修复功能。
通过接口抽象实现数据完整性服务与业务层的解耦。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any


class IntegrityLevel(Enum):
    """完整性检查级别"""

    BASIC = "basic"
    STANDARD = "standard"
    COMPREHENSIVE = "comprehensive"
    STRICT = "strict"


class IntegrityStatus(Enum):
    """完整性状态"""

    VALID = "valid"
    WARNING = "warning"
    ERROR = "error"
    CORRUPTED = "corrupted"


@dataclass
class IntegrityIssue:
    """完整性问题"""

    issue_type: str
    severity: IntegrityStatus
    description: str
    file_path: Path | None = None
    field_name: str | None = None
    expected_value: Any = None
    actual_value: Any = None
    suggestion: str | None = None


@dataclass
class IntegrityReport:
    """完整性检查报告"""

    check_id: str
    created_at: datetime
    status: IntegrityStatus
    level: IntegrityLevel
    total_checks: int
    passed_checks: int
    failed_checks: int
    warning_checks: int
    issues: list[IntegrityIssue]
    metadata: dict[str, Any]


class IDataIntegrityService(ABC):
    """数据完整性服务接口
    
    定义统一的数据完整性管理接口，支持:
    - 数据完整性检查和验证
    - 数据质量评估和报告
    - 数据修复和清理建议
    - 完整性规则配置和管理
    """

    @abstractmethod
    def check_integrity(self, data: Any, config: dict[str, Any] | None = None,
                       level: IntegrityLevel = IntegrityLevel.STANDARD) -> IntegrityReport:
        """检查数据完整性
        
        Args:
            data: 待检查的数据
            config: 检查配置
            level: 检查级别
            
        Returns:
            完整性检查报告

        """

    @abstractmethod
    def check_file_integrity(
        self, file_path: Path, expected_checksum: str | None = None,
    ) -> IntegrityReport:
        """检查文件完整性
        
        Args:
            file_path: 文件路径
            expected_checksum: 期望的校验和
            
        Returns:
            完整性检查报告

        """

    @abstractmethod
    def check_directory_integrity(self, directory: Path, recursive: bool = True) -> IntegrityReport:
        """检查目录完整性
        
        Args:
            directory: 目录路径
            recursive: 是否递归检查子目录
            
        Returns:
            完整性检查报告

        """

    @abstractmethod
    def validate_data_schema(self, data: Any, schema: dict[str, Any]) -> IntegrityReport:
        """验证数据模式
        
        Args:
            data: 待验证的数据
            schema: 数据模式定义
            
        Returns:
            验证报告

        """

    @abstractmethod
    def get_report(self, check_id: str) -> IntegrityReport | None:
        """获取检查报告
        
        Args:
            check_id: 检查ID
            
        Returns:
            检查报告，不存在时返回None

        """

    @abstractmethod
    def list_reports(self, status: IntegrityStatus | None = None,
                    limit: int = 100) -> list[IntegrityReport]:
        """列出检查报告
        
        Args:
            status: 过滤状态，None表示所有状态
            limit: 返回数量限制
            
        Returns:
            检查报告列表

        """

    @abstractmethod
    def repair_data(self, check_id: str, auto_fix: bool = False) -> IntegrityReport:
        """修复数据问题
        
        Args:
            check_id: 检查ID
            auto_fix: 是否自动修复
            
        Returns:
            修复后的检查报告

        """

    @abstractmethod
    def register_rule(self, rule_name: str, rule_config: dict[str, Any]) -> bool:
        """注册完整性规则
        
        Args:
            rule_name: 规则名称
            rule_config: 规则配置
            
        Returns:
            是否注册成功

        """

    @abstractmethod
    def get_rule(self, rule_name: str) -> dict[str, Any] | None:
        """获取完整性规则
        
        Args:
            rule_name: 规则名称
            
        Returns:
            规则配置，不存在时返回None

        """

    @abstractmethod
    def cleanup_old_reports(self, keep_days: int = 30) -> int:
        """清理旧报告
        
        Args:
            keep_days: 保留天数
            
        Returns:
            清理的报告数量

        """
