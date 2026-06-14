"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_validation_service_logging.py
文件名：test_unified_data_validation_service_logging.py
文件职责：覆盖 zinfra.persistence.unified_data_validation_service_impl 中本轮 G004 日志位点，确保缓存命中与验证失败时的日志语义保持稳定。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from share.interfaces.i_unified_data_validation_service import ValidationContext, ValidationRule
from share.types import ValidationLevel, ValidationReport
from zinfra.persistence.unified_data_validation_service_impl import (
    UnifiedDataValidationServiceImpl,
)


class _ConcreteUnifiedDataValidationService(UnifiedDataValidationServiceImpl):
    """为日志测试补齐抽象接口的最小具体实现。"""

    def validate_file(
        self,
        file_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: Any,
    ) -> ValidationReport:
        return ValidationReport(0, 0, 0, 0, [], {"file_path": str(file_path), "data_type": data_type})

    def validate_directory(
        self,
        directory_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        symbols: list[str] | None = None,
        **kwargs: Any,
    ) -> ValidationReport:
        return ValidationReport(
            0,
            0,
            0,
            0,
            [],
            {"directory_path": str(directory_path), "data_type": data_type, "symbols": symbols or []},
        )

    def register_validation_rule(
        self,
        rule: ValidationRule,
        data_types: list[str],
        priority: int = 100,
    ) -> None:
        return None

    def unregister_validation_rule(
        self,
        rule_name: str,
        data_types: list[str] | None = None,
    ) -> None:
        return None

    def get_registered_rules(self, data_type: str | None = None) -> dict[str, Any]:
        return {} if data_type is None else {data_type: []}

    def set_validation_level(self, level: ValidationLevel) -> None:
        self.validation_level = level

    def get_validation_level(self) -> ValidationLevel:
        return self.validation_level

    def get_performance_metrics(self) -> dict[str, Any]:
        return self.get_performance_stats()

    def health_check(self) -> dict[str, Any]:
        return {"status": "healthy", "cache_enabled": self.enable_cache}


def test_unified_data_validation_service_logs_cache_hit(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.DEBUG)
    service = _ConcreteUnifiedDataValidationService(enable_cache=True)
    context = ValidationContext(data_type="demo", validation_level=ValidationLevel.NORMAL)
    cached_report = ValidationReport(
        total_files=1,
        passed_files=1,
        warning_files=0,
        error_files=0,
        issues=[],
        summary={},
    )
    assert service.cache is not None
    monkeypatch.setattr(service.cache, "get", lambda data_hash, ctx: cached_report)

    out = service.validate_dataframe(pd.DataFrame({"value": [1]}), context)

    assert out is cached_report
    assert "使用缓存的验证结果 demo" in caplog.text


def test_unified_data_validation_service_logs_validation_failure(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.ERROR)
    service = _ConcreteUnifiedDataValidationService(enable_cache=False)
    context = ValidationContext(data_type="demo", validation_level=ValidationLevel.NORMAL)
    monkeypatch.setattr(
        service.validation_framework,
        "validate_dataframe_report",
        lambda data, validation_level: (_ for _ in ()).throw(RuntimeError("validate boom")),
    )

    out = service.validate_dataframe(pd.DataFrame({"value": [1]}), context)

    assert out.error_files == 1
    assert "数据验证失败: validate boom" in caplog.text
