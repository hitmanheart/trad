"""
文件路径：tests/unit/zservices/test_rl_serving_runtime.py
文件名：test_rl_serving_runtime.py
文件职责：保护 trader RL serving runtime 的最小闭环，避免 live seat state 注入与 fail-closed 语义回归。
"""

from __future__ import annotations

import inspect
import json
from typing import Any, TypedDict

import numpy as np
import pandas as pd
import pytest

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _require_json_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    result: JsonDict = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_json_rows(value: object) -> JsonRows:
    assert isinstance(value, list)
    return [_require_json_dict(item) for item in value]


def _require_object_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _require_str_list(value: object) -> list[str]:
    return [_require_str(item) for item in _require_object_list(value)]


def _require_str(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    assert not isinstance(value, bool)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    assert not isinstance(value, bool)
    return float(value)


def _build_price_df(close_values: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=len(close_values), freq="B")
    return pd.DataFrame(
        {
            "date": idx,
            "open": close_values,
            "high": close_values,
            "low": close_values,
            "close": close_values,
            "volume": [1_000_000] * len(close_values),
        }
    )


class _PredictTraderRlTargetRowsKwargs(TypedDict):
    trader_type: str
    as_of_date: str
    ranked_symbols: list[str]
    effective_scores: dict[str, float]
    selection_scores_raw: dict[str, float]
    symbol_to_df: dict[str, pd.DataFrame]
    portfolio_context: dict[str, Any] | None
    owned_symbol_positions: dict[str, dict[str, Any]] | None
    registry_path: str


def test_rl_serving_formal_entry_signature_excludes_final_decision_fields() -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as serving_mod,
    )
    from zservices.training import rl_serving_runtime as runtime_mod, rl_serving_runtime_observation as observation_mod

    runtime_params = set(inspect.signature(runtime_mod.predict_trader_rl_target_rows).parameters.keys())
    observation_params = set(inspect.signature(observation_mod.build_live_seat_runtime_state).parameters.keys())
    serving_params = set(inspect.signature(serving_mod.build_trader_signals_from_rl_serving).parameters.keys())

    required_runtime_fields = {
        "trader_type",
        "as_of_date",
        "ranked_symbols",
        "effective_scores",
        "selection_scores_raw",
        "symbol_to_df",
        "portfolio_context",
        "owned_symbol_positions",
        "registry_path",
    }
    assert required_runtime_fields.issubset(runtime_params)
    assert {"ranked_symbols", "symbol_to_df", "portfolio_context", "owned_symbol_positions"}.issubset(observation_params)
    assert {
        "ranked_symbols",
        "selection_scores_raw",
        "effective_scores",
        "symbol_to_df",
        "portfolio_context",
        "owned_symbol_positions",
    }.issubset(serving_params)

    forbidden_keywords = (
        "promotion",
        "team_gate",
        "market_env_bias",
        "capital_scale",
        "execution_gate",
        "profitability_gate",
    )
    for params in (runtime_params, observation_params, serving_params):
        for key in params:
            normalized = str(key).strip().lower()
            assert all(token not in normalized for token in forbidden_keywords), normalized

    disallowed_post_processed_fields = {
        "budget_block_reason",
        "desired_delta_position",
        "final_target_position",
        "orders",
        "policy_entry_score",
        "scheduled_target_today",
        "seat_action_mode",
        "seat_budget_ok",
    }
    assert runtime_params.isdisjoint(disallowed_post_processed_fields)
    assert observation_params.isdisjoint(disallowed_post_processed_fields)
    assert serving_params.isdisjoint(disallowed_post_processed_fields)


def test_live_seat_runtime_state_ignores_terminal_fields_in_owned_positions() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 80.0,
                "locked_shares_today": 20.0,
                "avg_cost": 9.0,
                "posterior_scale": 1.05,
                "posterior_shrink": 0.9,
                "position_sizing": {"mode_effective": "bayes_kelly"},
                "policy_entry_score": 0.7,
                "final_target_position": 0.12,
                "desired_delta_position": 0.07,
                "orders": [{"symbol": "AAA.SZ", "action": "sell"}],
                "scheduled_target_today": 0.0,
                "reward": 1.0,
                "observation": {"leak": True},
                "action_space": ["hold", "sell"],
                "training_label": "leaked_label",
                "serving_default_inputs": {"schema": "leaked"},
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 9000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 9000.0,
                        "committed_capital": 1000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )

    assert out["status"] == "ready"
    position_rows = _require_json_dict(out["position_rows"])
    row = _require_json_dict(position_rows["AAA.SZ"])
    assert row == {
        "symbol": "AAA.SZ",
        "shares_total": 100.0,
        "sellable_shares": 80.0,
        "locked_shares_today": 20.0,
        "avg_cost": 9.0,
        "last_price": 10.0,
        "market_value": 1000.0,
        "current_position_ratio": 0.1,
        "has_position": True,
        "purchase_lots": [],
    }
    assert out["positions"] == {"AAA.SZ": 100.0}
    assert out["avg_costs"] == {"AAA.SZ": 9.0}


def test_live_seat_runtime_state_fails_closed_when_held_symbol_market_data_missing() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"BBB.SZ": _build_price_df([20.0] * 80)},
        ranked_symbols=["BBB.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
            }
        },
        portfolio_context={},
        seat_symbol_count=2,
    )

    assert out == {
        "status": "error",
        "reason": "held_symbol_market_data_missing",
        "held_symbols_missing_market_data": ["AAA.SZ"],
    }


def test_live_seat_runtime_state_orders_holdings_by_earliest_open_lot() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="trend",
        as_of_date="2026-08-04",
        symbol_to_df={
            "000001.SZ": _build_price_df([10.0] * 80),
            "000002.SZ": _build_price_df([20.0] * 80),
        },
        ranked_symbols=["000001.SZ", "000002.SZ"],
        owned_symbol_positions={
            "000001.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "avg_cost": 9.0,
                "purchase_lots": [{"buy_date": "2026-08-03", "quantity": 100.0}],
            },
            "000002.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "avg_cost": 18.0,
                "purchase_lots": [{"buy_date": "2026-07-30", "quantity": 100.0}],
            },
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 10_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 10_000.0,
                        "committed_capital": 3_000.0,
                    }
                }
            }
        },
        seat_symbol_count=2,
    )

    assert out["status"] == "ready"
    assert out["active_symbols"] == ["000002.SZ", "000001.SZ"]
    assert _require_json_dict(out.get("projection"))["held_symbols"] == [
        "000002.SZ",
        "000001.SZ",
    ]


def test_live_seat_runtime_research_budget_filter_preserves_holdings_and_selector_order() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={
            "HELD.SZ": _build_price_df([30.0] * 80),
            "EXPENSIVE.SZ": _build_price_df([600.0] * 80),
            "AFFORDABLE.SZ": _build_price_df([20.0] * 80),
        },
        ranked_symbols=["EXPENSIVE.SZ", "AFFORDABLE.SZ"],
        owned_symbol_positions={
            "HELD.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 25.0,
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 5_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 5_000.0,
                        "committed_capital": 3_000.0,
                    }
                }
            }
        },
        seat_symbol_count=2,
        research_candidate_budget_filter={
            "enabled": True,
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "registry_path_name": "trader_rl_serving_registry_override.json",
        },
    )

    assert out["status"] == "ready"
    assert out["active_symbols"] == ["HELD.SZ", "AFFORDABLE.SZ"]
    filter_diag = _require_json_dict(out["research_candidate_budget_filter"])
    assert filter_diag["status"] == "ready"
    assert filter_diag["budget"] == 5_000.0
    excluded = _require_object_list(filter_diag["excluded_preview"])
    assert _require_json_dict(excluded[0])["reason"] == "candidate_one_lot_exceeds_budget"


def test_live_seat_runtime_research_budget_filter_fails_closed_without_budget() -> None:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    out = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 0.0,
                        "approved_buying_power": 0.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
        research_candidate_budget_filter={
            "enabled": True,
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "registry_path_name": "trader_rl_serving_registry_override.json",
        },
    )

    assert out["status"] == "error"
    assert out["reason"] == "research_candidate_budget_missing"


