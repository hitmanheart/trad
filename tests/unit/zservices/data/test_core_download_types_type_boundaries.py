"""
文件路径：tests/unit/zservices/data/test_core_download_types_type_boundaries.py
文件名：test_core_download_types_type_boundaries.py
主要功能/职责：验证 data core download result dataclass 的 JSON-like payload 类型边界。
"""

from __future__ import annotations

from zservices.data.core.download_types import (
    DownloadResult,
    DownloadStatus,
    GapAnalysisResult,
    GapInfo,
    ValidationReport,
)


def test_core_download_types_accept_json_like_payloads() -> None:
    gap = GapInfo(
        symbol="000001.SZ",
        start_date="2026-07-01",
        end_date="2026-07-03",
        gap_days=3,
        metadata={"source": "unit"},
    )
    gap_result = GapAnalysisResult(
        data_type="stock",
        symbols=["000001.SZ"],
        gaps=[gap],
        total_gaps=1,
        estimated_time_minutes=1.0,
        estimated_volume_mb=2,
        diagnosis={"status": "warning"},
    )
    download = DownloadResult(
        status=DownloadStatus.COMPLETED,
        data_type="stock",
        total_symbols=1,
        completed_symbols=1,
        metadata={"duration": 1.2},
    )
    validation = ValidationReport(
        data_type="stock",
        is_valid=False,
        total_records=1,
        invalid_records=1,
        validation_errors=[{"field": "close", "reason": "missing"}],
        metadata={"source": "unit"},
    )

    assert gap_result.gaps[0].metadata == {"source": "unit"}
    assert gap_result.diagnosis == {"status": "warning"}
    assert download.metadata == {"duration": 1.2}
    assert validation.validation_errors == [{"field": "close", "reason": "missing"}]
    assert validation.metadata == {"source": "unit"}
