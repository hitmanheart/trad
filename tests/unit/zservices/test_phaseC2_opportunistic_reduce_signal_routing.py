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


def test_build_trader_signals_snapshot_preserves_opportunistic_reduce_target(monkeypatch, tmp_path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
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

    monkeypatch.setattr(m, "_create_trader_instance", lambda trader_type: OpportunisticTrader({"position_size": 0.10}))
    monkeypatch.setattr(m, "_try_load_local_ohlcv", lambda **kwargs: df)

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

    sigs, diag = m._build_trader_signals_from_stock_selection_snapshot(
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
    assert 0.0 < float(row["target_position"]) < 0.2
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == "opportunistic"
    assert "owned_reduce_signal" in str(row.get("rank_reason") or "")
    assert str(diag.get("reason") or "") == "sell_signals_only"
    lfs = diag.get("learned_fields_summary") if isinstance(diag, dict) else {}
    assert int((lfs or {}).get("learning_fields_emitted_symbol_count") or 0) == 1
    assert int((lfs or {}).get("trader_intended_target_position_count") or 0) == 1
