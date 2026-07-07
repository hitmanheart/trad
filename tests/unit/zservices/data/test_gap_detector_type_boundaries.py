"""
文件路径：tests/unit/zservices/data/test_gap_detector_type_boundaries.py
文件名：test_gap_detector_type_boundaries.py
文件职责：验证 GapDetector 缺口行 JSON 输出与 metadata index 类型边界。
"""

from __future__ import annotations

from typing import cast

from share.types.business.data_types import DataType
from zservices.data.core.gap_detector import DataGap, GapDetector, GapPriority, GapType
from zservices.data.core.metadata_manager import MetadataManager


class _StubMetadataManager:
    def _get_storage_mode(self, data_type: DataType) -> str:
        assert data_type == DataType.STOCK
        return "symbol_based"

    def get_index_mapping(self, data_type: DataType) -> dict[str, dict[str, object]]:
        assert data_type == DataType.STOCK
        return {"000001.SZ": {"start_date": 20250101, "end_date": ""}}

    def get_metadata(self, data_type: DataType, symbol: str) -> dict[str, object] | None:
        _ = (data_type, symbol)
        return None


def test_data_gap_to_dict_returns_json_like_payload() -> None:
    gap = DataGap(
        data_type=DataType.STOCK.value,
        symbol="000001.SZ",
        start_date="20250101",
        end_date="20250131",
        gap_days=21,
        gap_type=GapType.MISSING_DATA,
        priority=GapPriority.HIGH,
        estimated_volume_mb=0.1,
        estimated_time_minutes=0.01,
        reason="首次下载",
        suggestion="建议下载全部数据",
    )

    payload = gap.to_dict()

    assert payload["gap_type"] == "missing_data"
    assert payload["priority"] == "high"
    assert payload["gap_days"] == 21


def test_metadata_index_object_dates_fall_back_to_incomplete_metadata_gap() -> None:
    detector = GapDetector(metadata_manager=cast(MetadataManager, _StubMetadataManager()))

    result = detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=["000001.SZ"],
        start_date="20250101",
        end_date="20250131",
    )

    assert result.total_gaps == 1
    assert result.gaps[0].reason == "元数据不完整"
