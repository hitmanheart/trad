"""
文件路径：tests/unit/zservices/jobs/test_scheduler_snapshot_utils.py
文件名：test_scheduler_snapshot_utils.py
文件职责：验证 scheduler 运行态 JSON 快照复用原子写入边界。
"""

from __future__ import annotations

import json
from pathlib import Path

from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.jobs.data_update_scheduler.snapshot_utils import write_json


def test_write_json_delegates_to_atomic_writer(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "runtime_data" / "snapshot.json"
    calls: list[tuple[Path, str, str, bool]] = []

    def _write_text(
        file_path: str | Path,
        content: str,
        encoding: str = "utf-8",
        backup: bool = False,
    ) -> None:
        calls.append((Path(file_path), content, encoding, backup))
        Path(file_path).parent.mkdir(parents=True, exist_ok=True)
        Path(file_path).write_text(content, encoding=encoding)

    monkeypatch.setattr(AtomicFileWriter, "write_text", staticmethod(_write_text))

    write_json(target, {"status": "ok", "count": 2})

    assert len(calls) == 1
    call_path, content, encoding, backup = calls[0]
    assert call_path == target
    assert encoding == "utf-8"
    assert backup is False
    assert json.loads(content) == {"status": "ok", "count": 2}
    assert json.loads(target.read_text(encoding="utf-8")) == {"status": "ok", "count": 2}
