"""
文件路径：tests/unit/trading_plan_briefing_test_helpers.py
文件名：trading_plan_briefing_test_helpers.py
文件职责：承接 trading_plan_briefing_service 测试共用的 JSON 写入与 T 轨调整样板构造函数，降低主测试文件顶部样板密度。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_distribution_adjustment_calendar(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "trading_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cal_date,is_open\n20260529,1\n20260530,1\n", encoding="utf-8")


def write_distribution_adjustment_dragon_tiger(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / "20260529_dragon_tiger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        (
            "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,"
            "net_amount,net_rate,amount_rate,float_values,reason\n"
            "2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n"
        ),
        encoding="utf-8",
    )


def write_distribution_adjustment_fact(runtime_root: Path) -> None:
    write_json(
        runtime_root / "distribution_risk_fact_last.json",
        {
            "status": "ready",
            "fact_map": {
                "688347.SH": {
                    "schema_version": "distribution_risk_fact_v1",
                    "as_of_date": "2026-05-29",
                    "ts_code": "688347.SH",
                    "risk_score": 78.0,
                    "risk_level": "high",
                    "confidence_score": 0.8,
                    "confidence_level": "high",
                    "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                    "usage_boundary": "research_only",
                },
                "002407.SZ": {
                    "schema_version": "distribution_risk_fact_v1",
                    "as_of_date": "2026-05-29",
                    "ts_code": "002407.SZ",
                    "risk_score": 92.0,
                    "risk_level": "critical",
                    "confidence_score": 0.9,
                    "confidence_level": "high",
                    "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                    "usage_boundary": "research_only",
                },
            },
        },
    )

def write_distribution_adjustment_default_plan(plan_dir: Path) -> None:
    # Intentionally keep the pre-adjustment default alias here: this fixture
    # seeds the formal_active adjustment path from its historical compat state.
    write_json(
        plan_dir / "trading_plan_default.json",
        {
            "plan_metadata": {
                "as_of_date": "2026-05-30",
                "trader_type": "default",
                "generated_at": "2026-05-29T17:30:00+08:00",
                "generator_id": "demo:baseline",
                "plan_type": "official",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "002407.SZ",
                        "action": "buy",
                        "action_type": "buy",
                        "quantity": 100,
                        "price": 20.0,
                        "value": 2000.0,
                    },
                    {
                        "symbol": "300001.SZ",
                        "action": "buy",
                        "action_type": "buy",
                        "quantity": 100,
                        "price": 10.0,
                        "value": 1000.0,
                    },
                ],
                "status": "success",
                "total_value": 3000.0,
            },
            "signals": [
                {
                    "symbol": "688347.SH",
                    "target_position": 0.5,
                    "current_position": 0.5,
                    "delta_target_position": 0.0,
                    "has_position": True,
                    "current_symbol_position": {"shares_total": 100.0, "has_position": True},
                },
                {
                    "symbol": "002407.SZ",
                    "target_position": 0.3,
                    "current_position": 0.0,
                    "delta_target_position": 0.3,
                    "has_position": False,
                },
                {
                    "symbol": "300001.SZ",
                    "target_position": 0.2,
                    "current_position": 0.0,
                    "delta_target_position": 0.2,
                    "has_position": False,
                },
            ],
            "diagnostics": {},
        },
    )
