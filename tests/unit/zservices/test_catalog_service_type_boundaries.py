"""
文件路径：tests/unit/zservices/test_catalog_service_type_boundaries.py
文件名：test_catalog_service_type_boundaries.py
文件职责：验证 CatalogServiceImpl 的目录条目/快照 metadata 使用只读 Mapping 边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import get_type_hints

from share.interfaces import CatalogEntry, CatalogSnapshot, ICatalogService
from zservices.adapters.catalog_service_impl import CatalogServiceImpl


class _CatalogBackend(ICatalogService):
    def __init__(self) -> None:
        self.entry = CatalogEntry(
            path=Path("demo.csv"),
            size=12,
            modified_time=datetime(2026, 1, 1),
            checksum="abc",
            metadata=MappingProxyType({"source": "unit-entry"}),
        )
        self.snapshot = CatalogSnapshot(
            snapshot_id="snap-1",
            created_at=datetime(2026, 1, 1),
            data_dir=Path("."),
            entries=[self.entry],
            total_size=12,
            total_files=1,
            metadata=MappingProxyType({"source": "unit-snapshot"}),
        )

    def create_snapshot(self, data_dir: Path, include_metadata: bool = True) -> CatalogSnapshot:
        _ = data_dir, include_metadata
        return self.snapshot

    def get_snapshot(self, snapshot_id: str) -> CatalogSnapshot | None:
        return self.snapshot if snapshot_id == "snap-1" else None

    def list_snapshots(self, data_dir: Path | None = None) -> list[CatalogSnapshot]:
        _ = data_dir
        return [self.snapshot]

    def delete_snapshot(self, snapshot_id: str) -> bool:
        return snapshot_id == "snap-1"

    def scan_directory(self, data_dir: Path, recursive: bool = True) -> list[CatalogEntry]:
        _ = data_dir, recursive
        return [self.entry]

    def get_entry(self, file_path: Path) -> CatalogEntry | None:
        return self.entry if file_path == self.entry.path else None

    def detect_changes(self, snapshot_id: str, current_dir: Path) -> dict[str, list[CatalogEntry]]:
        _ = snapshot_id, current_dir
        return {"added": [self.entry], "modified": [], "deleted": []}

    def cleanup_old_snapshots(self, keep_count: int = 10) -> int:
        _ = keep_count
        return 0


def test_catalog_metadata_contracts_are_readonly_mapping_boundaries() -> None:
    entry_hints = get_type_hints(CatalogEntry)
    snapshot_hints = get_type_hints(CatalogSnapshot)
    service = CatalogServiceImpl(catalog_service=_CatalogBackend())

    snapshot = service.create_snapshot(Path("."))
    entry = snapshot.entries[0]

    assert entry_hints["metadata"] == Mapping[str, object]
    assert snapshot_hints["metadata"] == Mapping[str, object]
    assert entry.metadata == {"source": "unit-entry"}
    assert snapshot.metadata == {"source": "unit-snapshot"}
    assert service.detect_changes("snap-1", Path("."))["added"][0].metadata == {
        "source": "unit-entry"
    }
