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
