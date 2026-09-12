"""
文件路径：tests/unit/tools/test_run_ai_trading_decision_exchange.py
文件名：test_run_ai_trading_decision_exchange.py
文件职责：验证 AI exchange 手工按日期构建请求时传递统一 A 账户路径。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import run_ai_trading_decision_exchange as cli


def test_publish_by_date_uses_research_a_account_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    observed: dict[str, object] = {}

    monkeypatch.setattr(cli, "initialize_services", lambda: None)

    def _build(**kwargs: object) -> dict[str, object]:
        observed.update(kwargs)
        return {"status": "ready"}

    monkeypatch.setattr(cli, "build_ai_trading_decision_request", _build)
    monkeypatch.setattr(
        cli,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published"},
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_ai_trading_decision_exchange.py",
            "--project-root",
            str(tmp_path),
            "publish-outbox",
            "--as-of-date",
            "2026-09-11",
        ],
    )

    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "published"
    assert observed["a_track_account_root"] == Path("ai_trading/runtime/accounts/A")
    assert observed["a_track_account_snapshot_path"] == (
        Path("ai_trading/runtime/accounts/A/account_snapshot_history/2026-09-11_account_snapshot.json")
    )