def test_rl_serving_runtime_fail_closed_when_held_symbols_exceed_seat_capacity(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    symbol_to_df = {
        "AAA.SZ": _build_price_df([10.0] * 80),
        "BBB.SZ": _build_price_df([20.0] * 80),
    }
    portfolio_context = {
        "seat_state_snapshot": {
            "seats": {
                "trend": {
                    "deployable_cash": 90_000.0,
                    "reserved_cash": 0.0,
                    "approved_buying_power": 90_000.0,
                    "committed_capital": 10_000.0,
                }
            }
        }
    }

    with pytest.raises(mod.TraderRlServingRuntimeError, match="held_symbols_exceed_seat_capacity"):
        mod.predict_trader_rl_target_rows(
            trader_type="trend",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ", "BBB.SZ"],
            effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.8},
            selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.1},
            symbol_to_df=symbol_to_df,
            portfolio_context=portfolio_context,
            owned_symbol_positions={
                "AAA.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "locked_shares_today": 0.0, "avg_cost": 9.0},
                "BBB.SZ": {"shares_total": 100.0, "sellable_shares": 100.0, "locked_shares_today": 0.0, "avg_cost": 19.0},
            },
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )


def test_rl_serving_runtime_builds_live_target_rows(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_symbol_count_source_semantics": "formal_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 0.3,
                    "target_position": 0.03,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                        "feature_snapshot": {"reserved_cash_ratio": 0.15},
                    }
                }
            }
        },
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 500.0,
                "sellable_shares": 500.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
            }
        },
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert out["status"] == "ready"
    rows = _require_json_rows(out["rows"])
    assert len(rows) == 2
    by_symbol = {str(row["symbol"]): row for row in rows}
    assert by_symbol["AAA.SZ"]["action_hint"] == "buy"
    assert abs(_require_float(by_symbol["AAA.SZ"]["current_position"]) - 0.05) < 1e-9
    assert abs(_require_float(by_symbol["AAA.SZ"]["delta_target_position"]) - 0.03) < 1e-9
    assert bool(by_symbol["AAA.SZ"]["seat_budget_ok"]) is True
    assert str(by_symbol["AAA.SZ"]["seat_action_mode"]) == "active_buy"
    assert _require_float(by_symbol["AAA.SZ"]["cash_reserve_ratio_hint"]) == 0.15
    assert abs(_require_float(by_symbol["AAA.SZ"]["local_urgency_before_rebalance_scheduler"]) - 0.655) < 1e-9
    assert str(by_symbol["AAA.SZ"]["local_urgency_source"]) == "rl_target_gap_v1"
    assert "urgency" not in by_symbol["AAA.SZ"]
    assert "urgency_source" not in by_symbol["AAA.SZ"]
    assert by_symbol["AAA.SZ"]["budget_block_reason"] is None
    assert by_symbol["BBB.SZ"]["action_hint"] == "buy"
    assert _require_float(by_symbol["BBB.SZ"]["target_position"]) == 0.03
    diagnostics = _require_json_dict(out["diagnostics"])
    action_counts = _require_json_dict(diagnostics["action_counts"])
    seat_action_mode_counts = _require_json_dict(diagnostics["seat_action_mode_counts"])
    projection = _require_json_dict(diagnostics["projection"])
    assert action_counts["buy"] == 2
    assert seat_action_mode_counts["active_buy"] == 2
    assert projection["projected_symbol_count"] == 2
    assert diagnostics["seat_symbol_count_source"] == "incumbent_signature"
    assert diagnostics["seat_symbol_count_source_semantics"] == "formal_signature"
    assert projection["projection_loss_status"] == "no_ranked_projection_loss"


def test_rl_serving_runtime_records_projection_loss_diagnostics(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 0.8, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.3, "BBB.SZ": 0.4},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    diagnostics = _require_json_dict(out.get("diagnostics"))
    projection = _require_json_dict(diagnostics.get("projection"))
    assert projection["dropped_ranked_symbol_count"] == 1
    assert projection["projection_loss_status"] == "seat_blocking_new_candidates"
    assert projection["dropped_ranked_symbols_sample"] == ["BBB.SZ"]
    assert abs(_require_float(projection["dropped_ranked_score_sum"]) - 0.9) < 1e-9


def test_rl_serving_runtime_converts_seat_local_targets_to_account_ratios_and_limits_buy_delta(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 1.0,
                    "target_position": 0.4,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 1.0,
                    "target_position": 0.4,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    def _portfolio_context(*, deployable_cash: float, status: str) -> dict[str, object]:
        def _seat(total_capital: float) -> dict[str, object]:
            return {"feature_snapshot": {"total_capital_estimate": total_capital}}

        return {
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        **_seat(45_000.0),
                        "status": status,
                        "deployable_cash": deployable_cash,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 45_000.0,
                        "committed_capital": 0.0,
                    },
                    "stable": _seat(55_000.0),
                    "opportunistic": _seat(55_000.0),
                    "explorer": _seat(45_000.0),
                }
            }
        }

    full_budget = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([10.0] * 80)},
        portfolio_context=_portfolio_context(deployable_cash=45_000.0, status="active"),
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )
    full_budget_row = _require_json_rows(full_budget["rows"])[0]
    assert abs(_require_float(full_budget_row["rl_target_position_seat_local"]) - 0.4) < 1e-9
    assert abs(_require_float(full_budget_row["seat_to_account_position_scale"]) - 0.225) < 1e-9
    assert abs(_require_float(full_budget_row["target_position"]) - 0.09) < 1e-9
    assert str(full_budget_row["seat_action_mode"]) == "active_buy"

    constrained = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.9},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([10.0] * 80)},
        portfolio_context=_portfolio_context(deployable_cash=9_000.0, status="limited"),
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )
    constrained_rows = _require_json_rows(constrained["rows"])
    constrained_row = constrained_rows[0]
    assert abs(_require_float(constrained_row["seat_buy_delta_scale"]) - 0.25) < 1e-9
    assert abs(_require_float(constrained_row["rl_target_position_seat_local_after_budget"]) - 0.1) < 1e-9
    assert abs(_require_float(constrained_row["target_position"]) - 0.0225) < 1e-9
    assert abs(sum(_require_float(row["rl_target_position_seat_local_after_budget"]) for row in constrained_rows) - 0.2) < 1e-9
    assert str(constrained_row["action_hint"]) == "buy"
    assert str(constrained_row["seat_action_mode"]) == "limited_buy"


def test_equal_seat_explicit_position_scale_is_independent_of_other_seats() -> None:
    from zservices.training import rl_serving_runtime as mod

    context = {
        "seat_state_snapshot": {
            "seats": {
                "stable": {
                    "seat_to_account_position_scale": 0.225,
                    "feature_snapshot": {"total_capital_estimate": 45_000.0},
                },
                "trend": {
                    "feature_snapshot": {"total_capital_estimate": 10_000.0},
                },
                "opportunistic": {
                    "feature_snapshot": {"total_capital_estimate": 80_000.0},
                },
                "explorer": {
                    "feature_snapshot": {"total_capital_estimate": 20_000.0},
                },
            }
        }
    }

    scale, account_total, source = mod._resolve_seat_to_account_position_scale(
        portfolio_context=context,
        trader_type="stable",
        seat_total_capital_estimate=45_000.0,
    )

    assert scale == pytest.approx(0.225)
    assert account_total == pytest.approx(200_000.0)
    assert source == "seat_snapshot_explicit_position_scale"


def test_seat_local_reduce_cannot_reverse_to_account_rebalance_buy(monkeypatch) -> None:
    """同一标的在统一比例换算后，rebalancer 不得把席位减仓反向为全账户买入。"""
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_rebalance_scheduler as scheduler,
    )
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.5,
                    "target_position": 0.2,
                    "runtime_max_position_size": 0.4,
                    "target_bucket_id": None,
                }
            ],
        },
    )
    def _seat() -> JsonDict:
        return {"feature_snapshot": {"total_capital_estimate": 50_000.0}}

    rows = _require_json_rows(
        mod.predict_trader_rl_target_rows(
            trader_type="trend",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ"],
            effective_scores={"AAA.SZ": 0.9},
            selection_scores_raw={"AAA.SZ": 0.8},
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
            portfolio_context={
                "seat_state_snapshot": {
                    "seats": {
                        "trend": {
                            **_seat(),
                            "status": "active",
                            "deployable_cash": 35_000.0,
                            "reserved_cash": 0.0,
                            "approved_buying_power": 35_000.0,
                            "committed_capital": 0.0,
                        },
                        "stable": _seat(),
                        "opportunistic": _seat(),
                        "explorer": _seat(),
                    }
                }
            },
            owned_symbol_positions={
                "AAA.SZ": {
                    "shares_total": 1_500.0,
                    "sellable_shares": 1_500.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                }
            },
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )["rows"]
    )
    row = rows[0]
    assert str(row["action_hint"]) == "reduce"
    assert abs(_require_float(row["current_position"]) - 0.075) < 1e-9
    assert abs(_require_float(row["target_position"]) - 0.05) < 1e-9

    _scheduled, diagnostics = scheduler.apply_rebalance_scheduler(
        as_of_date="2026-04-03",
        signals={"AAA.SZ": {**row, "team_score": 0.5}},
        current_position_by_symbol={"AAA.SZ": _require_float(row["current_position"])},
        mode_requested="static_urgency_v1",
        apply_mode_requested="enforce",
        max_trade_fraction_per_day=1.0,
    )
    per_symbol = _require_json_dict(_require_json_dict(diagnostics["per_symbol"])["AAA.SZ"])
    assert _require_float(per_symbol["desired_delta_position"]) < 0.0
    assert _require_float(per_symbol["scheduled_delta_today"]) < 0.0


