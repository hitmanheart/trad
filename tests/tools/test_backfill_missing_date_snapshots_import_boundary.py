"""
文件路径：tests/tools/test_backfill_missing_date_snapshots_import_boundary.py
文件名：test_backfill_missing_date_snapshots_import_boundary.py
文件职责：保护缺口补齐 diagnostics 工具的 local import 治理边界，避免轻量 share 类型导入回流到函数内。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools.diagnostics import backfill_missing_date_snapshots as backfill


def test_backfill_missing_date_snapshots_share_types_import_stays_top_level() -> None:
    path = Path("tools/diagnostics/backfill_missing_date_snapshots.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != "share.types":
            continue

        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(node.lineno)
                break
            parent = parents.get(parent)

    assert violations == []


def test_backfill_write_rejects_research_iofast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")

    with pytest.raises(RuntimeError, match="backfill_write_requires_scheduler_lane"):
        backfill._ensure_writable_download_lane()


def test_backfill_write_allows_scheduler_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "scheduler")

    backfill._ensure_writable_download_lane()
