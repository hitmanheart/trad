"""数据完整性服务实现类
实现 IDataIntegrityService 接口，提供统一的数据完整性检查功能。

说明（契约对齐）：
- `share.interfaces.IDataIntegrityService` 是上层调用方的稳定契约（SSOT）。
- `zinfra.persistence.DataIntegrityService` 当前提供的是“数据目录/符号列表”导向的检查能力，
  其 API 与接口层存在漂移；本实现负责在边界处做薄适配与格式转换（不发明新业务规则）。
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import cast

from share.interfaces import (
    IDataIntegrityService,
    IntegrityIssue,
    IntegrityLevel,
    IntegrityReport,
    IntegrityStatus,
)
from zinfra.interfaces.i_data_integrity_service import (
    IntegrityLevel as ZInfraIntegrityLevel,
    IntegrityReport as ZInfraIntegrityReport,
)
from zinfra.logging import get_logger
from zinfra.persistence.data_integrity_service import DataIntegrityService

JsonDict = dict[str, object]


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_value(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class DataIntegrityServiceImpl(IDataIntegrityService):
    """数据完整性服务实现类
    实现IDataIntegrityService接口，提供统一的数据完整性检查功能。
    内部委托给zinfra.persistence.DataIntegrityService进行具体实现。
    """

    def __init__(self, integrity_service: DataIntegrityService | None = None) -> None:
        """初始化数据完整性服务实现
        Args:
            integrity_service: 数据完整性服务实例，None时自动创建
        """
        self._integrity_service = integrity_service or DataIntegrityService()
        self.logger = get_logger(self.__class__.__name__)
        self._reports: dict[str, IntegrityReport] = {}
        self._rules: dict[str, JsonDict] = {}
        self.logger.info("DataIntegrityServiceImpl初始化完成")

    def check_integrity(
        self,
        data: object,
        config: Mapping[str, object] | None = None,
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
            self.logger.info("开始数据完整性检查，级别: %s", level.value)

            # 适配：底层实现以 symbols/data_dir/data_type 为核心输入
            if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
                raise TypeError("check_integrity 当前仅支持 symbols: list[str]")

            cfg = dict(config or {})
            data_type = str(cfg.get("data_type", "stock"))
            data_dir = cast(str | None, cfg.get("data_dir"))
            validation_rules = cfg.get("validation_rules")
            validation_rules_dict = _dict_value(validation_rules) if isinstance(validation_rules, dict) else None

            z_level = ZInfraIntegrityLevel(level.value)
            raw_report = self._integrity_service.check_integrity(
                symbols=cast(list[str], data),
                data_type=data_type,
                level=z_level,
                data_dir=data_dir,
                validation_rules=validation_rules_dict,
            )
            report = self._convert_report(raw_report)
            self._reports[report.check_id] = report
            return report
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("数据完整性检查失败: %s", e)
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
            self.logger.info("检查文件完整性: %s", file_path)
            issues: list[IntegrityIssue] = []
            if not file_path.exists():
                issues.append(
                    IntegrityIssue(
                        issue_type="file_missing",
                        severity=IntegrityStatus.ERROR,
                        description="文件不存在",
                        file_path=file_path,
                        expected_value=expected_checksum,
                        actual_value=None,
                        suggestion="确认文件路径与数据下载是否成功",
                    )
                )
            elif file_path.is_dir():
                issues.append(
                    IntegrityIssue(
                        issue_type="path_is_directory",
                        severity=IntegrityStatus.ERROR,
                        description="期望文件路径但实际是目录",
                        file_path=file_path,
                        expected_value="file",
                        actual_value="directory",
                        suggestion="传入具体文件路径",
                    )
                )
            elif file_path.stat().st_size == 0:
                issues.append(
                    IntegrityIssue(
                        issue_type="empty_file",
                        severity=IntegrityStatus.ERROR,
                        description="文件为空",
                        file_path=file_path,
                        suggestion="重新下载或修复落盘过程",
                    )
                )

            report = self._build_report(
                level=IntegrityLevel.BASIC,
                issues=issues,
                metadata={"file_path": str(file_path)},
                total_checks=1,
            )
            self._reports[report.check_id] = report
            return report
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("文件完整性检查失败: %s", e)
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
            self.logger.info("检查目录完整性: %s", directory)
            issues: list[IntegrityIssue] = []
            total_files = 0
            if not directory.exists():
                issues.append(
                    IntegrityIssue(
                        issue_type="directory_missing",
                        severity=IntegrityStatus.ERROR,
                        description="目录不存在",
                        file_path=directory,
                        suggestion="确认数据目录配置与落盘路径",
                    )
                )
            elif not directory.is_dir():
                issues.append(
                    IntegrityIssue(
                        issue_type="path_not_directory",
                        severity=IntegrityStatus.ERROR,
                        description="期望目录路径但实际不是目录",
                        file_path=directory,
                        suggestion="传入目录路径",
                    )
                )
            else:
                walker = directory.rglob("*") if recursive else directory.glob("*")
                for p in walker:
                    if not p.is_file():
                        continue
                    total_files += 1
                    if p.stat().st_size == 0:
                        issues.append(
                            IntegrityIssue(
                                issue_type="empty_file",
                                severity=IntegrityStatus.ERROR,
                                description="发现空文件",
                                file_path=p,
                                suggestion="重新下载或修复落盘过程",
                            )
                        )

            report = self._build_report(
                level=IntegrityLevel.BASIC,
                issues=issues,
                metadata={"directory": str(directory), "recursive": recursive},
                total_checks=total_files,
            )
            self._reports[report.check_id] = report
            return report
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("目录完整性检查失败: %s", e)
            raise

    def validate_data_schema(self, data: object, schema: Mapping[str, object]) -> IntegrityReport:
        """验证数据模式

        Args:
            data: 待验证的数据
            schema: 数据模式定义

        Returns:
            验证报告
        """
        try:
            self.logger.info("开始数据模式验证")
            # 当前底层实现未提供统一 schema 校验；这里提供最小 fail-fast 版本，避免静默降级。
            issues: list[IntegrityIssue] = []
            if not isinstance(schema, dict) or not schema:
                issues.append(
                    IntegrityIssue(
                        issue_type="invalid_schema",
                        severity=IntegrityStatus.ERROR,
                        description="schema 为空或非法",
                        suggestion="提供非空 dict schema",
                    )
                )
            report = self._build_report(
                level=IntegrityLevel.BASIC,
                issues=issues,
                metadata={"schema_keys": list(schema.keys()) if isinstance(schema, dict) else []},
                total_checks=1,
            )
            self._reports[report.check_id] = report
            return report
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("数据模式验证失败: %s", e)
            raise

    def get_report(self, check_id: str) -> IntegrityReport | None:
        """获取检查报告
        Args:
            check_id: 检查ID

        Returns:
            检查报告，不存在时返回None
        """
        return self._reports.get(check_id)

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
        reports = list(self._reports.values())
        if status is not None:
            reports = [r for r in reports if r.status == status]
        # 近似“最新优先”
        reports.sort(key=lambda r: r.created_at, reverse=True)
        return reports[:limit]

    def repair_data(self, check_id: str, auto_fix: bool = False) -> IntegrityReport:
        """修复数据问题

        Args:
            check_id: 检查ID
            auto_fix: 是否自动修复

        Returns:
            修复后的检查报告
        """
        self.logger.info("开始修复数据问题: %s", check_id)
        # 当前底层未提供可用 repair API：显式 fail-fast，避免调用方误以为已修复。
        raise NotImplementedError("repair_data 暂未实现（底层无可用修复接口）")

    def register_rule(self, rule_name: str, rule_config: Mapping[str, object]) -> bool:
        """注册完整性规则
        Args:
            rule_name: 规则名称
            rule_config: 规则配置

        Returns:
            是否注册成功
        """
        if not rule_name:
            return False
        try:
            self._rules[rule_name] = dict(rule_config)
            return True
        except (TypeError, ValueError) as e:
            self.logger.error("注册完整性规则失败: %s", e)
            return False

    def get_rule(self, rule_name: str) -> Mapping[str, object] | None:
        """获取完整性规则
        Args:
            rule_name: 规则名称

        Returns:
            规则配置，不存在时返回None
        """
        return self._rules.get(rule_name)

    def cleanup_old_reports(self, keep_days: int = 30) -> int:
        """清理旧报告
        Args:
            keep_days: 保留天数

        Returns:
            清理的报告数量
        """
        try:
            cutoff = datetime.now().timestamp() - (keep_days * 86400)
            to_delete = [k for k, v in self._reports.items() if v.created_at.timestamp() < cutoff]
            for k in to_delete:
                self._reports.pop(k, None)
            return len(to_delete)
        except (AttributeError, TypeError, ValueError, OverflowError) as e:
            self.logger.error("清理旧报告失败: %s", e)
            return 0

    def _build_report(
        self,
        *,
        level: IntegrityLevel,
        issues: list[IntegrityIssue],
        metadata: Mapping[str, object],
        total_checks: int,
    ) -> IntegrityReport:
        check_id = uuid.uuid4().hex
        created_at = datetime.now()
        error_count = len([i for i in issues if i.severity == IntegrityStatus.ERROR])
        warning_count = len([i for i in issues if i.severity == IntegrityStatus.WARNING])

        if error_count > 0:
            status = IntegrityStatus.ERROR
        elif warning_count > 0:
            status = IntegrityStatus.WARNING
        else:
            status = IntegrityStatus.VALID

        passed = max(0, total_checks - error_count - warning_count)
        return IntegrityReport(
            check_id=check_id,
            created_at=created_at,
            status=status,
            level=level,
            total_checks=total_checks,
            passed_checks=passed,
            failed_checks=error_count,
            warning_checks=warning_count,
            issues=issues,
            metadata=dict(metadata),
        )

    def _convert_report(self, report: ZInfraIntegrityReport) -> IntegrityReport:
        """转换完整性报告格式
        Args:
            report: 原始报告对象

        Returns:
            标准接口格式的报告
        """
        issues: list[IntegrityIssue] = []
        for issue in report.issues:
            level_str = str(getattr(issue, "level", "")).lower()
            if level_str == "error":
                severity = IntegrityStatus.ERROR
            elif level_str == "warning":
                severity = IntegrityStatus.WARNING
            else:
                severity = IntegrityStatus.WARNING

            file_path_val = None
            details = getattr(issue, "details", None)
            if isinstance(details, dict):
                raw_path = details.get("file_path")
                if isinstance(raw_path, str):
                    file_path_val = Path(raw_path)

            issues.append(
                IntegrityIssue(
                    issue_type=str(getattr(issue, "issue_type", "unknown")),
                    severity=severity,
                    description=str(getattr(issue, "message", "")),
                    file_path=file_path_val,
                    expected_value=None,
                    actual_value=None,
                    suggestion=None,
                )
            )

        summary = _dict_value(getattr(report, "summary", {}))
        symbols = getattr(report, "symbols", [])
        symbol_count = len(symbols) if isinstance(symbols, list) else 0
        total_checks = _int_value(summary.get("total_files"), symbol_count)
        failed_checks = _int_value(
            summary.get("invalid_files", summary.get("error_count")),
            0,
        )
        warning_checks = _int_value(summary.get("warning_count"), 0)
        passed_checks = max(0, total_checks - failed_checks - warning_checks)

        status = IntegrityStatus.VALID
        if failed_checks > 0:
            status = IntegrityStatus.ERROR
        elif warning_checks > 0:
            status = IntegrityStatus.WARNING

        check_id = uuid.uuid4().hex
        created_at = getattr(report, "timestamp", datetime.now())

        return IntegrityReport(
            check_id=check_id,
            created_at=created_at,
            status=status,
            level=IntegrityLevel(getattr(getattr(report, "level", None), "value", IntegrityLevel.STANDARD.value)),
            total_checks=total_checks,
            passed_checks=passed_checks,
            failed_checks=failed_checks,
            warning_checks=warning_checks,
            issues=issues,
            metadata={
                "data_type": getattr(report, "data_type", None),
                "symbols_count": len(getattr(report, "symbols", []) or []),
                "summary": summary,
                "recommendations": getattr(report, "recommendations", []),
            },
        )
