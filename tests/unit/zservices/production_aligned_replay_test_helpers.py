"""
文件路径：tests/unit/zservices/production_aligned_replay_test_helpers.py
文件名：production_aligned_replay_test_helpers.py
文件职责：承接 production_aligned_replay_service 测试共用的计划产物与账户快照构造辅助函数，减少超长测试文件重复样板。
"""

from __future__ import annotations

import json
from pathlib import Path


def write_plan_file(plan_root: Path, day: str, trader_type: str) -> None:
    day_dir = plan_root / day
    day_dir.mkdir(parents=True, exist_ok=True)
    # production_aligned_replay 使用隔离 replay 根；team default 在这里仍是有效样本，不代表 official current formal。
    name = "trading_plan_default.json" if trader_type == "default" else f"trading_plan_{trader_type}.json"
    (day_dir / name).write_text(
        json.dumps(
            {"trading_plan": {"status": "ok"}, "signals": [{"symbol": "000001.SZ", "target_position": 0.1}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def write_valid_account_snapshots(runtime_dir: Path, days: list[str]) -> None:
    hist_dir = runtime_dir / "accounting" / "account_snapshot_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    for day in days:
        (hist_dir / f"{day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 100000.0,
                    "current_portfolio_value": 100000.0,
                    "peak_portfolio_value": 100000.0,
                    "day_start_portfolio_value": 100000.0,
                    "intraday_peak_portfolio_value": 100000.0,
                    "positions": {},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
