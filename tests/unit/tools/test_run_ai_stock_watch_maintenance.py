"""
文件路径：tests/unit/tools/test_run_ai_stock_watch_maintenance.py
文件名：test_run_ai_stock_watch_maintenance.py
文件职责：验证统一 maintenance 可调用的关注池日批处理 CLI。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import run_ai_stock_watch_maintenance as cli


def test_maintenance_cli_loads_explicit_additions_and_prints_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    additions_path = tmp_path / "additions.json"
    additions_path.write_text(
        json.dumps([{"symbol": "600036.SH", "source": "manual"}]),
        encoding="utf-8",
    )
    observed: dict[str, object] = {}

    def _run(**kwargs: object) -> dict[str, object]:
        observed.update(kwargs)
        return {
            "schema_version": "ai_stock_watch_maintenance_receipt_v1",
            "status": "completed",
            "research_only": True,
            "automatic_buy": False,
        }

    monkeypatch.setattr(cli, "run_ai_stock_watch_maintenance", _run)

    result = cli.run(
        [
            "--project-root",
            str(tmp_path),
            "--as-of-date",
            "2026-08-27",
            "--additions-json",
            str(additions_path),
        ]
    )

    assert result == 0
    assert observed["additions"] == [{"symbol": "600036.SH", "source": "manual"}]
    assert json.loads(capsys.readouterr().out)["automatic_buy"] is False


def test_maintenance_cli_without_date_uses_latest_common_complete_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    observed: dict[str, object] = {}

    def _run_latest(**kwargs: object) -> dict[str, object]:
        observed.update(kwargs)
        return {
            "schema_version": "ai_stock_watch_maintenance_receipt_v1",
            "status": "idle",
            "research_only": True,
            "automatic_buy": False,
            "as_of_date": None,
            "reason": "no_common_complete_trading_day",
        }

    monkeypatch.setattr(cli, "run_latest_ai_stock_watch_maintenance", _run_latest)

    assert cli.run(["--project-root", str(tmp_path)]) == 0
    assert observed["project_root"] == str(tmp_path)
    assert json.loads(capsys.readouterr().out)["status"] == "idle"
