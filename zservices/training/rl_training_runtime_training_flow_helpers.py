"""
文件路径：zservices/training/rl_training_runtime_training_flow_helpers.py
文件名：rl_training_runtime_training_flow_helpers.py
文件职责：承接 rl_training_runtime 中训练环境准备、warm start 与两阶段 learn 主编排。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, TypedDict, cast

import pandas as pd
import torch
from stable_baselines3.common.base_class import BaseAlgorithm
from stable_baselines3.common.type_aliases import GymEnv

from zservices.training.rl_serving_runtime_observation import (
    capture_initial_policy_config_snapshot,
    capture_initial_risk_config_snapshot,
)
from zservices.training.rl_training_runtime_metadata import (
    _build_trader_style_profile,
    _build_warm_start_metadata,
    _update_observation_and_vector_env_consistency,
)
from zservices.training.rl_training_runtime_observation import (
    _ActionSpaceEnvLike,
    _assert_env_matches_action_space_identity,
    _assert_env_matches_observation_contract,
    _ObservationEnvLike,
)
from zservices.training.rl_training_runtime_progress import (
    _build_progress_callback_factory,
    _ProgressWriter,
    _run_training_stage_with_progress,
    _SupportsNumEnvs,
)
from zservices.training.rl_training_runtime_schedule import (
    validate_cross_seed_training_policy_identity,
    validate_cross_seed_training_risk_identity,
    validate_evaluation_risk_config_snapshot,
    validate_training_policy_config_snapshot,
)
from zservices.training.rl_training_runtime_tradability_helpers import FrozenTrainingTradabilitySnapshot

JsonDict = dict[str, object]


def _formal_repeat_training_selection_identity(meta: Mapping[str, object] | None) -> JsonDict | None:
    metadata = meta or {}
    if (str(metadata.get("schedule_mode") or metadata.get("mode") or "").strip().lower() == "formal"
            and bool(metadata.get("formal_repeat_confirmation_required"))
            and str(metadata.get("repeat_index") or "") == "2"
            and not bool(metadata.get("research_only")) and not bool(metadata.get("diagnostic_only"))
            and str(metadata.get("training_release_lane") or "").strip().lower() != "research_only"):
        prior = metadata.get("relative_cross_seed_prior")
        identity = prior.get("identity") if isinstance(prior, Mapping) else None
        selection = identity.get("selection_identity") if isinstance(identity, Mapping) else None
        return dict(selection) if isinstance(selection, Mapping) else {}
    return None


def resolve_formal_repeat_market_env_version(*, meta: Mapping[str, object]) -> str:
    """Read the MarketEnv version that actually supplied the first seed."""
    selection = _formal_repeat_training_selection_identity(meta)
    prepared = selection.get("prepared_training_data_identity") if selection is not None else None
    market_env = prepared.get("market_env_bound_input") if isinstance(prepared, Mapping) else None
    version = market_env.get("model_version_id") if isinstance(market_env, Mapping) else None
    return version.strip() if isinstance(version, str) else ""


def _resolve_training_risk_config_snapshot(*, meta: Mapping[str, object] | None = None) -> tuple[JsonDict, JsonDict]:
    metadata = meta or {}
    selection = _formal_repeat_training_selection_identity(meta)
    if selection is not None:
        snapshot = selection.get("training_risk_config_snapshot")
        if not isinstance(snapshot, Mapping):
            raise ValueError("formal_repeat_training_risk_snapshot_invalid:prior")
        try:
            config = validate_evaluation_risk_config_snapshot(snapshot)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("formal_repeat_training_risk_snapshot_invalid:prior") from exc
        if "training_risk_config_snapshot" in metadata:
            validate_cross_seed_training_risk_identity(
                current=metadata["training_risk_config_snapshot"], prior=snapshot,
            )
        return deepcopy(config), deepcopy(dict(snapshot))
    return capture_initial_risk_config_snapshot()


class _TrainingManifest(Protocol):
    finished_at_utc: str | None
    status: str
    error: str | None
    metadata: JsonDict
    warm_start: JsonDict


class _ModelStore(Protocol):
    def load_model(self, *, artifact_id: str) -> object: ...


class _WriteTrainingRunManifestFn(Protocol):
    def __call__(self, *, manifest: _TrainingManifest, manifest_path: Path) -> None: ...


class TrainingFlowResult(TypedDict):
    meta: JsonDict
    manifest: object
    risk_params_override: JsonDict
    post_training_eval_env_kwargs: JsonDict
    model: BaseAlgorithm
    env1: GymEnv
    env2: GymEnv
    stage1_actual_steps: int
    stage2_actual_steps: int
    stage1_budget_steps: int
    stage2_budget_steps: int


def _float_or_default(value: object, default: float) -> float:
    if isinstance(value, str | SupportsFloat | SupportsIndex):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return float(default)
    return float(default)


def _seed_model_bound_environment(
    *,
    model: BaseAlgorithm,
    seed: int,
    stage: str,
) -> JsonDict:
    bound_env = model.get_env()
    if bound_env is None:
        raise RuntimeError(f"model_bound_environment_missing:{stage}")
    bound_env.seed(int(seed))
    return {
        "stage": str(stage),
        "seed": int(seed),
        "target": type(bound_env).__name__,
        "reason": "restore_canonical_environment_seed_after_algorithm_binding",
    }


def _collect_episode_start_sampling_diagnostics(env_obj: object) -> JsonDict:
    rows: list[JsonDict] = []
    env_method = getattr(env_obj, "env_method", None)
    if callable(env_method):
        raw_rows = env_method("get_episode_start_sampling_diagnostics")
        if isinstance(raw_rows, list):
            rows = [dict(row) for row in raw_rows if isinstance(row, Mapping)]
    else:
        diagnostics_fn = getattr(env_obj, "get_episode_start_sampling_diagnostics", None)
        if callable(diagnostics_fn):
            raw = diagnostics_fn()
            if isinstance(raw, Mapping):
                rows = [dict(raw)]
    if not rows:
        raise RuntimeError("episode_start_sampling_diagnostics_missing")
    for row in rows:
        row.pop("start_steps", None)
    return {
        "env_count": int(len(rows)),
        "envs": rows,
        "facts_only": True,
    }


def _apply_research_continuous_action_mean_initialization(
    *,
    model: BaseAlgorithm,
    meta: JsonDict,
    trader_type: str,
    action_space_family: str,
    training_mode: str,
    algo_name: str,
) -> None:
    raw = meta.get("research_continuous_action_mean_init")
    raw_log_std = meta.get("research_continuous_action_log_std_init")
    if raw is None and raw_log_std is None:
        return
    if raw is None:
        raise ValueError("research_continuous_action_log_std_init_requires_mean")
    requested = _float_or_default(raw, float("nan"))
    if not 0.0 <= requested <= 1.0:
        raise ValueError("research_continuous_action_mean_init_out_of_range")
    if str(trader_type) != "explorer":
        raise ValueError("research_continuous_action_mean_init_explorer_only")
    if str(action_space_family) != "continuous_target_position":
        raise ValueError("research_continuous_action_mean_init_requires_continuous_action")
    if str(algo_name).upper() != "PPO":
        raise ValueError("research_continuous_action_mean_init_requires_ppo")
    if str(training_mode) == "self_bootstrap_continue":
        raise ValueError("research_continuous_action_mean_init_requires_scratch")
    if str(meta.get("training_release_lane") or "") != "research_only":
        raise ValueError("research_continuous_action_mean_init_requires_research_only")
    if bool(meta.get("registry_write_enabled", False)):
        raise ValueError("research_continuous_action_mean_init_registry_write_forbidden")
    if not bool(meta.get("disable_incumbent_continue", False)):
        raise ValueError("research_continuous_action_mean_init_requires_continue_disabled")

    policy = getattr(model, "policy", None)
    action_net = getattr(policy, "action_net", None)
    bias = getattr(action_net, "bias", None)
    if not isinstance(bias, torch.Tensor) or int(bias.numel()) <= 0:
        raise RuntimeError("research_continuous_action_mean_init_action_bias_missing")
    log_std = getattr(policy, "log_std", None)
    if raw_log_std is not None and (
        not isinstance(log_std, torch.Tensor) or int(log_std.numel()) <= 0
    ):
        raise RuntimeError("research_continuous_action_log_std_init_missing")
    requested_log_std = (
        _float_or_default(raw_log_std, float("nan"))
        if raw_log_std is not None
        else None
    )
    if requested_log_std is not None and not -5.0 <= requested_log_std <= 1.0:
        raise ValueError("research_continuous_action_log_std_init_out_of_range")
    before = [float(value) for value in bias.detach().cpu().reshape(-1).tolist()]
    log_std_before = (
        [float(value) for value in log_std.detach().cpu().reshape(-1).tolist()]
        if isinstance(log_std, torch.Tensor)
        else []
    )
    with torch.no_grad():
        bias.fill_(float(requested))
        if requested_log_std is not None and isinstance(log_std, torch.Tensor):
            log_std.fill_(float(requested_log_std))
    after = [float(value) for value in bias.detach().cpu().reshape(-1).tolist()]
    log_std_after = (
        [float(value) for value in log_std.detach().cpu().reshape(-1).tolist()]
        if isinstance(log_std, torch.Tensor)
        else []
    )
    meta["policy_action_mean_initialization"] = {
        "schema_version": 1,
        "status": "applied",
        "source": "cli_research_override",
        "requested_bias": float(requested),
        "action_dimension": int(bias.numel()),
        "bias_before_mean": float(sum(before) / len(before)),
        "bias_after_mean": float(sum(after) / len(after)),
        "requested_log_std": requested_log_std,
        "log_std_before_mean": (
            float(sum(log_std_before) / len(log_std_before))
            if log_std_before
            else None
        ),
        "log_std_after_mean": (
            float(sum(log_std_after) / len(log_std_after))
            if log_std_after
            else None
        ),
        "default_behavior_unchanged_when_absent": True,
        "facts_only": True,
    }


def _resolve_risk_params_override(
    trader_type: str,
    *,
    meta: Mapping[str, object] | None = None,
) -> JsonDict:
    risk_params_override: JsonDict = {"buy_step_ratio": 0.15}
    if str(trader_type) == "stable":
        risk_params_override["buy_step_ratio"] = 0.10
    elif str(trader_type) == "opportunistic":
        risk_params_override["buy_step_ratio"] = 0.16
    elif str(trader_type) == "trend":
        risk_params_override["buy_step_ratio"] = 0.15
    elif str(trader_type) == "explorer":
        risk_params_override["buy_step_ratio"] = 0.18
    override_meta = dict(meta or {})
    buy_step_ratio_override = override_meta.get("buy_step_ratio")
    if isinstance(buy_step_ratio_override, (int, float)):
        risk_params_override["buy_step_ratio"] = float(buy_step_ratio_override)
    return risk_params_override


def _build_training_env_kwargs_by_stage(
    *,
    training_env_common_kwargs: Mapping[str, object],
    active_symbol_permutation_policy_eff: str,
    stage1_episode_start_policy_eff: str,
    stage2_ranked_symbols_by_date: Mapping[str, list[str]] | None,
) -> tuple[JsonDict, JsonDict, JsonDict]:
    """Keep stage1, stage2, and post-eval symbol projection semantics aligned."""
    stage1_env_kwargs = dict(training_env_common_kwargs)
    stage2_env_kwargs = dict(training_env_common_kwargs)
    post_training_eval_env_kwargs = dict(training_env_common_kwargs)
    stage1_env_kwargs["episode_start_policy"] = str(stage1_episode_start_policy_eff)
    stage2_env_kwargs["episode_start_policy"] = "fixed_zero_v1"
    post_training_eval_env_kwargs["episode_start_policy"] = "fixed_zero_v1"
    if str(active_symbol_permutation_policy_eff) == "selector_daily_held_first_v1":
        daily_rankings = {
            str(date_key): [str(symbol) for symbol in symbols]
            for date_key, symbols in dict(stage2_ranked_symbols_by_date or {}).items()
        }
        stage1_env_kwargs["active_symbol_permutation_policy"] = "episode_static_v1"
        stage1_env_kwargs["ranked_symbols_by_date"] = {}
        stage2_env_kwargs["ranked_symbols_by_date"] = dict(daily_rankings)
        post_training_eval_env_kwargs["active_symbol_permutation_policy"] = "selector_daily_held_first_v1"
        post_training_eval_env_kwargs["ranked_symbols_by_date"] = dict(daily_rankings)
    return stage1_env_kwargs, stage2_env_kwargs, post_training_eval_env_kwargs


def _resolve_training_policy_config_snapshot(*, meta: Mapping[str, object] | None = None) -> tuple[JsonDict, JsonDict]:
    """Freeze the formal stop-loss config once for one training run."""
    selection = _formal_repeat_training_selection_identity(meta)
    if selection is not None:
        inherited_snapshot = selection.get("training_policy_config_snapshot")
        try:
            config = validate_training_policy_config_snapshot(inherited_snapshot)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("formal_repeat_training_policy_snapshot_invalid:prior") from exc
        metadata = meta or {}
        if "training_policy_config_snapshot" in metadata:
            validate_cross_seed_training_policy_identity(
                current=metadata["training_policy_config_snapshot"], prior=inherited_snapshot,
            )
        if not isinstance(inherited_snapshot, Mapping):
            raise ValueError("formal_repeat_training_policy_snapshot_invalid:prior")
        return deepcopy(config), deepcopy(dict(inherited_snapshot))
    return capture_initial_policy_config_snapshot()


def run_training_flow(
    *,
    tt: str,
    env_family: str,
    seat_symbol_count: int,
    action_space_family: str,
    window_size: int,
    initial_balance: float,
    disable_dynamic_risk_scaling: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_market_env_global_once: bool,
    enable_holding_age_context: bool,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    fundamental_analyzer: object | None,
    fundamental_config: JsonDict | None,
    reward_mode_eff: str,
    turnover_penalty_coef_eff: float,
    invalid_action_penalty_eff: float,
    risk_pressure_reward_scale_eff: float,
    risk_pressure_semantics_eff: str,
    preferred_holding_count_min_eff: int | None,
    preferred_holding_count_max_eff: int | None,
    holding_count_penalty_coef_eff: float,
    seat_target_position_buckets_eff: list[float],
    state_std_eff: str,
    fine_selection_policy: Mapping[str, object],
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    build_training_env_common_kwargs_fn: Callable[..., Mapping[str, object]],
    build_learning_env_fn: Callable[..., GymEnv],
    vector_env_config: JsonDict,
    broad_train_map_effective: dict[str, pd.DataFrame],
    fine_map_effective: dict[str, pd.DataFrame],
    training_tradability_snapshots: Mapping[str, FrozenTrainingTradabilitySnapshot],
    seed: int,
    algorithm_seed: int,
    observation_contract: Mapping[str, object],
    action_space_identity: Mapping[str, object],
    meta: JsonDict,
    manifest: _TrainingManifest,
    run_dir: Path,
    write_training_run_manifest_fn: _WriteTrainingRunManifestFn,
    obs_builder_id: str,
    training_mode: str,
    parent_artifact_id: str | None,
    self_bootstrap: JsonDict,
    store: _ModelStore,
    algo_cls: type[BaseAlgorithm],
    device: str,
    algo_cfg_effective: Mapping[str, object],
    diagnostic_exceptions: tuple[type[BaseException], ...],
    selection_mode: str,
    write_progress: _ProgressWriter,
    utc_now_iso_fn: Callable[[], str],
    record_timing: Callable[..., None],
    set_timing_segment: Callable[..., None],
    append_vector_env_note: Callable[[str], None],
    record_vector_env_stage: Callable[..., None],
    early_stop_state: JsonDict,
    stage1_steps: int,
    stage2_steps: int,
    copy_policy_state_fn: Callable[[BaseAlgorithm, BaseAlgorithm], None],
    buy_execution_projection_mode_eff: str = "training_cash_only_v1",
    active_symbol_permutation_policy_eff: str = "episode_static_v1",
    stage1_episode_start_policy_eff: str = "fixed_zero_v1",
    stage2_ranked_symbols_by_date: Mapping[str, list[str]] | None = None,
) -> TrainingFlowResult:
    risk_params_override = _resolve_risk_params_override(tt, meta=meta)
    risk_config_override, risk_config_snapshot = _resolve_training_risk_config_snapshot(meta=meta)
    meta["training_risk_config_snapshot"] = dict(risk_config_snapshot)
    policy_config_override, policy_config_snapshot = _resolve_training_policy_config_snapshot(meta=meta)
    meta["training_policy_config_snapshot"] = dict(policy_config_snapshot)
    training_env_common_kwargs = build_training_env_common_kwargs_fn(
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        action_space_family=str(action_space_family),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=f"{tt}_rl_trainer",
        risk_params_override=dict(risk_params_override),
        policy_config_override=dict(policy_config_override),
        disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
        enable_fundamental=bool(enable_fundamental),
        enable_sector_features=bool(enable_sector_features),
        enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
        enable_sector_raw_facts=bool(enable_sector_raw_facts),
        enable_cyq_features=bool(enable_cyq_features),
        enable_market_env_features=bool(enable_market_env_features),
        enable_market_env_probe_features=bool(enable_market_env_probe_features),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        enable_market_env_global_once=bool(enable_market_env_global_once),
        enable_holding_age_context=bool(enable_holding_age_context),
        enable_execution_lot_context=bool(enable_execution_lot_context),
        enable_execution_quantity_context=bool(enable_execution_quantity_context),
        enable_stock_behavior_features=bool(enable_stock_behavior_features),
        enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
        fundamental_analyzer=fundamental_analyzer,
        fundamental_config=fundamental_config,
        reward_mode=str(reward_mode_eff),
        turnover_penalty_coef=float(turnover_penalty_coef_eff),
        invalid_action_penalty=float(invalid_action_penalty_eff),
        risk_pressure_reward_scale=float(risk_pressure_reward_scale_eff),
        risk_pressure_semantics=str(risk_pressure_semantics_eff),
        preferred_holding_count_min=preferred_holding_count_min_eff,
        preferred_holding_count_max=preferred_holding_count_max_eff,
        holding_count_penalty_coef=float(holding_count_penalty_coef_eff),
        target_position_buckets=list(seat_target_position_buckets_eff),
        state_standardization_mode=str(state_std_eff),
        buy_execution_projection_mode=str(buy_execution_projection_mode_eff),
        active_symbol_permutation_policy=str(active_symbol_permutation_policy_eff),
        episode_start_policy="fixed_zero_v1",
    )
    training_env_common_kwargs = dict(training_env_common_kwargs)
    training_env_common_kwargs["training_tradability_snapshots"] = deepcopy(dict(training_tradability_snapshots))
    training_env_common_kwargs["risk_config_override"] = deepcopy(risk_config_override)
    (
        stage1_env_kwargs,
        stage2_env_kwargs,
        post_training_eval_env_kwargs,
    ) = _build_training_env_kwargs_by_stage(
        training_env_common_kwargs=training_env_common_kwargs,
        active_symbol_permutation_policy_eff=str(active_symbol_permutation_policy_eff),
        stage1_episode_start_policy_eff=str(stage1_episode_start_policy_eff),
        stage2_ranked_symbols_by_date=stage2_ranked_symbols_by_date,
    )
    if str(active_symbol_permutation_policy_eff) == "selector_daily_held_first_v1":
        projection = meta.get("stage2_daily_selector_projection")
        projection_payload = dict(projection) if isinstance(projection, Mapping) else {}
        validation = projection_payload.get("validation")
        validation_payload = dict(validation) if isinstance(validation, Mapping) else {}
        ranking_dates = sorted(str(date_key) for date_key in dict(stage2_ranked_symbols_by_date or {}))
        meta["post_training_eval_semantics"] = {
            "active_symbol_permutation_policy": "selector_daily_held_first_v1",
            "evaluation_mode": "task_aligned_dynamic_single_trajectory_v1",
            "authority": "diagnostic_only",
            "in_sample_task_aligned": True,
            "is_oos": False,
            "promotion_eligible": False,
            "trajectory_count": 1,
            "ranked_symbol_date_count": int(len(ranking_dates)),
            "ranked_symbol_date_min": ranking_dates[0] if ranking_dates else "",
            "ranked_symbol_date_max": ranking_dates[-1] if ranking_dates else "",
            "projection_content_digest": str(validation_payload.get("content_digest") or ""),
            "symbol_map_source": "stage2_fine_map_effective",
            "recent_eval_semantics": "compatibility_alias_of_eval_metrics",
            "window_sweep_semantics": "not_run_same_trajectory_not_independent",
            "promotion_authority": "paired_policy_raw_recent_fair25d",
            "reason": "reuse_validated_stage2_daily_selector_projection",
        }
    trader_style_profile = _build_trader_style_profile(
        trader_type=str(tt),
        algo_cls=algo_cls,
        algo_cfg_effective=algo_cfg_effective,
        turnover_penalty_coef=float(turnover_penalty_coef_eff),
        continue_stage1_scale=float(continue_stage1_scale),
        continue_stage2_scale=float(continue_stage2_scale),
        buy_step_ratio=_float_or_default(risk_params_override.get("buy_step_ratio"), 0.15),
        fine_selection_policy=dict(fine_selection_policy),
    )
    meta["trader_style_profile"] = dict(trader_style_profile)
    manifest.metadata = dict(meta)
    write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")

    env1_build_started = time.perf_counter()
    env1 = build_learning_env_fn(
        vector_env_config=vector_env_config,
        symbol_to_df=broad_train_map_effective,
        seed=seed,
        **stage1_env_kwargs,
    )
    record_vector_env_stage(
        "stage1",
        build_sec=float(max(0.0, time.perf_counter() - env1_build_started)),
        env_obj=env1,
    )
    env1_consistency = _assert_env_matches_observation_contract(
        stage="stage1_train_env",
        observation_contract=observation_contract,
        env=cast(_ObservationEnvLike, env1),
    )
    env1_action_consistency = _assert_env_matches_action_space_identity(
        stage="stage1_train_env",
        action_space_identity=action_space_identity,
        env=cast(_ActionSpaceEnvLike, env1),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    _update_observation_and_vector_env_consistency(
        meta=meta,
        env_consistency=env1_consistency,
        env_action_consistency=env1_action_consistency,
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )
    append_vector_env_note(f"stage1_env={type(env1).__name__}:num_envs={int(getattr(env1, 'num_envs', 1) or 1)}")

    model: BaseAlgorithm | None = None
    warm_start = _build_warm_start_metadata(
        disabled_reason="removed_from_mainline",
        obs_builder_id=str(obs_builder_id),
    )
    warm_start_started = time.perf_counter()
    if training_mode == "self_bootstrap_continue" and parent_artifact_id:
        try:
            incumbent_model = store.load_model(artifact_id=str(parent_artifact_id))
            if not isinstance(incumbent_model, algo_cls):
                raise RuntimeError(f"incumbent_algo_mismatch:{type(incumbent_model).__name__}!={algo_cls.__name__}")
            algo_factory = cast(Callable[..., BaseAlgorithm], algo_cls)
            model = algo_factory(
                "MlpPolicy",
                env1,
                verbose=0,
                seed=algorithm_seed,
                device=device,
                **dict(algo_cfg_effective),
            )
            copy_policy_state_fn(incumbent_model, model)
            self_bootstrap["load_status"] = "loaded"
            meta["self_bootstrap"] = dict(self_bootstrap)
        except Exception as exc:
            self_bootstrap["load_status"] = "failed"
            self_bootstrap["load_error"] = str(exc)
            meta["self_bootstrap"] = dict(self_bootstrap)
            manifest.metadata = dict(meta)
            raise RuntimeError(f"self_bootstrap_incumbent_load_failed:{exc}") from exc
    if model is None:
        algo_factory = cast(Callable[..., BaseAlgorithm], algo_cls)
        model = algo_factory(
            "MlpPolicy",
            env1,
            verbose=0,
            seed=algorithm_seed,
            device=device,
            **dict(algo_cfg_effective),
        )
    _apply_research_continuous_action_mean_initialization(
        model=model,
        meta=meta,
        trader_type=str(tt),
        action_space_family=str(action_space_family),
        training_mode=str(training_mode),
        algo_name=str(algo_cls.__name__),
    )
    seed_restoration = {
        "stage1": _seed_model_bound_environment(
            model=model,
            seed=int(seed),
            stage="stage1",
        )
    }

    record_timing(
        "warm_start_total",
        warm_start_started,
        enabled=bool(warm_start.get("enabled")),
        source=str(warm_start.get("source") or "none"),
        training_mode=str(training_mode),
        parent_artifact_id=str(parent_artifact_id or ""),
    )

    manifest.warm_start = dict(warm_start)
    manifest.metadata = dict(meta)
    write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")

    env2_build_started = time.perf_counter()
    env2 = build_learning_env_fn(
        vector_env_config=vector_env_config,
        symbol_to_df=fine_map_effective,
        seed=seed + 7,
        **stage2_env_kwargs,
    )
    record_timing(
        "stage2_env_build",
        env2_build_started,
        selection_mode=str(selection_mode),
        env_class=str(type(env2).__name__),
        vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
    )
    record_vector_env_stage(
        "stage2",
        build_sec=float(max(0.0, time.perf_counter() - env2_build_started)),
        env_obj=env2,
    )
    stage2_contract_check_started = time.perf_counter()
    env2_consistency = _assert_env_matches_observation_contract(
        stage="stage2_train_env",
        observation_contract=observation_contract,
        env=cast(_ObservationEnvLike, env2),
    )
    env2_action_consistency = _assert_env_matches_action_space_identity(
        stage="stage2_train_env",
        action_space_identity=action_space_identity,
        env=cast(_ActionSpaceEnvLike, env2),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    record_timing(
        "stage2_contract_checks",
        stage2_contract_check_started,
        selection_mode=str(selection_mode),
    )
    _update_observation_and_vector_env_consistency(
        meta=meta,
        env_consistency=env2_consistency,
        env_action_consistency=env2_action_consistency,
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )
    append_vector_env_note(f"stage2_env={type(env2).__name__}:num_envs={int(getattr(env2, 'num_envs', 1) or 1)}")

    progress_callback_factory = _build_progress_callback_factory(
        write_progress=write_progress,
        utc_now_iso_fn=utc_now_iso_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )

    stage1_budget_steps = int(stage1_steps)
    stage2_budget_steps = int(stage2_steps)
    overall_total = int(stage1_budget_steps) + int(stage2_budget_steps)
    stage1_actual_steps, _ = _run_training_stage_with_progress(
        model=model,
        stage_name="stage1",
        stage_total=int(stage1_budget_steps),
        overall_total=int(overall_total),
        base_offset=0,
        selection_mode=str(selection_mode),
        env_obj=cast(_SupportsNumEnvs, env1),
        write_progress=write_progress,
        record_timing=record_timing,
        set_timing_segment=set_timing_segment,
        record_vector_env_stage=record_vector_env_stage,
        progress_callback_factory=progress_callback_factory,
        reset_num_timesteps=True,
    )

    stage2_set_env_started = time.perf_counter()
    model.set_env(env2)
    seed_restoration["stage2"] = {
        "stage": "stage2",
        "seed": int(seed) + 7,
        "target": type(env2).__name__,
        "reason": "constructed_environment_seed_preserved_set_env_does_not_reseed",
    }
    meta["training_environment_seed_restoration"] = seed_restoration
    record_timing(
        "stage2_set_env",
        stage2_set_env_started,
        selection_mode=str(selection_mode),
        env_class=str(type(env2).__name__),
        vector_env_num_envs=int(getattr(env2, "num_envs", 1) or 1),
    )
    stage2_actual_steps, _ = _run_training_stage_with_progress(
        model=model,
        stage_name="stage2",
        stage_total=int(stage2_budget_steps),
        overall_total=int(overall_total),
        base_offset=int(stage1_budget_steps),
        selection_mode=str(selection_mode),
        env_obj=cast(_SupportsNumEnvs, env2),
        write_progress=write_progress,
        record_timing=record_timing,
        set_timing_segment=set_timing_segment,
        record_vector_env_stage=record_vector_env_stage,
        progress_callback_factory=progress_callback_factory,
        reset_num_timesteps=False,
    )
    raw_sampling = meta.get("episode_start_sampling")
    sampling = dict(raw_sampling) if isinstance(raw_sampling, Mapping) else {}
    sampling["status"] = "observed"
    stage1_sampling = _collect_episode_start_sampling_diagnostics(env1)
    stage2_sampling = _collect_episode_start_sampling_diagnostics(env2)
    sampling["stage1"] = stage1_sampling
    sampling["stage2"] = stage2_sampling
    meta["episode_start_sampling"] = sampling
    seed_contract_raw = meta.get("training_seed_contract")
    seed_contract = (
        dict(seed_contract_raw)
        if isinstance(seed_contract_raw, Mapping)
        else {}
    )
    if bool(seed_contract.get("algorithm_seed_decoupled")):
        schedule_identity: JsonDict = {}
        for stage_key, stage_sampling in (
            ("stage1", stage1_sampling),
            ("stage2", stage2_sampling),
        ):
            env_rows = stage_sampling.get("envs")
            schedule_identity[stage_key] = [
                {
                    "env_index": int(index),
                    "episode_count": row.get("episode_count"),
                    "active_symbol_schedule_count": row.get(
                        "active_symbol_schedule_count"
                    ),
                    "active_symbol_schedule_digest_sha256": row.get(
                        "active_symbol_schedule_digest_sha256"
                    ),
                    "contract_version": row.get(
                        "active_symbol_schedule_digest_contract_version"
                    ),
                }
                for index, row in enumerate(env_rows)
                if isinstance(row, Mapping)
            ] if isinstance(env_rows, list) else []
        seed_contract["active_symbol_schedule_identity"] = schedule_identity
        meta["training_seed_contract"] = seed_contract
    meta["training_early_stop"] = dict(early_stop_state)
    manifest.metadata = dict(meta)
    write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")

    return {
        "meta": dict(meta),
        "manifest": manifest,
        "risk_params_override": dict(risk_params_override),
        "post_training_eval_env_kwargs": dict(post_training_eval_env_kwargs),
        "model": model,
        "env1": env1,
        "env2": env2,
        "stage1_actual_steps": int(stage1_actual_steps),
        "stage2_actual_steps": int(stage2_actual_steps),
        "stage1_budget_steps": int(stage1_budget_steps),
        "stage2_budget_steps": int(stage2_budget_steps),
    }
