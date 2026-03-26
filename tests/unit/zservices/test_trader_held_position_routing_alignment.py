"""
文件路径：tests/unit/zservices/test_trader_held_position_routing_alignment.py
文件名：test_trader_held_position_routing_alignment.py
文件职责：保护 stable / trend / opportunistic / explorer 4 个 trader，在 trader snapshot 主链里继续统一保留 shared reduce 语义与核心归属字段；各自的专项买入、held_add、exit 细节仍由对应专项测试补充保护。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import pytest


TraderFactory = Callable[[], Any]


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_rows(close_values: list[float], *, open_offset: float = 0.01, high_offset: float = 0.03, low_offset: float = 0.03) -> pd.DataFrame:
    rows = []
    for idx, price in enumerate(close_values):
        rows.append(
            {
                "trade_date": f"2026-01-{idx + 1:02d}",
                "symbol": "000001.SZ",
                "open": price + open_offset,
                "high": price + high_offset,
                "low": price - low_offset,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def _stable_case() -> tuple[TraderFactory, pd.DataFrame, dict, str, list[str], list[float]]:
    from strategies.ai_traders.trader_stable import StableTrader

    return (
        lambda: StableTrader({"position_size": 0.15}),
        _make_rows([10.0 + idx * 0.05 for idx in range(30)] + [11.50, 11.52, 11.50, 11.45, 11.40, 11.36, 11.33, 11.30, 11.26, 11.22]),
        {
            "seat_ledger": {
                "seat_key": "stable",
                "position": {
                    "owner_trader": "stable",
                    "shares_total": 200.0,
                    "sellable_shares": 200.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.8,
                },
            },
            "team_seat_budget": {
                "seat_key": "stable",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 10_000.0,
                },
            },
        },
        "stable",
        ["000001.SZ"],
        [1.0],
    )


def _trend_case() -> tuple[TraderFactory, pd.DataFrame, dict, str, list[str], list[float]]:
    from strategies.ai_traders.trader_trend import TrendTrader

    return (
        lambda: TrendTrader({"position_size": 0.15}),
        _make_rows([10.0 + idx * 0.04 for idx in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]),
        {
            "seat_ledger": {
                "seat_key": "trend",
                "position": {
                    "owner_trader": "trend",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "trend",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 8_000.0,
                    "deployable_cash": 20_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 70_000.0,
                },
            },
        },
        "trend",
        [],
        [],
    )


def _opportunistic_case() -> tuple[TraderFactory, pd.DataFrame, dict, str, list[str], list[float]]:
    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

    return (
        lambda: OpportunisticTrader({"position_size": 0.10}),
        _make_rows([10.0 + idx * 0.05 for idx in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]),
        {
            "seat_ledger": {
                "seat_key": "opportunistic",
                "position": {
                    "owner_trader": "opportunistic",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "opportunistic",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 8_000.0,
                    "deployable_cash": 20_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 70_000.0,
                },
            },
        },
        "opportunistic",
        [],
        [],
    )


def _explorer_case() -> tuple[TraderFactory, pd.DataFrame, dict, str, list[str], list[float]]:
    from strategies.ai_traders.trader_explorer import ExplorerTrader

    return (
        lambda: ExplorerTrader({"position_size": 0.08}),
        _make_rows([10.0 + idx * 0.05 for idx in range(34)] + [11.74, 11.72, 11.70, 11.69, 11.68, 11.69]),
        {
            "seat_ledger": {
                "seat_key": "explorer",
                "position": {
                    "owner_trader": "explorer",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "explorer",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 100_000.0,
                },
            },
        },
        "explorer",
        [],
        [],
    )


CASE_BUILDERS = [_stable_case, _trend_case, _opportunistic_case, _explorer_case]


@pytest.mark.parametrize("case_builder", CASE_BUILDERS, ids=["stable", "trend", "opportunistic", "explorer"])
def test_trader_snapshot_preserves_shared_reduce_contract(monkeypatch, tmp_path: Path, case_builder: Callable[[], tuple[TraderFactory, pd.DataFrame, dict, str, list[str], list[float]]]) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    trader_factory, df, cfg_payload, trader_type, selected_symbols, scores = case_builder()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(m, "_create_trader_instance", lambda trader_type: trader_factory())
    monkeypatch.setattr(m, "_try_load_local_ohlcv", lambda **kwargs: df)

    seat_key = str(cfg_payload["seat_ledger"]["seat_key"])
    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                seat_key: {
                    "positions": {
                        "000001.SZ": dict(cfg_payload["seat_ledger"]["position"]),
                    }
                }
            }
        },
    )

    sigs, diag = m._build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {trader_type: {"selected_symbols": list(selected_symbols), "scores": list(scores)}}},
        trader_type=trader_type,
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={
            "seat_ledger": {"path": str(seat_ledger_path)},
            "team_seat_budget": {
                "snapshot": {
                    "seats": {
                        seat_key: dict(cfg_payload["team_seat_budget"]["seat_snapshot"]),
                    }
                }
            },
        },
    )

    row = sigs["000001.SZ"]
    assert 0.0 < float(row["target_position"])
    assert abs(float(row.get("trader_intended_target_position") or 0.0) - float(row["target_position"])) < 1e-9
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == trader_type
    assert str(row.get("seat_id") or "") == trader_type
    assert bool(row.get("has_position")) is True
    assert "owned_reduce_signal" in str(row.get("rank_reason") or "")
    assert str(diag.get("reason") or "") == "sell_signals_only"
    lfs = diag.get("learned_fields_summary") if isinstance(diag, dict) else {}
    assert int((lfs or {}).get("learning_fields_emitted_symbol_count") or 0) == 1
    assert int((lfs or {}).get("trader_intended_target_position_count") or 0) == 1
