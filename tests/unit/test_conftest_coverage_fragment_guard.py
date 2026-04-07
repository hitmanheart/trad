"""
文件路径：tests/unit/test_conftest_coverage_fragment_guard.py
文件名：test_conftest_coverage_fragment_guard.py
文件职责：验证测试入口会清理损坏的 coverage 临时分片与主账文件，避免 pytest-cov 收尾阶段被坏 sqlite 污染。
"""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path


def _load_repo_conftest_module(repo_root: Path):
    spec = importlib.util.spec_from_file_location("repo_tests_conftest", repo_root / "tests" / "conftest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cleanup_invalid_coverage_fragments_removes_zero_byte_and_invalid_sqlite(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    zero_file = coverage_dir / ".coverage.demo-zero"
    zero_file.write_bytes(b"")

    broken_sqlite = coverage_dir / ".coverage.demo-broken"
    broken_sqlite.write_text("not a sqlite db", encoding="utf-8")

    valid_sqlite = coverage_dir / ".coverage.demo-valid"
    with sqlite3.connect(valid_sqlite) as conn:
        conn.execute("CREATE TABLE file (id integer primary key, path text)")
        conn.commit()

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    module._cleanup_invalid_coverage_fragments()

    assert not zero_file.exists()
    assert not broken_sqlite.exists()
    assert valid_sqlite.exists()


def test_cleanup_invalid_coverage_fragments_quarantines_invalid_main_coverage_file(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    main_file = coverage_dir / ".coverage"
    main_file.write_text("broken main coverage sqlite", encoding="utf-8")

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    module._cleanup_invalid_coverage_fragments()

    quarantined = list(coverage_dir.glob(".coverage.corrupt.*"))
    assert not main_file.exists()
    assert len(quarantined) == 1
