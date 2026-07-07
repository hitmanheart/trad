"""
文件路径：tests/unit/zservices/data/test_breakpoint_resume_type_boundaries.py
文件名：test_breakpoint_resume_type_boundaries.py
主要功能/职责：验证断点续传 checkpoint JSON-like payload 类型边界。
"""

from __future__ import annotations

from datetime import datetime

from zservices.data.core.download_types import DownloadStatus
from zservices.data.extensions.breakpoint_resume import (
    BreakpointResumeExtension,
    Checkpoint,
    FileCheckpointStorage,
)


def test_checkpoint_round_trip_preserves_public_payload() -> None:
    checkpoint = Checkpoint(
        task_id="task-1",
        data_type="stock",
        symbols=["000001.SZ", "600000.SH"],
        completed_symbols=["000001.SZ"],
        failed_symbols=[],
        current_index=1,
        status=DownloadStatus.RUNNING,
        created_at=datetime(2026, 7, 7, 7, 0, 0),
        updated_at=datetime(2026, 7, 7, 7, 1, 0),
        metadata={"source": "unit"},
    )

    payload = checkpoint.to_dict()
    restored = Checkpoint.from_dict(payload)

    assert payload["status"] == "running"
    assert payload["metadata"] == {"source": "unit"}
    assert restored == checkpoint


def test_file_checkpoint_storage_and_resume_info(tmp_path) -> None:
    storage = FileCheckpointStorage(checkpoint_dir=str(tmp_path))
    extension = BreakpointResumeExtension(backend="file")
    extension.storage = storage

    assert extension.save_checkpoint(
        task_id="task-1",
        data_type="stock",
        symbols=["000001.SZ", "600000.SH"],
        completed_symbols=["000001.SZ"],
        failed_symbols=[],
        current_index=1,
        status=DownloadStatus.RUNNING,
        metadata={"source": "unit"},
    )

    loaded = extension.load_checkpoint("task-1")
    info = extension.get_resume_info("task-1")

    assert loaded is not None
    assert loaded.metadata == {"source": "unit"}
    assert info is not None
    assert info["remaining_symbols"] == 1
    assert info["progress_percentage"] == 50.0
    assert extension.can_resume("task-1") is True
