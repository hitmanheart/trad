"""
文件路径：tests/unit/zinfra/test_catalog_service_logging.py
文件名：test_catalog_service_logging.py
文件职责：覆盖 zinfra.persistence.catalog_service 中本轮 G004 日志位点，确保快照保存成功/失败时的可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pytest

from zinfra.persistence.catalog_service import CatalogEntry, CatalogService, CatalogSnapshot


def test_catalog_service_logs_snapshot_saved(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    caplog.set_level(logging.INFO)
    service = CatalogService(cache_dir=tmp_path)
    snapshot = CatalogSnapshot(
        [CatalogEntry(file_path="demo.csv", file_size=12, mtime=datetime(2026, 1, 1, 0, 0, 0))]
    )

    service._save_snapshot(snapshot)

    assert "快照已保存:" in caplog.text


def test_catalog_service_logs_snapshot_save_failure(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    caplog.set_level(logging.ERROR)
    service = CatalogService(cache_dir=tmp_path)
    snapshot = CatalogSnapshot()

    def _boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        _ = args, kwargs
        raise OSError("disk boom")

    monkeypatch.setattr("builtins.open", _boom)

    service._save_snapshot(snapshot)

    assert "保存快照失败: disk boom" in caplog.text
