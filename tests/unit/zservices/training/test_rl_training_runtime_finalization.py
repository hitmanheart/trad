"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_finalization.py
文件名：test_rl_training_runtime_finalization.py
文件职责：验证 RL manifest 收尾写入的基础落盘语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from zservices.training import rl_training_runtime_finalization


def test_write_training_run_manifest_replaces_payload(tmp_path: Path) -> None:
    manifest_path = tmp_path / "run" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text('{"status":"completed","version":1}\n', encoding="utf-8")

    rl_training_runtime_finalization._write_training_run_manifest(
        manifest=SimpleNamespace(status="completed", version=2),
        manifest_path=manifest_path,
    )

    assert json.loads(manifest_path.read_text(encoding="utf-8")) == {
        "status": "completed",
        "version": 2,
    }
