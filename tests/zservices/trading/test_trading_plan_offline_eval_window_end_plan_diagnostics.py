from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import cast


def _as_dict(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    return {}


def _as_int(value: object) -> int:
    if isinstance(value, int | float | str | bytes | bytearray):
        return int(value or 0)
    return 0


def test_build_window_end_plan_diagnostics_snapshot_trims_payload(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_diagnostics_snapshot,
    )

    plan_root = tmp_path / "plans"
    day = date.fromisoformat("2026-01-28")
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "plan_metadata": {"as_of_date": day.isoformat(), "trader_type": "default", "generator_id": "g1"},
        "signals": [],
        "diagnostics": {
            "universe_exclusions": {"status": "success", "excluded_total": 2, "facts_only": True},
            "candidate_pool_exclusions": {
                "count": 3,
                "preview": ["A", "B", "C"],
                "reason": "short_history",
                "auto_exclusions": {
                    "count": 1,
                    "preview": ["D"],
                    "diagnostics": {
                        "status": "success",
                        "excluded_total": 1,
                        "excluded_by_reason": {"non_positive_volume": 1},
                        "excluded_preview": ["D"] * 50,  # should be trimmed away
                    },
                },
            },
            "executable_orders": {
                "summary": {"reason_code": "ok", "buy_value_ratio_of_decision_value": 0.5},
                "missing_price_preview": ["X"] * 100,  # should not appear in shrunken payload
                "missing_price_count": 0,
                "transaction_cost_rate": 0.001,
                "buy_order_count": 1,
                "buy_value_total": 100.0,
            },
        },
    }
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    snap = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=day,
        trader_types=["default"],
    )

    assert snap["facts_only"] is True
    assert snap["complete"] is True
    by_trader = _as_dict(snap["by_trader"])
    row = _as_dict(by_trader["default"])
    diag = _as_dict(row["diagnostics"])
    universe_exclusions = _as_dict(diag["universe_exclusions"])
    assert universe_exclusions["excluded_total"] == 2
    assert "missing_price_preview" not in json.dumps(diag.get("executable_orders") or {})
    candidate_pool_exclusions = _as_dict(diag["candidate_pool_exclusions"])
    auto_exclusions = _as_dict(candidate_pool_exclusions["auto_exclusions"])
    auto = _as_dict(auto_exclusions["diagnostics"])
    assert "excluded_preview" not in auto


def test_build_window_end_plan_diagnostics_snapshot_keeps_seat_state_action_summary(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_diagnostics_snapshot,
    )

    plan_root = tmp_path / "plans"
    day = date.fromisoformat("2026-01-28")
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "plan_metadata": {"as_of_date": day.isoformat(), "trader_type": "stable", "generator_id": "g1"},
        "signals": [],
        "diagnostics": {
            "trader": {
                "seat_state_action_summary": {
                    "action_counts": {"buy": 0, "hold": 3, "sell": 1},
                    "seat_action_mode_counts": {"blocked": 2},
                    "sell_signal_symbol_count": 1,
                    "seat_blocked_count": 2,
                    "cash_reserve_ratio_avg": 0.3,
                    "cash_reserve_ratio_max": 0.5,
                    "sellable_symbol_count_max": 1,
                    "locked_symbol_count_max": 1,
                    "non_buy_reason_counts": {"seat_blocked": 2},
                    "non_buy_reason_examples": ["seat_blocked(status=frozen)"]
                }
            }
        },
    }
    (day_dir / "trading_plan_stable.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    snap = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=day,
        trader_types=["stable"],
    )

    by_trader = _as_dict(snap.get("by_trader"))
    stable_row = _as_dict(by_trader.get("stable"))
    diag = _as_dict(stable_row.get("diagnostics"))
    trader_diag = _as_dict(diag.get("trader"))
    summary = _as_dict(trader_diag.get("seat_state_action_summary"))
    seat_action_mode_counts = _as_dict(summary.get("seat_action_mode_counts"))
    assert _as_int(summary.get("seat_blocked_count")) == 2
    assert _as_int(summary.get("sell_signal_symbol_count")) == 1
    assert _as_int(seat_action_mode_counts.get("blocked")) == 2
    assert summary.get("non_buy_reason_examples") == ["seat_blocked(status=frozen)"]