def test_rl_serving_runtime_explains_budget_block_reason(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 1.0},
        selection_scores_raw={"AAA.SZ": 0.4},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 0.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 0.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    row = _require_json_rows(out["rows"])[0]
    assert str(row["action_hint"]) == "hold"
    assert bool(row["seat_budget_ok"]) is False
    assert str(row["seat_action_mode"]) == "blocked"
    assert str(row["budget_block_reason"]) == "approved_buying_power_exhausted+deployable_cash_exhausted"
    assert _require_float(row["local_urgency_before_rebalance_scheduler"]) <= 0.15


def test_selection_scores_raw_shadow_summary_stays_local_and_attributable(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
                {
                    "symbol": "BBB.SZ",
                    "slot_index": 1,
                    "target_position_ratio_raw": 0.3,
                    "target_position": 0.03,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_selection_scores_raw_shadow_summary(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 1.0, "BBB.SZ": 0.7},
        selection_scores_raw={"AAA.SZ": 0.4, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert str(summary["field_under_test"]) == "selection_scores_raw"
    assert str(summary["shadow_mode"]) == "drop_input_visibility_only"
    assert summary["row_contract_stable"] is True
    assert summary["projection_stable"] is True
    assert summary["action_counts_stable"] is True
    assert summary["seat_action_mode_counts_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "selection_scores_raw_only_affects_diagnostics"


def test_rl_serving_runtime_does_not_mutate_input_symbol_frames(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _mutating_predict(**kwargs):
        frames = dict(kwargs.get("symbol_to_df") or {})
        frame = frames["AAA.SZ"]
        frame["market_env_prob_trend_up"] = 1.0
        frame["gap_up_freq_20d"] = 0.1
        return {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        }

    monkeypatch.setattr(mod, "_predict_live_target_position_ratios", _mutating_predict)

    input_df = _build_price_df([10.0] * 80)
    original_columns = list(input_df.columns)

    out = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": input_df},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert out["status"] == "ready"
    assert list(input_df.columns) == original_columns
    assert "market_env_prob_trend_up" not in input_df.columns
    assert "gap_up_freq_20d" not in input_df.columns


def test_rl_serving_attaches_manifest_bound_market_env_without_mutating_input(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    original_columns = list(input_df.columns)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    market_env_frame = pd.DataFrame(
        {
            **{name: [0.25] * len(trade_dates) for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES},
            "market_env_model_version_id": ["market-v1"] * len(trade_dates),
        },
        index=trade_dates,
    )
    captured: dict[str, object] = {}

    def _load_bound(**kwargs: object) -> tuple[pd.DataFrame, JsonDict]:
        captured.update(kwargs)
        return market_env_frame, {
            "status": "ready",
            "model_version_id": "market-v1",
            "path": "runtime_data/market_env_daily_facts/market-v1.csv",
        }

    monkeypatch.setattr(mod, "_build_market_env_feature_frame_for_symbol_map", _load_bound)
    attached, diag = mod._attach_manifest_bound_market_env_features_for_serving(
        bundle={
            "meta": {
                "enable_market_env_features": True,
                "market_env_model_version_id": "market-v1",
                "market_env_features": {
                    "enabled_effective": True,
                    "index_symbol": "000001.SH",
                    "lookback_days": 120,
                },
            }
        },
        data_manager=object(),
        symbol_to_df={"AAA.SZ": input_df},
        observation_switches={
            "enable_market_env_features": True,
            "enable_market_env_raw_facts": True,
            "enable_market_env_raw_breadth": False,
            "enable_market_env_probe_features": False,
        },
    )

    assert list(input_df.columns) == original_columns
    assert all(name in attached["AAA.SZ"].columns for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert all(float(attached["AAA.SZ"][name].iloc[-1]) == 0.25 for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert diag["status"] == "ready"
    assert diag["model_version_id"] == "market-v1"
    assert captured["market_env_model_version_id"] == "market-v1"


def test_rl_serving_market_env_fails_closed_without_manifest_version() -> None:
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(mod.TraderRlServingRuntimeError, match="market_env_model_version_id_missing"):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    }
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 5)},
            observation_switches={"enable_market_env_features": True},
        )


def test_rl_serving_market_env_fails_closed_when_bound_range_is_not_ready(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            pd.DataFrame(),
            {"status": "bound_range_not_covered_end", "model_version_id": "market-v1"},
        ),
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="market_env_bound_facts_not_ready:bound_range_not_covered_end",
    ):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 5)},
            observation_switches={"enable_market_env_features": True},
        )


def test_rl_serving_market_env_fails_closed_when_bound_middle_date_is_missing(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    market_env_frame = pd.DataFrame(
        {
            **{name: [0.25] * 4 for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES},
            "market_env_model_version_id": ["market-v1"] * 4,
        },
        index=trade_dates.delete(2),
    )
    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            market_env_frame,
            {"status": "ready", "model_version_id": "market-v1", "path": "market-v1.csv"},
        ),
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="market_env_bound_facts_dates_missing:AAA.SZ:2026-01-05",
    ):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": input_df},
            observation_switches={
                "enable_market_env_features": True,
                "enable_market_env_raw_facts": True,
            },
        )


def test_rl_serving_market_env_fails_closed_when_required_feature_is_missing(monkeypatch) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_serving_runtime as mod

    input_df = _build_price_df([10.0] * 5)
    trade_dates = pd.DatetimeIndex(pd.to_datetime(input_df["date"])).normalize()
    missing_feature = D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES[-1]
    market_env_frame = pd.DataFrame(
        {
            **{
                name: [0.25] * len(trade_dates)
                for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
                if name != missing_feature
            },
            "market_env_model_version_id": ["market-v1"] * len(trade_dates),
        },
        index=trade_dates,
    )
    monkeypatch.setattr(
        mod,
        "_build_market_env_feature_frame_for_symbol_map",
        lambda **kwargs: (
            market_env_frame,
            {"status": "ready", "model_version_id": "market-v1", "path": "market-v1.csv"},
        ),
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match=f"features_missing:{missing_feature}"):
        mod._attach_manifest_bound_market_env_features_for_serving(
            bundle={
                "meta": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "market-v1",
                    "market_env_features": {
                        "enabled_effective": True,
                        "index_symbol": "000001.SH",
                        "lookback_days": 120,
                    },
                }
            },
            data_manager=object(),
            symbol_to_df={"AAA.SZ": input_df},
            observation_switches={
                "enable_market_env_features": True,
                "enable_market_env_raw_facts": True,
            },
        )


