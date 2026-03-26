"""
文件路径：tests/unit/zservices/test_phaseC1_stable_reduce_signal_routing.py
文件名：test_phaseC1_stable_reduce_signal_routing.py
文件职责：保护 Phase C1 中 stable trader 的最小 held add / reduce 语义从 trader → trader snapshot → team/default 融合层的透传，避免加仓/减仓意图在中间层被静默抹平。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_build_trader_signals_snapshot_preserves_reduce_target(monkeypatch, tmp_path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)

    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-21", "close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1.0},
            {"trade_date": "2026-01-22", "close": 10.1, "open": 10.1, "high": 10.2, "low": 10.0, "volume": 1.0},
            {"trade_date": "2026-01-23", "close": 10.2, "open": 10.2, "high": 10.3, "low": 10.1, "volume": 1.0},
        ]
    )
    monkeypatch.setattr(m, "_create_trader_instance", lambda trader_type: object())
    monkeypatch.setattr(m, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        m,
        "_predict_trader_decision",
        lambda **kwargs: {"action": "sell", "position": 0.03, "trader_intended_target_position": 0.03, "confidence": 0.8, "reasoning": "held_reduce_minimal(...)"},
    )

    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                "stable": {
                    "positions": {
                        "000001.SZ": {
                            "owner_trader": "stable",
                            "shares_total": 1000.0,
                            "sellable_shares": 1000.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 10.0,
                        }
                    }
                }
            }
        },
    )

    sigs, diag = m._build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={"seat_ledger": {"path": str(seat_ledger_path)}},
    )

    row = sigs["000001.SZ"]
    assert float(row["target_position"]) == 0.03
    assert float(row.get("trader_intended_target_position") or 0.0) == 0.03
    assert str(row.get("signal_action") or "") == "reduce"
    assert "owned_reduce_signal" in str(row.get("rank_reason") or "")
    assert str(diag.get("reason") or "") == "sell_signals_only"
    lfs = diag.get("learned_fields_summary") if isinstance(diag, dict) else {}
    assert int((lfs or {}).get("learning_fields_emitted_symbol_count") or 0) == 1
    assert int((lfs or {}).get("trader_intended_target_position_count") or 0) == 1


def test_build_team_signals_preserves_reduce_target_from_owner_signal(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    def _fake_build(snapshot, *, trader_type, **kwargs):
        if str(trader_type) == "stable":
            return {
                "000001.SZ": {
                    "target_position": 0.03,
                    "signal_strength": 0.8,
                    "confidence": 0.8,
                    "policy_entry_score": 0.8,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "source_traders": ["stable"],
                    "raw_strength": 0.8,
                    "selection_score": 1.0,
                    "signal_action": "reduce",
                    "trader_intended_target_position": 0.03,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "reasoning": "held_reduce_minimal(...)",
                }
            }, {"reason": "ok", "candidate_count": 1}
        return {}, {"reason": "ok", "candidate_count": 0}

    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        m,
        "_load_trader_weights_from_offline_eval",
        lambda **kwargs: ({"stable": 1.0}, {"status": "ok"}),
    )

    signals, diag = m._build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        plan_inputs=None,
        account_config=None,
    )

    row = signals["000001.SZ"]
    assert float(row["target_position"]) == 0.03
    assert float(row.get("trader_intended_target_position") or 0.0) == 0.03
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == "stable"
    assert "team_reduce" in str(row.get("rank_reason") or "")
    assert str(diag.get("fallback_mode") or "") == "trader_models"


def test_build_trader_signals_snapshot_preserves_held_add_evidence(monkeypatch, tmp_path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    monkeypatch.chdir(tmp_path)

    df = pd.DataFrame(
        [
            {"trade_date": "2026-01-21", "close": 10.0, "open": 10.0, "high": 10.1, "low": 9.9, "volume": 1.0},
            {"trade_date": "2026-01-22", "close": 10.1, "open": 10.1, "high": 10.2, "low": 10.0, "volume": 1.0},
            {"trade_date": "2026-01-23", "close": 10.2, "open": 10.2, "high": 10.3, "low": 10.1, "volume": 1.0},
        ]
    )
    monkeypatch.setattr(m, "_create_trader_instance", lambda trader_type: object())
    monkeypatch.setattr(m, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        m,
        "_predict_trader_decision",
        lambda **kwargs: {
            "action": "buy",
            "position": 0.05,
            "trader_intended_target_position": 0.05,
            "confidence": 0.8,
            "raw": {
                "reasoning": "held_add_minimal(...)",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
            },
        },
    )

    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                "stable": {
                    "positions": {
                        "000001.SZ": {
                            "owner_trader": "stable",
                            "shares_total": 1000.0,
                            "sellable_shares": 1000.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 10.0,
                            "has_position": True,
                        }
                    }
                }
            }
        },
    )

    sigs, diag = m._build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={"seat_ledger": {"path": str(seat_ledger_path)}},
    )

    row = sigs["000001.SZ"]
    assert float(row.get("trader_intended_target_position") or 0.0) == 0.05
    assert bool(row.get("has_position")) is True
    assert float(row.get("sellable_shares") or 0.0) == 1000.0
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert "held_add_minimal" in str(row.get("reasoning") or "")
    assert str(diag.get("reason") or "") != "sell_signals_only"


def test_build_team_signals_preserves_held_add_evidence_from_owner_signal(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    def _fake_build(snapshot, *, trader_type, **kwargs):
        if str(trader_type) == "stable":
            return {
                "000001.SZ": {
                    "target_position": 0.05,
                    "signal_strength": 0.8,
                    "confidence": 0.8,
                    "policy_entry_score": 0.8,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "source_traders": ["stable"],
                    "raw_strength": 0.8,
                    "selection_score": 1.0,
                    "trader_intended_target_position": 0.05,
                    "sellable_shares": 100.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": True,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "reasoning": "held_add_minimal(...)",
                }
            }, {"reason": "ok", "candidate_count": 1}
        return {}, {"reason": "ok", "candidate_count": 0}

    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        m,
        "_load_trader_weights_from_offline_eval",
        lambda **kwargs: ({"stable": 1.0}, {"status": "ok"}),
    )

    signals, diag = m._build_team_signals_from_trader_models(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}},
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(enable_local_market_data_preflight=False),
        plan_inputs=None,
        account_config=None,
    )

    row = signals["000001.SZ"]
    assert float(row["target_position"]) > 0.0
    assert str(row.get("owner_trader") or "") == "stable"
    assert bool(row.get("has_position")) is True
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert bool(row.get("seat_state_applied")) is True
    assert "held_add_minimal" in str(row.get("reasoning") or "")
    assert str(diag.get("fallback_mode") or "") == "trader_models"
