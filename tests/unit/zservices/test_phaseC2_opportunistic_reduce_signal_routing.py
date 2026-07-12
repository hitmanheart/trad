"""
文件路径：tests/unit/zservices/test_phaseC2_opportunistic_reduce_signal_routing.py
文件名：test_phaseC2_opportunistic_reduce_signal_routing.py
文件职责：保护 Phase C2 第二刀中 opportunistic trader 的最小 reduce 语义可从 trader 本体透传到 trader snapshot，避免减仓目标被静默抹平。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _patch_rl_serving_reduce(monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as rl_mod,
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "000001.SZ",
                    "action_hint": "reduce",
                    "target_position": 0.05,
                    "current_position": 0.15,
                    "delta_target_position": -0.10,
                    "raw_strength": 0.8,
                    "confidence": 0.8,
                    "effective_selection_score": 0.9,
                    "selection_score_raw": 0.0,
                    "seat_action_mode": "held_reduce",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 8000.0,
                    "deployable_cash": 20000.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                    "has_position": True,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "rl_incumbent_target(slot=0,delta=-0.1000)",
                }
            ],
            "diagnostics": {"status": "ready", "decision_source": "trader_rl_incumbent_serving"},
        },
    )


def test_build_trader_signals_snapshot_preserves_opportunistic_reduce_target(monkeypatch, tmp_path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)
    close = [10.0 + idx * 0.05 for idx in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]
    rows = []
    for idx, price in enumerate(close):
        rows.append(
            {
                "trade_date": f"2026-01-{idx + 1:02d}",
                "symbol": "000001.SZ",
                "open": price + 0.01,
                "high": price + 0.03,
                "low": price - 0.03,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    df = pd.DataFrame(rows)

    monkeypatch.setattr(m, "try_load_local_ohlcv", lambda **kwargs: df)
    _patch_rl_serving_reduce(monkeypatch)

    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                "opportunistic": {
                    "positions": {
                        "000001.SZ": {
                            "owner_trader": "opportunistic",
                            "shares_total": 600.0,
                            "sellable_shares": 600.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 10.2,
                        }
                    }
                }
            }
        },
    )

    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"opportunistic": {"selected_symbols": [], "scores": []}}},
        trader_type="opportunistic",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={
            "seat_ledger": {"path": str(seat_ledger_path)},
            "team_seat_budget": {
                "snapshot": {
                    "seats": {
                        "opportunistic": {
                            "status": "active",
                            "approved_buying_power": 8_000.0,
                            "deployable_cash": 20_000.0,
                            "reserved_cash": 10_000.0,
                            "committed_capital": 70_000.0,
                        }
                    }
                }
            },
        },
    )

    row = sigs["000001.SZ"]
    target_position = row["target_position"]
    assert isinstance(target_position, (str, int, float))
    assert 0.0 < float(target_position) < 0.2
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == "opportunistic"
    assert str(row.get("rank_reason") or "") == "rl_incumbent_target_position"
    assert str(diag.get("reason") or "") == "ok"
    lfs_raw = diag.get("learned_fields_summary") if isinstance(diag, dict) else None
    assert lfs_raw is None or isinstance(lfs_raw, dict)
    lfs = lfs_raw if isinstance(lfs_raw, dict) else {}
    emitted_symbol_count = lfs.get("learning_fields_emitted_symbol_count") or 0
    intended_target_count = lfs.get("local_intended_target_position_before_position_sizing_count") or 0
    assert isinstance(emitted_symbol_count, (str, int, float))
    assert isinstance(intended_target_count, (str, int, float))
    assert int(emitted_symbol_count) == 0
    assert int(intended_target_count) == 0
