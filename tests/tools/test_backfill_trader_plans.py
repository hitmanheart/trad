# 文件路径：tests/tools/test_backfill_trader_plans.py
# 文件名：test_backfill_trader_plans.py
# 文件职责：验证 backfill_trader_plans CLI 不再默认回落到账户快照根，并正确透传显式参数。

from __future__ import annotations

import importlib
from pathlib import Path

from zservices.trading.trading_plan_backfill_service import BackfillResult


def test_backfill_trader_plans_omits_account_snapshot_root_by_default(
    monkeypatch,
    tmp_path: Path,
) -> None:
    mod = importlib.import_module("tools.backfill_trader_plans")
    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)

    def _fake_run_replay_tool(**kwargs: object) -> BackfillResult:
        captured.update(kwargs)
        return BackfillResult(
            total_days=1,
            considered_days=1,
            days_with_missing_snapshot=0,
            missing_files_total=0,
            missing_files_by_trader={},
            files_written=0,
            errors=0,
        )

    monkeypatch.setattr(mod, "run_replay_tool", _fake_run_replay_tool)
    monkeypatch.setattr(
        "sys.argv",
        [
            "backfill_trader_plans.py",
            "--plan-root",
            "reports/trader_plans",
            "--snapshot-root",
            "runtime_data/stock_selection_history",
        ],
    )

    mod.main()

    assert captured["tool_kind"] == "trading_plan_backfill"
    assert captured["account_snapshot_root"] is None