def test_rl_serving_runtime_sanitizes_portfolio_context_before_live_state(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _capture_live_state(**kwargs):
        captured["portfolio_context"] = kwargs.get("portfolio_context")
        return {"status": "error", "reason": "captured_context"}

    monkeypatch.setattr(mod, "build_live_seat_runtime_state", _capture_live_state)

    with pytest.raises(mod.TraderRlServingRuntimeError, match="captured_context"):
        mod.predict_trader_rl_target_rows(
            trader_type="stable",
            as_of_date="2026-04-03",
            ranked_symbols=["AAA.SZ"],
            effective_scores={"AAA.SZ": 0.8},
            selection_scores_raw={"AAA.SZ": 0.2},
            symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
            portfolio_context={
                "seat_state_snapshot": {
                    "seats": {
                        "stable": {
                            "deployable_cash": 90_000.0,
                            "reserved_cash": 0.0,
                            "approved_buying_power": 90_000.0,
                            "committed_capital": 10_000.0,
                        }
                    }
                },
                "team_gate": {"weights_by_trader": {"stable": 1.2}},
                "market_env_bias": {"mode": "shadow", "status": "ok"},
                "promotion_evidence": {"decision": "hold"},
                "capital_scale_hint": 0.3,
            },
            owned_symbol_positions={},
            registry_path="runtime_data/trader_rl_incumbent_registry.json",
        )

    safe_ctx = captured.get("portfolio_context")
    assert isinstance(safe_ctx, dict)
    assert set(safe_ctx.keys()) == {"seat_state_snapshot"}
    assert "team_gate" not in safe_ctx
    assert "market_env_bias" not in safe_ctx
    assert "promotion_evidence" not in safe_ctx
    assert "capital_scale_hint" not in safe_ctx


def test_rl_serving_runtime_emits_portfolio_context_guard_summary(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    out = mod.predict_trader_rl_target_rows(
        trader_type="trend",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 1.0},
        selection_scores_raw={"AAA.SZ": 0.4},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            },
            "team_gate": {"weights_by_trader": {"trend": 1.1}},
            "market_env_bias": {"mode": "shadow"},
            "promotion_evidence": {"decision": "hold"},
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    diagnostics = _require_json_dict(out.get("diagnostics"))
    guard = _require_json_dict(diagnostics.get("portfolio_context_guard"))
    assert str(guard.get("policy") or "") == "seat_state_snapshot_only_v1"
    assert guard.get("kept_keys") == ["seat_state_snapshot"]
    assert guard.get("input_keys") == ["market_env_bias", "promotion_evidence", "seat_state_snapshot", "team_gate"]
    assert guard.get("dropped_keys") == ["market_env_bias", "promotion_evidence", "team_gate"]
    assert guard.get("dropped_terminal_like_keys") == ["market_env_bias", "promotion_evidence", "team_gate"]


def test_portfolio_context_guard_marks_posterior_and_order_outputs_as_terminal_like() -> None:
    from zservices.training import rl_serving_runtime as mod

    guard = mod.build_portfolio_context_guard_summary(
        {
            "seat_state_snapshot": {"seats": {"stable": {}}},
            "posterior_scale": 1.05,
            "posterior_shrink": 0.9,
            "position_sizing": {"mode_effective": "bayes_kelly"},
            "policy_entry_score": 0.7,
            "final_target_position": 0.12,
            "desired_delta_position": 0.07,
            "scheduled_target_today": 0.03,
            "orders": [{"symbol": "AAA.SZ", "action": "buy"}],
            "positions": {"AAA.SZ": {"shares": 100}},
            "reward": 1.0,
            "observation": {"leak": True},
            "action_space": ["hold", "buy"],
            "training_label": "leaked_label",
            "serving_default_inputs": {"schema": "leaked"},
        }
    )

    assert guard["kept_keys"] == ["seat_state_snapshot"]
    assert guard["dropped_keys"] == [
        "action_space",
        "desired_delta_position",
        "final_target_position",
        "observation",
        "orders",
        "policy_entry_score",
        "position_sizing",
        "positions",
        "posterior_scale",
        "posterior_shrink",
        "reward",
        "scheduled_target_today",
        "serving_default_inputs",
        "training_label",
    ]
    assert guard["dropped_terminal_like_keys"] == [
        "action_space",
        "desired_delta_position",
        "final_target_position",
        "observation",
        "orders",
        "policy_entry_score",
        "position_sizing",
        "positions",
        "posterior_scale",
        "posterior_shrink",
        "reward",
        "scheduled_target_today",
        "serving_default_inputs",
        "training_label",
    ]


def test_selection_scores_raw_shadow_summary_stays_stable_when_predictor_mutates_local_frames(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )

    def _mutating_predict(**kwargs):
        frames = dict(kwargs.get("symbol_to_df") or {})
        frame = frames["AAA.SZ"]
        frame["market_env_prob_trend_up"] = 1.0
        frame["gap_up_freq_20d"] = 0.1
        return {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        }

    monkeypatch.setattr(mod, "_predict_live_target_position_ratios", _mutating_predict)

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_selection_scores_raw_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 0


def test_effective_scores_shadow_summary_allows_only_post_processing_differences(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
            "manifest_path": "runtime_data/training_runs/demo/manifest.json",
            "observation_contract": {"feature_count": 10},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "seat_target_position_buckets": [0.0, 0.5, 1.0],
            "model": object(),
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.8,
                    "target_position": 0.08,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                },
            ],
        },
    )

    baseline = mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    summary = mod.build_effective_scores_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.3},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert str(summary["field_under_test"]) == "effective_scores"
    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["difference_symbol_count"]) == 1
    assert _require_int(summary["allowed_difference_symbol_count"]) == 1
    assert _require_int(summary["unexpected_difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "effective_scores_affects_post_processing_only"
    assert summary["projection_stable"] is True
    assert summary["action_counts_stable"] is True
    assert summary["seat_action_mode_counts_stable"] is True
    diff_example = _require_json_rows(summary["difference_examples"])[0]
    assert set(_require_object_list(diff_example["diff_fields"])).issubset(
        {"confidence", "effective_selection_score", "raw_strength"}
    )
    stable_fields = {
        "action_hint",
        "current_position",
        "delta_target_position",
        "seat_action_mode",
        "target_position",
        "target_position_ratio_raw",
        "local_urgency_before_rebalance_scheduler",
    }
    baseline_row = _require_json_dict(diff_example["baseline"])
    shadow_row = _require_json_dict(diff_example["shadow"])
    for field in stable_fields:
        assert baseline_row[field] == shadow_row[field]
    assert diff_example["unexpected_diff_fields"] == []


def test_effective_scores_rank_based_shadow_summary_uses_ranked_order(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    def _shadow_predict(**kwargs):
        effective_scores = dict(kwargs.get("effective_scores") or {})
        captured["effective_scores"] = dict(effective_scores)
        rows = []
        for symbol in list(kwargs.get("ranked_symbols") or []):
            rows.append(
                {
                    "symbol": str(symbol),
                    "slot_index": len(rows),
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "target_bucket_id": None,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "action_hint": "buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "budget_block_reason": None,
                    "approved_buying_power": 90000.0,
                    "deployable_cash": 90000.0,
                    "confidence": float(effective_scores.get(str(symbol), 0.0)),
                    "local_urgency_before_rebalance_scheduler": 0.75,
                    "local_urgency_source": "rl_target_gap_v1",
                    "raw_strength": float(effective_scores.get(str(symbol), 0.0)),
                    "effective_selection_score": float(effective_scores.get(str(symbol), 0.0)),
                    "has_position": False,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "reasoning": "demo",
                }
            )
        return {
            "status": "ready",
            "rows": list(rows),
            "diagnostics": {
                "status": "ready",
                "projection": {
                    "status": "ready",
                    "held_symbol_count": 0,
                    "projected_symbol_count": 2,
                    "seat_symbol_count": 2,
                    "held_symbols": [],
                    "ranked_symbol_count": 2,
                    "new_candidate_slots_available": 2,
                    "selected_ranked_symbol_count": 2,
                    "dropped_ranked_symbol_count": 0,
                    "dropped_ranked_symbols_sample": [],
                    "projection_loss_status": "none",
                },
                "action_counts": {"buy": 2},
                "seat_action_mode_counts": {"active_buy": 2},
            },
        }

    monkeypatch.setattr(mod, "predict_trader_rl_target_rows", _shadow_predict)

    baseline = {
        "status": "ready",
        "rows": [
            {
                "symbol": "AAA.SZ",
                "slot_index": 0,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.6,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.6,
                "effective_selection_score": 0.6,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            },
            {
                "symbol": "BBB.SZ",
                "slot_index": 1,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.4,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.4,
                "effective_selection_score": 0.4,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            },
        ],
        "diagnostics": {
            "status": "ready",
            "projection": {
                "status": "ready",
                "held_symbol_count": 0,
                "projected_symbol_count": 2,
                "seat_symbol_count": 2,
                "held_symbols": [],
                "ranked_symbol_count": 2,
                "new_candidate_slots_available": 2,
                "selected_ranked_symbol_count": 2,
                "dropped_ranked_symbol_count": 0,
                "dropped_ranked_symbols_sample": [],
                "projection_loss_status": "none",
            },
            "action_counts": {"buy": 2},
            "seat_action_mode_counts": {"active_buy": 2},
        },
    }

    summary = mod.build_effective_scores_rank_based_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["AAA.SZ", "BBB.SZ"],
        effective_scores={"AAA.SZ": 0.6, "BBB.SZ": 0.4},
        selection_scores_raw={"AAA.SZ": 0.3, "BBB.SZ": 0.2},
        symbol_to_df={
            "AAA.SZ": _build_price_df([10.0] * 80),
            "BBB.SZ": _build_price_df([20.0] * 80),
        },
        portfolio_context={"seat_state_snapshot": {"seats": {"stable": {}}}},
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert captured["effective_scores"] == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}
    assert str(summary["field_under_test"]) == "effective_scores"
    assert str(summary["effective_scores_replacement_policy"]) == "rank_based_effective_score_v1"
    assert str(summary["shadow_effective_scores_source"]) == "rank_based_effective_score_v1"
    assert summary["row_contract_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert _require_int(summary["unexpected_difference_symbol_count"]) == 0
    assert str(summary["attribution_hint"]) == "effective_scores_replaced_by_rank_based_effective_score_v1"


def test_effective_scores_rank_based_candidate_scores_are_direct_rank_conversion() -> None:
    from zservices.training import rl_serving_runtime as mod

    scores = mod.derive_effective_scores_rank_based_candidate_scores(
        ranked_symbols=["AAA.SZ", "BBB.SZ", "AAA.SZ", ""],
    )

    assert scores == {"AAA.SZ": 1.0, "BBB.SZ": 0.5}


def test_effective_scores_rank_based_candidate_scores_empty_input_returns_empty_scores() -> None:
    from zservices.training import rl_serving_runtime as mod

    scores = mod.derive_effective_scores_rank_based_candidate_scores(
        ranked_symbols=["", "  "],
    )

    assert scores == {}
    assert mod.derive_effective_scores_rank_based_candidate_scores(ranked_symbols=None) == {}


def test_ranked_symbols_shadow_summary_uses_deterministic_shadow_order(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    def _shadow_predict(**kwargs):
        captured["ranked_symbols"] = list(kwargs.get("ranked_symbols") or [])
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position": 0.05,
                    "target_position_ratio_raw": 0.5,
                    "target_bucket_id": None,
                    "current_position": 0.0,
                    "delta_target_position": 0.05,
                    "action_hint": "buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "budget_block_reason": None,
                    "approved_buying_power": 90000.0,
                    "deployable_cash": 90000.0,
                    "confidence": 0.85,
                    "local_urgency_before_rebalance_scheduler": 0.75,
                    "local_urgency_source": "rl_target_gap_v1",
                    "raw_strength": 0.85,
                    "effective_selection_score": 0.9,
                    "has_position": False,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "reasoning": "demo",
                }
            ],
            "diagnostics": {
                "status": "ready",
                "projection": {
                    "status": "ready",
                    "held_symbol_count": 0,
                    "projected_symbol_count": 1,
                    "seat_symbol_count": 1,
                    "held_symbols": [],
                    "ranked_symbol_count": 2,
                    "new_candidate_slots_available": 1,
                    "selected_ranked_symbol_count": 1,
                    "dropped_ranked_symbol_count": 1,
                    "dropped_ranked_symbols_sample": ["BBB.SZ"],
                    "projection_loss_status": "seat_blocking_new_candidates",
                },
                "action_counts": {"buy": 1},
                "seat_action_mode_counts": {"active_buy": 1},
            },
        }

    monkeypatch.setattr(mod, "predict_trader_rl_target_rows", _shadow_predict)

    baseline = {
        "status": "ready",
        "rows": [
            {
                "symbol": "AAA.SZ",
                "slot_index": 0,
                "target_position": 0.05,
                "target_position_ratio_raw": 0.5,
                "target_bucket_id": None,
                "current_position": 0.0,
                "delta_target_position": 0.05,
                "action_hint": "buy",
                "seat_action_mode": "active_buy",
                "seat_state_applied": True,
                "seat_budget_ok": True,
                "budget_block_reason": None,
                "approved_buying_power": 90000.0,
                "deployable_cash": 90000.0,
                "confidence": 0.85,
                "local_urgency_before_rebalance_scheduler": 0.75,
                "local_urgency_source": "rl_target_gap_v1",
                "raw_strength": 0.85,
                "effective_selection_score": 0.9,
                "has_position": False,
                "sellable_shares": 0.0,
                "locked_shares_today": 0.0,
                "avg_cost": 0.0,
                "reasoning": "demo",
            }
        ],
        "diagnostics": {
            "status": "ready",
            "projection": {
                "status": "ready",
                "held_symbol_count": 0,
                "projected_symbol_count": 1,
                "seat_symbol_count": 1,
                "held_symbols": [],
                "ranked_symbol_count": 2,
                "new_candidate_slots_available": 1,
                "selected_ranked_symbol_count": 1,
                "dropped_ranked_symbol_count": 1,
                "dropped_ranked_symbols_sample": ["BBB.SZ"],
                "projection_loss_status": "seat_blocking_new_candidates",
            },
            "action_counts": {"buy": 1},
            "seat_action_mode_counts": {"active_buy": 1},
        },
    }

    summary = mod.build_ranked_symbols_shadow_summary(
        trader_type="stable",
        as_of_date="2026-04-03",
        ranked_symbols=["ZZZ.SZ", "AAA.SZ"],
        effective_scores={"AAA.SZ": 0.9, "BBB.SZ": 0.5},
        selection_scores_raw={"AAA.SZ": 0.2, "BBB.SZ": 0.1},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80), "BBB.SZ": _build_price_df([8.0] * 80)},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 90_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 90_000.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
        baseline_result=baseline,
    )

    assert captured["ranked_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert str(summary["field_under_test"]) == "ranked_symbols"
    assert summary["row_contract_stable"] is True
    assert summary["projection_stable"] is True
    assert summary["local_shadow_passed"] is True
    assert str(summary["shadow_ranked_symbols_source"]) == "effective_scores_then_selection_scores_raw_then_symbol"
    assert _require_object_list(summary["shadow_ranked_symbols_sample"]) == ["AAA.SZ", "BBB.SZ"]
    assert str(summary["attribution_hint"]) == "ranked_symbols_replaced_by_deterministic_shadow_order"


def test_build_runtime_env_applies_schema_profile_switches_without_explicit_enable_keys(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            "window_size": 30,
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {"feature_count": 501},
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["enable_fundamental"] is False
    assert captured["enable_sector_features"] is True
    assert captured["enable_sector_weak_moneyflow_features"] is False
    assert captured["enable_cyq_features"] is True
    assert captured["enable_market_env_features"] is True
    assert captured["enable_market_env_probe_features"] is False
    assert captured["enable_stock_behavior_features"] is True


def test_build_runtime_env_prefers_manifest_observation_contract_switches(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v1",
            "window_size": 30,
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {
            "feature_count": 597,
            "enable_fundamental": False,
            "enable_sector_features": True,
            "enable_sector_weak_moneyflow_features": False,
            "enable_sector_raw_facts": False,
            "enable_cyq_features": True,
            "enable_market_env_features": True,
            "enable_market_env_probe_features": False,
            "enable_market_env_raw_facts": True,
            "enable_market_env_raw_breadth": False,
            "enable_stock_behavior_features": True,
            "enable_distribution_risk_candidate_features": True,
            "feature_group_counts": {
                "technical": 23,
                "sector": 13,
                "cyq": 4,
                "market_env": 16,
                "stock_behavior": 5,
                "distribution_risk_candidate": 6,
                "portfolio": 5,
            },
        },
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["enable_sector_features"] is True
    assert captured["enable_sector_weak_moneyflow_features"] is False
    assert captured["enable_sector_raw_facts"] is False
    assert captured["enable_cyq_features"] is True
    assert captured["enable_market_env_features"] is True
    assert captured["enable_market_env_raw_facts"] is True
    assert captured["enable_market_env_raw_breadth"] is False
    assert captured["enable_stock_behavior_features"] is True
    assert captured["enable_distribution_risk_candidate_features"] is True


def test_build_runtime_env_defaults_window_size_to_current_course_window(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    captured: dict[str, object] = {}

    class _FakeSeatPortfolioEnv:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

        def reset(self, *args, **kwargs):
            return None

    monkeypatch.setattr(mod, "_SeatPortfolioEnv", _FakeSeatPortfolioEnv)

    bundle = {
        "entry": {"trader_type": "explorer", "artifact_id": "artifact-demo"},
        "meta": {
            "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"},
        "manifest_path": "runtime_data/training_runs/demo/manifest.json",
        "observation_contract": {"feature_count": 501},
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    mod._build_runtime_env(
        bundle=bundle,
        active_symbols=["AAA.SZ"],
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        initial_balance=100000.0,
    )

    assert captured["window_size"] == 20


def test_predict_live_target_position_ratios_uses_runtime_max_position_size(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    class _FixedTargetModel:
        def predict(self, _obs, deterministic: bool = True):
            return np.asarray([0.4], dtype=np.float32), None

    monkeypatch.setattr(
        mod,
        "_extract_runtime_risk_meta_from_env",
        lambda _env: {
            "max_position_size": 0.35,
            "buy_step_ratio": 0.2,
            "runtime_state_status": "updated",
            "runtime_state_error": None,
        },
    )
    meta = {
        "window_size": 20,
        "seed": 42,
        "state_standardization_mode": "window",
    }
    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
    }
    contract = mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-risk-meta-test"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": _FixedTargetModel(),
    }

    out = mod._predict_live_target_position_ratios(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        live_state={"total_capital_estimate": 100_000.0},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
    )

    row = _require_json_rows(out["slot_rows"])[0]
    assert row["symbol"] == "AAA.SZ"
    assert abs(_require_float(row["target_position_ratio_raw"]) - 0.4) < 1e-6
    assert abs(_require_float(row["runtime_max_position_size"]) - 0.35) < 1e-6
    assert abs(_require_float(row["target_position"]) - (0.35 * 0.4)) < 1e-6


def test_deterministically_migrated_model_rejects_partial_active_slots() -> None:
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match="deterministic_observation_migration_requires_full_active_slots:actual=7:expected=8",
    ):
        mod._predict_live_target_position_ratios(
            bundle={
                "entry": {"trader_type": "stable"},
                "meta": {
                    "deterministic_observation_migration": {
                        "requires_full_active_slots": True,
                    }
                },
                "seat_symbol_count": 8,
            },
            active_symbols=[f"{index:06d}.SZ" for index in range(7)],
            live_state={},
            symbol_to_df={},
        )


def test_predict_trader_rl_target_rows_attaches_distribution_risk_candidate_features(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    called: dict[str, object] = {}

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "meta": {"window_size": 20, "seed": 7},
            "observation_contract": {
                "feature_count": 10,
                "enable_distribution_risk_candidate_features": True,
                "feature_group_counts": {"distribution_risk_candidate": 6},
            },
            "runtime_root": "runtime_data",
            "seat_symbol_count": 1,
            "manifest_path": "runtime_data/training_runs/rl_stable_demo/manifest.json",
            "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
        },
    )
    monkeypatch.setattr(
        mod,
        "_attach_distribution_risk_candidate_features_for_serving",
        lambda **kwargs: called.update(kwargs) or dict(kwargs.get("symbol_to_df") or {}),
    )
    monkeypatch.setattr(
        mod,
        "build_live_seat_runtime_state",
        lambda **kwargs: {
            "status": "ready",
            "active_symbols": ["AAA.SZ"],
            "projection": {},
            "position_rows": {},
            "approved_buying_power": 0.0,
            "deployable_cash": 0.0,
            "total_capital_estimate": 100000.0,
            "balance_cash": 100000.0,
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position": 0.0,
                    "target_position_ratio_raw": 0.0,
                    "runtime_max_position_size": 0.5,
                    "target_bucket_id": None,
                }
            ],
            "observation_feature_count": 10,
        },
    )

    mod.predict_trader_rl_target_rows(
        trader_type="stable",
        as_of_date="2026-05-29",
        ranked_symbols=["AAA.SZ"],
        effective_scores={"AAA.SZ": 0.8},
        selection_scores_raw={"AAA.SZ": 0.7},
        symbol_to_df={"AAA.SZ": _build_price_df([10.0] * 80)},
        portfolio_context={},
        owned_symbol_positions={},
        registry_path="runtime_data/trader_rl_incumbent_registry.json",
    )

    assert str(called.get("runtime_root") or "") == "runtime_data"
    called_symbol_to_df = called.get("symbol_to_df")
    assert isinstance(called_symbol_to_df, dict)
    assert list(called_symbol_to_df.keys()) == ["AAA.SZ"]


