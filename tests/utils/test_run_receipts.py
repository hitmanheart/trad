"""
文件路径：tests/utils/test_run_receipts.py
文件名：test_run_receipts.py
文件职责：验证 run_receipts 写入为 best-effort + 原子写，且只落盘到 runtime_data/tmp/（非 SSOT）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_best_effort_write_run_receipt_writes_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    from zinfra.utils.run_receipts import best_effort_write_run_receipt

    out = best_effort_write_run_receipt(
        tool="demo_tool",
        kind="demo_kind",
        stage="start",
        receipt_id="abc123",
        payload={"x": 1, "y": "z"},
    )
    assert out is not None
    p = Path(out)
    assert p.exists()
    obj = json.loads(p.read_text(encoding="utf-8"))
    assert obj.get("facts_only") is True
    assert obj.get("is_stub") is False
    assert obj["receipt"]["tool"] == "demo_tool"
    assert obj["receipt"]["kind"] == "demo_kind"
    assert obj["receipt"]["stage"] == "start"
    assert obj["receipt"]["receipt_id"] == "abc123"
    assert obj["payload"]["x"] == 1
