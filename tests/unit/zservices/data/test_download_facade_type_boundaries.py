"""
文件路径：tests/unit/zservices/data/test_download_facade_type_boundaries.py
文件名：test_download_facade_type_boundaries.py
文件职责：验证 DataDownloadFacade 结果格式化 payload 类型边界。
"""

from __future__ import annotations

from zservices.data.core.download_types import (
    DownloadResult,
    DownloadStatus,
    GapAnalysisResult,
    GapInfo,
)
from zservices.data.download_facade import DataDownloadFacade


def _gap_result() -> GapAnalysisResult:
    return GapAnalysisResult(
        data_type="stock",
        symbols=["000001.SZ"],
        gaps=[
            GapInfo(
                symbol="000001.SZ",
                start_date="2025-01-01",
                end_date="2025-01-02",
                gap_days=2,
                metadata={"source": "unit"},
            )
        ],
        total_gaps=1,
        estimated_time_minutes=0.5,
        estimated_volume_mb=2,
        diagnosis={"status": "warning"},
        trace_id="trace-unit",
    )


def test_format_download_result_keeps_public_shape() -> None:
    facade = DataDownloadFacade.__new__(DataDownloadFacade)
    result = DownloadResult(
        status=DownloadStatus.COMPLETED,
        data_type="stock",
        total_symbols=1,
        completed_symbols=1,
        failed_symbols=[],
        duration_seconds=1.25,
        error_message=None,
    )

    payload = facade._format_download_result(result, _gap_result())

    assert payload == {
        "status": "completed",
        "data_type": "stock",
        "total_symbols": 1,
        "completed_symbols": 1,
        "failed_symbols": [],
        "duration_seconds": 1.25,
        "error_message": None,
        "gaps": [
            {
                "symbol": "000001.SZ",
                "start_date": "2025-01-01",
                "end_date": "2025-01-02",
                "gap_days": 2,
            }
        ],
        "total_gaps": 1,
        "estimated_time_minutes": 0.5,
        "estimated_volume_mb": 2,
    }


def test_format_dry_run_result_keeps_diagnosis() -> None:
    facade = DataDownloadFacade.__new__(DataDownloadFacade)

    payload = facade._format_dry_run_result(_gap_result())

    assert payload["status"] == "dry_run"
    assert payload["data_type"] == "stock"
    assert payload["total_symbols"] == 1
    assert payload["diagnosis"] == {"status": "warning"}


def test_format_gap_result_keeps_gap_metadata_and_trace_id() -> None:
    facade = DataDownloadFacade.__new__(DataDownloadFacade)

    payload = facade._format_gap_result(_gap_result())

    assert payload["trace_id"] == "trace-unit"
    assert payload["gaps"] == [
        {
            "symbol": "000001.SZ",
            "start_date": "2025-01-01",
            "end_date": "2025-01-02",
            "gap_days": 2,
            "metadata": {"source": "unit"},
        }
    ]
