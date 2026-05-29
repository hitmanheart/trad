"""
文件路径：tests/unit/zservices/accounting/test_trading_account_reset_service.py
文件名：test_trading_account_reset_service.py
文件职责：回归保护纸面账户完整重置服务，确保归档旧资产、清理当前账本并播种空仓账户的核心语义稳定。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_execute_trading_account_reset_archives_and_seeds_clean_account(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    old_account_dir = Path("runtime_data") / "accounting"
    old_account_dir.mkdir(parents=True, exist_ok=True)
    (old_account_dir / "account_events.jsonl").write_text('{"old": true}\n', encoding="utf-8")
    old_plan_dir = Path("reports") / "trader_plans" / "2026-04-16"
    old_plan_dir.mkdir(parents=True, exist_ok=True)
    (old_plan_dir / "trading_plan_default.json").write_text('{"old": true}\n', encoding="utf-8")

    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    result = execute_trading_account_reset(
        reset_at="2026-04-17",
        initial_capital=100000.0,
        reason="unit_test",
        request_id="req_unit",
    )

    assert result["status"] == "ok"
    assert result["reset_at"] == "2026-04-17"
    assert result["initial_capital"] == 100000.0
    assert result["archived_count"] >= 2
    assert not old_plan_dir.exists()
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()

    epoch = json.loads((Path("runtime_data") / "accounting" / "account_epoch.json").read_text(encoding="utf-8"))
    assert epoch["reset_at"] == "2026-04-17"
    assert epoch["initial_capital"] == 100000.0

    snapshot = json.loads(
        (Path("runtime_data") / "accounting" / "account_snapshot_last.json").read_text(encoding="utf-8")
    )
    assert snapshot["status"] == "ok"
    assert snapshot["as_of_date"] == "2026-04-17"
    assert snapshot["cash"] == 100000.0
    assert snapshot["positions"] == {}

    archive_root = Path(str(result["archive_root"]))
    assert (archive_root / "reset_archive_manifest.json").exists()
    assert (archive_root / "reports" / "trader_plans" / "2026-04-16" / "trading_plan_default.json").exists()
