# 文件路径：tests/tools/test_backfill_trader_plans.py
# 文件名：test_backfill_trader_plans.py
# 文件职责：验证 backfill_trader_plans CLI 不再默认回落到账户快照根，并正确透传显式参数。

from __future__ import annotations

import importlib


def test_backfill_trader_plans_omits_account_snapshot_root_by_default(monkeypatch) -> None:
    mod = importlib.import_module("tools.backfill_trader_plans")
    captured: dict[str, object] = {}

    def _fake_run_replay_tool(**kwargs):
        captured.update(kwargs)
        return type(
            "Result",
            (),
            {
                "considered_days": 1,
                "days_with_missing_snapshot": 0,
                "missing_files_total": 0,
                "missing_files_by_trader": {},
                "files_written": 0,
                "errors": 0,
            },
        )()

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
