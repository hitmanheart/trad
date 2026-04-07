"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py
文件名：test_scheduler_trader_plan_export_plan_inputs.py
文件职责：
- 回归保护：TRADER_PLAN_EXPORT 在导出 trader 计划前，必须先准备 default 计划；
- 确保 trader 计划会复用 default 的统一 seat_state_snapshot，避免预算护栏失效。
"""

from __future__ import annotations

import json


class _LoggerStub:
    def info(self, *args, **kwargs) -> None:
        return None


def test_collect_plan_files_injects_default_plan_inputs_for_trader(tmp_path) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_trader_plan_export as m

    calls: list[dict[str, object]] = []

    def _fake_generate_trading_plan_for_date(
        *,
        as_of_date,
        trader_types,
        account_config,
        output_dir,
        plan_inputs,
        prefer_governed_output,
    ) -> None:
        calls.append(
            {
                "as_of_date": as_of_date,
                "trader_types": list(trader_types) if isinstance(trader_types, list) else None,
                "plan_inputs": json.loads(json.dumps(plan_inputs, ensure_ascii=False)),
            }
        )
        if trader_types is None:
            payload = {
                "plan_inputs": {
                    "default": {
                        "portfolio_context": {
                            "seat_state_snapshot": {
                                "as_of_date": as_of_date,
                                "seats": {"trend": {"approved_buying_power": 12000.0}},
                            }
                        }
                    }
                }
            }
            (tmp_path / "trading_plan_default.json").write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
        else:
            trader_type = str(trader_types[0])
            (tmp_path / f"trading_plan_{trader_type}.json").write_text(
                json.dumps({"plan_inputs": plan_inputs}, ensure_ascii=False),
                encoding="utf-8",
            )

    plan_files = m._collect_plan_files(
        plan_dir=str(tmp_path),
        mode="force_regenerate",
        trader_types=["trend"],
        as_of_date="2026-01-30",
        selected_symbols=["300164.SZ"],
        selected_symbols_by_trader={"trend": ["300164.SZ"]},
        excluded_symbols=None,
        stock_selection_snapshot_paths={"runtime_history": "runtime_data/stock_selection_history/2026-01-30_stock_selection_by_trader.json"},
        governance_by_trader=None,
        account_config={"source": "test"},
        prefer_governed_output=False,
        generate_trading_plan_for_date=_fake_generate_trading_plan_for_date,
        trace_id="trace-test",
        logger=_LoggerStub(),
    )

    assert calls[0]["trader_types"] is None
    assert calls[1]["trader_types"] == ["trend"]
    trend_plan_inputs = calls[1]["plan_inputs"] if isinstance(calls[1]["plan_inputs"], dict) else {}
    default_payload = trend_plan_inputs.get("default") if isinstance(trend_plan_inputs.get("default"), dict) else {}
    portfolio_context = (
        default_payload.get("portfolio_context")
        if isinstance(default_payload.get("portfolio_context"), dict)
        else {}
    )
    snapshot = (
        portfolio_context.get("seat_state_snapshot")
        if isinstance(portfolio_context.get("seat_state_snapshot"), dict)
        else {}
    )
    assert snapshot.get("as_of_date") == "2026-01-30"
    assert float((((snapshot.get("seats") or {}).get("trend") or {}).get("approved_buying_power")) or 0.0) == 12000.0
    assert str(tmp_path / "trading_plan_default.json") in plan_files
    assert str(tmp_path / "trading_plan_trend.json") in plan_files
