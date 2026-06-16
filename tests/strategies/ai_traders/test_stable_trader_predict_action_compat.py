"""
Path: tests/strategies/ai_traders/test_stable_trader_predict_action_compat.py
Role: StableTrader formal signal / learning-fields regression pack.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd

from strategies.ai_traders.trader_stable import StableTrader


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_learning_fields_reads_latest_ready_shadow_artifact(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_stable_old/manifest.json"),
        {
            "run_id": "rl_stable_old",
            "status": "completed",
            "trader_type": "stable",
            "as_of_date": "2026-03-04",
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_stable_old/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "stable",
            "run_id": "rl_stable_old",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.21, "local_urgency_before_rebalance_scheduler": 0.35}},
        },
    )

    _write_json(
        Path("runtime_data/training_runs/rl_stable_new/manifest.json"),
        {
            "run_id": "rl_stable_new",
            "status": "completed",
            "trader_type": "stable",
            "as_of_date": "2026-03-05",
            "metadata": {"learned_fields_artifact_path": "/app/runtime_data/training_runs/rl_stable_new/learning_fields_shadow.json"},
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_stable_new/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "stable",
            "run_id": "rl_stable_new",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.34, "local_urgency_before_rebalance_scheduler": 0.62}},
        },
    )

    trader = StableTrader.__new__(StableTrader)
    trader.config = {}
    trader.logger = MagicMock()

    out = StableTrader.generate_learning_fields(
        trader,
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.1, "confidence": 0.7},
    )

    assert abs(float(out["local_intended_target_position_before_position_sizing"]) - 0.34) < 1e-9
    assert abs(float(out["local_urgency_before_rebalance_scheduler"]) - 0.62) < 1e-9
    assert out["training_run_id"] == "rl_stable_new"
    assert out["training_manifest_path"].endswith("manifest.json")
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0


def test_generate_learning_fields_skips_runs_without_gates(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_stable_blocked/manifest.json"),
        {
            "run_id": "rl_stable_blocked",
            "status": "completed",
            "trader_type": "stable",
            "as_of_date": "2026-03-06",
            "metrics": {"quality_gate": {"passed": False}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_stable_blocked/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "stable",
            "run_id": "rl_stable_blocked",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.88, "local_urgency_before_rebalance_scheduler": 0.99}},
        },
    )

    trader = StableTrader.__new__(StableTrader)
    trader.config = {}
    trader.logger = MagicMock()

    out = StableTrader.generate_learning_fields(
        trader,
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.1, "confidence": 0.7},
    )

    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0


def test_generate_learning_fields_does_not_fallback_to_sibling_when_manifest_path_is_invalid(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("runtime_data/training_runs/rl_stable_invalid_hint/manifest.json"),
        {
            "run_id": "rl_stable_invalid_hint",
            "status": "completed",
            "trader_type": "stable",
            "as_of_date": "2026-03-06",
            "metadata": {
                "learned_fields_artifact_path": "/tmp/not-the-formal-shadow.json",
            },
            "metrics": {"quality_gate": {"passed": True}, "evidence_gate": {"passed": True}},
        },
    )
    _write_json(
        Path("runtime_data/training_runs/rl_stable_invalid_hint/learning_fields_shadow.json"),
        {
            "schema_version": 1,
            "mode": "shadow",
            "trader_type": "stable",
            "run_id": "rl_stable_invalid_hint",
            "symbols": {"000001.SZ": {"local_intended_target_position_before_position_sizing": 0.88, "local_urgency_before_rebalance_scheduler": 0.99}},
        },
    )

    trader = StableTrader.__new__(StableTrader)
    trader.config = {}
    trader.logger = MagicMock()

    out = StableTrader.generate_learning_fields(
        trader,
        pd.DataFrame([{"symbol": "000001.SZ", "close": 10.0}]),
        {"action": "buy", "position": 0.1, "confidence": 0.7},
    )

    assert "local_intended_target_position_before_position_sizing" not in out
    assert "local_urgency_before_rebalance_scheduler" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out



def _make_trending_ohlcv() -> pd.DataFrame:
    rows = []
    base = 10.0
    for idx in range(40):
        close = base + idx * 0.08
        rows.append(
            {
                "symbol": "000001.SZ",
                "open": close - 0.02,
                "high": close + 0.03,
                "low": close - 0.03,
                "close": close,
                "volume": 1_000_000 + idx * 1_000,
            }
        )
    return pd.DataFrame(rows)


def test_generate_signals_accepts_portfolio_context_and_blocks_when_seat_frozen() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    ohlcv = _make_trending_ohlcv()

    out = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "status": "frozen",
                        "approved_buying_power": 0.0,
                        "deployable_cash": 0.0,
                        "reserved_cash": 5_000.0,
                        "committed_capital": 95_000.0,
                        "constraints_applied": ["no_owned_signals_today"],
                        "positions_summary": {"sellable_symbol_count": 1, "locked_symbol_count": 0},
                    }
                }
            }
        },
    )

    assert out["action"] == "hold"
    assert float(out["position"]) == 0.0
    assert "seat_blocked" in str(out.get("reasoning") or "")


def test_generate_signals_caps_position_by_stable_seat_buying_power() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    ohlcv = _make_trending_ohlcv()

    baseline = trader.generate_signals(ohlcv)
    limited = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "status": "limited",
                        "approved_buying_power": 2_000.0,
                        "deployable_cash": 5_000.0,
                        "reserved_cash": 10_000.0,
                        "committed_capital": 85_000.0,
                        "constraints_applied": ["industry_crowding"],
                        "positions_summary": {"sellable_symbol_count": 2, "locked_symbol_count": 1},
                    }
                }
            }
        },
    )

    assert baseline["action"] == "buy"
    assert limited["action"] == "buy"
    assert 0.0 < float(limited["position"]) < float(baseline["position"])
    assert "seat_state(" in str(limited.get("reasoning") or "")



def test_generate_signals_marks_held_keep_for_owned_position_when_trend_not_broken() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    rows = []
    for idx in range(40):
        price = 10.0 + idx * 0.05
        rows.append({
            "symbol": "000001.SZ",
            "open": price + 0.02,
            "high": price + 0.05,
            "low": price - 0.05,
            "close": price,
            "volume": 1_000_000 + idx * 1_000,
        })
    ohlcv = pd.DataFrame(rows)

    out = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "current_symbol_position": {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.2,
                "has_position": True,
            }
        },
    )

    assert out["action"] == "hold"
    assert str(out.get("seat_action_mode") or "") == "held_keep"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_keep_minimal" in str(out.get("reasoning") or "")


def test_generate_signals_emits_minimal_add_for_owned_position_when_trend_remains_strong_and_budget_available() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    rows = []
    for idx in range(40):
        price = 10.0 + idx * 0.05
        rows.append({
            "symbol": "000001.SZ",
            "open": price + 0.02,
            "high": price + 0.05,
            "low": price - 0.05,
            "close": price,
            "volume": 1_000_000 + idx * 1_000,
        })
    ohlcv = pd.DataFrame(rows)

    out = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "status": "active",
                        "approved_buying_power": 40_000.0,
                        "deployable_cash": 45_000.0,
                        "reserved_cash": 10_000.0,
                        "committed_capital": 45_000.0,
                    }
                }
            },
            "current_symbol_position": {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.2,
                "has_position": True,
            }
        },
    )

    assert out["action"] == "buy"
    assert float(out["position"]) > 0.01
    assert float(out["local_intended_target_position_before_position_sizing"]) >= float(out["position"])
    assert str(out.get("seat_action_mode") or "") in {"active_buy", "limited_buy"}
    assert bool(out.get("seat_state_applied")) is True
    assert "held_add_minimal" in str(out.get("reasoning") or "")


def test_generate_signals_emits_minimal_reduce_for_owned_position_when_only_trend_softens() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    close = [10.0 + i * 0.04 for i in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]
    rows = []
    for idx, price in enumerate(close):
        rows.append({
            "symbol": "000001.SZ",
            "open": price + 0.01,
            "high": price + 0.03,
            "low": price - 0.03,
            "close": price,
            "volume": 1_000_000 + idx * 500,
        })
    ohlcv = pd.DataFrame(rows)

    out = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "status": "active",
                        "approved_buying_power": 8_000.0,
                        "deployable_cash": 20_000.0,
                        "reserved_cash": 10_000.0,
                        "committed_capital": 70_000.0,
                    }
                }
            },
            "current_symbol_position": {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 600.0,
                "sellable_shares": 600.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.2,
                "has_position": True,
            }
        },
    )

    assert out["action"] == "sell"
    assert 0.0 < float(out["position"]) < 0.2
    assert str(out.get("seat_action_mode") or "") == "held_reduce"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_reduce_minimal" in str(out.get("reasoning") or "")


def test_generate_signals_emits_minimal_sell_for_owned_sellable_position_when_trend_breaks() -> None:
    trader = StableTrader({"enable_news_policy_features": False, "position_size": 0.08})
    close = [10.0 + i * 0.05 for i in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0]
    rows = []
    for idx, price in enumerate(close):
        rows.append({
            "symbol": "000001.SZ",
            "open": price + 0.02,
            "high": price + 0.05,
            "low": price - 0.05,
            "close": price,
            "volume": 1_000_000 + idx * 1_000,
        })
    ohlcv = pd.DataFrame(rows)

    out = trader.generate_signals(
        ohlcv,
        portfolio_context={
            "current_symbol_position": {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.2,
                "has_position": True,
            }
        },
    )

    assert out["action"] == "sell"
    assert float(out["position"]) == 0.0
    assert float(out["confidence"]) > 0.0
    assert str(out.get("seat_action_mode") or "") == "held_exit"
    assert bool(out.get("seat_state_applied")) is True
    assert "held_exit_minimal" in str(out.get("reasoning") or "")
