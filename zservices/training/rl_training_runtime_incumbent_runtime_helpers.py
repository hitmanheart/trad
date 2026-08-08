"""
文件路径：zservices/training/rl_training_runtime_incumbent_runtime_helpers.py
文件名：rl_training_runtime_incumbent_runtime_helpers.py
文件职责：承接 rl_training_runtime 中与 incumbent 解析、forced-continue、shadow-reset 相关的运行时 wrapper。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Protocol, TypedDict, cast

from stable_baselines3 import A2C
from stable_baselines3.common.base_class import BaseAlgorithm

from share.utils.json_mapping import as_json_dict as _json_dict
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
    _FindBestIncumbentModelFn,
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

JsonDict = dict[str, object]


class _TrainingRunManifestLike(Protocol):
    metadata: JsonDict


FallbackIncumbentGuardEvaluator = Callable[..., Mapping[str, object]]
CompareIncumbentExclusionEvaluator = Callable[..., Mapping[str, object]]
OptimizationContextBaselineRemover = Callable[..., Mapping[str, object]]
OptimizationContextMetadataApplier = Callable[
    [MutableMapping[str, object], Mapping[str, object]],
    MutableMapping[str, object],
]
CompareFormulaPayloadBuilder = Callable[[Mapping[str, object]], Mapping[str, object]]
TrainingBudgetMetadataBuilder = Callable[..., Mapping[str, object]]
TrainingRunManifestWriter = Callable[..., None]


class TrainingModeContext(TypedDict):
    meta: JsonDict
    optimization_context: JsonDict
    compare_incumbent_candidate: JsonDict | None
    training_mode: str
    parent_artifact_id: str | None
    parent_trader_type: str | None
    self_bootstrap: JsonDict
    algo_cfg_effective: JsonDict
    stage1_steps: int
    stage2_steps: int
    early_stop_state: JsonDict


def _dict_value(payload: Mapping[str, object], key: str) -> JsonDict:
    value = payload.get(key)
    return dict(value) if isinstance(value, Mapping) else {}




def _optional_json_dict(value: object) -> JsonDict | None:
    return dict(value) if isinstance(value, Mapping) else None


def _list_value(value: object) -> list[object]:
    if isinstance(value, (str, bytes)):
        return []
    return list(value) if isinstance(value, Sequence) else []


_INCUMBENT_CONTRACT_MIGRATION_KEYS = (
    "training_step_timing_migration",
    "reward_contract_migration",
    "execution_contract_migration",
)


def _resolve_effective_incumbent_continue_disabled(
    *,
    meta: MutableMapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
    disable_incumbent_continue: bool,
    incumbent_continue_disabled_before_migration: bool,
) -> bool:
    if bool(incumbent_continue_disabled_before_migration):
        return True
    if not bool(disable_incumbent_continue):
        return False

    forced_artifact_id = str(meta.get("force_continue_artifact_id") or "").strip()
    forced_manifest_path = str(meta.get("force_continue_manifest_path") or "").strip()
    candidate_artifact_id = str((incumbent_candidate or {}).get("artifact_id") or "").strip()
    candidate_manifest_path = str((incumbent_candidate or {}).get("manifest_path") or "").strip()
    forced_rejection = _dict_value(meta, "forced_continue_rejection")
    validated_forced_candidate = bool(
        forced_artifact_id
        and forced_manifest_path
        and candidate_artifact_id == forced_artifact_id
        and candidate_manifest_path == forced_manifest_path
        and not forced_rejection
    )
    migration_keys = [
        key
        for key in _INCUMBENT_CONTRACT_MIGRATION_KEYS
        if str(_dict_value(meta, key).get("status") or "") == "scratch_required"
    ]
    if not validated_forced_candidate or not migration_keys:
        return True

    for key in migration_keys:
        migration = _dict_value(meta, key)
        migration["status"] = "continued_from_validated_forced_artifact"
        migration["incumbent_use"] = "forced_continue_parent"
        meta[key] = migration
    return False


def _resolve_explicit_compare_baseline_candidate(
    *,
    trader_type: str,
    meta: Mapping[str, object],
    optimization_context: Mapping[str, object],
) -> JsonDict | None:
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
    hydrated_payload: JsonDict = dict(hydrated)

    baseline_manifest = read_json_dict(Path(baseline_manifest_path))
    if not isinstance(baseline_manifest, dict):
        return None
    stages = _dict_value(baseline_manifest, "stages")
    artifact_node = _dict_value(stages, "artifact")
    metrics = _dict_value(baseline_manifest, "metrics")
    compare = _dict_value(metrics, "compare")
    promotion = _dict_value(compare, "promotion_decision")

    if not str(hydrated_payload.get("artifact_id") or "").strip():
        artifact_id = str(
            artifact_node.get("artifact_id")
            or promotion.get("challenger_artifact_id")
            or baseline_artifact_id
            or ""
        ).strip()
        if artifact_id:
            hydrated_payload["artifact_id"] = artifact_id
    if baseline_run_id and not str(hydrated_payload.get("run_id") or "").strip():
        hydrated_payload["run_id"] = str(baseline_run_id)
    if not isinstance(hydrated_payload.get("compare_score"), (int, float)):
        candidate_score = compare.get("challenger_score")
        if not isinstance(candidate_score, (int, float)):
            candidate_score = promotion.get("challenger_compare_score")
        if isinstance(candidate_score, (int, float)):
            hydrated_payload["compare_score"] = float(candidate_score)
    return hydrated_payload


def _copy_policy_state(src_model: BaseAlgorithm, dst_model: BaseAlgorithm) -> None:
    if not hasattr(src_model, "policy") or not hasattr(dst_model, "policy"):
        raise RuntimeError("policy_state_copy_not_supported")
    dst_model.policy.load_state_dict(src_model.policy.state_dict())


def _resolve_incumbent_candidate(
    *,
    store: ModelArtifactStore,
    runtime_dir: Path,
    trader_type: str,
    required_signature: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    allow_registry_signature_mismatch_for_compare: bool = False,
    find_best_incumbent_model_fn: object | None = None,
) -> tuple[JsonDict | None, str]:
    resolved_find_best_incumbent_model_fn = cast(
        _FindBestIncumbentModelFn,
        find_best_incumbent_model_fn or find_best_incumbent_model,
    )
    candidate, source = _incumbent_resolve_incumbent_candidate(
        store=store,
        runtime_dir=runtime_dir,
        trader_type=trader_type,
        required_signature=dict(required_signature),
        compare_cfg=dict(compare_cfg),
        allow_registry_signature_mismatch_for_compare=bool(allow_registry_signature_mismatch_for_compare),
        build_incumbent_registry_path_fn=_build_incumbent_registry_path,
        load_incumbent_registry_fn=_load_incumbent_registry,
        find_best_incumbent_model_fn=resolved_find_best_incumbent_model_fn,
        read_json_dict_fn=read_json_dict,
        diagnostic_exceptions=_RL_RUNTIME_INCUMBENT_DIAGNOSTIC_EXCEPTIONS,
    )
    return _optional_json_dict(candidate), str(source)


def _resolve_forced_continue_candidate(
    *,
    meta: Mapping[str, object],
    required_signature: Mapping[str, object],
) -> tuple[JsonDict | None, str]:
    candidate, source = _incumbent_resolve_forced_continue_candidate(
        meta=dict(meta),
        required_signature=dict(required_signature),
        safe_str_fn=safe_str,
        read_json_dict_fn=read_json_dict,
    )
    return _optional_json_dict(candidate), str(source)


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
    incumbent_candidate: Mapping[str, object] | None,
    incumbent_source: str,
    promotion_decision: Mapping[str, object],
    challenger_summary: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    training_mode: str,
    meta: Mapping[str, object],
) -> JsonDict:
    return _incumbent_evaluate_bootstrap_incumbent_decision(
        incumbent_candidate=dict(incumbent_candidate) if isinstance(incumbent_candidate, Mapping) else None,
        incumbent_source=incumbent_source,
        promotion_decision=dict(promotion_decision),
        challenger_summary=dict(challenger_summary),
        evidence_gate=dict(evidence_gate),
        training_mode=training_mode,
        meta=dict(meta),
        safe_float_fn=_runtime_safe_float,
    )


def _should_replace_bootstrap_incumbent(
    *,
    existing_bootstrap_candidate: Mapping[str, object] | None,
    required_signature: Mapping[str, object],
    challenger_compare_score: float,
) -> bool:
    return _incumbent_should_replace_bootstrap_incumbent(
        existing_bootstrap_candidate=(
            dict(existing_bootstrap_candidate) if isinstance(existing_bootstrap_candidate, Mapping) else None
        ),
        required_signature=dict(required_signature),
        challenger_compare_score=float(challenger_compare_score),
    )


def _resolve_shadow_reset_policy(
    *,
    history_path: Path,
    trader_type: str,
    incumbent_candidate: Mapping[str, object] | None,
    current_fine_symbols: list[str],
    meta: Mapping[str, object],
) -> JsonDict:
    return _incumbent_resolve_shadow_reset_policy(
        history_path=history_path,
        trader_type=trader_type,
        incumbent_candidate=dict(incumbent_candidate) if isinstance(incumbent_candidate, Mapping) else None,
        current_fine_symbols=current_fine_symbols,
        meta=dict(meta),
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
    meta: JsonDict,
    manifest: _TrainingRunManifestLike,
    run_dir: Path,
    smoke_mode: bool,
    algo_cls: object,
    algo_cfg: Mapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
    incumbent_source: str,
    incumbent_artifact_id_before_run: str,
    disable_incumbent_continue: bool,
    incumbent_continue_disabled_before_migration: bool,
    disable_incumbent_resolution: bool,
    registry_write_enabled: bool,
    shadow_reset_policy: Mapping[str, object],
    continue_lr_scale: float,
    continue_stage1_scale: float,
    continue_stage2_scale: float,
    cold_start_stage1_steps: int,
    cold_start_stage2_steps: int,
    shadow_reset_stage1_steps: int,
    shadow_reset_stage2_steps: int,
    stage1_steps_requested: int,
    stage2_steps_requested: int,
    compare_cfg: Mapping[str, object],
    optimization_context: JsonDict,
    evaluate_fallback_incumbent_continue_guard_fn: FallbackIncumbentGuardEvaluator,
    should_exclude_fallback_incumbent_from_compare_fn: CompareIncumbentExclusionEvaluator,
    remove_optimization_context_compare_baseline_fn: OptimizationContextBaselineRemover,
    apply_optimization_context_metadata_fn: OptimizationContextMetadataApplier,
    build_compare_formula_payload_fn: CompareFormulaPayloadBuilder,
    build_training_budget_effective_metadata_fn: TrainingBudgetMetadataBuilder,
    write_training_run_manifest_fn: TrainingRunManifestWriter,
) -> TrainingModeContext:
    disable_incumbent_continue = _resolve_effective_incumbent_continue_disabled(
        meta=meta,
        incumbent_candidate=incumbent_candidate,
        disable_incumbent_continue=bool(disable_incumbent_continue),
        incumbent_continue_disabled_before_migration=bool(
            incumbent_continue_disabled_before_migration
        ),
    )
    training_mode = "smoke_precheck" if bool(smoke_mode) else "scratch"
    parent_artifact_id: str | None = None
    parent_trader_type: str | None = None
    self_bootstrap: JsonDict = {
        "enabled": False,
        "source": "none",
        "candidate_source": str(incumbent_source),
        "candidate_found": bool(incumbent_artifact_id_before_run),
        "continue_lr_scale": float(continue_lr_scale),
        "continue_stage1_scale": float(continue_stage1_scale),
        "continue_stage2_scale": float(continue_stage2_scale),
    }
    fallback_incumbent_guard = _json_dict(
        evaluate_fallback_incumbent_continue_guard_fn(
            meta=meta,
            incumbent_source=str(incumbent_source),
            disable_incumbent_continue=bool(disable_incumbent_continue),
        )
    )
    compare_incumbent_guard = _json_dict(
        should_exclude_fallback_incumbent_from_compare_fn(
            meta=meta,
            incumbent_source=str(incumbent_source),
        )
    )
    compare_incumbent_candidate = dict(incumbent_candidate) if isinstance(incumbent_candidate, Mapping) else None
    if bool((compare_incumbent_guard or {}).get("excluded")):
        compare_incumbent_candidate = None
        updated_optimization_context = remove_optimization_context_compare_baseline_fn(
            optimization_context,
            reason=str((compare_incumbent_guard or {}).get("reason") or "excluded"),
        )
        optimization_context = (
            dict(updated_optimization_context) if isinstance(updated_optimization_context, Mapping) else optimization_context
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
    stable_shadow_reset_guard: JsonDict = {
        "applicable": bool(str(tt) == "stable" and bool(incumbent_artifact_id_before_run)),
        "explicit_opt_in": bool(meta.get("allow_stable_shadow_reset", False)),
        "blocked": False,
        "reason": "",
        "shadow_reset_reasons": _list_value(shadow_reset_policy.get("reasons")),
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
        self_bootstrap["shadow_reset_reasons"] = _list_value(shadow_reset_policy.get("reasons"))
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
            incumbent_signature = _dict_value(incumbent_candidate or {}, "signature")
            parent_trader_type = str(incumbent_signature.get("trader_type") or tt)
            base_lr_default = 7e-4 if algo_cls is A2C else 3e-4
            base_lr = float(_runtime_safe_float(algo_cfg_effective.get("learning_rate"), base_lr_default) or base_lr_default)
            algo_cfg_effective["learning_rate"] = float(base_lr * continue_lr_scale)
            stage1_steps = max(1, int(round(float(stage1_steps_requested) * float(continue_stage1_scale))))
            stage2_steps = max(1, int(round(float(stage2_steps_requested) * float(continue_stage2_scale))))
            self_bootstrap["enabled"] = True
            self_bootstrap["source"] = "incumbent_registry_or_best_eligible"
            self_bootstrap["parent_artifact_id"] = str(parent_artifact_id)
            self_bootstrap["incumbent_compare_score"] = float(
                _runtime_safe_float((incumbent_candidate or {}).get("compare_score"), 0.0) or 0.0
            )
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
    meta["training_budget_effective"] = _json_dict(
        build_training_budget_effective_metadata_fn(
            training_mode=str(training_mode),
            cold_start_stage1_steps=int(cold_start_stage1_steps),
            cold_start_stage2_steps=int(cold_start_stage2_steps),
        continue_stage1_scale=float(continue_stage1_scale),
        continue_stage2_scale=float(continue_stage2_scale),
        continue_lr_scale=float(continue_lr_scale),
            shadow_reset_stage1_steps=int(shadow_reset_stage1_steps),
            shadow_reset_stage2_steps=int(shadow_reset_stage2_steps),
        )
    )
    meta["algo_cfg_effective"] = dict(algo_cfg_effective)
    early_stop_state: JsonDict = {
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
