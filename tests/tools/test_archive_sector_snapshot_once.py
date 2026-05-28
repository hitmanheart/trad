"""
文件路径：tests/tools/test_archive_sector_snapshot_once.py
文件名：test_archive_sector_snapshot_once.py
文件职责：验证板块快照归档工具复用正式下载主链，不私造第二套下载逻辑。
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterable
from typing import cast

import pytest


def test_archive_sector_snapshot_once_uses_web_service(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.diagnostics.archive_sector_snapshot_once")

    captured: dict[str, object] = {}

    class _FakeService:
        def download_initial_data(self, *, years: float, data_types: Iterable[object]) -> dict[str, object]:
            captured["years"] = years
            captured["data_types"] = data_types
            return {
                "status": "success",
                "global_results": {
                    "ths_index": {"status": "completed"},
                    "ths_member": {"status": "completed"},
                },
            }

    monkeypatch.setattr(module, "DataDownloadWebService", lambda: _FakeService())
    monkeypatch.setattr(sys, "argv", ["archive_sector_snapshot_once.py"])

    rc = module.main()

    assert rc == 0
    assert float(cast(float, captured["years"])) == 0.01
    values = [getattr(item, "value", str(item)) for item in cast(Iterable[object], captured["data_types"])]
    assert values == ["ths_index", "ths_member"]
