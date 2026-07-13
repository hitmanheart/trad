"""
文件路径：tests/fixtures/coverage_cleanup.py
文件名：coverage_cleanup.py
文件职责：封装 pytest 启动前 coverage 文件清理逻辑，避免 tests/conftest.py 承担过重工具实现。
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from share.utils.utc_time import utc_now

_PYTEST_COVERAGE_FRAGMENT_KEEP = 80


def _is_valid_coverage_sqlite(path: Path, *, require_schema: bool) -> bool:
    try:
        with sqlite3.connect(path) as conn:
            if require_schema:
                row = conn.execute("SELECT version FROM coverage_schema LIMIT 1").fetchone()
                if row is None:
                    return False
                required_tables = {"coverage_schema", "file", "tracer"}
            else:
                required_tables = {"coverage_schema", "file", "tracer"}

            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            present_tables = {str(name) for (name,) in rows}
            return required_tables.issubset(present_tables)
    except (OSError, sqlite3.Error):
        return False


def _quarantine_invalid_main_coverage_file(coverage_dir: Path) -> str | None:
    main_file = coverage_dir / ".coverage"
    if not main_file.exists() or not main_file.is_file():
        return None
    if _is_valid_coverage_sqlite(main_file, require_schema=True):
        return None
    stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
    quarantined = coverage_dir / f".coverage.corrupt.{stamp}"
    try:
        if quarantined.exists():
            quarantined.unlink(missing_ok=True)
        main_file.replace(quarantined)
        return str(quarantined)
    except OSError:
        try:
            main_file.unlink(missing_ok=True)
        except OSError:
            return None
        return "deleted_invalid_main_coverage"


def _extract_coverage_fragment_pid(path: Path) -> int | None:
    match = re.search(r"\.pid(\d+)\.", path.name)
    if match is None:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _is_process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _should_preserve_live_coverage_fragment(path: Path) -> bool:
    """避免并发 pytest 互删仍在写入中的 coverage 分片。"""
    pid = _extract_coverage_fragment_pid(path)
    return pid is not None and _is_process_alive(pid)


def _prune_old_pytest_coverage_fragments(
    coverage_dir: Path,
    *,
    keep: int = _PYTEST_COVERAGE_FRAGMENT_KEEP,
) -> None:
    """限制本地并发 pytest 自动分流 coverage 文件数量。"""
    if keep <= 0:
        return
    candidates: list[Path] = []
    for path in coverage_dir.glob(".coverage.pytest.*"):
        try:
            if not path.is_file() or _should_preserve_live_coverage_fragment(path):
                continue
            candidates.append(path)
        except OSError:
            continue
    candidates.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0.0, reverse=True)
    for path in candidates[keep:]:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def cleanup_invalid_coverage_fragments(project_root: Path) -> None:
    """清理损坏的 coverage 总账/临时分片，避免 pytest-cov 被坏 sqlite 卡死。"""
    coverage_dir = project_root / "reports" / "coverage"
    _quarantine_invalid_main_coverage_file(coverage_dir)
    for path in coverage_dir.glob(".coverage.*"):
        try:
            if not path.is_file():
                continue
            if path.name.startswith(".coverage.corrupt."):
                continue
            if _should_preserve_live_coverage_fragment(path):
                continue
            if path.stat().st_size == 0:
                path.unlink(missing_ok=True)
                continue
            if not _is_valid_coverage_sqlite(path, require_schema=False):
                path.unlink(missing_ok=True)
        except OSError:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    _prune_old_pytest_coverage_fragments(
        coverage_dir,
        keep=_PYTEST_COVERAGE_FRAGMENT_KEEP,
    )