def test_explicit_sell_summary_does_not_count_reduce_sell_orders() -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_explicit_sell_summary_from_plan_payload,
        _build_reduce_summary_from_plan_payload,
    )

    payload = {
        "signals": [
            {"symbol": "000001.SZ", "signal_action": "sell", "target_position": 0.0, "owner_trader": "stable"},
                {
                    "symbol": "000002.SZ",
                    "signal_action": "reduce",
                    "target_position": 0.03,
                    "local_intended_target_position_before_position_sizing": 0.03,
                    "owner_trader": "trend",
                },
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "000001.SZ", "action": "sell", "owner_trader": "stable"},
                {"symbol": "000002.SZ", "action": "sell", "owner_trader": "trend"},
            ]
        },
        "diagnostics": {
            "executable_orders": {
                "summary": {"reason_code": "sell_only"},
                "rebalance_scheduler": {"per_symbol": {}},
            }
        },
    }

    explicit_sell_summary = _build_explicit_sell_summary_from_plan_payload(payload)
    reduce_summary = _build_reduce_summary_from_plan_payload(payload)

    assert explicit_sell_summary is not None
    assert explicit_sell_summary.get("sell_signal_count") == 1
    assert explicit_sell_summary.get("sell_order_count") == 1
    assert explicit_sell_summary.get("missing_sell_order_count") == 0
    assert explicit_sell_summary.get("execution_reason_human") == "计划已生成对应卖单，成交以执行回执为准"
    assert explicit_sell_summary.get("sell_order_symbols_preview") == ["000001.SZ"]

    assert reduce_summary is not None
    assert reduce_summary.get("reduce_signal_count") == 1
    assert reduce_summary.get("reduce_order_count") == 1
    assert reduce_summary.get("missing_reduce_order_count") == 0
    assert reduce_summary.get("reduce_order_symbols_preview") == ["000002.SZ"]
    assert reduce_summary.get("target_positions_preview") == [{"symbol": "000002.SZ", "target_position": 0.03}]


def test_shared_symbol_intents_exclude_global_sell_from_seat_formation() -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_explicit_sell_summary_from_plan_payload,
        _build_reduce_summary_from_plan_payload,
    )

    symbol = "600111.SH"
    payload = {
        "signals": [{
            "symbol": symbol,
            "seat_id": "stable",
            "signal_action": "reduce",
            "target_position": 0.15,
            "seat_sell_targets": {"stable": 0.0, "trend": 0.1},
        }],
        "trading_plan": {"orders": [
            {"symbol": symbol, "seat_id": "stable", "action": "sell", "policy_scope": "seat"},
            {"symbol": symbol, "seat_id": "trend", "action": "sell", "policy_scope": "global",
             "override_reason": "risk_limit"},
        ]},
    }

    exits = _build_explicit_sell_summary_from_plan_payload(payload)
    reductions = _build_reduce_summary_from_plan_payload(payload)
    assert exits is not None and reductions is not None
    assert exits["owner_traders_preview"] == ["stable"]
    assert exits["sell_order_count"] == 1
    assert reductions["owner_traders_preview"] == ["trend"]
    assert reductions["reduce_order_count"] == 0
    assert reductions["missing_reduce_order_count"] == 1


