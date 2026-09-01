"""
文件路径：tests/unit/tools/test_tmp_storage_tools.py
文件名：test_tmp_storage_tools.py
文件职责：
- 验证 `/tmp` 读板工具能正确统计一级/二级目录占盘；
- 验证轻量清理工具默认 dry-run、不误删，且 apply 只清理白名单目录的旧子目录。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, cast

import pytest

import tools.cleanup_tmp_storage as cleanup_tool
import tools.show_tmp_storage_summary as show_tool


def test_show_tmp_storage_summary_collects_rows(tmp_path: Path) -> None:
    (tmp_path / "selector_quality_repair" / "batch_a").mkdir(parents=True)
    (tmp_path / "selector_quality_repair" / "batch_a" / "a.bin").write_bytes(b"x" * 10)
    (tmp_path / "sector_feature_provider_cache" / "default").mkdir(parents=True)
    (tmp_path / "sector_feature_provider_cache" / "default" / "b.bin").write_bytes(b"y" * 20)

    payload = show_tool._build_payload(tmp_path, max_depth=2)
    rows = cast(list[dict[str, Any]], payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    assert any(isinstance(row, dict) and str(row.get("path") or "").endswith("/selector_quality_repair") for row in rows)
    assert any(isinstance(row, dict) and str(row.get("path") or "").endswith("/sector_feature_provider_cache/default") for row in rows)


def test_cleanup_tmp_storage_dry_run_keeps_recent_and_does_not_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "selector_quality_repair"
    old_dir = root / "old_run"
    new_dir = root / "new_run"
    old_dir.mkdir(parents=True)
    new_dir.mkdir(parents=True)
    (old_dir / "a.bin").write_bytes(b"x" * 10)
    (new_dir / "b.bin").write_bytes(b"y" * 20)
    now = time.time()
    os.utime(old_dir / "a.bin", (now - 120, now - 120))
    os.utime(old_dir, (now - 120, now - 120))
    os.utime(new_dir / "b.bin", (now, now))
    os.utime(new_dir, (now, now))

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_tmp_storage.py",
            "--tmp-root",
            str(tmp_path),
            "--keep-last-per-dir",
            "1",
        ],
    )
    assert cleanup_tool.main() == 0
    assert old_dir.exists()
    assert new_dir.exists()


def test_cleanup_tmp_storage_apply_only_deletes_old_whitelist_dirs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "selector_quality_repair"
    old_dir = root / "old_run"
    new_dir = root / "new_run"
    old_dir.mkdir(parents=True)
    new_dir.mkdir(parents=True)
    (old_dir / "a.bin").write_bytes(b"x" * 10)
    (new_dir / "b.bin").write_bytes(b"y" * 20)
    now = time.time()
    os.utime(old_dir / "a.bin", (now - 120, now - 120))
    os.utime(old_dir, (now - 120, now - 120))
    os.utime(new_dir / "b.bin", (now, now))
    os.utime(new_dir, (now, now))
    other_root = tmp_path / "unknown_group"
    other_child = other_root / "should_stay"
    other_child.mkdir(parents=True)
    (other_child / "c.bin").write_bytes(b"z" * 10)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_tmp_storage.py",
            "--tmp-root",
            str(tmp_path),
            "--keep-last-per-dir",
            "1",
            "--apply",
        ],
    )
    assert cleanup_tool.main() == 0
    assert not old_dir.exists()
    assert new_dir.exists()
    assert other_child.exists()


def test_cleanup_tmp_storage_writes_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "sector_feature_provider_cache"
    child = root / "default"
    child.mkdir(parents=True)
    (child / "cache.pkl").write_bytes(b"data")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_tmp_storage.py",
            "--tmp-root",
            str(tmp_path),
        ],
    )
    assert cleanup_tool.main() == 0
    receipts = sorted(tmp_path.glob("cleanup_tmp_storage_*_dryrun.json"))
    assert receipts
    payload = json.loads(receipts[-1].read_text(encoding="utf-8"))
    assert str(payload.get("tmp_root") or "") == str(tmp_path.as_posix())


def test_cleanup_tmp_storage_direct_files_use_age_retention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "run_receipts"
    root.mkdir(parents=True)
    old_file = root / "old.json"
    new_file = root / "new.json"
    protected_file = root / "20260101__rl_training_batch__finish.json"
    old_file.write_text("old", encoding="utf-8")
    new_file.write_text("new", encoding="utf-8")
    protected_file.write_text("protected", encoding="utf-8")
    now = time.time()
    os.utime(old_file, (now - 3 * 86400, now - 3 * 86400))
    os.utime(new_file, (now, now))
    os.utime(protected_file, (now - 365 * 86400, now - 365 * 86400))

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_tmp_storage.py",
            "--tmp-root",
            str(tmp_path),
            "--allowed-dir",
            "run_receipts",
            "--allow-direct-files",
            "--file-retention-days",
            "1",
            "--apply",
        ],
    )
    assert cleanup_tool.main() == 0
    assert not old_file.exists()
    assert new_file.exists()
    assert protected_file.exists()
