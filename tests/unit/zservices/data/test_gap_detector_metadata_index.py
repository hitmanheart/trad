"""
文件路径：tests/unit/zservices/data/test_gap_detector_metadata_index.py
文件名：test_gap_detector_metadata_index.py
文件职责：验证 GapDetector 在 symbol-based 缺口诊断中优先复用 metadata 索引映射，而非逐 symbol 重查 metadata。
"""

from typing import cast

from share.types.business.data_types import DataType
from zservices.data.core.gap_detector import GapDetector
from zservices.data.core.metadata_manager import MetadataManager


class _StubMetadataManager:
    def __init__(self) -> None:
        self.index_calls = 0
        self.per_symbol_calls = 0

    def _get_storage_mode(self, data_type: DataType) -> str:
        assert data_type == DataType.STOCK
        return "symbol_based"

    def get_index_mapping(self, data_type: DataType) -> dict[str, dict]:
        assert data_type == DataType.STOCK
        self.index_calls += 1
        return {
            "000001.SZ": {"start_date": "20250102", "end_date": "20250105", "downloaded": True},
            "000002.SZ": {"start_date": "20250103", "end_date": "20250105", "downloaded": True},
        }

    def get_metadata(self, data_type: DataType, symbol: str):  # noqa: ANN201
        _ = (data_type, symbol)
        self.per_symbol_calls += 1
        raise AssertionError("GapDetector symbol batch path should not call get_metadata per symbol")


def test_gap_detector_symbol_batch_reuses_index_mapping() -> None:
    mm = _StubMetadataManager()
    detector = GapDetector(metadata_manager=cast(MetadataManager, mm))

    out = detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=["000001.SZ", "000002.SZ"],
        start_date="20250101",
        end_date="20250106",
    )

    assert out.total_symbols == 2
    assert out.total_gaps == 4
    assert mm.index_calls == 1
    assert mm.per_symbol_calls == 0
