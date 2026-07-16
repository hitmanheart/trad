"""
文件路径：tests/unit/test_trading_plan_cost_sensitivity.py
文件名：test_trading_plan_cost_sensitivity.py
文件职责：验证成本敏感性诊断的日线参与率口径与 offline_eval no-write 边界。
"""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Mapping
from pathlib import Path


def _load_module() -> object:
    path = Path("tools/diagnostics/trading_plan_cost_sensitivity.py")
    spec = importlib.util.spec_from_file_location("trading_plan_cost_sensitivity", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("diagnostic module spec missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cost_sensitivity_uses_lot_adjusted_participation_and_no_write_evaluator(tmp_path: Path) -> None:
    module = _load_module()
    plan_root = tmp_path / "reports" / "trader_plans"
    plan_dir = plan_root / "2026-01-02"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "trading_plan": {
                    "orders": [
                        {"symbol": "000001.SZ", "action": "buy", "quantity": 1000, "price": 10, "value": 10000}
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("cal_date,is_open\n20260102,1\n20260105,1\n", encoding="utf-8")
    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    (daily_root / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n"
        "2026-01-05,000001.SZ,10,10.5,9.5,10.2,2,100,1000\n",
        encoding="utf-8",
    )
    calls: list[Mapping[str, object]] = []

    def fake_evaluator(**kwargs: object) -> Mapping[str, object]:
        calls.append(kwargs)
        return {
            "window_end": "2026-01-02",
            "results": {
                "default__1": {
                    "trader_type": "default",
                    "horizon": 1,
                    "candidate": {
                        "raw_metrics_before_effective_25d_gate": {"success": True, "total_return": 0.01},
                        "execution_diagnostics": {"cost": {"turnover": 1000, "fees_total": 1, "slippage_cost_abs": 2}},
                    },
                }
            },
        }

    payload = module.build_cost_sensitivity_report(
        plan_root=plan_root,
        calendar_path=calendar,
        daily_root=daily_root,
        trader_types=["default"],
        horizons=[1],
        evaluator=fake_evaluator,
    )

    liquidity = payload["liquidity_facts"]
    assert liquidity["coverage"]["orders_with_t_plus_1_daily_bar"] == 1
    assert liquidity["participation_rate_bps"]["p50"] == 1000 / (100 * 100) * 10000
    assert len(calls) == 3
    assert all(call["write"] is False for call in calls)
    assert all(call["pandera_enabled"] is False for call in calls)
    assert all(call["trajectory_output_dir"] is None for call in calls)
