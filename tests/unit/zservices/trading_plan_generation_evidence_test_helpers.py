"""
文件路径：tests/unit/zservices/trading_plan_generation_evidence_test_helpers.py
文件名：trading_plan_generation_evidence_test_helpers.py
文件职责：承接 trading_plan_generation_evidence 大型测试文件中的计划搭建与落盘脚手架，减少主测试文件重复输入组织代码。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _basic_trading_plan_config(m: Any, **overrides: Any) -> Any:
    kwargs = {
        "max_orders_per_trader": 3,
        "enable_offline_eval_weights": False,
        "candidate_ohlcv_lookback_days": 30,
        "enable_local_market_data_preflight": False,
    }
    kwargs.update(overrides)
    return m.TradingPlanGenerationConfig(**kwargs)


def _write_json_file(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_stock_selection_snapshot(
    path: Path,
    *,
    trader_type: str = "stable",
    symbols: list[str] | None = None,
) -> Path:
    return _write_json_file(
        path,
        {
            "stock_selection_by_trader": {
                str(trader_type): {
                    "selected_symbols": list(symbols or []),
                    "scores": [1.0 for _ in list(symbols or [])],
                }
            }
        },
    )


def _write_seat_ledger(
    path: Path,
    *,
    trader_type: str = "stable",
    symbol: str = "000001.SZ",
    shares_total: float = 100.0,
    sellable_shares: float | None = None,
    locked_shares_today: float = 0.0,
    avg_cost: float = 10.2,
    as_of_date: str = "2026-01-08",
) -> Path:
    sellable = shares_total if sellable_shares is None else sellable_shares
    return _write_json_file(
        path,
        {
            "schema_version": 1,
            "as_of_date": str(as_of_date),
            "status": "ok",
            "seats": {
                str(trader_type): {
                    "positions": {
                        str(symbol): {
                            "owner_trader": str(trader_type),
                            "shares_total": float(shares_total),
                            "sellable_shares": float(sellable),
                            "locked_shares_today": float(locked_shares_today),
                            "avg_cost": float(avg_cost),
                        }
                    }
                }
            },
        },
    )


def _single_seat_plan_inputs(
    *,
    snapshot_path: Path,
    trader_type: str = "stable",
    deployable_cash: float = 10000.0,
    approved_buying_power: float = 10000.0,
    committed_capital: float = 10000.0,
    reserved_cash: float = 0.0,
    symbol_count: int = 1,
    sellable_symbol_count: int = 1,
    locked_symbol_count: int = 0,
    as_of_date: str = "2026-01-08",
) -> dict[str, Any]:
    trader = str(trader_type)
    return {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": str(as_of_date),
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        trader: {
                            "owner_trader": trader,
                            "status": "active",
                            "deployable_cash": float(deployable_cash),
                            "reserved_cash": float(reserved_cash),
                            "committed_capital": float(committed_capital),
                            "approved_buying_power": float(approved_buying_power),
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {
                                "symbol_count": int(symbol_count),
                                "sellable_symbol_count": int(sellable_symbol_count),
                                "locked_symbol_count": int(locked_symbol_count),
                            },
                        }
                    },
                }
            },
        },
        trader: {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }


def _single_position_account_config(
    *,
    seat_ledger_path: Path,
    symbol: str = "000001.SZ",
    shares: float = 100.0,
    cost_price: float = 10.2,
    available_cash: float = 0.0,
) -> dict[str, Any]:
    return {
        "available_cash": float(available_cash),
        "positions": {str(symbol): {"shares": float(shares), "cost_price": float(cost_price)}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }


def _generate_single_trader_plan(
    m: Any,
    *,
    tmp_path: Path,
    trader_type: str,
    snapshot_path: Path,
    account_config: dict[str, Any] | None,
    plan_inputs: dict[str, Any],
    as_of_date: str = "2026-01-08",
    out_dir_name: str = "plans",
) -> dict[str, Any]:
    _ = snapshot_path
    out_dir = tmp_path / out_dir_name
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date=str(as_of_date),
        trader_types=[str(trader_type)],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=_basic_trading_plan_config(m),
        prefer_governed_output=False,
    )
    return json.loads((out_dir / f"trading_plan_{trader_type}.json").read_text(encoding="utf-8"))


def _single_symbol_holding_plan_setup(
    tmp_path: Path,
    *,
    trader_type: str,
    symbol: str = "000001.SZ",
    snapshot_name: str,
    selected_symbols: list[str] | None,
    shares_total: float = 600.0,
    avg_cost: float = 10.2,
    cost_price: float = 10.2,
    deployable_cash: float = 0.0,
    approved_buying_power: float = 0.0,
    committed_capital: float = 100000.0,
    reserved_cash: float = 0.0,
    account_shares: float | None = None,
    available_cash: float = 0.0,
    as_of_date: str = "2026-01-23",
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    snapshot_path = tmp_path / snapshot_name
    _write_stock_selection_snapshot(
        snapshot_path,
        trader_type=trader_type,
        symbols=list(selected_symbols or []),
    )
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(
        seat_ledger_path,
        trader_type=trader_type,
        symbol=symbol,
        shares_total=shares_total,
        avg_cost=avg_cost,
        as_of_date=as_of_date,
    )
    plan_inputs = _single_seat_plan_inputs(
        snapshot_path=snapshot_path,
        trader_type=trader_type,
        deployable_cash=deployable_cash,
        approved_buying_power=approved_buying_power,
        committed_capital=committed_capital,
        reserved_cash=reserved_cash,
        as_of_date=as_of_date,
    )
    account_config = _single_position_account_config(
        seat_ledger_path=seat_ledger_path,
        symbol=symbol,
        shares=shares_total if account_shares is None else account_shares,
        cost_price=cost_price,
        available_cash=available_cash,
    )
    return snapshot_path, plan_inputs, account_config
