#!/usr/bin/env python3
# 文件: zservices/validation/validation_service.py
# 功能: 统一数据验证服务实现(迁移期薄实现, 供 validation_service_factory/handlers 使用)

from __future__ import annotations

import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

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
from share.validation import validate_dataframe_contract


class UnifiedDataValidationService(IUnifiedDataValidationService):
    """统一数据验证服务(迁移期实现)。

    说明:
    - zservices 的各 data handlers 期望 ValidationReport 具备
      has_errors/has_warnings/is_valid/quality_score/summary 等属性
    - 这里以 share.types.business.data_types.ValidationReport 作为返回类型, 以保持契约一致
    - 迁移期先提供基础的存在性/空文件检查, 避免因验证服务缺失导致端到端链路直接崩溃
    """

    def __init__(self) -> None:
        self._logger = logging.getLogger(__name__)
        self._default_level = ValidationLevel.NORMAL
        self._rules: dict[str, list[tuple[int, ValidationRule]]] = defaultdict(list)

    def health_check(self) -> dict[str, Any]:
        return {"status": "healthy", "rules": sum(len(v) for v in self._rules.values())}

    def validate_dataframe(
        self,
        data: Any,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: Any,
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

            if isinstance(data, pd.DataFrame):
                pandera_report = validate_dataframe_contract(
                    data,
                    data_type,
                    enabled=kwargs.get("pandera_enabled"),
                )
                if pandera_report is not None:
                    return pandera_report

            return ValidationReport(1, 1, 0, 0, issues, 0.0)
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

    def validate_file(
        self,
        file_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: Any,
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
        **kwargs: Any,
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
                if pair[1].get_rule_name() != rule_name
            ]

    def get_registered_rules(self, data_type: str | None = None) -> dict[str, Any]:
        if data_type is None:
            return {k: [r.get_rule_name() for _, r in v] for k, v in self._rules.items()}
        return {str(data_type): [r.get_rule_name() for _, r in self._rules.get(str(data_type), [])]}

    def set_validation_level(self, level: ValidationLevel) -> None:
        self._default_level = level

    def get_validation_level(self) -> ValidationLevel:
        return self._default_level

    def clear_cache(self) -> None:
        return

    def get_cache_stats(self) -> dict[str, Any]:
        return {"enabled": False, "items": 0}

    def get_performance_metrics(self) -> dict[str, Any]:
        return {}
