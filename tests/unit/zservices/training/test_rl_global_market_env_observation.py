"""
文件路径：tests/unit/zservices/training/test_rl_global_market_env_observation.py
文件名：test_rl_global_market_env_observation.py
文件职责：验证 research-only 全局 MarketEnv observation 的训练/服务同契约与正式隔离边界。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
    get_formal_rl_observation_schema_version,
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


@pytest.mark.parametrize("case", [
    "missing_schema", "current_default", "formal", "regression", "research_lane",
    "research_flag", "diagnostic", "smoke", "nonformal", "profile_alias", "mismatch",
])
def test_direct_runtime_classifies_resolved_schema_before_features_without_learning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    import config.path_manager as paths
    from zservices.training import rl_training_runtime as runtime
    from zservices.training.rl_training_runtime_promotion import _evaluate_registry_write_gate

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    manager = paths.PathManager()
    manager._project_root = tmp_path
    manager._in_docker = False
    manager._is_testing = True
    monkeypatch.setattr(paths, "_path_manager", manager)
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps({
        "request": {"as_of_date": "2026-10-19"},
        "candidate_symbols_by_trader": {"stable": ["000001.SZ"]},
    }), encoding="utf-8")
    explicit_root = tmp_path / "explicit_research_or_formal_root"
    current_schema = get_formal_rl_observation_schema_version("stable")
    metadata: dict[str, object] = {
        "runtime_dir": explicit_root.as_posix(), "candidate_snapshot_path": candidate.as_posix(),
        "as_of_date": "2026-10-19",
    }
    if case != "missing_schema":
        metadata["observation_schema_version"] = current_schema
    if case in {"formal", "regression", "smoke"}:
        metadata["schedule_mode"] = case
    if case == "research_lane":
        metadata["training_release_lane"] = "research_only"
    elif case == "research_flag":
        metadata["research_only"] = True
    elif case == "diagnostic":
        metadata["diagnostic_only"] = True
    elif case == "nonformal":
        metadata["observation_schema_version"] = RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    elif case == "profile_alias":
        metadata.pop("observation_schema_version")
        metadata["observation_profile"] = current_schema
    elif case == "mismatch":
        metadata["observation_profile"] = RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    observed: list[dict[str, object]] = []

    class ReachedFirstFeature(Exception):
        pass

    def stop_before_features(*, meta: dict[str, object], **kwargs: object) -> None:
        observed.append(dict(meta))
        raise ReachedFirstFeature

    monkeypatch.setattr(runtime, "_metadata_initialize_fundamental_runtime", stop_before_features)
    with pytest.raises(ReachedFirstFeature):
        runtime.run_scheduled_trader_rl_training_job(
            trader_type="stable", trigger_source="direct_runtime_no_learning_probe",
            extra_metadata=metadata,
        )
    assert len(observed) == 1
    effective = observed[0]
    research = case in {"missing_schema", "research_lane", "research_flag", "diagnostic", "smoke", "nonformal"}
    assert effective["training_release_lane"] == ("research_only" if research else "formal_challenger")
    assert effective["runtime_dir"] == explicit_root.as_posix()
    assert effective["observation_profile"] == effective["observation_schema_version"]
    assert not (explicit_root / "training_runs").exists()
    if case == "missing_schema":
        # The kernel's existing historical default must not become a new schema.
        assert effective["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    elif case == "nonformal":
        assert effective["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    else:
        assert effective["observation_schema_version"] == current_schema
    if case not in {"missing_schema", "nonformal", "smoke"}:
        assert effective["formal_observation_contract_required"] is True
    if case == "profile_alias":
        assert effective["observation_profile_alias_status"] == "schema_filled_from_profile"
    elif case == "mismatch":
        assert effective["observation_profile_alias_status"] == "profile_alias_mismatch"
    if research:
        assert effective["research_only"] is True
        assert effective["registry_write_enabled"] is False
        assert effective["disable_incumbent_continue"] is True
        assert effective.get("research_runtime_scope") != "batch_isolated"
    else:
        # This is a pure gate check, not evidence that the runtime writes registry.
        gate = _evaluate_registry_write_gate(
            promotion_decision={"promoted": True}, challenger_summary={"status": "ready"},
            runtime_metadata=effective,
        )
        assert gate["allowed"] is False
        assert gate["reason"] == "formal_challenger_policy_raw_qualification_missing"


@pytest.mark.parametrize("override,error", [
    ({"training_release_lane": "formal_challenger"}, "research_algorithm_seed_requires_research_only"),
    ({"registry_write_enabled": True}, "research_algorithm_seed_registry_write_forbidden"),
    ({"disable_incumbent_continue": False}, "research_algorithm_seed_requires_continue_disabled"),
])
def test_direct_runtime_cannot_infer_algorithm_seed_research_permission_from_old_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: dict[str, object], error: str,
) -> None:
    import config.path_manager as paths
    from zservices.training import rl_training_runtime as runtime

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    manager = paths.PathManager()
    manager._project_root = tmp_path
    manager._in_docker = False
    manager._is_testing = True
    monkeypatch.setattr(paths, "_path_manager", manager)
    metadata: dict[str, object] = {
        "runtime_dir": (tmp_path / "runtime").as_posix(), "as_of_date": "2026-10-19",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "training_release_lane": "research_only", "registry_write_enabled": False,
        "disable_incumbent_continue": True, "seed": 42, "research_algorithm_seed": 43,
        "selection_reuse_required": True, "selection_artifact_path": "never_read.json",
        **override,
    }
    feature_calls: list[bool] = []

    def stop_before_features(**kwargs: object) -> None:
        feature_calls.append(True)
        raise AssertionError("permission check must stop before features or learning")

    monkeypatch.setattr(runtime, "_metadata_initialize_fundamental_runtime", stop_before_features)
    with pytest.raises(ValueError, match=error):
        runtime.run_scheduled_trader_rl_training_job(
            trader_type="stable", extra_metadata=metadata,
        )
    assert feature_calls == []
    assert not (tmp_path / "runtime/training_runs").exists()


def _candidate_contract(
    *, enable_execution_lot_context: bool = False, enable_execution_quantity_context: bool = False,
) -> dict[str, object]:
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
        enable_execution_lot_context=enable_execution_lot_context,
        enable_execution_quantity_context=enable_execution_quantity_context,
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
    assert trend_meta["observation_schema_lifecycle"] == "candidate"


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


def test_execution_lot_candidate_has_distinct_identity_despite_v12_same_dimension() -> None:
    import json

    from share.contracts.model_version_contracts import get_rl_observation_schema_lifecycle_for_trader
    from zservices.training.rl_training_runtime_metadata import _build_model_compatibility_signature
    from zservices.training.rl_training_runtime_observation import _resolve_observation_profile

    contract = _candidate_contract(enable_execution_lot_context=True)
    age_contract = _holding_age_candidate_contract()
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    assert contract["feature_count"] == age_contract["feature_count"] == 493
    assert contract["feature_set_id"] != age_contract["feature_set_id"]
    profile = _resolve_observation_profile({"observation_schema_version": contract["schema_version"]})
    assert profile["enable_execution_lot_context"] is True
    assert profile["enable_holding_age_context"] is False
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        lifecycle = get_rl_observation_schema_lifecycle_for_trader(str(contract["schema_version"]), trader_type=trader)
        assert lifecycle["lifecycle"] == "candidate" and lifecycle["is_formal"] is False
    roundtrip = json.loads(json.dumps(contract))
    kwargs = {"trader_type": "trend", "action_space_identity": {}, "algo_name": "PPO"}
    new_signature = _build_model_compatibility_signature(observation_contract=roundtrip, **kwargs)
    old_signature = _build_model_compatibility_signature(observation_contract=age_contract, **kwargs)
    assert new_signature != old_signature
    assert new_signature["observation_feature_count"] == old_signature["observation_feature_count"]


def test_execution_quantity_candidate_has_new_identity_and_shared_rule_semantics() -> None:
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zservices.training.rl_training_runtime_metadata import _build_model_compatibility_signature
    from zservices.training.rl_training_runtime_observation import _resolve_observation_profile

    v13 = _candidate_contract(enable_execution_lot_context=True)
    v14 = _candidate_contract(enable_execution_quantity_context=True)
    assert v13["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE
    assert v14["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    assert v13["feature_count"] == v14["feature_count"] == 493
    assert v13["feature_set_id"] != v14["feature_set_id"]
    assert v14["buy_quantity_contract_version"] == BUY_QUANTITY_CONTRACT_VERSION
    assert _resolve_observation_profile({"observation_schema_version": v14["schema_version"]})[
        "enable_execution_quantity_context"
    ] is True
    kwargs = {"trader_type": "trend", "action_space_identity": {}, "algo_name": "PPO"}
    assert _build_model_compatibility_signature(observation_contract=v13, **kwargs) != (
        _build_model_compatibility_signature(observation_contract=v14, **kwargs)
    )


@pytest.mark.parametrize(
    "quantity_version",
    [None, "obsolete_contract_v0"],
)
def test_execution_quantity_serving_requires_current_quantity_contract(
    quantity_version: str | None,
) -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _resolve_serving_observation_switches,
    )

    contract = _candidate_contract(enable_execution_quantity_context=True)
    if quantity_version is None:
        contract.pop("buy_quantity_contract_version", None)
    else:
        contract["buy_quantity_contract_version"] = quantity_version

    with pytest.raises(TraderRlServingRuntimeError, match="signature_mismatch:buy_quantity_contract_version"):
        _resolve_serving_observation_switches(
            meta={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
            observation_contract=contract,
        )


def test_execution_quantity_serving_accepts_current_quantity_contract() -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zservices.training.rl_serving_runtime import _resolve_serving_observation_switches

    contract = _candidate_contract(enable_execution_quantity_context=True)
    assert contract["buy_quantity_contract_version"] == BUY_QUANTITY_CONTRACT_VERSION
    switches = _resolve_serving_observation_switches(
        meta={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
        observation_contract=contract,
    )
    assert switches["enable_execution_lot_context"] is True
    assert switches["enable_execution_quantity_context"] is True


def test_trend_v14_is_formal_and_v11_remains_serving_rollback() -> None:
    from share.contracts.model_version_contracts import (
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    )
    from zservices.training.rl_serving_runtime import (
        TraderRlServingRuntimeError,
        _validate_formal_serving_observation_schema,
    )
    from zservices.training.rl_training_runtime_metadata import build_training_release_metadata

    trend_meta = build_training_release_metadata(
        trader_type="trend",
        metadata={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
        mode="formal",
        batch_id="trend-v14-contract-test",
    )
    assert trend_meta["training_release_lane"] == "formal_challenger"
    assert trend_meta["formal_observation_contract_required"] is True
    assert trend_meta.get("research_only") is not True
    assert trend_meta.get("registry_write_enabled") is not False

    stable_meta = build_training_release_metadata(
        trader_type="stable",
        metadata={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
        mode="formal",
        batch_id="stable-v14-contract-test",
    )
    assert stable_meta["training_release_lane"] == "research_only"
    assert stable_meta["registry_write_enabled"] is False

    for schema in (
        RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    ):
        _validate_formal_serving_observation_schema(
            signature_summary={"observation_schema_version": schema},
            meta={"observation_schema_version": schema},
            trader_type="trend",
        )

    with pytest.raises(TraderRlServingRuntimeError, match="unsupported_formal_observation_schema_version"):
        _validate_formal_serving_observation_schema(
            signature_summary={
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
            },
            meta={
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
            },
            trader_type="stable",
        )


@pytest.mark.parametrize("signature_version", [None, "obsolete_contract_v0"])
def test_execution_quantity_serving_signature_rejects_missing_or_old_contract(
    signature_version: str | None,
) -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError, _validate_serving_signature

    signature = {
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        "feature_set_id": "execution_quantity_candidate_v1",
    }
    if signature_version is not None:
        signature["buy_quantity_contract_version"] = signature_version

    with pytest.raises(TraderRlServingRuntimeError, match="signature_mismatch:buy_quantity_contract_version"):
        _validate_serving_signature(
            registry_signature=signature,
            manifest_signature=signature,
            meta={},
        )


def test_execution_quantity_serving_signature_accepts_current_contract() -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zservices.training.rl_serving_runtime import _validate_serving_signature

    signature = {
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        "feature_set_id": f"execution_quantity_candidate__{BUY_QUANTITY_CONTRACT_VERSION}",
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
    }
    resolved = _validate_serving_signature(
        registry_signature=signature,
        manifest_signature=signature,
        meta={},
    )
    assert resolved["buy_quantity_contract_version"] == BUY_QUANTITY_CONTRACT_VERSION


def test_execution_quantity_serving_signature_rejects_registry_manifest_version_mismatch() -> None:
    from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE
    from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
    from zservices.training.rl_serving_runtime import TraderRlServingRuntimeError, _validate_serving_signature

    registry_signature = {
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
        "feature_set_id": f"execution_quantity_candidate__{BUY_QUANTITY_CONTRACT_VERSION}",
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
    }
    manifest_signature = {
        **registry_signature,
        "buy_quantity_contract_version": "obsolete_contract_v0",
    }
    with pytest.raises(TraderRlServingRuntimeError, match="signature_mismatch:buy_quantity_contract_version"):
        _validate_serving_signature(
            registry_signature=registry_signature,
            manifest_signature=manifest_signature,
            meta={},
        )


@pytest.mark.parametrize("balance", [10_000.0, 100_000.0])
def test_execution_lot_candidate_preserves_v11_and_exposes_empty_seat_scale(balance: float) -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frames = {"000001.SZ": _frame()}
    kwargs = dict(symbol_to_df=frames, window_size=20, initial_balance=balance, trader_id="trend_lot_input",
                  seed=7, seat_symbol_count=8, action_space_family="continuous_target_position",
                  enable_sector_features=True, enable_cyq_features=True, enable_market_env_features=True,
                  enable_market_env_raw_facts=True, enable_market_env_global_once=True,
                  enable_stock_behavior_features=True)
    baseline = _SeatPortfolioEnv(**kwargs)
    candidate = _SeatPortfolioEnv(**kwargs, enable_execution_lot_context=True)
    opts = {"fixed_active_symbols": list(frames)}
    original, _ = baseline.reset(seed=7, options=opts)
    observation, _ = candidate.reset(seed=7, options=opts)
    contract = _candidate_contract(enable_execution_lot_context=True)
    names = list(contract["feature_names"])
    keep = [i for i, name in enumerate(names) if "slot_reference_buy_lot_nav_ratio" not in name]
    assert observation.shape == candidate.observation_space.shape == (493,)
    assert np.array_equal(observation[keep], original)
    expected = float(frames["000001.SZ"].iloc[19]["close"]) * 100.0 / balance
    assert observation[names.index("slot0.slot_reference_buy_lot_nav_ratio")] == pytest.approx(expected)
    for slot in range(1, 8):
        assert observation[names.index(f"slot{slot}.slot_reference_buy_lot_nav_ratio")] == 0.0
    repeated, _ = candidate.reset(seed=7, options=opts)
    assert np.array_equal(repeated, observation)
    # Both the view and direct-symbol paths retain the independent empty-seat fact.
    env = candidate._get_or_create_symbol_env("000001.SZ")
    direct = candidate._build_symbol_block(symbol="000001.SZ", env=env, current_step=0,
                                         cash=balance, total_portfolio_value=balance)
    viewed = candidate._build_symbol_block(symbol="000001.SZ", env=env, current_step=0,
                                         cash=balance, total_portfolio_value=balance,
                                         symbol_view={"symbol": "000001.SZ", "current_price": float(frames["000001.SZ"].iloc[19]["close"]), "shares": 0.0})
    assert direct[-1] == viewed[-1] == pytest.approx(expected)
    original_again, _ = baseline.reset(seed=7, options=opts)
    assert original_again.tobytes() == original.tobytes()


@pytest.mark.parametrize("symbol,minimum", [("000001.SZ", 100), ("688008.SH", 200), ("689009.SH", 200)])
def test_execution_quantity_candidate_uses_shared_symbol_minimum(symbol: str, minimum: int) -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frame = _frame()
    env = _SeatPortfolioEnv(
        symbol_to_df={symbol: frame}, window_size=20, initial_balance=50_000.0,
        trader_id="trend_lot_rule", seed=7, seat_symbol_count=1,
        enable_market_env_features=True, enable_market_env_global_once=True,
        enable_execution_quantity_context=True,
    )
    env.reset(seed=7, options={"fixed_active_symbols": [symbol]})
    block = env._build_symbol_block(
        symbol=symbol, env=env._get_or_create_symbol_env(symbol), current_step=0,
        cash=50_000.0, total_portfolio_value=50_000.0,
    )
    expected = float(frame.iloc[19]["close"]) * minimum / 50_000.0
    assert block[-1] == pytest.approx(expected)


@pytest.mark.parametrize("price,nav,lot", [(0.0, 100.0, 100), (float("nan"), 100.0, 100),
                                           (float("inf"), 100.0, 100), (10.0, 0.0, 100),
                                           (10.0, -1.0, 100), (10.0, float("nan"), 100),
                                           (10.0, 100.0, 0), (1e38, 1.0, 100), (1e-300, 1e10, 100)])
def test_execution_lot_context_rejects_invalid_or_unrepresentable_inputs(price: float, nav: float, lot: int) -> None:
    from zservices.training.rl_training_runtime_observation_helpers import build_reference_buy_lot_nav_ratio

    for _ in range(2):
        with pytest.raises(ValueError, match="execution_lot_context_"):
            build_reference_buy_lot_nav_ratio(current_price=price, total_portfolio_value=nav, lot_size=lot)
    assert build_reference_buy_lot_nav_ratio(current_price=50.0, total_portfolio_value=1000.0, lot_size=100) == 5.0


def test_execution_lot_context_uses_current_nav_and_is_not_cached_with_market_features() -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frame = _frame()
    env = _SeatPortfolioEnv(symbol_to_df={"000001.SZ": frame}, initial_balance=5000.0, window_size=20,
                            trader_id="trend_lot_dynamic", seed=7, seat_symbol_count=1,
                            enable_market_env_features=True, enable_market_env_global_once=True,
                            enable_execution_lot_context=True)
    env.reset(seed=7, options={"fixed_active_symbols": ["000001.SZ"]})
    symbol_env = env._get_or_create_symbol_env("000001.SZ")
    first = env._build_symbol_block(symbol="000001.SZ", env=symbol_env, current_step=0,
                                   cash=5000.0, total_portfolio_value=5000.0)
    second = env._build_symbol_block(symbol="000001.SZ", env=symbol_env, current_step=0,
                                    cash=50_000.0, total_portfolio_value=50_000.0)
    assert first[-1] == pytest.approx(10.0 * second[-1])
    assert np.array_equal(first[:-1], second[:-1])
    with pytest.raises(ValueError, match="execution_lot_context_invalid"):
        env._build_symbol_block(symbol="000001.SZ", env=symbol_env, current_step=0,
                                cash=5000.0, total_portfolio_value=5000.0,
                                symbol_view={"current_price": 0.0, "shares": 0.0})
    recovered = env._build_symbol_block(symbol="000001.SZ", env=symbol_env, current_step=0,
                                       cash=5000.0, total_portfolio_value=5000.0)
    assert np.array_equal(first, recovered)


@pytest.mark.parametrize("meta", [
    {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
     "enable_execution_lot_context": True},
    {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
     "enable_execution_lot_context": False},
    {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
     "enable_holding_age_context": True},
])
def test_execution_lot_candidate_refuses_unversioned_or_combined_profile(meta: dict[str, object]) -> None:
    from zservices.training.rl_training_runtime_observation import _resolve_observation_profile

    with pytest.raises(ValueError, match="execution_lot_context_requires_exact_candidate_profile"):
        _resolve_observation_profile(meta)


def test_execution_lot_candidate_does_not_change_fixed_action_execution_or_reward() -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    frames = {"000001.SZ": _frame()}
    kwargs = dict(symbol_to_df=frames, initial_balance=50000.0, window_size=20,
                  trader_id="trend_input_only", seed=7, seat_symbol_count=1,
                  action_space_family="continuous_target_position", enable_market_env_features=True,
                  enable_market_env_global_once=True)
    old = _SeatPortfolioEnv(**kwargs)
    new = _SeatPortfolioEnv(**kwargs, enable_execution_lot_context=True)
    options = {"fixed_active_symbols": list(frames)}
    old.reset(seed=7, options=options)
    new.reset(seed=7, options=options)
    for action in [0.04, 0.50, 0.0]:
        _, old_reward, old_done, old_truncated, old_info = old.step(np.asarray([action], dtype=np.float32))
        _, new_reward, new_done, new_truncated, new_info = new.step(np.asarray([action], dtype=np.float32))
        assert (new_reward, new_done, new_truncated) == (old_reward, old_done, old_truncated)
        assert new_info == old_info
        assert new._positions == old._positions
        assert new._balance == old._balance


def test_execution_lot_context_tracks_held_nav_and_live_state_cache_refresh() -> None:
    from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv

    symbol = "000001.SZ"
    frame = _frame()
    env = _SeatPortfolioEnv(
        symbol_to_df={symbol: frame}, initial_balance=50000.0, window_size=20,
        trader_id="trend_lot_held", seed=7, seat_symbol_count=8,
        action_space_family="continuous_target_position", enable_sector_features=True,
        enable_cyq_features=True, enable_market_env_features=True,
        enable_market_env_raw_facts=True, enable_market_env_global_once=True,
        enable_stock_behavior_features=True, enable_execution_lot_context=True,
    )
    env.reset(seed=7, options={"fixed_active_symbols": [symbol]})
    observation, _, _, _, _ = env.step(np.asarray([0.5] + [0.0] * 7, dtype=np.float32))
    assert env._positions[symbol] > 0.0
    contract = _candidate_contract(enable_execution_lot_context=True)
    index = list(contract["feature_names"]).index("slot0.slot_reference_buy_lot_nav_ratio")
    close = float(frame.iloc[19 + env._current_step]["close"])
    nav = env._balance + env._positions[symbol] * close
    assert observation[index] == pytest.approx(close * 100.0 / nav)

    cash = env._balance
    shares = env._positions[symbol]
    for multiplier in (1.0, 2.0, 2.0):
        env.apply_live_runtime_state(
            balance_cash=cash, positions={symbol: shares * multiplier},
            avg_costs={symbol: close}, purchase_dates={}, current_step=env._current_step,
        )
        current, _ = env.build_current_runtime_observation_sample(risk_symbols=[symbol])
        expected_nav = cash + shares * multiplier * close
        assert current[index] == pytest.approx(close * 100.0 / expected_nav)
        if multiplier == 2.0:
            assert current[index] < observation[index]
