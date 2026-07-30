"""
文件路径：tests/unit/zservices/training/test_rl_global_market_env_observation.py
文件名：test_rl_global_market_env_observation.py
文件职责：验证 research-only 全局 MarketEnv observation 的训练/服务同契约与正式隔离边界。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
)


def _frame(*, market_offset: float = 0.0) -> pd.DataFrame:
    index = pd.date_range("2026-01-01", periods=80, freq="D")
    base = np.linspace(10.0, 11.0, len(index))
    out = pd.DataFrame(
        {
            "open": base,
            "high": base * 1.01,
            "low": base * 0.99,
            "close": base,
            "volume": np.full(len(index), 1_000_000.0),
        },
        index=index,
    )
    for idx, name in enumerate(D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES):
        out[name] = float(idx + 1) + float(market_offset)
    return out


def _candidate_contract() -> dict[str, object]:
    from zservices.training.rl_training_runtime_observation import _build_runtime_observation_contract

    return _build_runtime_observation_contract(
        enable_fundamental=False,
        enable_sector_features=True,
        enable_sector_weak_moneyflow_features=False,
        enable_sector_raw_facts=False,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
        enable_distribution_risk_candidate_features=False,
        enable_market_env_global_once=True,
        env_family="seat_portfolio_v1",
        seat_symbol_count=8,
        seat_target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
    )


def _holding_age_candidate_contract(*, seat_symbol_count: int = 8) -> dict[str, object]:
    from zservices.training.rl_training_runtime_observation import _build_runtime_observation_contract

    return _build_runtime_observation_contract(
        enable_fundamental=False,
        enable_sector_features=True,
        enable_sector_weak_moneyflow_features=False,
        enable_sector_raw_facts=False,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
        enable_distribution_risk_candidate_features=False,
        enable_market_env_global_once=True,
        enable_holding_age_context=True,
        env_family="seat_portfolio_v1",
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
    )


def test_candidate_profile_builds_single_global_market_block_and_keeps_v10_3_unchanged() -> None:
    from zservices.training.rl_training_runtime_observation import (
        _build_runtime_observation_contract,
        _resolve_observation_profile,
    )

    profile = _resolve_observation_profile(
        {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE}
    )
    contract = _candidate_contract()
    incumbent_contract = _build_runtime_observation_contract(
        enable_fundamental=False,
        enable_sector_features=True,
        enable_sector_weak_moneyflow_features=False,
        enable_sector_raw_facts=False,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
        enable_distribution_risk_candidate_features=False,
        env_family="seat_portfolio_v1",
        seat_symbol_count=8,
        seat_target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
    )

    assert profile["enable_market_env_global_once"] is True
    assert profile["market_env_placement"] == "seat_global_once_v1"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
    assert contract["feature_count"] == 485
    assert contract["market_env_placement"] == "seat_global_once_v1"
    assert contract["market_env_global_source"] == "first_active_slot_v1"
    assert contract["feature_group_counts"]["seat_global_market_env"] == 16
    assert incumbent_contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert incumbent_contract["feature_count"] == 597


def test_training_and_serving_env_share_candidate_global_market_vector() -> None:
    from zservices.training.rl_serving_runtime import _build_runtime_env
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frames = {f"00000{idx}.SZ": _frame() for idx in range(1, 9)}
    train_env = _SeatPortfolioEnv(
        symbol_to_df=frames,
        window_size=20,
        initial_balance=100_000.0,
        trader_id="trend_candidate",
        seed=7,
        seat_symbol_count=8,
        action_space_family="continuous_target_position",
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_global_once=True,
        enable_stock_behavior_features=True,
    )
    obs, _ = train_env.reset(seed=7, options={"fixed_active_symbols": list(frames)})
    contract = _candidate_contract()
    feature_names = list(contract["feature_names"])
    global_start = feature_names.index(f"seat_global_market.{D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES[0]}")
    assert obs.shape == (485,)
    assert train_env.observation_space.shape == (485,)
    assert np.allclose(obs[global_start : global_start + 16], np.arange(1.0, 17.0))

    serving_env = _build_runtime_env(
        bundle={
            "entry": {"trader_type": "trend"},
            "meta": {"window_size": 20, "seed": 7},
            "observation_contract": contract,
            "seat_symbol_count": 8,
            "action_space_family": "continuous_target_position",
            "seat_target_position_buckets": [0.0, 0.25, 0.5, 0.75, 1.0],
        },
        active_symbols=list(frames),
        symbol_to_df=frames,
        initial_balance=100_000.0,
    )
    assert serving_env.observation_space.shape == train_env.observation_space.shape


def test_holding_age_candidate_adds_one_trusted_age_fact_per_slot() -> None:
    from zservices.training.rl_training_runtime_observation import _resolve_observation_profile

    profile = _resolve_observation_profile(
        {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE}
    )
    contract = _holding_age_candidate_contract()

    assert profile["enable_holding_age_context"] is True
    assert profile["enable_market_env_global_once"] is True
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE
    assert contract["feature_count"] == 493
    assert contract["feature_group_counts"]["seat_position_context"] == 8
    assert contract["feature_group_counts"]["seat_holding_age_context"] == 1
    assert contract["holding_age_semantics"] == "quantity_weighted_trading_days_capped_20d_v1"


def test_holding_age_candidate_uses_quantity_weighted_trading_days() -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frame = _frame()
    frame.index = pd.bdate_range("2026-01-01", periods=len(frame))
    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": frame},
        window_size=20,
        initial_balance=100_000.0,
        trader_id="trend_v12_candidate",
        seed=7,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_global_once=True,
        enable_holding_age_context=True,
        enable_stock_behavior_features=True,
    )
    env.reset(seed=7, options={"fixed_active_symbols": ["000001.SZ"]})
    env._current_step = 40
    env._positions = {"000001.SZ": 400.0}
    env._avg_costs = {"000001.SZ": 10.0}
    current_date = pd.Timestamp(frame.index[59])
    env._purchase_dates = {
        "000001.SZ": [
            (pd.Timestamp(frame.index[54]), 100.0),
            (pd.Timestamp(frame.index[49]), 300.0),
        ]
    }
    env._clear_runtime_observation_caches()

    observation = np.asarray(env._build_state(), dtype=np.float32)
    contract = _holding_age_candidate_contract(seat_symbol_count=1)
    feature_names = list(contract["feature_names"])
    age_index = feature_names.index("slot0.slot_holding_age_ratio_20d")

    assert env._get_holding_age_ratio(
        symbol="000001.SZ",
        current_date=current_date,
    ) == pytest.approx(0.4375)
    assert observation[age_index] == pytest.approx(0.4375)


def test_holding_age_candidate_rejects_serving_fallback_purchase_dates() -> None:
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frame = _frame()
    frame.index = pd.bdate_range("2026-01-01", periods=len(frame))
    as_of_date = pd.Timestamp(frame.index[-1]).date().isoformat()
    live_state = build_live_seat_runtime_state(
        trader_type="trend",
        as_of_date=as_of_date,
        ranked_symbols=["000001.SZ"],
        symbol_to_df={"000001.SZ": frame},
        owned_symbol_positions={
            "000001.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 99_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 99_000.0,
                        "committed_capital": 1_000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )
    assert live_state["purchase_date_evidence"] == {"000001.SZ": False}

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": frame},
        window_size=20,
        initial_balance=100_000.0,
        trader_id="trend_v12_serving",
        seed=7,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_global_once=True,
        enable_holding_age_context=True,
        enable_stock_behavior_features=True,
    )
    env.reset(seed=7, options={"fixed_active_symbols": ["000001.SZ"]})
    apply_live_state_to_seat_env(env=env, live_state=live_state)

    assert env._get_holding_age_ratio(
        symbol="000001.SZ",
        current_date=pd.Timestamp(as_of_date),
    ) == 0.0


def test_holding_age_candidate_uses_trusted_serving_purchase_lots() -> None:
    from zservices.training.rl_serving_runtime_observation import (
        apply_live_state_to_seat_env,
        build_live_seat_runtime_state,
    )
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frame = _frame()
    frame.index = pd.bdate_range("2026-01-01", periods=len(frame))
    as_of_ts = pd.Timestamp(frame.index[-1])
    buy_ts = pd.Timestamp(frame.index[-6])
    live_state = build_live_seat_runtime_state(
        trader_type="trend",
        as_of_date=as_of_ts.date().isoformat(),
        ranked_symbols=["000001.SZ"],
        symbol_to_df={"000001.SZ": frame},
        owned_symbol_positions={
            "000001.SZ": {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.0,
                "purchase_lots": [
                    {
                        "buy_date": buy_ts.date().isoformat(),
                        "quantity": 100.0,
                    }
                ],
            }
        },
        portfolio_context={
            "seat_state_snapshot": {
                "seats": {
                    "trend": {
                        "deployable_cash": 99_000.0,
                        "reserved_cash": 0.0,
                        "approved_buying_power": 99_000.0,
                        "committed_capital": 1_000.0,
                    }
                }
            }
        },
        seat_symbol_count=1,
    )
    assert live_state["purchase_date_evidence"] == {"000001.SZ": True}

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": frame},
        window_size=20,
        initial_balance=100_000.0,
        trader_id="trend_v12_serving_trusted_lot",
        seed=7,
        seat_symbol_count=1,
        action_space_family="continuous_target_position",
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_global_once=True,
        enable_holding_age_context=True,
        enable_stock_behavior_features=True,
    )
    env.reset(seed=7, options={"fixed_active_symbols": ["000001.SZ"]})
    apply_live_state_to_seat_env(env=env, live_state=live_state)

    assert env._get_holding_age_ratio(
        symbol="000001.SZ",
        current_date=as_of_ts,
    ) == pytest.approx(0.25)


def test_formal_serving_rejects_candidate_observation_schema() -> None:
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _validate_formal_serving_observation_schema,
    )

    with pytest.raises(TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
        _validate_formal_serving_observation_schema(
            signature_summary={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE}
        )


def test_opportunistic_formal_serving_accepts_v11_and_rejects_v10() -> None:
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _validate_formal_serving_observation_schema,
    )

    _validate_formal_serving_observation_schema(
        signature_summary={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
        },
        trader_type="opportunistic",
    )
    with pytest.raises(TraderRlServingRuntimeError):
        _validate_formal_serving_observation_schema(
            signature_summary={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            trader_type="opportunistic",
        )


def test_all_traders_formal_serving_accept_v11_and_reject_v10_incumbents() -> None:
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _validate_formal_serving_observation_schema,
    )

    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        _validate_formal_serving_observation_schema(
            signature_summary={
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
            },
            trader_type=trader_type,
        )
        with pytest.raises(TraderRlServingRuntimeError):
            _validate_formal_serving_observation_schema(
                signature_summary={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                trader_type=trader_type,
            )


def test_training_runtime_resolves_v11_lifecycle_with_explicit_trader_type() -> None:
    from zservices.training.rl_training_runtime_metadata import _initialize_training_runtime_contract_metadata

    opportunistic_meta: dict[str, object] = {
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
    }
    _initialize_training_runtime_contract_metadata(
        opportunistic_meta,
        trader_type="opportunistic",
    )
    assert opportunistic_meta["observation_schema_lifecycle"] == "formal"

    trend_meta: dict[str, object] = {
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
    }
    _initialize_training_runtime_contract_metadata(
        trend_meta,
        trader_type="trend",
    )
    assert trend_meta["observation_schema_lifecycle"] == "formal"


def test_research_only_sidecar_can_load_candidate_observation_schema() -> None:
    from zservices.training.rl_serving_runtime import _validate_formal_serving_observation_schema

    _validate_formal_serving_observation_schema(
        signature_summary={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
        },
        meta={
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "observation_schema_lifecycle": "candidate",
        },
        entry={},
        registry_path=Path("formal_reference_eval/trader_rl_serving_registry_override.json"),
        research_experiment_flags={
            "research_only_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
        },
    )


def test_research_only_sidecar_rejects_candidate_without_complete_identity() -> None:
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _validate_formal_serving_observation_schema,
    )

    with pytest.raises(TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
        _validate_formal_serving_observation_schema(
            signature_summary={
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
            },
            meta={
                "training_release_lane": "research_only",
                "registry_write_enabled": False,
                "observation_schema_lifecycle": "candidate",
            },
            entry={"model_artifact_store_scope": "run_isolated_research"},
            registry_path=Path("formal_reference_eval/trader_rl_serving_registry_override.json"),
            research_experiment_flags={},
        )
