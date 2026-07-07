"""
文件路径：tests/unit/zservices/data/test_data_type_specific_handler_type_boundaries.py
文件名：test_data_type_specific_handler_type_boundaries.py
文件职责：验证 DataTypeSpecificHandler 的 metadata 与 report payload 类型边界。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from share.types import DataType
from zservices.data import data_type_specific_handler as module
from zservices.data.data_type_specific_handler import (
    DataTypeSpecificHandler,
    EnhancedDataStatus,
    EnhancedGapInfo,
)


def test_enhanced_gap_metadata_accepts_json_like_payload() -> None:
    gap = EnhancedGapInfo(
        symbol="000001.SZ",
        start_time=datetime(2025, 1, 1),
        end_time=datetime(2025, 1, 3),
        data_status=EnhancedDataStatus.NO_DATA,
    )

    gap.add_metadata("reason", "missing")
    gap.add_metadata("active_days", 3)
    gap.add_metadata("flags", ["ssot"])

    assert gap.metadata == {
        "reason": "missing",
        "active_days": 3,
        "flags": ["ssot"],
    }
    assert gap.get_metadata("missing", "fallback") == "fallback"


def test_generate_processing_report_keeps_public_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    audit_calls: list[dict[str, object]] = []

    def _fake_log(**kwargs: object) -> None:
        audit_calls.append(dict(kwargs))

    monkeypatch.setattr(module.audit_logger, "log", _fake_log)

    service = DataTypeSpecificHandler()
    gap = EnhancedGapInfo(
        symbol="000001.SZ",
        start_time=datetime(2025, 1, 1),
        end_time=datetime(2025, 1, 3),
        data_status=EnhancedDataStatus.NO_DATA,
    )

    report = service.generate_processing_report(DataType.STOCK, [gap], "trace-unit")

    assert report["trace_id"] == "trace-unit"
    assert report["data_type"] == DataType.STOCK.value
    assert report["handler_category"] == "stock"
    assert report["total_gaps"] == 1
    assert report["total_gap_days"] == 3
    assert report["status_statistics"] == {"no_data": {"count": 1, "days": 3}}
    assert report["gate_decision"] in {"pass", "warn", "block"}
    assert audit_calls and audit_calls[0]["trace_id"] == "trace-unit"
