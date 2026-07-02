"""
文件路径：zservices/training/rl_training_runtime_training_setup_helpers.py
文件名：rl_training_runtime_training_setup_helpers.py
文件职责：承接 rl_training_runtime 中 selection 后的训练前置上下文拼装逻辑。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def build_training_setup_context(
    *,
    meta: dict[str, Any],
    data_root: Path,
    runtime_dir: Path,
    tt: str,
    fine_map: dict[str, Any],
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
    universe_source: str,
    universe_symbols: list[str],
    candidate_symbols_full: list[str],
    broad_symbols: list[str],
    broad_train_map: dict[str, Any],
    holdout_map: dict[str, Any],
    fine_symbols: list[str],
    broad_stats: dict[str, Any],
    fine_stats: dict[str, Any],
    candidate_snapshot_facts: dict[str, Any],
    selection_mode: str,
    selection_reuse_run_id: str,
    selection_artifact_path: Path,
    fine_selection_policy: dict[str, Any],
    seed: int,
    max_broad: int,
    max_fine: int,
    window: int,
    min_rows_required: int,
    as_of_date: str,
    env_family: str,
    action_space_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    observation_builder_fallback_id: str,
    started_at: str,
    git_commit: str,
    trigger: str,
    run_id: str,
    strategy_snapshot: dict[str, Any],
    build_curriculum_window_plan_fn: Any,
    clip_symbol_map_to_recent_window_fn: Any,
    build_runtime_observation_contract_fn: Any,
    build_action_space_identity_fn: Any,
    hash_symbols_fn: Any,
) -> dict[str, Any]:
    meta = {
        **dict(meta),
        "data_root": str(data_root.as_posix()),
        "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
        "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "candidate_symbol_count": int(len(candidate_symbols_full)),
        "broad_symbol_count": int(len(broad_symbols)),
        "broad_train_count": int(len(broad_train_map)),
        "holdout_count": int(len(holdout_map)),
        "holdout_ratio": 0.2,
        "holdout_strategy": "seeded_ratio_split_v1",
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": hash_symbols_fn(broad_symbols),
        "fine_symbols_hash": hash_symbols_fn(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": list(
            candidate_snapshot_facts.get("candidate_snapshot_requested_traders") or []
        ),
        "candidate_snapshot_trader_counts": dict(
            candidate_snapshot_facts.get("candidate_snapshot_trader_counts") or {}
        ),
        "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
        "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
        "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
        "fine_pool_policy": "required_no_broad_fallback",
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_artifact_path": str(selection_artifact_path.as_posix()),
        "fine_selection_policy": dict(fine_selection_policy),
        "sampling": {"seed": int(seed), "max_broad_symbols": int(max_broad), "max_fine_symbols": int(max_fine)},
    }
    try:
        from zservices.training.stock_selection_quality_service import load_latest_trader_quality_manifest_summary

        meta["upstream_candidate_quality_summary"] = load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            as_of_date=str(as_of_date or ""),
        )
    except Exception as exc:  # noqa: BLE001
        meta["upstream_candidate_quality_summary"] = {
            "status": "error",
            "trader_type": str(tt),
            "source_path": str((Path(runtime_dir) / "stock_selection_quality_last.json").as_posix()),
            "error": str(exc),
        }

    curriculum_plan = build_curriculum_window_plan_fn(
        meta=meta,
        window_days=int(window),
        min_rows_required=int(min_rows_required),
    )
    broad_train_map_effective, broad_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        broad_train_map,
        keep_days=int(curriculum_plan.get("long_cycle_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    fine_map_effective, fine_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        fine_map,
        keep_days=int(curriculum_plan.get("recent_adaptation_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    holdout_map_effective, holdout_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        holdout_map if holdout_map else {},
        keep_days=int(curriculum_plan.get("current_market_window_days") or window),
        min_rows_required=int(min_rows_required),
    )
    if not broad_train_map_effective:
        broad_train_map_effective = dict(broad_train_map)
    if not holdout_map_effective:
        holdout_map_effective = dict(holdout_map if holdout_map else {})
    curriculum_plan["effective_stats"] = {
        "broad": dict(broad_curriculum_stats),
        "fine": dict(fine_curriculum_stats),
        "eval": dict(holdout_curriculum_stats),
    }
    meta["curriculum_window_plan"] = dict(curriculum_plan)
    observation_contract = build_runtime_observation_contract_fn(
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
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    meta["observation_contract"] = dict(observation_contract)
    meta["observation_schema_version"] = str(observation_contract.get("schema_version") or "")
    meta["feature_set_id"] = str(observation_contract.get("feature_set_id") or "")
    meta["observation_builder_id"] = str(
        observation_contract.get("observation_builder_id") or observation_builder_fallback_id or ""
    )
    meta["env_family_effective"] = str(observation_contract.get("env_family") or env_family)
    meta["seat_symbol_count_effective"] = int(observation_contract.get("seat_symbol_count") or seat_symbol_count)
    meta["seat_target_position_buckets_effective"] = list(observation_contract.get("seat_target_position_buckets") or [])
    meta["seat_target_bucket_count_effective"] = int(observation_contract.get("seat_target_bucket_count") or 0)
    meta["observation_runtime_consistency"] = {"status": "pending", "failure_reason": None, "entries": []}
    action_space_identity = build_action_space_identity_fn(
        env_family=str(observation_contract.get("env_family") or env_family),
        action_space_family=str(action_space_family),
        target_position_buckets=list(observation_contract.get("seat_target_position_buckets") or []),
    )
    meta["action_space_family"] = str(action_space_identity.get("family") or "")
    meta["action_space_version"] = str(action_space_identity.get("version") or "")
    meta["action_space_projection_mode"] = str(action_space_identity.get("projection_mode") or "")

    return {
        "meta": meta,
        "selection_fact": {
            "data_root": str(data_root.as_posix()),
            "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
            "enable_fundamental": bool(enable_fundamental),
            "enable_sector_features": bool(enable_sector_features),
            "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
            "enable_sector_raw_facts": bool(enable_sector_raw_facts),
            "enable_cyq_features": bool(enable_cyq_features),
            "enable_market_env_features": bool(enable_market_env_features),
            "enable_market_env_probe_features": bool(enable_market_env_probe_features),
            "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
            "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
            "enable_stock_behavior_features": bool(enable_stock_behavior_features),
            "universe_source": universe_source,
            "universe_symbol_count": int(len(universe_symbols)),
            "candidate_symbol_count": int(len(candidate_symbols_full)),
            "broad_symbol_count": int(len(broad_symbols)),
            "broad_train_count": int(len(broad_train_map)),
            "holdout_count": int(len(holdout_map)),
            "holdout_ratio": 0.2,
            "holdout_strategy": "seeded_ratio_split_v1",
            "fine_symbol_count": int(len(fine_symbols)),
            "broad_symbols_hash": hash_symbols_fn(broad_symbols),
            "fine_symbols_hash": hash_symbols_fn(fine_symbols),
            "broad_data_stats": broad_stats,
            "fine_data_stats": fine_stats,
            "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
            "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
            "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
            "candidate_snapshot_requested_traders": list(
                candidate_snapshot_facts.get("candidate_snapshot_requested_traders") or []
            ),
            "candidate_snapshot_trader_counts": dict(
                candidate_snapshot_facts.get("candidate_snapshot_trader_counts") or {}
            ),
            "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
            "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
            "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
            "fine_pool_policy": "required_no_broad_fallback",
            "selection_mode": selection_mode,
            "selection_reuse_run_id": selection_reuse_run_id or None,
            "selection_artifact_path": str(selection_artifact_path.as_posix()),
            "fine_selection_policy": dict(fine_selection_policy),
            "sampling": {
                "seed": int(seed),
                "max_broad_symbols": int(max_broad),
                "max_fine_symbols": int(max_fine),
            },
        },
        "curriculum_plan": dict(curriculum_plan),
        "observation_contract": dict(observation_contract),
        "action_space_identity": dict(action_space_identity),
        "broad_train_map_effective": dict(broad_train_map_effective),
        "fine_map_effective": dict(fine_map_effective),
        "holdout_map_effective": dict(holdout_map_effective),
    }