def test_build_runtime_env_observation_uses_seat_native_market_state_full_vector() -> None:
    from strategies.ai_traders.trader_stable_observation import build_symbol_market_observation_view
    from zservices.training import rl_serving_runtime as mod

    close = np.asarray([10.0 + i * 0.1 for i in range(80)], dtype=float)
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": pd.date_range("2026-01-01", periods=len(close), freq="B"),
                "open": close,
                "high": close + 0.2,
                "low": close - 0.2,
                "close": close,
                "volume": np.full(len(close), 1_000_000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.linspace(-0.1, 0.1, len(close)),
                "macdsignal": np.zeros(len(close)),
                "macdhist": np.zeros(len(close)),
                "rsi14": np.full(len(close), 50.0),
                "slowk": np.full(len(close), 50.0),
                "slowd": np.full(len(close), 50.0),
                "fastj": np.full(len(close), 50.0),
                "upperband": close + 1.0,
                "middleband": close,
                "lowerband": close - 1.0,
                "volume_ma5": np.full(len(close), 1_000_000.0),
                "volume_ma10": np.full(len(close), 1_000_000.0),
            }
        )
    }
    meta = {
        "window_size": 20,
        "seed": 42,
        "state_standardization_mode": "window",
    }
    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "target_position_bucket",
        "seat_symbol_count": 1,
    }
    contract = mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-demo"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "target_position_bucket",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }

    helper_env = mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        symbol_to_df=dict(symbol_to_df),
        initial_balance=100_000.0,
    )
    assert helper_env._frozen_runtime_risk_state is None
    assert helper_env._frozen_training_market_env_labels is None
    helper_obs = helper_env._build_state()
    helper_view = build_symbol_market_observation_view(
        data=symbol_to_df["AAA.SZ"],
        current_step=0,
        window_size=20,
        enable_sector_features=False,
        enable_sector_weak_moneyflow_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        state_standardization_mode="window",
    )
    helper_market_state = np.asarray(helper_view["market_state"], dtype=np.float32)
    mod._assert_observation_vector_matches_contract(
        stage="rl_serving:test",
        observation_contract=dict(contract),
        observation=helper_obs,
        source="seat_portfolio_env_live_state",
    )

    helper_observation_shape = helper_env.observation_space.shape
    assert helper_observation_shape is not None
    assert helper_obs.shape == tuple(helper_observation_shape)
    np.testing.assert_allclose(helper_obs[: len(helper_market_state)], helper_market_state, rtol=1e-6, atol=1e-6)