def test_build_window_end_plan_diagnostics_snapshot_keeps_reduce_summary(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_diagnostics_snapshot,
    )

    plan_root = tmp_path / "plans"
    day = date.fromisoformat("2026-01-28")
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "plan_metadata": {"as_of_date": day.isoformat(), "trader_type": "default", "generator_id": "g1"},
        "signals": [
            {
                    "symbol": "000001.SZ",
                    "signal_action": "reduce",
                    "target_position": 0.03,
                    "local_intended_target_position_before_position_sizing": 0.03,
                    "owner_trader": "stable",
            }
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "000002.SZ", "action": "buy", "policy_scope": "seat"},
            ]
        },
        "diagnostics": {
            "executable_orders": {
                "summary": {"reason_code": "no_orders"},
                "rebalance_scheduler": {
                    "per_symbol": {
                        "000001.SZ": {
                            "current_position": 0.08,
                            "final_target_position": 0.03,
                            "scheduled_target_today": 0.05,
                            "local_urgency_source": "static_urgency_v1_baseline",
                        }
                    }
                },
            }
        },
    }
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    snap = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=day,
        trader_types=["default"],
    )

    by_trader = _as_dict(snap.get("by_trader"))
    default_row = _as_dict(by_trader.get("default"))
    diag = _as_dict(default_row.get("diagnostics"))
    summary = _as_dict(diag.get("reduce_summary"))
    assert _as_int(summary.get("reduce_signal_count")) == 1
    assert _as_int(summary.get("reduce_order_count")) == 0
    assert _as_int(summary.get("missing_reduce_order_count")) == 1
    assert summary.get("target_positions_preview") == [{"symbol": "000001.SZ", "target_position": 0.03}]
    assert str(summary.get("execution_reason_code") or "") == "no_orders"
    assert summary.get("execution_reason_human") == "计划未生成对应卖单，原因待核实"


def test_build_window_end_plan_diagnostics_snapshot_keeps_order_policy_scope_summary(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_diagnostics_snapshot,
    )

    plan_root = tmp_path / "plans"
    day = date.fromisoformat("2026-01-28")
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "plan_metadata": {"as_of_date": day.isoformat(), "trader_type": "default", "generator_id": "g1"},
        "signals": [],
        "trading_plan": {
            "orders": [
                {"symbol": "000001.SZ", "action": "buy", "policy_scope": "seat"},
                {"symbol": "000002.SZ", "action": "sell", "policy_scope": "global", "override_reason": "industry_crowding"},
            ]
        },
        "diagnostics": {},
    }
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    snap = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=day,
        trader_types=["default"],
    )

    by_trader = _as_dict(snap.get("by_trader"))
    default_row = _as_dict(by_trader.get("default"))
    diag = _as_dict(default_row.get("diagnostics"))
    summary = _as_dict(diag.get("order_policy_scope_summary"))
    override_reason_counts = _as_dict(summary.get("override_reason_counts"))
    assert _as_int(summary.get("seat_count")) == 1
    assert _as_int(summary.get("global_count")) == 1
    assert _as_int(override_reason_counts.get("industry_crowding")) == 1


def test_build_reduce_summary_prefers_local_intended_target_position_over_legacy_and_final_target() -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_reduce_summary_from_plan_payload,
    )

    payload = {
        "signals": [
            {
                "symbol": "000003.SZ",
                "signal_action": "reduce",
                "target_position": 0.05,
                "local_intended_target_position_before_position_sizing": 0.04,
                "owner_trader": "stable",
            }
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "000003.SZ", "action": "sell", "owner_trader": "stable"},
            ]
        },
        "diagnostics": {
            "executable_orders": {
                "summary": {"reason_code": "sell_only"},
                "rebalance_scheduler": {"per_symbol": {}},
            }
        },
    }

    reduce_summary = _build_reduce_summary_from_plan_payload(payload)
    assert reduce_summary is not None
    assert reduce_summary.get("target_positions_preview") == [{"symbol": "000003.SZ", "target_position": 0.04}]


def test_build_reduce_summary_does_not_fallback_to_legacy_learning_intent() -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_reduce_summary_from_plan_payload,
    )

    payload = {
        "signals": [
            {
                "symbol": "000003.SZ",
                "signal_action": "reduce",
                "target_position": 0.05,
                "owner_trader": "stable",
            }
        ],
        "trading_plan": {"orders": []},
        "diagnostics": {
            "executable_orders": {
                "summary": {"reason_code": "sell_only"},
                "rebalance_scheduler": {"per_symbol": {}},
            }
        },
    }

    reduce_summary = _build_reduce_summary_from_plan_payload(payload)
    assert reduce_summary is not None
    assert reduce_summary.get("target_positions_preview") == []
