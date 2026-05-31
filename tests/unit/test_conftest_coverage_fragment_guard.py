"""
文件路径：tests/unit/test_conftest_coverage_fragment_guard.py
文件名：test_conftest_coverage_fragment_guard.py
文件职责：验证测试入口会清理损坏的 coverage 临时分片与主账文件，避免 pytest-cov 收尾阶段被坏 sqlite 污染。
"""

from __future__ import annotations

import importlib.util
import os
import sqlite3
import types
from pathlib import Path

import pytest


def _load_repo_conftest_module(repo_root: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("repo_tests_conftest", repo_root / "tests" / "conftest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_min_valid_coverage_sqlite(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE coverage_schema (version integer)")
        conn.execute("INSERT INTO coverage_schema(version) VALUES (7)")
        conn.execute("CREATE TABLE file (id integer primary key, path text)")
        conn.execute("CREATE TABLE tracer (file_id integer primary key, tracer text)")
        conn.commit()


def test_cleanup_invalid_coverage_fragments_removes_zero_byte_and_invalid_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
    _create_min_valid_coverage_sqlite(valid_sqlite)

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    module._cleanup_invalid_coverage_fragments()

    assert not zero_file.exists()
    assert not broken_sqlite.exists()
    assert valid_sqlite.exists()


def test_cleanup_invalid_coverage_fragments_removes_fragment_missing_tracer_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    missing_tracer = coverage_dir / ".coverage.pytest.host.pid10001.badtracer"
    with sqlite3.connect(missing_tracer) as conn:
        conn.execute("CREATE TABLE coverage_schema (version integer)")
        conn.execute("INSERT INTO coverage_schema(version) VALUES (7)")
        conn.execute("CREATE TABLE file (id integer primary key, path text)")
        conn.commit()

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(module, "_is_process_alive", lambda pid: False)
    module._cleanup_invalid_coverage_fragments()

    assert not missing_tracer.exists()


def test_cleanup_invalid_coverage_fragments_quarantines_invalid_main_coverage_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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


def test_cleanup_invalid_coverage_fragments_preserves_live_process_fragment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    live_fragment = coverage_dir / ".coverage.demo.pid43210.abcd"
    live_fragment.write_text("still initializing", encoding="utf-8")

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(module, "_is_process_alive", lambda pid: pid == 43210)
    module._cleanup_invalid_coverage_fragments()

    assert live_fragment.exists()


def test_cleanup_invalid_coverage_fragments_deletes_dead_process_fragment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    dead_fragment = coverage_dir / ".coverage.demo.pid54321.abcd"
    dead_fragment.write_text("broken after crash", encoding="utf-8")

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(module, "_is_process_alive", lambda pid: False)
    module._cleanup_invalid_coverage_fragments()

    assert not dead_fragment.exists()


def test_cleanup_invalid_coverage_fragments_prunes_old_pytest_isolated_fragments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    module = _load_repo_conftest_module(repo_root)

    fake_root = tmp_path / "repo"
    coverage_dir = fake_root / "reports" / "coverage"
    coverage_dir.mkdir(parents=True, exist_ok=True)

    files = []
    for idx in range(5):
        path = coverage_dir / f".coverage.pytest.host.pid{1000 + idx}.abc{idx}"
        _create_min_valid_coverage_sqlite(path)
        os.utime(path, (1000 + idx, 1000 + idx))
        files.append(path)

    monkeypatch.setattr(module, "PROJECT_ROOT", fake_root)
    monkeypatch.setattr(module, "_PYTEST_COVERAGE_FRAGMENT_KEEP", 2)
    monkeypatch.setattr(module, "_is_process_alive", lambda pid: False)
    module._cleanup_invalid_coverage_fragments()

    remaining = sorted(path.name for path in coverage_dir.glob(".coverage.pytest.*"))
    assert remaining == [files[3].name, files[4].name]
