"""
文件路径：tests/unit/tools/test_show_ai_stock_watch.py
文件名：test_show_ai_stock_watch.py
文件职责：验证关注股 CLI 的隔离输出与冲突保护。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import show_ai_stock_watch as cli


def _ready_report() -> dict[str, object]:
    return {
        "schema_version": "ai_stock_watch_report_v1",
        "status": "ready",
        "research_only": True,
        "automatic_buy": False,
        "items": [],
    }


def test_cli_writes_only_idempotent_research_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "build_ai_stock_watch_report", lambda **_kwargs: _ready_report())
    output = tmp_path / "ai_trading" / "test" / "stock-watch" / "sample.json"
    args = [
        "--project-root",
        str(tmp_path),
        "--as-of-date",
        "2026-08-27",
        "--symbol",
        "600036.SH",
        "--output",
        str(output),
    ]

    assert cli.run(args) == 0
    first = output.read_text(encoding="utf-8")
    assert json.loads(first)["automatic_buy"] is False
    assert json.loads(capsys.readouterr().out) == json.loads(first)
    assert cli.run(args) == 0
    assert output.read_text(encoding="utf-8") == first


def test_cli_rejects_outside_path_and_conflicting_existing_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "build_ai_stock_watch_report", lambda **_kwargs: _ready_report())
    common = [
        "--project-root",
        str(tmp_path),
        "--as-of-date",
        "2026-08-27",
        "--symbol",
        "600036.SH",
    ]
    with pytest.raises(ValueError, match="output_path_not_allowed"):
        cli.run([*common, "--output", str(tmp_path / "runtime_data" / "forbidden.json")])

    output = tmp_path / "ai_trading" / "runtime" / "watchlist" / "adhoc" / "sample.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="output_conflict"):
        cli.run([*common, "--output", str(output)])

    with pytest.raises(ValueError, match="output_path_not_allowed"):
        cli.run(
            [
                *common,
                "--output",
                str(tmp_path / "ai_trading" / "runtime" / "watchlist" / "watchlist.json"),
            ]
        )


def test_cli_rejects_empty_symbol_input(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="symbols_required"):
        cli.run(["--project-root", str(tmp_path), "--as-of-date", "2026-08-27"])
