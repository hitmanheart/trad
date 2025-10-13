"""数据完整性服务实现类

实现IDataIntegrityService接口，内部委托给zinfra.persistence.DataIntegrityService�?遵循适配器模式，提供统一的数据完整性检查服务�?"""

import logging
from pathlib import Path
from typing import Any

from share.interfaces import (
    IDataIntegrityService,
    IntegrityIssue,
    IntegrityLevel,
    IntegrityReport,
    IntegrityStatus,
)
from zinfra.persistence.data_integrity_service import DataIntegrityService


class DataIntegrityServiceImpl(IDataIntegrityService):
    """数据完整性服务实现类
    
    实现IDataIntegrityService接口，提供统一的数据完整性检查功能�?    内部委托给zinfra.persistence.DataIntegrityService进行具体实现�?    """

    def __init__(self, integrity_service: DataIntegrityService | None = None):
        """初始化数据完整性服务实�?        
        Args:
            integrity_service: 数据完整性服务实例，None时自动创�?        """
        self._integrity_service = integrity_service or DataIntegrityService()
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info("DataIntegrityServiceImpl初始化完�?)

    def check_integrity(self, data: Any, config: dict[str, Any] | None = None, 
                       level: IntegrityLevel = IntegrityLevel.STANDARD) -> IntegrityReport:
        """检查数据完整�?        
        Args:
            data: 待检查的数据
            config: 检查配�?            level: 检查级�?            
        Returns:
            完整性检查报�?        """
        try:
            self.logger.info(f"开始数据完整性检查，级别: {level.value}")
            
            # 转换检查级�?            level_str = level.value
            report = self._integrity_service.check_integrity(data, config, level_str)
            
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"数据完整性检查失�? {e}"
            )
            raise

    def check_file_integrity(
        self, 
        file_path: Path, 
        expected_checksum: str | None = None
    ) -> IntegrityReport:
        """检查文件完整�?        
        Args:
            file_path: 文件路径
            expected_checksum: 期望的校验和
            
        Returns:
            完整性检查报�?        """
        try:
            self.logger.info(f"检查文件完整�? {file_path}")
            report = self._integrity_service.check_file_integrity(file_path, expected_checksum)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"文件完整性检查失�? {e}"
            )
            raise

    def check_directory_integrity(self, directory: Path, recursive: bool = True) -> IntegrityReport:
        """检查目录完整�?        
        Args:
            directory: 目录路径
            recursive: 是否递归检查子目录
            
        Returns:
            完整性检查报�?        """
        try:
            self.logger.info(f"检查目录完整�? {directory}")
            report = self._integrity_service.check_directory_integrity(directory, recursive)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"目录完整性检查失�? {e}"
            )
            raise

    def validate_data_schema(self, data: Any, schema: dict[str, Any]) -> IntegrityReport:
        """验证数据模式
        
        Args:
            data: 待验证的数据
            schema: 数据模式定义
            
        Returns:
            验证报告
        """
        try:
            self.logger.info("开始数据模式验�?)
            report = self._integrity_service.validate_data_schema(data, schema)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"数据模式验证失败: {e}"
            )
            raise

    def get_report(self, check_id: str) -> IntegrityReport | None:
        """获取检查报�?        
        Args:
            check_id: 检查ID
            
        Returns:
            检查报告，不存在时返回None
        """
        try:
            report = self._integrity_service.get_report(check_id)
            if report is None:
                return None
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"获取检查报告失�? {e}"
            )
            return None

    def list_reports(self, status: IntegrityStatus | None = None, 
                    limit: int = 100) -> list[IntegrityReport]:
        """列出检查报�?        
        Args:
            status: 过滤状态，None表示所有状�?            limit: 返回数量限制
            
        Returns:
            检查报告列�?        """
        try:
            status_str = status.value if status else None
            reports = self._integrity_service.list_reports(status_str, limit)
            return [self._convert_report(report) for report in reports]
        except Exception as e:
            self.logger.error(
                f"列出检查报告失�? {e}"
            )
            return []

    def repair_data(self, check_id: str, auto_fix: bool = False) -> IntegrityReport:
        """修复数据问题
        
        Args:
            check_id: 检查ID
            auto_fix: 是否自动修复
            
        Returns:
            修复后的检查报�?        """
        try:
            self.logger.info(f"开始修复数据问�? {check_id}")
            report = self._integrity_service.repair_data(check_id, auto_fix)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(
                f"修复数据问题失败: {e}"
            )
            raise

    def register_rule(self, rule_name: str, rule_config: dict[str, Any]) -> bool:
        """注册完整性规�?        
        Args:
            rule_name: 规则名称
            rule_config: 规则配置
            
        Returns:
            是否注册成功
        """
        try:
            return self._integrity_service.register_rule(rule_name, rule_config)
        except Exception as e:
            self.logger.error(
                f"注册完整性规则失�? {e}"
            )
            return False

    def get_rule(self, rule_name: str) -> dict[str, Any] | None:
        """获取完整性规�?        
        Args:
            rule_name: 规则名称
            
        Returns:
            规则配置，不存在时返回None
        """
        try:
            return self._integrity_service.get_rule(rule_name)
        except Exception as e:
            self.logger.error(
                f"获取完整性规则失�? {e}"
            )
            return None

    def cleanup_old_reports(self, keep_days: int = 30) -> int:
        """清理旧报�?        
        Args:
            keep_days: 保留天数
            
        Returns:
            清理的报告数�?        """
        try:
            return self._integrity_service.cleanup_old_reports(keep_days)
        except Exception as e:
            self.logger.error(
                f"清理旧报告失�? {e}"
            )
            return 0

    def _convert_report(self, report) -> IntegrityReport:
        """转换完整性报告格�?        
        Args:
            report: 原始报告对象
            
        Returns:
            标准接口格式的报�?        """
        # 转换状态枚�?        status = (
            IntegrityStatus(report.status) 
            if hasattr(report, 'status') 
            else IntegrityStatus.VALID
        )
        level = (
            IntegrityLevel(report.level) 
            if hasattr(report, 'level') 
            else IntegrityLevel.STANDARD
        )
        
        # 转换问题列表
        issues = []
        if hasattr(report, 'issues'):
            for issue in report.issues:
                issues.append(IntegrityIssue(
                    issue_type=issue.issue_type,
                    severity=(
                        IntegrityStatus(issue.severity) 
                        if hasattr(issue, 'severity') 
                        else IntegrityStatus.VALID
                    ),
                    description=issue.description,
                    file_path=getattr(issue, 'file_path', None),
                    field_name=getattr(issue, 'field_name', None),
                    expected_value=getattr(issue, 'expected_value', None),
                    actual_value=getattr(issue, 'actual_value', None),
                    suggestion=getattr(issue, 'suggestion', None)
                ))
        
        return IntegrityReport(
            check_id=report.check_id,
            created_at=report.created_at,
            status=status,
            level=level,
            total_checks=getattr(report, 'total_checks', 0),
            passed_checks=getattr(report, 'passed_checks', 0),
            failed_checks=getattr(report, 'failed_checks', 0),
            warning_checks=getattr(report, 'warning_checks', 0),
            issues=issues,
            metadata=getattr(report, 'metadata', {})
        )
