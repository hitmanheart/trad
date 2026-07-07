#!/usr/bin/env python3
# 文件: zservices/validation/validation_service.py
# 功能: 统一数据验证服务实现(迁移期服务, 支持 Pandera 与已注册规则的显式执行)
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pandas as pd

from share.interfaces.i_unified_data_validation_service import (
    IUnifiedDataValidationService,
    ValidationRule,
)
from share.interfaces.i_validation_framework import (
    ValidationIssue,
    ValidationLevel,
    ValidationReport,
)
from share.types import ValidationSeverity
from share.types.validation_types import ValidationResult
from share.validation import validate_dataframe_contract
from zinfra.logging import get_logger

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _optional_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


class UnifiedDataValidationService(IUnifiedDataValidationService):
    """统一数据验证服务(迁移期实现)。

    说明:
    - zservices 的各 data handlers 期望 ValidationReport 具备
      has_errors/has_warnings/is_valid/quality_score/summary 等属性
    - 这里以 share.types.business.data_types.ValidationReport 作为返回类型, 以保持契约一致
    - 迁移期先提供基础的存在性/空文件检查
    - 已注册规则默认保持显式执行：调用方可通过 `apply_registered_rules=True` 打开
    """

    def __init__(self) -> None:
        self._logger = get_logger(__name__)
        self._default_level = ValidationLevel.NORMAL
        self._rules: dict[str, list[tuple[int, ValidationRule]]] = defaultdict(list)

    def health_check(self) -> JsonDict:
        return {"status": "healthy", "rules": sum(len(v) for v in self._rules.values())}

    def validate_dataframe(
        self,
        data: object,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: object,
    ) -> ValidationReport:
        issues: list[ValidationIssue] = []
        try:
            if data is None:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="data is None",
                        file_path="",
                        details={"data_type": data_type},
                    )
                )
                return ValidationReport(1, 0, 0, 1, issues, 0.0)

            is_empty = getattr(data, "empty", False)
            if bool(is_empty):
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="dataframe is empty",
                        file_path="",
                        details={"data_type": data_type},
                    )
                )
                return ValidationReport(1, 0, 0, 1, issues, 0.0)

            report = ValidationReport(1, 1, 0, 0, issues, 0.0)
            if isinstance(data, pd.DataFrame):
                pandera_report = validate_dataframe_contract(
                    data,
                    data_type,
                    enabled=_optional_bool(kwargs.get("pandera_enabled")),
                )
                if pandera_report is not None:
                    report = pandera_report

            if bool(kwargs.get("apply_registered_rules")):
                rule_limit = kwargs.get("registered_rule_row_limit")
                if isinstance(rule_limit, int) and rule_limit > 0:
                    rule_row_limit = rule_limit
                else:
                    rule_row_limit = None
                rule_issues = self._validate_registered_rules(
                    data,
                    data_type,
                    row_limit=rule_row_limit,
                )
                if rule_issues:
                    report = self._merge_rule_issues(report, rule_issues, data_type)

            return report
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("validate_dataframe failed: %s", e)
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=str(e),
                    file_path="",
                    details={"data_type": data_type, "exception": str(e)},
                )
            )
            return ValidationReport(1, 0, 0, 1, issues, 0.0)

    def _validate_registered_rules(
        self,
        data: object,
        data_type: str,
        *,
        row_limit: int | None = None,
    ) -> list[ValidationIssue]:
        """执行工厂注册的规则（显式 opt-in）。"""
        rules = list(self._rules.get(str(data_type), []))
        if not rules:
            return []

        records = self._extract_validation_records(data, row_limit=row_limit)
        if not records:
            return []

        issues: list[ValidationIssue] = []
        for priority, rule in rules:
            rule_name = self._get_rule_name(rule)
            for record_index, record in enumerate(records):
                try:
                    result = rule.validate(record)
                except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                    issues.append(
                        ValidationIssue(
                            severity=ValidationSeverity.ERROR,
                            message=f"registered rule failed: {e!s}",
                            file_path="",
                            details={
                                "data_type": data_type,
                                "rule_name": rule_name,
                                "priority": priority,
                                "record_index": record_index,
                                "exception": str(e),
                            },
                        )
                    )
                    continue
                issues.extend(
                    self._convert_validation_result_to_issues(
                        result,
                        data_type=data_type,
                        rule_name=rule_name,
                        priority=priority,
                        record_index=record_index,
                    )
                )
        return issues

    def _extract_validation_records(
        self,
        data: object,
        *,
        row_limit: int | None = None,
    ) -> JsonRows:
        """把输入收敛成可供规则逐条执行的记录列表。"""
        records: JsonRows
        if isinstance(data, pd.DataFrame):
            records = [
                {str(key): value for key, value in row.items()}
                for row in data.to_dict(orient="records")
            ]
        elif isinstance(data, dict):
            records = [{str(key): value for key, value in data.items()}]
        elif isinstance(data, list):
            records = [
                {str(key): value for key, value in item.items()}
                for item in data
                if isinstance(item, dict)
            ]
        else:
            return []

        if row_limit is not None and row_limit > 0:
            return records[:row_limit]
        return records

    def _get_rule_name(self, rule: ValidationRule) -> str:
        name = getattr(rule, "get_rule_name", None)
        if callable(name):
            try:
                rule_name = name()
                if isinstance(rule_name, str) and rule_name:
                    return rule_name
            except (RuntimeError, TypeError, ValueError, AttributeError):
                pass
        return rule.__class__.__name__

    def _convert_validation_result_to_issues(
        self,
        result: ValidationResult | object,
        *,
        data_type: str,
        rule_name: str,
        priority: int,
        record_index: int,
    ) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        if result is None:
            return issues

        errors = list(getattr(result, "errors", []) or [])
        warnings = list(getattr(result, "warnings", []) or [])
        context: JsonDict = {
            "data_type": data_type,
            "rule_name": rule_name,
            "priority": priority,
            "record_index": record_index,
        }
        for message in errors:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=str(message),
                    file_path="",
                    details=context.copy(),
                )
            )
        for message in warnings:
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.WARNING,
                    message=str(message),
                    file_path="",
                    details=context.copy(),
                )
            )
        return issues

    def _merge_rule_issues(
        self,
        base_report: ValidationReport,
        rule_issues: list[ValidationIssue],
        data_type: str,
    ) -> ValidationReport:
        combined_issues = list(getattr(base_report, "issues", []) or []) + list(rule_issues)
        error_count = sum(
            1 for issue in combined_issues if getattr(issue, "severity", None) == ValidationSeverity.ERROR
        )
        warning_count = sum(
            1 for issue in combined_issues if getattr(issue, "severity", None) == ValidationSeverity.WARNING
        )

        raw_summary = getattr(base_report, "summary", {}) or {}
        summary: JsonDict = (
            {str(key): value for key, value in raw_summary.items()}
            if isinstance(raw_summary, dict)
            else {}
        )
        raw_sources = summary.get("validation_sources")
        sources = [str(item) for item in raw_sources] if isinstance(raw_sources, list) else []
        if "registered_rules" not in sources:
            sources.append("registered_rules")
        summary["validation_sources"] = sources
        summary["registered_rule_count"] = len(self._rules.get(str(data_type), []))
        summary["registered_rule_issues"] = len(rule_issues)

        return ValidationReport(
            total_files=max(1, int(getattr(base_report, "total_files", 1) or 1)),
            passed_files=1 if error_count == 0 and warning_count == 0 else 0,
            warning_files=1 if error_count == 0 and warning_count > 0 else 0,
            error_files=1 if error_count > 0 else 0,
            issues=combined_issues,
            summary=summary,
        )

    def validate_file(
        self,
        file_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: object,
    ) -> ValidationReport:
        path = Path(file_path)
        issues: list[ValidationIssue] = []
        try:
            if not path.exists() or not path.is_file():
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="file not found",
                        file_path=str(path),
                    )
                )
                return ValidationReport(1, 0, 0, 1, issues, 0.0)

            try:
                if path.stat().st_size <= 0:
                    issues.append(
                        ValidationIssue(
                            severity=ValidationSeverity.WARNING,
                            message="empty file",
                            file_path=str(path),
                        )
                    )
                    return ValidationReport(1, 0, 1, 0, issues, 0.0)
            except OSError:
                pass

            return ValidationReport(1, 1, 0, 0, issues, 0.0)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("validate_file failed: %s", e)
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=str(e),
                    file_path=str(path),
                    details={"data_type": data_type, "exception": str(e)},
                )
            )
            return ValidationReport(1, 0, 0, 1, issues, 0.0)

    def validate_directory(
        self,
        directory_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        symbols: list[str] | None = None,
        **kwargs: object,
    ) -> ValidationReport:
        directory = Path(directory_path)
        issues: list[ValidationIssue] = []
        try:
            if not directory.exists() or not directory.is_dir():
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.ERROR,
                        message="directory not found",
                        file_path=str(directory),
                        details={"data_type": data_type},
                    )
                )
                return ValidationReport(1, 0, 0, 1, issues, 0.0)

            files = [p for p in directory.glob("**/*") if p.is_file()]
            if symbols:
                symbol_set = {str(s) for s in symbols}
                files = [p for p in files if any(sym in p.name for sym in symbol_set)]

            if not files:
                issues.append(
                    ValidationIssue(
                        severity=ValidationSeverity.WARNING,
                        message="no files to validate",
                        file_path=str(directory),
                        details={"data_type": data_type},
                    )
                )
                return ValidationReport(1, 0, 1, 0, issues, 0.0)

            passed = 0
            warnings = 0
            errors = 0
            for f in files:
                r = self.validate_file(f, data_type, validation_level, **kwargs)
                passed += r.passed_files
                warnings += r.warning_files
                errors += r.error_files
                issues.extend(r.issues)

            return ValidationReport(len(files), passed, warnings, errors, issues, 0.0)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("validate_directory failed: %s", e)
            issues.append(
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message=str(e),
                    file_path=str(directory),
                    details={"data_type": data_type, "exception": str(e)},
                )
            )
            return ValidationReport(1, 0, 0, 1, issues, 0.0)

    def register_validation_rule(
        self, rule: ValidationRule, data_types: list[str], priority: int = 100
    ) -> None:
        for dt in data_types:
            self._rules[str(dt)].append((int(priority), rule))
            self._rules[str(dt)].sort(key=lambda x: x[0])

    def unregister_validation_rule(
        self, rule_name: str, data_types: list[str] | None = None
    ) -> None:
        targets = data_types or list(self._rules.keys())
        for dt in targets:
            self._rules[str(dt)] = [
                pair
                for pair in self._rules.get(str(dt), [])
                if self._get_rule_name(pair[1]) != rule_name
            ]

    def get_registered_rules(self, data_type: str | None = None) -> dict[str, list[str]]:
        if data_type is None:
            return {k: [self._get_rule_name(r) for _, r in v] for k, v in self._rules.items()}
        return {str(data_type): [self._get_rule_name(r) for _, r in self._rules.get(str(data_type), [])]}

    def set_validation_level(self, level: ValidationLevel) -> None:
        self._default_level = level

    def get_validation_level(self) -> ValidationLevel:
        return self._default_level

    def clear_cache(self) -> None:
        return

    def get_cache_stats(self) -> JsonDict:
        return {"enabled": False, "items": 0}

    def get_performance_metrics(self) -> JsonDict:
        return {}