def test_training_and_serving_seat_env_snapshots_match_for_same_empty_seat_world() -> None:
    from zservices.training import rl_serving_runtime as serving_mod
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime import (
        _extract_runtime_risk_meta_from_env,
        _SeatPortfolioEnv,
    )

    close_a = np.asarray([10.0 + i * 0.05 for i in range(80)], dtype=float)
    close_b = np.asarray([20.0 + i * 0.08 for i in range(80)], dtype=float)
    dates = pd.date_range("2026-01-01", periods=len(close_a), freq="B")
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close_a,
                "high": close_a + 0.2,
                "low": close_a - 0.2,
                "close": close_a,
                "volume": np.full(len(close_a), 1_000_000.0),
                "ma5": close_a,
                "ma10": close_a,
                "ma20": close_a,
                "ma60": close_a,
                "macd": np.linspace(-0.1, 0.1, len(close_a)),
                "macdsignal": np.zeros(len(close_a)),
                "macdhist": np.zeros(len(close_a)),
                "rsi14": np.full(len(close_a), 50.0),
                "slowk": np.full(len(close_a), 50.0),
                "slowd": np.full(len(close_a), 50.0),
                "fastj": np.full(len(close_a), 50.0),
                "upperband": close_a + 1.0,
                "middleband": close_a,
                "lowerband": close_a - 1.0,
                "volume_ma5": np.full(len(close_a), 1_000_000.0),
                "volume_ma10": np.full(len(close_a), 1_000_000.0),
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close_b,
                "high": close_b + 0.2,
                "low": close_b - 0.2,
                "close": close_b,
                "volume": np.full(len(close_b), 1_000_000.0),
                "ma5": close_b,
                "ma10": close_b,
                "ma20": close_b,
                "ma60": close_b,
                "macd": np.linspace(-0.05, 0.05, len(close_b)),
                "macdsignal": np.zeros(len(close_b)),
                "macdhist": np.zeros(len(close_b)),
                "rsi14": np.full(len(close_b), 50.0),
                "slowk": np.full(len(close_b), 50.0),
                "slowd": np.full(len(close_b), 50.0),
                "fastj": np.full(len(close_b), 50.0),
                "upperband": close_b + 1.0,
                "middleband": close_b,
                "lowerband": close_b - 1.0,
                "volume_ma5": np.full(len(close_b), 1_000_000.0),
                "volume_ma10": np.full(len(close_b), 1_000_000.0),
            }
        ),
    }
    window_size = 20
    seat_symbol_count = 2
    initial_balance = 100_000.0
    meta = {
        "window_size": window_size,
        "seed": 42,
        "state_standardization_mode": "window",
        "action_space_family": "continuous_target_position",
    }
    profile = serving_mod._resolve_observation_profile(dict(meta))
    training_env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df),
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id="stable_rl_serving",
        seed=42,
        seat_symbol_count=seat_symbol_count,
        action_space_family="continuous_target_position",
        disable_dynamic_risk_scaling=False,
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(profile.get("enable_market_env_raw_breadth")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        reward_mode="net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
        risk_pressure_reward_scale=0.0,
        target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
        state_standardization_mode="window",
    )
    _reset_obs, training_reset_info = training_env.reset(
        seed=0,
        options={"fixed_active_symbols": ["AAA.SZ", "BBB.SZ"]},
    )
    training_active_symbols = _require_str_list(training_reset_info.get("symbols"))
    training_latest_start = min(
        max(0, int(len(training_env._get_or_create_symbol_env(sym).data)) - int(training_env._window_size))
        for sym in training_env._active_symbols
    )
    training_env._current_step = int(training_latest_start)
    training_obs = np.asarray(training_env._build_state(), dtype=np.float32)
    training_risk_meta = _extract_runtime_risk_meta_from_env(training_env._get_or_create_symbol_env("AAA.SZ"))

    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": seat_symbol_count,
    }
    contract = serving_mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-snapshot"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": seat_symbol_count,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }
    live_state = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date="2026-04-03",
        symbol_to_df=dict(symbol_to_df),
        ranked_symbols=list(training_active_symbols),
        owned_symbol_positions={},
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": initial_balance,
                        "reserved_cash": 0.0,
                        "approved_buying_power": initial_balance,
                        "committed_capital": 0.0,
                    }
                }
            }
        },
        seat_symbol_count=seat_symbol_count,
    )

    assert live_state["status"] == "ready"
    assert _require_str_list(live_state.get("active_symbols")) == training_active_symbols

    serving_env = serving_mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=list(training_active_symbols),
        symbol_to_df=dict(symbol_to_df),
        initial_balance=initial_balance,
    )
    apply_live_state_to_seat_env(env=serving_env, live_state=dict(live_state))
    latest_start = min(
        max(0, int(len(serving_env._get_or_create_symbol_env(sym).data)) - int(serving_env._window_size))
        for sym in serving_env._active_symbols
    )
    serving_env._current_step = int(latest_start)
    serving_obs = np.asarray(serving_env._build_state(), dtype=np.float32)
    serving_risk_meta = _extract_runtime_risk_meta_from_env(serving_env._get_or_create_symbol_env("AAA.SZ"))

    serving_mod._assert_observation_vector_matches_contract(
        stage="rl_serving:test_snapshot_alignment",
        observation_contract=dict(contract),
        observation=serving_obs,
        source="seat_portfolio_env_live_state",
    )

    assert serving_obs.shape == training_obs.shape
    training_observation_shape = training_env.observation_space.shape
    serving_observation_shape = serving_env.observation_space.shape
    assert training_observation_shape is not None
    assert serving_observation_shape is not None
    assert tuple(training_observation_shape) == tuple(training_obs.shape)
    assert tuple(serving_observation_shape) == tuple(serving_obs.shape)
    assert str(live_state.get("status") or "") == "ready"
    assert live_state.get("positions") == {"AAA.SZ": 0.0, "BBB.SZ": 0.0}
    assert live_state.get("avg_costs") == {"AAA.SZ": 0.0, "BBB.SZ": 0.0}
    assert _require_float(live_state.get("balance_cash")) == initial_balance
    assert serving_risk_meta == training_risk_meta
    np.testing.assert_allclose(serving_obs, training_obs, rtol=1e-6, atol=1e-6)

    noop_action = np.asarray([0.0, 0.0], dtype=np.float32)
    training_next_obs, training_reward, training_terminated, training_truncated, training_step_info = training_env.step(
        noop_action
    )
    serving_next_obs, serving_reward, serving_terminated, serving_truncated, serving_step_info = serving_env.step(
        noop_action
    )

    assert bool(serving_terminated) is bool(training_terminated)
    assert bool(serving_truncated) is bool(training_truncated)
    assert float(serving_reward) == float(training_reward)
    np.testing.assert_allclose(serving_next_obs, training_next_obs, rtol=1e-6, atol=1e-6)
    for key in ("turnover_value", "invalid_action_count", "trade_count", "estimated_fee_value"):
        assert serving_step_info.get(key) == training_step_info.get(key)
    assert _require_object_list(serving_step_info.get("trades")) == _require_object_list(
        training_step_info.get("trades")
    )


