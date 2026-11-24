"""
文件路径：tests/tools/test_backfill_missing_date_snapshots_import_boundary.py
文件名：test_backfill_missing_date_snapshots_import_boundary.py
文件职责：验证按日快照缺口盘点的只读边界和轻量依赖。
"""

from __future__ import annotations

import ast
import json
import sys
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


def test_legacy_write_invocation_exits_before_reading_or_creating_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["backfill_missing_date_snapshots"])
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "unconfigured"))

    with pytest.raises(SystemExit) as exc:
        backfill.main()

    assert exc.value.code == 2
    assert "scheduler data_download" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_dry_run_checks_exact_fund_snapshot_days(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        sys, "argv",
        ["backfill_missing_date_snapshots", "--dry-run", "--start-day", "20261119", "--end-day", "20261122"]
    )
    unified_dir = tmp_path / "unified"
    fund_dir = unified_dir / "raw" / "fund" / "flow"
    fund_dir.mkdir(parents=True)
    calendar_path = unified_dir / "trading_calendar.csv"
    calendar_path.write_text(
        "cal_date,is_open\n20261118,1\n20261119,1\n20261120,1\n20261121,0\n20261122,0\n",
        encoding="utf-8",
    )
    (fund_dir / "fund_flow_20261119.csv").write_text("present\n", encoding="utf-8")
    (fund_dir / "fund_flow_20261120.csv").touch()
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.csv")}

    assert backfill.main() == 0

    report = json.loads(capsys.readouterr().out)
    assert report["data_type"] == "fund_data"
    assert (report["open_days"], report["present"], report["missing"]) == (2, 1, 1)
    assert report["missing_sample"] == ["20261120"]
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.csv")} == before
