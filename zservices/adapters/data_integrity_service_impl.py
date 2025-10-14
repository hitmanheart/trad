"""数据完整性服务实现类
实现IDataIntegrityService接口，提供统一的数据完整性检查功能。
内部委托给zinfra.persistence.DataIntegrityService进行具体实现。
"""

import logging
from pathlib import Path
from typing import Any

from share.interfaces import (
    IDataIntegrityService,
    IntegrityLevel,
    IntegrityReport,
    IntegrityStatus,
)
from zinfra.persistence.data_integrity_service import DataIntegrityService


class DataIntegrityServiceImpl(IDataIntegrityService):
    """数据完整性服务实现类
    实现IDataIntegrityService接口，提供统一的数据完整性检查功能。
    内部委托给zinfra.persistence.DataIntegrityService进行具体实现。
    """

    def __init__(self, integrity_service: DataIntegrityService | None = None):
        """初始化数据完整性服务实现
        Args:
            integrity_service: 数据完整性服务实例，None时自动创建
        """
        self._integrity_service = integrity_service or DataIntegrityService()
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info("DataIntegrityServiceImpl初始化完成")

    def check_integrity(
        self,
        data: Any,
        config: dict[str, Any] | None = None,
        level: IntegrityLevel = IntegrityLevel.STANDARD,
    ) -> IntegrityReport:
        """检查数据完整性
        Args:
            data: 待检查的数据
            config: 检查配置
            level: 检查级别
        Returns:
            完整性检查报告
        """
        try:
            self.logger.info(f"开始数据完整性检查，级别: {level.value}")

            # 转换检查级别
            level_str = level.value
            report = self._integrity_service.check_integrity(data, config, level_str)

            return self._convert_report(report)
        except Exception as e:
            self.logger.error(f"数据完整性检查失败: {e}")
            raise

    def check_file_integrity(
        self, file_path: Path, expected_checksum: str | None = None
    ) -> IntegrityReport:
        """检查文件完整性
        Args:
            file_path: 文件路径
            expected_checksum: 期望的校验和

        Returns:
            完整性检查报告
        """
        try:
            self.logger.info(f"检查文件完整性: {file_path}")
            report = self._integrity_service.check_file_integrity(file_path, expected_checksum)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(f"文件完整性检查失败: {e}")
            raise

    def check_directory_integrity(self, directory: Path, recursive: bool = True) -> IntegrityReport:
        """检查目录完整性
        Args:
            directory: 目录路径
            recursive: 是否递归检查子目录

        Returns:
            完整性检查报告
        """
        try:
            self.logger.info(f"检查目录完整性: {directory}")
            report = self._integrity_service.check_directory_integrity(directory, recursive)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(f"目录完整性检查失败: {e}")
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
            self.logger.info("开始数据模式验证")
            report = self._integrity_service.validate_data_schema(data, schema)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(f"数据模式验证失败: {e}")
            raise

    def get_report(self, check_id: str) -> IntegrityReport | None:
        """获取检查报告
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
            self.logger.error(f"获取检查报告失败: {e}")
            return None

    def list_reports(
        self, status: IntegrityStatus | None = None, limit: int = 100
    ) -> list[IntegrityReport]:
        """列出检查报告
        Args:
            status: 过滤状态，None表示所有状态
            limit: 返回数量限制

        Returns:
            检查报告列表
        """
        try:
            status_str = status.value if status else None
            reports = self._integrity_service.list_reports(status_str, limit)
            return [self._convert_report(report) for report in reports]
        except Exception as e:
            self.logger.error(f"列出检查报告失败: {e}")
            return []

    def repair_data(self, check_id: str, auto_fix: bool = False) -> IntegrityReport:
        """修复数据问题

        Args:
            check_id: 检查ID
            auto_fix: 是否自动修复

        Returns:
            修复后的检查报告
        """
        try:
            self.logger.info(f"开始修复数据问题: {check_id}")
            report = self._integrity_service.repair_data(check_id, auto_fix)
            return self._convert_report(report)
        except Exception as e:
            self.logger.error(f"修复数据问题失败: {e}")
            raise

    def register_rule(self, rule_name: str, rule_config: dict[str, Any]) -> bool:
        """注册完整性规则
        Args:
            rule_name: 规则名称
            rule_config: 规则配置

        Returns:
            是否注册成功
        """
        try:
            return self._integrity_service.register_rule(rule_name, rule_config)
        except Exception as e:
            self.logger.error(f"注册完整性规则失败: {e}")
            return False

    def get_rule(self, rule_name: str) -> dict[str, Any] | None:
        """获取完整性规则
        Args:
            rule_name: 规则名称

        Returns:
            规则配置，不存在时返回None
        """
        try:
            return self._integrity_service.get_rule(rule_name)
        except Exception as e:
            self.logger.error(f"获取完整性规则失败: {e}")
            return None

    def cleanup_old_reports(self, keep_days: int = 30) -> int:
        """清理旧报告
        Args:
            keep_days: 保留天数

        Returns:
            清理的报告数量
        """
        try:
            return self._integrity_service.cleanup_old_reports(keep_days)
        except Exception as e:
            self.logger.error(f"清理旧报告失败: {e}")
            return 0

    def _convert_report(self, report) -> IntegrityReport:
        """转换完整性报告格式
        Args:
            report: 原始报告对象

        Returns:
            标准接口格式的报告
        """
        return IntegrityReport(
            check_id=report.check_id,
            status=report.status,
            data_type=report.data_type,
            issues=report.issues,
            metrics=report.metrics,
            created_at=report.created_at,
            completed_at=report.completed_at,
            duration=report.duration,
            metadata=report.metadata,
        )