def test_training_and_serving_seat_env_snapshots_match_for_same_held_position_world() -> None:
    from zservices.training import rl_serving_runtime as serving_mod
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime import _SeatPortfolioEnv

    close = np.asarray([10.0] * 80, dtype=float)
    dates = pd.date_range("2026-01-01", periods=len(close), freq="B")
    symbol_to_df = {
        "AAA.SZ": pd.DataFrame(
            {
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(close), 1_000_000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(close)),
                "macdsignal": np.zeros(len(close)),
                "macdhist": np.zeros(len(close)),
                "rsi14": np.full(len(close), 50.0),
                "slowk": np.full(len(close), 50.0),
                "slowd": np.full(len(close), 50.0),
                "fastj": np.full(len(close), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(close), 1_000_000.0),
                "volume_ma10": np.full(len(close), 1_000_000.0),
            }
        )
    }
    window_size = 20
    initial_balance = 10_000.0
    meta = {
        "window_size": window_size,
        "seed": 42,
        "state_standardization_mode": "window",
        "action_space_family": "continuous_target_position",
    }
    profile = serving_mod._resolve_observation_profile(dict(meta))
    training_env = _SeatPortfolioEnv(
        symbol_to_df=dict(symbol_to_df),
        window_size=window_size,
        initial_balance=initial_balance,
        trader_id="stable_rl_serving",
        seed=42,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        disable_dynamic_risk_scaling=False,
        enable_fundamental=bool(profile.get("enable_fundamental")),
        enable_sector_features=bool(profile.get("enable_sector_features")),
        enable_sector_weak_moneyflow_features=bool(profile.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
        enable_cyq_features=bool(profile.get("enable_cyq_features")),
        enable_market_env_features=bool(profile.get("enable_market_env_features")),
        enable_market_env_probe_features=bool(profile.get("enable_market_env_probe_features")),
        enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
        enable_market_env_raw_breadth=bool(profile.get("enable_market_env_raw_breadth")),
        enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
        reward_mode="net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
        risk_pressure_reward_scale=0.0,
        target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
        state_standardization_mode="window",
    )
    _obs, info = training_env.reset(seed=0, options={"fixed_active_symbols": ["AAA.SZ"]})
    assert _require_str_list(info.get("symbols")) == ["AAA.SZ"]

    as_of_date = "2026-04-03"
    training_env._balance = 8_000.0
    training_env._positions = {"AAA.SZ": 200.0}
    training_env._avg_costs = {"AAA.SZ": 9.0}
    training_env._purchase_dates = {
        "AAA.SZ": [
            (pd.Timestamp("2026-03-27"), 120.0),
            (pd.Timestamp(as_of_date), 80.0),
        ]
    }
    latest_start = min(
        max(0, int(len(training_env._get_or_create_symbol_env(sym).data)) - int(training_env._window_size))
        for sym in training_env._active_symbols
    )
    training_env._current_step = int(latest_start)
    training_obs = np.asarray(training_env._build_state(), dtype=np.float32)

    signature = {
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
    }
    contract = serving_mod._resolve_observation_contract(meta=dict(meta), signature=dict(signature))
    bundle = {
        "entry": {"trader_type": "stable", "artifact_id": "artifact-snapshot-held"},
        "meta": dict(meta),
        "signature": dict(signature),
        "observation_contract": dict(contract),
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 1,
        "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        "model": object(),
    }
    live_state = build_live_seat_runtime_state(
        trader_type="stable",
        as_of_date=as_of_date,
        symbol_to_df=dict(symbol_to_df),
        ranked_symbols=["AAA.SZ"],
        owned_symbol_positions={
            "AAA.SZ": {
                "shares_total": 200.0,
                "sellable_shares": 120.0,
                "locked_shares_today": 80.0,
                "avg_cost": 9.0,
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "stable": {
                        "deployable_cash": 7_000.0,
                        "reserved_cash": 1_000.0,
                        "approved_buying_power": 8_000.0,
                        "committed_capital": 2_000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )

    assert live_state["status"] == "ready"
    assert live_state.get("positions") == {"AAA.SZ": 200.0}
    assert live_state.get("avg_costs") == {"AAA.SZ": 9.0}
    assert _require_float(live_state.get("balance_cash")) == 8_000.0
    purchase_dates = _require_json_dict(live_state.get("purchase_dates"))
    assert _require_object_list(purchase_dates.get("AAA.SZ")) == [
        (pd.Timestamp("2026-03-29"), 120.0),
        (pd.Timestamp("2026-04-03"), 80.0),
    ]

    serving_env = serving_mod._build_runtime_env(
        bundle=dict(bundle),
        active_symbols=["AAA.SZ"],
        symbol_to_df=dict(symbol_to_df),
        initial_balance=10_000.0,
    )
    apply_live_state_to_seat_env(env=serving_env, live_state=dict(live_state))
    latest_start = min(
        max(0, int(len(serving_env._get_or_create_symbol_env(sym).data)) - int(serving_env._window_size))
        for sym in serving_env._active_symbols
    )
    serving_env._current_step = int(latest_start)
    serving_obs = np.asarray(serving_env._build_state(), dtype=np.float32)

    assert serving_env._positions == training_env._positions
    assert serving_env._avg_costs == training_env._avg_costs
    assert float(serving_env._balance) == float(training_env._balance)
    assert serving_obs.shape == training_obs.shape
    np.testing.assert_allclose(serving_obs, training_obs, rtol=1e-6, atol=1e-6)


def test_load_serving_bundle_fail_closed_on_signature_mismatch(tmp_path) -> None:
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_trend_demo" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        """
{
  "metadata": {
    "model_compatibility_signature": {
      "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
      "feature_set_id": "feature_set_actual",
      "env_family": "seat_portfolio_v1",
      "action_space_family": "continuous_target_position",
      "seat_symbol_count": 10
    }
  }
}
        """.strip(),
        encoding="utf-8",
    )

    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        f"""
{{
  "incumbents": {{
    "trend": {{
      "artifact_id": "artifact-trend-demo",
      "manifest_path": "{manifest_path.as_posix()}",
      "signature": {{
        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
        "feature_set_id": "feature_set_registry",
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 10
      }}
    }}
  }}
}}
        """.strip(),
        encoding="utf-8",
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match="signature_mismatch:feature_set_id"):
        mod._load_serving_bundle(
            trader_type="trend",
            registry_path=registry_path,
        )


def test_load_serving_bundle_fail_closed_on_non_current_formal_observation_schema(tmp_path) -> None:
    from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_trend_demo" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        """
{
  "metadata": {
    "model_compatibility_signature": {
      "observation_schema_version": "d1_observation_v9_sector13",
      "feature_set_id": "feature_set_legacy",
      "env_family": "seat_portfolio_v1",
      "action_space_family": "continuous_target_position",
      "seat_symbol_count": 8
    }
  }
}
        """.strip(),
        encoding="utf-8",
    )

    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        f"""
{{
  "incumbents": {{
    "trend": {{
      "artifact_id": "artifact-trend-demo",
      "manifest_path": "{manifest_path.as_posix()}",
      "signature": {{
        "observation_schema_version": "d1_observation_v9_sector13",
        "feature_set_id": "feature_set_legacy",
        "env_family": "seat_portfolio_v1",
        "action_space_family": "continuous_target_position",
        "seat_symbol_count": 8
      }}
    }}
  }}
}}
        """.strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match=(
            "unsupported_formal_observation_schema_version:"
            "d1_observation_v9_sector13:"
            f"expected={get_formal_rl_observation_schema_version('trend')}"
        ),
    ):
        mod._load_serving_bundle(
            trader_type="trend",
            registry_path=registry_path,
        )


def test_formal_serving_rejects_retired_v10_even_when_rollback_is_requested() -> None:
    from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version
    from zservices.training import rl_serving_runtime as mod

    with pytest.raises(
        mod.TraderRlServingRuntimeError,
        match=(
            "unsupported_formal_observation_schema_version:"
            "d1_observation_v10_3_raw_env_sector_facts:"
            f"expected={get_formal_rl_observation_schema_version('trend')}"
        ),
    ):
        mod._validate_formal_serving_observation_schema(
            signature_summary={
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"
            },
            trader_type="trend",
        )


def test_rl_serving_runtime_opportunistic_research_candidate_a_can_override_hold(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "manifest_path": "runtime_data/training_runs/rl_opp_demo/manifest.json",
            "entry": {"artifact_id": "artifact-opp-demo"},
            "signature": {
                "observation_schema_version": "demo",
                "feature_set_id": "demo",
                "seat_symbol_count": 1,
            },
            "signature_summary": {"status": "ok"},
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 1,
            "seat_symbol_count_source": "incumbent_signature",
            "serving_bundle_cache_hit": False,
        },
    )
    monkeypatch.setattr(
        mod,
        "_predict_live_target_position_ratios",
        lambda **kwargs: {
            "status": "ready",
            "observation_feature_count": 10,
            "slot_rows": [
                {
                    "symbol": "AAA.SZ",
                    "slot_index": 0,
                    "target_position_ratio_raw": 0.99,
                    "target_position": 0.099,
                    "runtime_max_position_size": 0.1,
                    "target_bucket_id": None,
                }
            ],
        },
    )

    class _Behavior:
        amount_ratio_10v10 = 8.5
        return_skew_20d = 0.2
        turnover_spike_freq_20d = 0.4

    class _Provider:
        def get_stock_behavior_features(self, *, symbol: str, trade_date: str):
            _ = (symbol, trade_date)
            return _Behavior()

    import zservices.providers.stock_behavior_provider as behavior_mod

    monkeypatch.setattr(behavior_mod, "StockBehaviorProvider", _Provider)

    kwargs: _PredictTraderRlTargetRowsKwargs = {
        "trader_type": "opportunistic",
        "as_of_date": "2026-04-03",
        "ranked_symbols": ["AAA.SZ"],
        "effective_scores": {"AAA.SZ": 0.9},
        "selection_scores_raw": {"AAA.SZ": 0.3},
        "symbol_to_df": {
            "AAA.SZ": _build_price_df([10.0] * 80),
        },
        "portfolio_context": {
            "seat_state_snapshot": {
                "seats": {
                    "opportunistic": {
                        "deployable_cash": 0.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 0.0,
                        "committed_capital": 10_000.0,
                    }
                }
            }
        },
        "owned_symbol_positions": {
            "AAA.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
                "purchase_lots": [
                    {
                        "buy_date": "2026-03-20",
                        "quantity": 100.0,
                        "cost_price": 9.0,
                    }
                ],
            }
        },
        "registry_path": "runtime_data/trader_rl_incumbent_registry.json",
    }

    baseline = mod.predict_trader_rl_target_rows(**kwargs)
    baseline_row = _require_json_rows(baseline["rows"])[0]
    assert baseline_row["action_hint"] == "hold"
    assert baseline_row["research_experiment_candidate_a_applied"] is False

    candidate = mod.predict_trader_rl_target_rows(
        **kwargs,
        research_experiment_flags={"opportunistic_research_candidate_a": True},
    )
    row = _require_json_rows(candidate["rows"])[0]
    assert row["action_hint"] == "reduce"
    assert row["seat_action_mode"] == "held_reduce"
    assert row["research_experiment_candidate_a_applied"] is True
    assert row["research_experiment_candidate_a_hit"] is True
    assert row["research_experiment_candidate_b_hit"] is True
    assert _require_int(row["research_experiment_candidate_a_held_days_estimate"]) >= 5
    candidate_diagnostics = _require_json_dict(candidate["diagnostics"])
    assert candidate_diagnostics["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }


def test_load_serving_bundle_rejects_failed_manifest_before_model_load(tmp_path) -> None:
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "training_runs" / "failed" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        '{"status": "failed", "stages": {"artifact": {"artifact_id": "failed-artifact"}}}',
        encoding="utf-8",
    )
    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "failed-artifact",
                        "manifest_path": str(manifest_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(mod.TraderRlServingRuntimeError, match="manifest_not_completed:trend:failed"):
        mod._load_serving_bundle(trader_type="trend", registry_path=registry_path)
