"""
文件路径：tests/unit/zinfra/persistence/test_validation_service_object_contract.py
文件名：test_validation_service_object_contract.py
文件职责：验证验证服务与事件缓存的 object 契约收窄后仍保持原有行为。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from share.interfaces.i_unified_data_validation_service import ValidationContext, ValidationRule
from share.types import ValidationLevel, ValidationReport
from zinfra.persistence.event_aware_unified_cache_manager import EventAwareUnifiedCacheManager
from zinfra.persistence.unified_data_validation_service_impl import UnifiedDataValidationServiceImpl


class _ConcreteUnifiedDataValidationService(UnifiedDataValidationServiceImpl):
    """补齐抽象接口的最小测试实现。"""

    def validate_file(
        self,
        file_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs: object,
    ) -> ValidationReport:
        return ValidationReport(0, 0, 0, 0, [], {"file_path": str(file_path), "data_type": data_type})

    def validate_directory(
        self,
        directory_path: str | Path,
        data_type: str,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        symbols: list[str] | None = None,
        **kwargs: object,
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


class _ValidationPerformanceMonitor:
    """记录验证服务发出的性能事件。"""

    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def record_validation_event(
        self,
        *,
        data_type: str,
        validation_time: float,
        is_cached: bool,
        success: bool,
        error: str | None = None,
    ) -> None:
        self.events.append(
            {
                "data_type": data_type,
                "validation_time": validation_time,
                "is_cached": is_cached,
                "success": success,
                "error": error,
            },
        )


def test_event_aware_cache_stores_plain_object_values() -> None:
    cache = EventAwareUnifiedCacheManager()
    value = {"rows": [1, 2, 3]}

    cache.set_cache("sample", value)

    assert cache.get_cache("sample") == value
    assert cache.has_cache("sample") is True


def test_unified_data_validation_service_records_performance_event() -> None:
    monitor = _ValidationPerformanceMonitor()
    service = _ConcreteUnifiedDataValidationService(
        enable_cache=False,
        performance_monitor=monitor,
    )
    context = ValidationContext(data_type="demo", validation_level=ValidationLevel.NORMAL)

    report = service.validate_dataframe(pd.DataFrame({"value": [1]}), context)

    assert report.total_files == 1
    assert monitor.events
    assert monitor.events[0]["data_type"] == "demo"
    assert monitor.events[0]["is_cached"] is False
    assert monitor.events[0]["success"] is True


def test_unified_data_validation_service_clear_cache_keeps_empty_stats() -> None:
    service = _ConcreteUnifiedDataValidationService(enable_cache=True)
    context = ValidationContext(data_type="demo", validation_level=ValidationLevel.NORMAL)
    assert service.cache is not None
    service.cache.put(
        "hash",
        context,
        ValidationReport(1, 1, 0, 0, [], {"data_type": "demo"}),
    )

    service.clear_cache()

    assert service.get_cache_stats()["size"] == 0
