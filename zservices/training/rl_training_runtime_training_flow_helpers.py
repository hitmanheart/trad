"""
文件路径：zservices/training/rl_training_runtime_training_flow_helpers.py
文件名：rl_training_runtime_training_flow_helpers.py
文件职责：承接 rl_training_runtime 中训练环境准备、warm start 与两阶段 learn 主编排。
"""

from __future__ import annotations

import time
from typing import Any

from stable_baselines3.common.base_class import BaseAlgorithm

from zservices.training.rl_training_runtime_metadata import (
    _build_trader_style_profile,
    _build_warm_start_metadata,
    _update_observation_and_vector_env_consistency,
)
from zservices.training.rl_training_runtime_observation import (
    _assert_env_matches_action_space_identity,
    _assert_env_matches_observation_contract,
)
from zservices.training.rl_training_runtime_progress import (
    _build_progress_callback_factory,
    _run_training_stage_with_progress,
)


def _resolve_risk_params_override(
    trader_type: str,
    *,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    risk_params_override: dict[str, Any] = {"buy_step_ratio": 0.15}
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
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    fundamental_analyzer: Any | None,
    fundamental_config: dict[str, Any] | None,
    reward_mode_eff: str,
    turnover_penalty_coef_eff: float,
    invalid_action_penalty_eff: float,
    risk_pressure_reward_scale_eff: float,
    risk_pressure_semantics_eff: str,
    preferred_holding_count_min_eff: Any,
    preferred_holding_count_max_eff: Any,
    holding_count_penalty_coef_eff: float,
    seat_target_position_buckets_eff: list[float],
    state_std_eff: str,
    reward_shaping_config_eff: dict[str, Any],
    fine_selection_policy: dict[str, Any],
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    build_training_env_common_kwargs_fn: Any,
    build_learning_env_fn: Any,
    vector_env_config: dict[str, Any],
    broad_train_map_effective: dict[str, Any],
    fine_map_effective: dict[str, Any],
    seed: int,
    observation_contract: dict[str, Any],
    action_space_identity: dict[str, Any],
    meta: dict[str, Any],
    manifest: Any,
    run_dir: Any,
    write_training_run_manifest_fn: Any,
    obs_builder_id: str,
    training_mode: str,
    parent_artifact_id: str | None,
    self_bootstrap: dict[str, Any],
    store: Any,
    algo_cls: type[BaseAlgorithm],
    device: str,
    algo_cfg_effective: dict[str, Any],
    diagnostic_exceptions: tuple[type[BaseException], ...],
    selection_mode: str,
    write_progress: Any,
    utc_now_iso_fn: Any,
    record_timing: Any,
    set_timing_segment: Any,
    append_vector_env_note: Any,
    record_vector_env_stage: Any,
    early_stop_state: dict[str, Any],
    stage1_steps: int,
    stage2_steps: int,
    copy_policy_state_fn: Any,
) -> dict[str, Any]:
    risk_params_override = _resolve_risk_params_override(tt, meta=meta)
    training_env_common_kwargs = build_training_env_common_kwargs_fn(
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        action_space_family=str(action_space_family),
        window_size=int(window_size),
        initial_balance=float(initial_balance),
        trader_id=f"{tt}_rl_trainer",
        risk_params_override=dict(risk_params_override),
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
        reward_shaping_config=dict(reward_shaping_config_eff),
    )
    trader_style_profile = _build_trader_style_profile(
        trader_type=str(tt),
        algo_cls=algo_cls,
        algo_cfg_effective=algo_cfg_effective,
        turnover_penalty_coef=float(turnover_penalty_coef_eff),
        continue_stage1_scale=float(continue_stage1_scale),
        continue_stage2_scale=float(continue_stage2_scale),
        buy_step_ratio=float(risk_params_override.get("buy_step_ratio") or 0.15),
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
        **training_env_common_kwargs,
    )
    record_vector_env_stage(
        "stage1",
        build_sec=float(max(0.0, time.perf_counter() - env1_build_started)),
        env_obj=env1,
    )
    env1_consistency = _assert_env_matches_observation_contract(
        stage="stage1_train_env",
        observation_contract=observation_contract,
        env=env1,
    )
    env1_action_consistency = _assert_env_matches_action_space_identity(
        stage="stage1_train_env",
        action_space_identity=action_space_identity,
        env=env1,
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
            model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)
            copy_policy_state_fn(incumbent_model, model)
            self_bootstrap["load_status"] = "loaded"
        except Exception as exc:
            self_bootstrap["load_status"] = "failed"
            self_bootstrap["load_error"] = str(exc)
            meta["self_bootstrap"] = dict(self_bootstrap)
            manifest.metadata = dict(meta)
            raise RuntimeError(f"self_bootstrap_incumbent_load_failed:{exc}") from exc
    if model is None:
        model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg_effective)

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
        **training_env_common_kwargs,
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
        env=env2,
    )
    env2_action_consistency = _assert_env_matches_action_space_identity(
        stage="stage2_train_env",
        action_space_identity=action_space_identity,
        env=env2,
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

    try:
        from stable_baselines3.common.callbacks import BaseCallback
    except diagnostic_exceptions:  # pragma: no cover
        BaseCallback = object  # type: ignore

    progress_callback_factory = _build_progress_callback_factory(
        base_callback_cls=BaseCallback,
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
        env_obj=env1,
        write_progress=write_progress,
        record_timing=record_timing,
        set_timing_segment=set_timing_segment,
        record_vector_env_stage=record_vector_env_stage,
        progress_callback_factory=progress_callback_factory,
        reset_num_timesteps=True,
    )

    stage2_set_env_started = time.perf_counter()
    model.set_env(env2)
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
        env_obj=env2,
        write_progress=write_progress,
        record_timing=record_timing,
        set_timing_segment=set_timing_segment,
        record_vector_env_stage=record_vector_env_stage,
        progress_callback_factory=progress_callback_factory,
        reset_num_timesteps=False,
    )
    meta["training_early_stop"] = dict(early_stop_state)
    manifest.metadata = dict(meta)
    write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")

    return {
        "meta": dict(meta),
        "manifest": manifest,
        "risk_params_override": dict(risk_params_override),
        "training_env_common_kwargs": dict(training_env_common_kwargs),
        "model": model,
        "env1": env1,
        "env2": env2,
        "stage1_actual_steps": int(stage1_actual_steps),
        "stage2_actual_steps": int(stage2_actual_steps),
        "stage1_budget_steps": int(stage1_budget_steps),
        "stage2_budget_steps": int(stage2_budget_steps),
    }
