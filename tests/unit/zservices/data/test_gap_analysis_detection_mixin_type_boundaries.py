"""
文件路径：tests/unit/zservices/data/test_gap_analysis_detection_mixin_type_boundaries.py
文件名：test_gap_analysis_detection_mixin_type_boundaries.py
文件职责：验证 GapAnalysisDetectionMixin legacy metadata helper 类型边界。
"""

from __future__ import annotations

import logging

from share.types import DataType as GapDataType
from zservices.data.gap_analysis.mixins.detection_mixin import GapAnalysisDetectionMixin


def test_get_symbol_files_legacy_filters_malformed_file_rows() -> None:
    service = GapAnalysisDetectionMixin.__new__(GapAnalysisDetectionMixin)
    service.logger = logging.getLogger("test.gap_analysis_detection_mixin")

    files = service._get_symbol_files_legacy(
        {
            "files": [
                {"path": "stock/000001.SZ/20240101.csv", "records": 10},
                {"path": "stock/000002.SZ/20240101.csv", "records": 20},
                {"path": 20240101, "records": 30},
                object(),
                {"records": 40},
            ]
        },
        "000001.SZ",
        GapDataType.STOCK,
    )

    assert files == [{"path": "stock/000001.SZ/20240101.csv", "records": 10}]


def test_get_symbol_files_legacy_handles_non_list_files_payload() -> None:
    service = GapAnalysisDetectionMixin.__new__(GapAnalysisDetectionMixin)
    service.logger = logging.getLogger("test.gap_analysis_detection_mixin")

    files = service._get_symbol_files_legacy(
        {"files": {"path": "stock/000001.SZ/20240101.csv"}},
        "000001.SZ",
        GapDataType.STOCK,
    )

    assert files == []
