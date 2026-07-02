"""
文件路径：zservices/training/rl_training_runtime_incumbent_runtime_helpers.py
文件名：rl_training_runtime_incumbent_runtime_helpers.py
文件职责：承接 rl_training_runtime 中与 incumbent 解析、forced-continue、shadow-reset 相关的运行时 wrapper。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from stable_baselines3 import A2C
from stable_baselines3.common.base_class import BaseAlgorithm

from share.utils.runtime_parse_utils import read_json_dict, safe_str
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model
from zservices.training.rl_training_runtime_data import (
    _compute_symbol_set_overlap_ratio,
    _count_recent_streak,
    _filter_history_by_trader,
    _load_history_entries,
    _load_selection_symbols_from_artifact,
)
from zservices.training.rl_training_runtime_helpers import _clamp_unit_float, _safe_float, _safe_int
from zservices.training.rl_training_runtime_incumbent import (
    _evaluate_bootstrap_incumbent_decision as _incumbent_evaluate_bootstrap_incumbent_decision,
    _hydrate_incumbent_candidate as _incumbent_hydrate_incumbent_candidate,
    _resolve_forced_continue_candidate as _incumbent_resolve_forced_continue_candidate,
    _resolve_incumbent_candidate as _incumbent_resolve_incumbent_candidate,
    _resolve_shadow_reset_policy as _incumbent_resolve_shadow_reset_policy,
    _should_replace_bootstrap_incumbent as _incumbent_should_replace_bootstrap_incumbent,
)
from zservices.training.rl_training_runtime_registry import (
    _build_incumbent_registry_path,
    _load_incumbent_registry,
)

_RL_RUNTIME_INCUMBENT_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    IndexError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _resolve_explicit_compare_baseline_candidate(
    *,
    trader_type: str,
    meta: dict[str, Any],
    optimization_context: dict[str, Any],
) -> dict[str, Any] | None:
    baseline_manifest_path = str(
        (optimization_context or {}).get("compare_baseline_manifest_path")
        or meta.get("compare_baseline_manifest_path")
        or ""
    ).strip()
    baseline_artifact_id = str(
        (optimization_context or {}).get("compare_baseline_artifact_id")
        or meta.get("compare_baseline_artifact_id")
        or ""
    ).strip()
    baseline_run_id = str(
        (optimization_context or {}).get("compare_baseline_run_id")
        or meta.get("compare_baseline_run_id")
        or ""
    ).strip()
    selection_reuse_run_id = str(
        (optimization_context or {}).get("selection_reuse_run_id")
        or meta.get("selection_reuse_run_id")
        or ""
    ).strip()
    baseline_source = str(
        (optimization_context or {}).get("compare_baseline_source")
        or meta.get("compare_baseline_source")
        or ""
    ).strip().lower()
    if not baseline_source and (baseline_manifest_path or baseline_run_id or baseline_artifact_id):
        baseline_source = "explicit_metadata"
        if selection_reuse_run_id and baseline_run_id and selection_reuse_run_id == baseline_run_id:
            baseline_source = "selection_reuse_control"
    if not baseline_source or baseline_source in {"none", "registry"} or "fallback_best_eligible" in baseline_source:
        return None
    if not baseline_manifest_path:
        return None

    hydrated = _incumbent_hydrate_incumbent_candidate(
        {
            "artifact_id": str(baseline_artifact_id),
            "manifest_path": str(baseline_manifest_path),
            "trader_type": str(trader_type),
        },
        read_json_dict_fn=read_json_dict,
        diagnostic_exceptions=_RL_RUNTIME_INCUMBENT_DIAGNOSTIC_EXCEPTIONS,
    )
    if not isinstance(hydrated, dict):
        return None

    baseline_manifest = read_json_dict(Path(baseline_manifest_path))
    if not isinstance(baseline_manifest, dict):
        return None
    stages_raw = baseline_manifest.get("stages")
    stages = stages_raw if isinstance(stages_raw, dict) else {}
    artifact_raw = stages.get("artifact")
    artifact_node = artifact_raw if isinstance(artifact_raw, dict) else {}
    metrics_raw = baseline_manifest.get("metrics")
    metrics = metrics_raw if isinstance(metrics_raw, dict) else {}
    compare_raw = metrics.get("compare")
    compare = compare_raw if isinstance(compare_raw, dict) else {}
    promotion_raw = compare.get("promotion_decision")
    promotion = promotion_raw if isinstance(promotion_raw, dict) else {}

    if not str(hydrated.get("artifact_id") or "").strip():
        artifact_id = str(
            artifact_node.get("artifact_id")
            or promotion.get("challenger_artifact_id")
            or baseline_artifact_id
            or ""
        ).strip()
        if artifact_id:
            hydrated["artifact_id"] = artifact_id
    if baseline_run_id and not str(hydrated.get("run_id") or "").strip():
        hydrated["run_id"] = str(baseline_run_id)
    if not isinstance(hydrated.get("compare_score"), (int, float)):
        candidate_score = compare.get("challenger_score")
        if not isinstance(candidate_score, (int, float)):
            candidate_score = promotion.get("challenger_compare_score")
        if isinstance(candidate_score, (int, float)):
            hydrated["compare_score"] = float(candidate_score)
    return hydrated


def _copy_policy_state(src_model: BaseAlgorithm, dst_model: BaseAlgorithm) -> None:
    if not hasattr(src_model, "policy") or not hasattr(dst_model, "policy"):
        raise RuntimeError("policy_state_copy_not_supported")
    dst_model.policy.load_state_dict(src_model.policy.state_dict())


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: dict[str, Any],
    compare_cfg: dict[str, Any],
    find_best_incumbent_model_fn: Any = find_best_incumbent_model,
) -> tuple[dict[str, Any] | None, str]:
    return _incumbent_resolve_incumbent_candidate(
        store=store,
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        required_signature=required_signature,
        compare_cfg=compare_cfg,
        build_incumbent_registry_path_fn=_build_incumbent_registry_path,
        load_incumbent_registry_fn=_load_incumbent_registry,
        find_best_incumbent_model_fn=find_best_incumbent_model_fn,
        read_json_dict_fn=read_json_dict,
        diagnostic_exceptions=_RL_RUNTIME_INCUMBENT_DIAGNOSTIC_EXCEPTIONS,
    )


def _resolve_forced_continue_candidate(
    *,
    meta: dict[str, Any],
    required_signature: dict[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    return _incumbent_resolve_forced_continue_candidate(
        meta=meta,
        required_signature=required_signature,
        safe_str_fn=safe_str,
        read_json_dict_fn=read_json_dict,
    )


def _runtime_safe_float(value: object, default: float | None = None) -> float | None:
    return _safe_float(value, 0.0 if default is None else float(default))


def _runtime_safe_int(value: object, default: int | None = None) -> int | None:
    return _safe_int(value, 0 if default is None else int(default))


def _load_selection_symbols_from_artifact_for_policy(artifact_path: str, *, key: str) -> list[str]:
    return _load_selection_symbols_from_artifact(artifact_path, key=key)


def _compute_symbol_set_overlap_ratio_for_policy(
    current_symbols: list[str],
    incumbent_symbols: list[str],
) -> float | None:
    return _compute_symbol_set_overlap_ratio(current_symbols, incumbent_symbols)


def _evaluate_bootstrap_incumbent_decision(
    *,
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
    promotion_decision: dict[str, Any],
    challenger_summary: dict[str, Any],
    evidence_gate: dict[str, Any],
    training_mode: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    return _incumbent_evaluate_bootstrap_incumbent_decision(
        incumbent_candidate=incumbent_candidate,
        incumbent_source=incumbent_source,
        promotion_decision=promotion_decision,
        challenger_summary=challenger_summary,
        evidence_gate=evidence_gate,
        training_mode=training_mode,
        meta=meta,
        safe_float_fn=_runtime_safe_float,
    )


def _should_replace_bootstrap_incumbent(
    *,
    existing_bootstrap_candidate: dict[str, Any] | None,
    required_signature: dict[str, Any],
    challenger_compare_score: float,
) -> bool:
    return _incumbent_should_replace_bootstrap_incumbent(
        existing_bootstrap_candidate=existing_bootstrap_candidate,
        required_signature=required_signature,
        challenger_compare_score=float(challenger_compare_score),
    )


def _resolve_shadow_reset_policy(
    *,
    history_path: Path,
    trader_type: str,
    incumbent_candidate: dict[str, Any] | None,
    current_fine_symbols: list[str],
    meta: dict[str, Any],
) -> dict[str, Any]:
    return _incumbent_resolve_shadow_reset_policy(
        history_path=history_path,
        trader_type=trader_type,
        incumbent_candidate=incumbent_candidate,
        current_fine_symbols=current_fine_symbols,
        meta=meta,
        safe_int_fn=_runtime_safe_int,
        safe_float_fn=_runtime_safe_float,
        clamp_unit_float_fn=_clamp_unit_float,
        filter_history_by_trader_fn=_filter_history_by_trader,
        load_history_entries_fn=_load_history_entries,
        count_recent_streak_fn=_count_recent_streak,
        read_json_dict_fn=read_json_dict,
        load_selection_symbols_from_artifact_fn=_load_selection_symbols_from_artifact_for_policy,
        compute_symbol_set_overlap_ratio_fn=_compute_symbol_set_overlap_ratio_for_policy,
    )


def resolve_training_mode_and_budget(
    *,
    tt: str,
    meta: dict[str, Any],
    manifest: Any,
    run_dir: Path,
    smoke_mode: bool,
    algo_cls: Any,
    algo_cfg: dict[str, Any],
    incumbent_candidate: dict[str, Any] | None,
    incumbent_source: str,
    incumbent_artifact_id_before_run: str,
    disable_incumbent_continue: bool,
    disable_incumbent_resolution: bool,
    registry_write_enabled: bool,
    shadow_reset_policy: dict[str, Any],
    continue_lr_scale: float,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    cold_start_stage1_steps: int,
    cold_start_stage2_steps: int,
    shadow_reset_stage1_steps: int,
    shadow_reset_stage2_steps: int,
    stage1_steps_requested: int,
    stage2_steps_requested: int,
    compare_cfg: dict[str, Any],
    optimization_context: dict[str, Any],
    evaluate_fallback_incumbent_continue_guard_fn: Any,
    should_exclude_fallback_incumbent_from_compare_fn: Any,
    remove_optimization_context_compare_baseline_fn: Any,
    apply_optimization_context_metadata_fn: Any,
    build_compare_formula_payload_fn: Any,
    build_training_budget_effective_metadata_fn: Any,
    write_training_run_manifest_fn: Any,
) -> dict[str, Any]:
    training_mode = "smoke_precheck" if bool(smoke_mode) else "scratch"
    parent_artifact_id: str | None = None
    parent_trader_type: str | None = None
    self_bootstrap: dict[str, Any] = {
        "enabled": False,
        "source": "none",
        "candidate_source": str(incumbent_source),
        "candidate_found": bool(incumbent_artifact_id_before_run),
        "continue_lr_scale": float(continue_lr_scale),
        "continue_stage1_scale": float(continue_stage1_scale),
        "continue_stage2_scale": float(continue_stage2_scale),
    }
    fallback_incumbent_guard = evaluate_fallback_incumbent_continue_guard_fn(
        meta=meta,
        incumbent_source=str(incumbent_source),
        disable_incumbent_continue=bool(disable_incumbent_continue),
    )
    compare_incumbent_guard = should_exclude_fallback_incumbent_from_compare_fn(
        meta=meta,
        incumbent_source=str(incumbent_source),
    )
    compare_incumbent_candidate = incumbent_candidate
    if bool((compare_incumbent_guard or {}).get("excluded")):
        compare_incumbent_candidate = None
        optimization_context = remove_optimization_context_compare_baseline_fn(
            optimization_context,
            reason=str((compare_incumbent_guard or {}).get("reason") or "excluded"),
        )
        apply_optimization_context_metadata_fn(meta, optimization_context)
    else:
        explicit_compare_baseline_candidate = _resolve_explicit_compare_baseline_candidate(
            trader_type=str(tt),
            meta=dict(meta),
            optimization_context=dict(optimization_context),
        )
        if isinstance(explicit_compare_baseline_candidate, dict):
            compare_incumbent_candidate = explicit_compare_baseline_candidate
    stable_shadow_reset_guard = {
        "applicable": bool(str(tt) == "stable" and bool(incumbent_artifact_id_before_run)),
        "explicit_opt_in": bool(meta.get("allow_stable_shadow_reset", False)),
        "blocked": False,
        "reason": "",
        "shadow_reset_reasons": list(shadow_reset_policy.get("reasons") or []),
    }
    meta["fallback_incumbent_guard"] = dict(fallback_incumbent_guard)
    meta["compare_incumbent_guard"] = dict(compare_incumbent_guard)
    algo_cfg_effective = dict(algo_cfg)
    stage1_steps = int(stage1_steps_requested)
    stage2_steps = int(stage2_steps_requested)
    if bool(smoke_mode):
        self_bootstrap["disabled_reason"] = "smoke_mode_forces_requested_budget"
    elif bool(shadow_reset_policy.get("triggered")):
        if bool(stable_shadow_reset_guard.get("applicable")) and not bool(
            stable_shadow_reset_guard.get("explicit_opt_in")
        ):
            stable_shadow_reset_guard["blocked"] = True
            stable_shadow_reset_guard["reason"] = "stable_shadow_reset_requires_explicit_opt_in"
            self_bootstrap["disabled_reason"] = "stable_shadow_reset_requires_explicit_opt_in"
            meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
            manifest.metadata = dict(meta)
            write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
            raise RuntimeError(
                "stable_shadow_reset_requires_explicit_opt_in:"
                " stable has compatible incumbent; "
                "set allow_stable_shadow_reset=true only for explicit diagnostic runs"
            )
        training_mode = "shadow_reset_candidate"
        stage1_steps = int(shadow_reset_stage1_steps)
        stage2_steps = int(shadow_reset_stage2_steps)
        self_bootstrap["disabled_reason"] = "shadow_reset_candidate_forced_scratch"
        self_bootstrap["shadow_reset_reasons"] = list(shadow_reset_policy.get("reasons") or [])
    elif incumbent_artifact_id_before_run:
        if bool(disable_incumbent_continue):
            training_mode = "scratch_no_continue"
            stage1_steps = int(cold_start_stage1_steps)
            stage2_steps = int(cold_start_stage2_steps)
            self_bootstrap["disabled_reason"] = "incumbent_continue_disabled"
            self_bootstrap["candidate_source"] = str(incumbent_source)
        else:
            if bool(fallback_incumbent_guard.get("blocked")):
                self_bootstrap["disabled_reason"] = str(
                    fallback_incumbent_guard.get("reason") or "formal_lane_requires_registry_current_incumbent"
                )
                meta["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
                meta["incumbent_candidate_source"] = str(incumbent_source)
                meta["self_bootstrap"] = dict(self_bootstrap)
                manifest.metadata = dict(meta)
                write_training_run_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
                raise RuntimeError(
                    "formal_fallback_incumbent_continue_blocked:"
                    f" trader={tt}; source={incumbent_source}; "
                    "formal/research promotion-oriented lanes must continue from current registry incumbent "
                    "or run scratch/disable incumbent continue explicitly"
                )
            training_mode = "self_bootstrap_continue"
            parent_artifact_id = str(incumbent_artifact_id_before_run)
            parent_trader_type = str(((incumbent_candidate or {}).get("signature") or {}).get("trader_type") or tt)
            base_lr_default = 7e-4 if algo_cls is A2C else 3e-4
            base_lr = float(algo_cfg_effective.get("learning_rate") or base_lr_default)
            algo_cfg_effective["learning_rate"] = float(base_lr * continue_lr_scale)
            stage1_steps = max(1, int(round(float(stage1_steps_requested) * float(continue_stage1_scale))))
            stage2_steps = max(1, int(round(float(stage2_steps_requested) * float(continue_stage2_scale))))
            self_bootstrap["enabled"] = True
            self_bootstrap["source"] = "incumbent_registry_or_best_eligible"
            self_bootstrap["parent_artifact_id"] = str(parent_artifact_id)
            self_bootstrap["incumbent_compare_score"] = float((incumbent_candidate or {}).get("compare_score") or 0.0)
    else:
        stage1_steps = int(cold_start_stage1_steps)
        stage2_steps = int(cold_start_stage2_steps)
        self_bootstrap["disabled_reason"] = "no_compatible_incumbent"

    meta["training_mode"] = str(training_mode)
    meta["parent_artifact_id"] = str(parent_artifact_id or "")
    meta["parent_trader_type"] = str(parent_trader_type or "")
    meta["incumbent_artifact_id_before_run"] = str(incumbent_artifact_id_before_run or "")
    meta["incumbent_candidate_source"] = str(incumbent_source)
    meta["continue_lr_scale"] = float(continue_lr_scale)
    meta["continue_stage1_scale"] = float(continue_stage1_scale)
    meta["continue_stage2_scale"] = float(continue_stage2_scale)
    meta["shadow_reset_stage1_timesteps_effective"] = int(shadow_reset_stage1_steps)
    meta["shadow_reset_stage2_timesteps_effective"] = int(shadow_reset_stage2_steps)
    meta["stage1_timesteps_requested"] = int(stage1_steps_requested)
    meta["stage2_timesteps_requested"] = int(stage2_steps_requested)
    meta["stage1_timesteps_effective"] = int(stage1_steps)
    meta["stage2_timesteps_effective"] = int(stage2_steps)
    meta["cold_start_stage1_timesteps_effective"] = int(cold_start_stage1_steps)
    meta["cold_start_stage2_timesteps_effective"] = int(cold_start_stage2_steps)
    meta["compare_config_effective"] = dict(build_compare_formula_payload_fn(compare_cfg))
    meta["stable_shadow_reset_guard"] = dict(stable_shadow_reset_guard)
    meta["self_bootstrap"] = dict(self_bootstrap)
    meta["shadow_reset_policy"] = dict(shadow_reset_policy)
    meta["disable_incumbent_continue"] = bool(disable_incumbent_continue)
    meta["disable_incumbent_resolution"] = bool(disable_incumbent_resolution)
    meta["registry_write_enabled"] = bool(registry_write_enabled)
    meta["training_budget_effective"] = build_training_budget_effective_metadata_fn(
        training_mode=str(training_mode),
        cold_start_stage1_steps=int(cold_start_stage1_steps),
        cold_start_stage2_steps=int(cold_start_stage2_steps),
        continue_stage1_scale=float(continue_stage1_scale),
        continue_stage2_scale=float(continue_stage2_scale),
        continue_lr_scale=float(continue_lr_scale),
        shadow_reset_stage1_steps=int(shadow_reset_stage1_steps),
        shadow_reset_stage2_steps=int(shadow_reset_stage2_steps),
    )
    meta["algo_cfg_effective"] = dict(algo_cfg_effective)
    early_stop_state: dict[str, Any] = {
        "enabled": False,
        "status": "retired",
        "reason": "retired_from_rl_formal_training",
        "triggered": False,
        "config": {
            "enabled": False,
            "mode": "retired_from_rl_formal_training",
        },
    }
    meta["training_early_stop"] = dict(early_stop_state)
    return {
        "meta": dict(meta),
        "optimization_context": dict(optimization_context),
        "compare_incumbent_candidate": compare_incumbent_candidate,
        "training_mode": str(training_mode),
        "parent_artifact_id": parent_artifact_id,
        "parent_trader_type": parent_trader_type,
        "self_bootstrap": dict(self_bootstrap),
        "algo_cfg_effective": dict(algo_cfg_effective),
        "stage1_steps": int(stage1_steps),
        "stage2_steps": int(stage2_steps),
        "early_stop_state": dict(early_stop_state),
    }
