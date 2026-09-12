"""
文件路径：tests/unit/tools/test_run_ai_trading_decision_shadow_cli.py
文件名：test_run_ai_trading_decision_shadow_cli.py
文件职责：保护 AI shadow CLI 的 stdout JSON 协议与诊断输出边界。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from tools import run_ai_trading_decision_shadow as cli


def test_main_keeps_stdout_machine_readable(
    monkeypatch,
    capsys,
    tmp_path: Path,
) -> None:
    def _initialize() -> None:
        print("bootstrap diagnostic")

    monkeypatch.setattr(cli, "initialize_services", _initialize)
    monkeypatch.setattr(
        cli,
        "ensure_current_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "idle", "write_performed": False},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_ai_trading_decision_shadow.py",
            "--project-root",
            str(tmp_path),
            "ensure-current-outbox",
            "--execution-date",
            "2026-09-12",
        ],
    )

    assert cli.main() == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"status": "idle", "write_performed": False}
    assert captured.err.strip() == "bootstrap diagnostic"
