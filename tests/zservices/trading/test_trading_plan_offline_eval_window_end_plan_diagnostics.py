from __future__ import annotations

import json
from datetime import date
from pathlib import Path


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
    row = snap["by_trader"]["default"]
    diag = row["diagnostics"]
    assert diag["universe_exclusions"]["excluded_total"] == 2
    assert "missing_price_preview" not in json.dumps(diag.get("executable_orders") or {})
    auto = diag["candidate_pool_exclusions"]["auto_exclusions"]["diagnostics"]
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

    diag = (((snap.get("by_trader") or {}).get("stable") or {}).get("diagnostics") or {})
    trader_diag = diag.get("trader") if isinstance(diag.get("trader"), dict) else {}
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("seat_blocked_count") or 0)) == 2
    assert int((summary.get("sell_signal_symbol_count") or 0)) == 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("blocked") or 0)) == 2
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
    assert explicit_sell_summary.get("sell_order_symbols_preview") == ["000001.SZ"]

    assert reduce_summary is not None
    assert reduce_summary.get("reduce_signal_count") == 1
    assert reduce_summary.get("reduce_order_count") == 1
    assert reduce_summary.get("missing_reduce_order_count") == 0
    assert reduce_summary.get("reduce_order_symbols_preview") == ["000002.SZ"]
    assert reduce_summary.get("target_positions_preview") == [{"symbol": "000002.SZ", "target_position": 0.03}]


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
                            "local_urgency_source": "static_urgency_v1_fallback",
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

    diag = (((snap.get("by_trader") or {}).get("default") or {}).get("diagnostics") or {})
    summary = diag.get("reduce_summary") if isinstance(diag.get("reduce_summary"), dict) else {}
    assert int(summary.get("reduce_signal_count") or 0) == 1
    assert int(summary.get("reduce_order_count") or 0) == 0
    assert int(summary.get("missing_reduce_order_count") or 0) == 1
    assert summary.get("target_positions_preview") == [{"symbol": "000001.SZ", "target_position": 0.03}]
    assert str(summary.get("execution_reason_code") or "") == "no_orders"
    assert str(summary.get("execution_reason_human") or "") == "当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"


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

    diag = (((snap.get("by_trader") or {}).get("default") or {}).get("diagnostics") or {})
    summary = diag.get("order_policy_scope_summary") if isinstance(diag.get("order_policy_scope_summary"), dict) else {}
    assert int(summary.get("seat_count") or 0) == 1
    assert int(summary.get("global_count") or 0) == 1
    assert int(((summary.get("override_reason_counts") or {}).get("industry_crowding") or 0)) == 1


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
