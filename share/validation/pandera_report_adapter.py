"""
文件路径：share/validation/pandera_report_adapter.py
文件名：pandera_report_adapter.py
文件职责：
- 执行 Pandera schema 校验；
- 将 Pandera 失败信息转换成项目既有 ValidationIssue / ValidationReport；
- 保持统一验证出口不暴露 Pandera 原生异常类型。
"""

from __future__ import annotations

from typing import Protocol, cast

import pandas as pd

from share.types import ValidationIssue, ValidationReport, ValidationSeverity

from .pandera_contracts import build_stock_selection_feature_matrix_schema, has_pandera_support
from .pandera_runtime import is_pandera_validation_enabled
from .pandera_schema_registry import get_pandera_schema_for_data_type, resolve_pandera_contract_name

_FAILURE_CASE_SAMPLE_LIMIT = 20
JsonDict = dict[str, object]


class _SchemaLike(Protocol):
    def validate(self, data: object, *, lazy: bool = False) -> object: ...


def _issue(message: str, *, details: JsonDict | None = None) -> ValidationIssue:
    return ValidationIssue(
        severity=ValidationSeverity.ERROR,
        message=message,
        file_path="",
        details=details,
    )


def _failure_case_issues(exc: Exception, *, data_type: str, contract_name: str) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    failure_cases = getattr(exc, "failure_cases", None)
    if isinstance(failure_cases, pd.DataFrame) and not failure_cases.empty:
        for _, row in failure_cases.head(int(_FAILURE_CASE_SAMPLE_LIMIT)).iterrows():
            column = str(row.get("column") or "")
            check = str(row.get("check") or "")
            failure_case = row.get("failure_case")
            index_value = row.get("index")
            message = "Pandera schema 校验失败"
            if column:
                message += f"：{column}"
            if check:
                message += f" / {check}"
            issues.append(
                _issue(
                    message,
                    details={
                        "data_type": data_type,
                        "contract_name": contract_name,
                        "column": column,
                        "check": check,
                        "failure_case": None if pd.isna(failure_case) else failure_case,
                        "index": None if pd.isna(index_value) else index_value,
                    },
                )
            )
    if issues:
        return issues
    return [
        _issue(
            f"Pandera schema 校验失败: {exc!s}",
            details={"data_type": data_type, "contract_name": contract_name},
        )
    ]


def _validate_with_schema(
    data: pd.DataFrame,
    *,
    data_type: str,
    contract_name: str,
    schema: object,
    enabled: bool | None = None,
    extra_summary: JsonDict | None = None,
) -> ValidationReport | None:
    if not is_pandera_validation_enabled(enabled):
        return None
    if not has_pandera_support():
        return None
    if schema is None:
        return None
    summary = {
        "validator": "pandera",
        "contract_name": contract_name,
        "data_type": data_type,
        "pandera_enabled": True,
    }
    summary.update(dict(extra_summary or {}))
    try:
        cast(_SchemaLike, schema).validate(data, lazy=True)
        return ValidationReport(
            total_files=1,
            passed_files=1,
            warning_files=0,
            error_files=0,
            issues=[],
            summary=summary,
        )
    except Exception as exc:  # pragma: no cover - 具体异常类型由 Pandera 版本决定
        issues = _failure_case_issues(exc, data_type=data_type, contract_name=contract_name)
        failed_summary = dict(summary)
        failed_summary["error_type"] = type(exc).__name__
        return ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=issues,
            summary=failed_summary,
        )


def validate_dataframe_contract(
    data: pd.DataFrame,
    data_type: str,
    *,
    enabled: bool | None = None,
) -> ValidationReport | None:
    contract_name = resolve_pandera_contract_name(data_type)
    if not contract_name:
        return None
    schema = get_pandera_schema_for_data_type(data_type)
    return _validate_with_schema(
        data,
        data_type=data_type,
        contract_name=contract_name,
        schema=schema,
        enabled=enabled,
    )


def validate_feature_matrix_contract(
    data: pd.DataFrame,
    feature_columns: tuple[str, ...] | list[str],
    *,
    enabled: bool | None = None,
) -> ValidationReport | None:
    normalized_columns = tuple(str(x) for x in feature_columns)
    schema = build_stock_selection_feature_matrix_schema(normalized_columns)
    return _validate_with_schema(
        data,
        data_type="stock_selection_feature_matrix",
        contract_name="stock_selection_feature_matrix",
        schema=schema,
        enabled=enabled,
        extra_summary={"feature_count": int(len(normalized_columns))},
    )
