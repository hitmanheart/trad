"""Atomic file writer type-boundary tests."""

# 文件路径：tests/unit/zinfra/test_atomic_file_writer_contract.py
# 文件名：test_atomic_file_writer_contract.py
# 文件职责：验证 AtomicFileWriter JSON payload 与文件信息 readout 的明确类型契约。

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import get_type_hints

from zinfra.utils.atomic_file_writer import AtomicFileWriter, FileInfoPayload


def test_atomic_file_writer_annotations_do_not_regress() -> None:
    open_hints = get_type_hints(AtomicFileWriter.open)
    write_json_hints = get_type_hints(AtomicFileWriter.write_json_atomic)
    get_file_info_hints = get_type_hints(AtomicFileWriter.get_file_info)

    assert open_hints["kwargs"] is object
    assert write_json_hints["data"] == Mapping[str, object]
    assert get_file_info_hints["return"] is FileInfoPayload


def test_atomic_file_writer_json_and_file_info_payload(tmp_path: Path) -> None:
    path = tmp_path / "payload.json"
    writer = AtomicFileWriter(backup=False)

    assert writer.write_json_atomic(
        str(path),
        {"status": "ok", "count": 2},
        backup=False,
    )

    assert json.loads(path.read_text(encoding="utf-8")) == {"status": "ok", "count": 2}
    info = writer.get_file_info(str(path))
    assert info["exists"] is True
    assert isinstance(info["size"], int)

    missing = writer.get_file_info(str(tmp_path / "missing.json"))
    assert missing == {"exists": False}
