"""
文件路径：tests/unit/zservices/data/test_metadata_manager_type_boundaries.py
文件名：test_metadata_manager_type_boundaries.py
文件职责：验证 MetadataManager 的 metadata JSON payload 与统计读取类型边界。
"""

from __future__ import annotations

from pathlib import Path

from share.types.business.data_types import DataType
from zservices.data.core.metadata_manager import MetadataManager


def test_metadata_statistics_are_json_like_copy(tmp_path: Path) -> None:
    manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    manager._cache[DataType.STOCK.value] = {
        "data_type": DataType.STOCK.value,
        "storage_mode": "symbol_based",
        "statistics": {"total_files": "3", 42: "kept-with-string-key"},
        "symbol_index": {},
    }

    stats = manager.get_statistics(DataType.STOCK)

    assert stats == {"total_files": "3", "42": "kept-with-string-key"}
    assert manager.get_file_count(DataType.STOCK) == 3


def test_update_statistics_coerces_numeric_metadata_values(tmp_path: Path) -> None:
    manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    manager._cache[DataType.STOCK.value] = {
        "data_type": DataType.STOCK.value,
        "storage_mode": "symbol_based",
        "symbol_index": {
            "000001.SZ": {"file_size_kb": "1024", "record_count": "10"},
            "000002.SZ": {"file_size_kb": 512, "record_count": 5},
        },
    }

    manager._update_statistics(DataType.STOCK)
    stats = manager.get_statistics(DataType.STOCK)

    assert stats["total_files"] == 2
    assert stats["total_size_mb"] == 1.5
    assert stats["total_records"] == 15
