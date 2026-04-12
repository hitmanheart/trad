"""
文件路径：tests/unit/zservices/test_rl_serving_runtime.py
文件名：test_rl_serving_runtime.py
文件职责：保护 trader RL serving runtime 的最小闭环，避免 live seat state 注入与 fail-closed 语义回归。
"""

from __future__ import annotations

import pandas as pd
import pytest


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
            "signature": {"observation_schema_version": "d1_observation_v9_sector13"},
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
    rows = list(out["rows"])
    assert len(rows) == 2
    by_symbol = {str(row["symbol"]): row for row in rows}
    assert by_symbol["AAA.SZ"]["action_hint"] == "buy"
    assert abs(float(by_symbol["AAA.SZ"]["current_position"]) - 0.05) < 1e-9
    assert abs(float(by_symbol["AAA.SZ"]["delta_target_position"]) - 0.03) < 1e-9
    assert bool(by_symbol["AAA.SZ"]["seat_budget_ok"]) is True
    assert str(by_symbol["AAA.SZ"]["seat_action_mode"]) == "active_buy"
    assert abs(float(by_symbol["AAA.SZ"]["urgency"]) - 0.655) < 1e-9
    assert str(by_symbol["AAA.SZ"]["urgency_source"]) == "rl_target_gap_v1"
    assert by_symbol["AAA.SZ"]["budget_block_reason"] is None
    assert by_symbol["BBB.SZ"]["action_hint"] == "buy"
    assert float(by_symbol["BBB.SZ"]["target_position"]) == 0.03
    diag = dict(out["diagnostics"])
    assert diag["action_counts"]["buy"] == 2
    assert diag["seat_action_mode_counts"]["active_buy"] == 2
    assert diag["projection"]["projected_symbol_count"] == 2
    assert diag["seat_symbol_count_source"] == "incumbent_signature"
    assert diag["projection"]["projection_loss_status"] == "no_ranked_projection_loss"


def test_rl_serving_runtime_records_projection_loss_diagnostics(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v9_sector13"},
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

    projection = dict((out.get("diagnostics") or {}).get("projection") or {})
    assert projection["dropped_ranked_symbol_count"] == 1
    assert projection["projection_loss_status"] == "seat_blocking_new_candidates"
    assert projection["dropped_ranked_symbols_sample"] == ["BBB.SZ"]
    assert abs(float(projection["dropped_ranked_score_sum"]) - 0.9) < 1e-9


def test_rl_serving_runtime_explains_budget_block_reason(monkeypatch) -> None:
    from zservices.training import rl_serving_runtime as mod

    monkeypatch.setattr(
        mod,
        "_load_serving_bundle",
        lambda **kwargs: {
            "entry": {"trader_type": "trend", "artifact_id": "artifact-demo"},
            "meta": {},
            "signature": {"observation_schema_version": "d1_observation_v9_sector13"},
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

    row = dict(out["rows"][0])
    assert str(row["action_hint"]) == "hold"
    assert bool(row["seat_budget_ok"]) is False
    assert str(row["seat_action_mode"]) == "blocked"
    assert str(row["budget_block_reason"]) == "approved_buying_power_exhausted+deployable_cash_exhausted"
    assert float(row["urgency"]) <= 0.15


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
            "observation_schema_version": "d1_observation_v9_sector13",
            "window_size": 30,
            "seed": 42,
        },
        "signature": {"observation_schema_version": "d1_observation_v9_sector13"},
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


def test_load_serving_bundle_fail_closed_on_signature_mismatch(tmp_path) -> None:
    from zservices.training import rl_serving_runtime as mod

    manifest_path = tmp_path / "runtime_data" / "training_runs" / "rl_trend_demo" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        """
{
  "metadata": {
    "model_compatibility_signature": {
      "observation_schema_version": "d1_observation_v9_sector13",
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
        "observation_schema_version": "d1_observation_v9_sector13",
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
