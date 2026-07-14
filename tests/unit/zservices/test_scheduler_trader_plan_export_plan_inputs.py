"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_plan_inputs.py
文件名：test_scheduler_trader_plan_export_plan_inputs.py
文件职责：
- 回归保护：TRADER_PLAN_EXPORT 在导出 trader 计划前，必须先准备 current formal team plan；
- 确保 trader 计划会复用 team plan 的统一 seat_state_snapshot，避免预算护栏失效。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class _LoggerStub:
    def info(self, msg: str, *args: object, **kwargs: object) -> None:
        return None

    def warning(self, msg: str, *args: object, **kwargs: object) -> None:
        return None

    def error(self, msg: str, *args: object, **kwargs: object) -> None:
        return None


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def test_collect_plan_files_injects_default_plan_inputs_for_trader(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_trader_plan_export as m

    calls: list[dict[str, object]] = []

    def _fake_generate_trading_plan_for_date(
        *,
        as_of_date: str,
        trader_types: list[str] | None,
        account_config: object | None,
        output_dir: str,
        plan_inputs: Mapping[str, object] | None,
        prefer_governed_output: bool,
        market_env_judge: object | None = None,
    ) -> None:
        _ = (account_config, output_dir, prefer_governed_output)
        resolved_plan_inputs = plan_inputs or {}
        calls.append(
            {
                "as_of_date": as_of_date,
                "trader_types": list(trader_types) if isinstance(trader_types, list) else None,
                "plan_inputs": json.loads(json.dumps(resolved_plan_inputs, ensure_ascii=False)),
                "market_env_judge": market_env_judge,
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
            (tmp_path / "trading_plan_final.json").write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
        else:
            trader_type = str(trader_types[0])
            (tmp_path / f"trading_plan_{trader_type}.json").write_text(
                json.dumps({"plan_inputs": resolved_plan_inputs}, ensure_ascii=False),
                encoding="utf-8",
            )

    market_env_judge = object()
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
        market_env_judge=market_env_judge,
        trace_id="trace-test",
        logger=_LoggerStub(),
    )

    assert calls[0]["trader_types"] is None
    assert calls[1]["trader_types"] == ["trend"]
    assert calls[0]["market_env_judge"] is market_env_judge
    assert calls[1]["market_env_judge"] is market_env_judge
    trend_plan_inputs = _as_dict(calls[1].get("plan_inputs"))
    default_payload = _as_dict(trend_plan_inputs.get("default"))
    portfolio_context = _as_dict(default_payload.get("portfolio_context"))
    snapshot = _as_dict(portfolio_context.get("seat_state_snapshot"))
    assert snapshot.get("as_of_date") == "2026-01-30"
    seats = _as_dict(snapshot.get("seats"))
    trend_seat = _as_dict(seats.get("trend"))
    assert float(trend_seat.get("approved_buying_power") or 0.0) == 12000.0
    assert str(tmp_path / "trading_plan_final.json") in plan_files
    assert str(tmp_path / "trading_plan_trend.json") in plan_files


def test_load_default_plan_inputs_payload_ignores_retired_default_alias_when_final_missing(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_trader_plan_export as m

    payload = {
        "plan_inputs": {
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "as_of_date": "2026-01-30",
                        "seats": {"stable": {"approved_buying_power": 8000.0}},
                    }
                }
            }
        }
    }
    (tmp_path / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )

    out = m._load_default_plan_inputs_payload(str(tmp_path))

    assert out is None
