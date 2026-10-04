"""
文件路径：zui/services/optional_capabilities_data_service.py
文件名：optional_capabilities_data_service.py
文件职责：
- 为可插拔外挂能力独立页面提供只读视图模型；
- 汇总 Pandera / RL Optuna / LGBM Optuna / QuantStats 的能力状态、最近一次研究产物与 Pandera 告警摘要；
- 不启动研究任务、不改正式 latest/history/manifest，只读取既有产物。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import SupportsFloat

from tools.diagnostics.show_capability_status import build_capability_status
from tools.diagnostics.show_pandera_alert_summary import summarize_pandera_alerts

JsonDict = dict[str, object]
JsonList = list[object]
JsonRows = list[JsonDict]

_RL_SIGNATURE_KEYS = (
    "observation_schema_version",
    "feature_set_id",
    "observation_feature_count",
    "env_family",
    "seat_symbol_count",
    "action_space_family",
    "action_space_version",
    "action_space_projection_mode",
    "policy_arch",
    "algo",
)
_RL_SIGNATURE_ALIGNED_STATUSES = {
    "aligned_to_registry",
    "research_isolated_signature_aligned",
}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _runtime_root(repo_root: Path) -> Path:
    return repo_root / "runtime_data"


def _read_json_dict(path: Path) -> JsonDict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return _dict_or_empty(payload)


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _safe_int(value: object, *, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            text = value.strip()
            return int(float(text)) if text else default
        if isinstance(value, SupportsFloat):
            return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _resolve_repo_local_path(raw_path: str, *, repo_root: Path) -> Path | None:
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    direct = Path(raw)
    if direct.exists():
        return direct
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/app/"):
        mapped = repo_root / normalized.removeprefix("/app/")
        if mapped.exists():
            return mapped
    return direct


def _resolve_optuna_child_summary_path(raw_path: str, *, repo_root: Path) -> Path | None:
    """Resolve a child summary without treating an old runtime path as proof of absence.

    Older batch manifests recorded the child study under the pre-migration
    ``runtime_data/experiments/optuna`` tree while retaining a report copy under
    ``reports/research/optuna/<study_id>/summary.json``.  The report copy is
    still read-only evidence; downstream alignment must continue to require the
    referenced training manifest and therefore remains fail-closed when that
    manifest is unavailable.
    """

    resolved = _resolve_repo_local_path(raw_path, repo_root=repo_root)
    if resolved is not None and resolved.exists():
        return resolved
    normalized = str(raw_path or "").strip().replace("\\", "/")
    marker = "/runtime_data/experiments/optuna/"
    if marker not in normalized:
        marker = "runtime_data/experiments/optuna/"
    if marker not in normalized:
        return resolved
    suffix = normalized.split(marker, 1)[1]
    study_id = suffix.split("/", 1)[0].strip()
    if not study_id:
        return resolved
    report_copy = repo_root / "reports" / "research" / "optuna" / study_id / "summary.json"
    return report_copy if report_copy.exists() else resolved


def _compact_bool(value: object) -> str:
    return "是" if bool(value) else "否"


def _read_training_manifest(path_str: str, *, repo_root: Path) -> JsonDict:
    resolved = _resolve_repo_local_path(path_str, repo_root=repo_root)
    if resolved is None:
        return {}
    try:
        return _read_json_dict(resolved)
    except (OSError, TypeError, ValueError):
        return {}


def _resolve_training_manifest_fallback(
    path_str: str,
    *,
    trader_type: str,
    repo_root: Path,
) -> Path | None:
    """Resolve only the canonical manifest for an orphaned trial path.

    Historical Optuna child summaries can retain a trial-specific path after
    the trial runtime directory is retired.  The run itself is still a valid
    training artifact when the canonical ``runtime_data/training_runs``
    manifest exists.  This helper is deliberately narrow: it only accepts a
    path containing ``training_runs/<run_id>/manifest.json`` and verifies both
    the manifest run id and trader type before returning it.
    """

    normalized = str(path_str or "").strip().replace("\\", "/")
    marker = "/training_runs/"
    if marker not in normalized or not normalized.endswith("/manifest.json"):
        return None
    run_id = normalized.split(marker, 1)[1].removesuffix("/manifest.json").strip("/")
    if not run_id or "/" in run_id:
        return None
    canonical = repo_root / "runtime_data" / "training_runs" / run_id / "manifest.json"
    if not canonical.is_file():
        return None
    manifest = _read_json_dict(canonical)
    if str(manifest.get("run_id") or "").strip() != run_id:
        return None
    if str(manifest.get("trader_type") or "").strip() != str(trader_type or "").strip():
        return None
    return canonical


def _read_training_manifest_for_alignment(
    path_str: str,
    *,
    trader_type: str,
    repo_root: Path,
) -> tuple[JsonDict, Path | None]:
    resolved = _resolve_repo_local_path(path_str, repo_root=repo_root)
    if resolved is not None and resolved.is_file():
        return _read_json_dict(resolved), resolved
    fallback = _resolve_training_manifest_fallback(
        path_str,
        trader_type=trader_type,
        repo_root=repo_root,
    )
    if fallback is None:
        return {}, None
    return _read_json_dict(fallback), fallback


def _load_rl_incumbent_registry(runtime_root: Path) -> JsonDict:
    registry_path = runtime_root / "trader_rl_incumbent_registry.json"
    payload = _read_json_dict(registry_path)
    return _dict_or_empty(payload.get("incumbents"))


def _extract_rl_signature_from_manifest(manifest: JsonDict) -> JsonDict:
    meta = _dict_or_empty(manifest.get("metadata"))
    return _dict_or_empty(meta.get("model_compatibility_signature"))


def _build_rl_optuna_incumbent_alignment(
    *,
    runtime_root: Path,
    trader_type: str,
    training_manifest_path: str,
    repo_root: Path,
) -> JsonDict:
    raw_trader = str(trader_type or "").strip()
    manifest, resolved_manifest_path = _read_training_manifest_for_alignment(
        training_manifest_path,
        trader_type=raw_trader,
        repo_root=repo_root,
    )
    if not manifest:
        return {
            "status": "missing_training_manifest",
            "trader_type": raw_trader,
            "training_manifest_path": str(training_manifest_path or ""),
            "resolved_training_manifest_path": "",
            "mismatch_keys": [],
        }

    meta = _dict_or_empty(manifest.get("metadata"))
    training_sig = _extract_rl_signature_from_manifest(manifest)
    registry = _load_rl_incumbent_registry(runtime_root)
    registry_node = _dict_or_empty(registry.get(raw_trader))
    registry_sig = _dict_or_empty(registry_node.get("signature"))
    registry_manifest = _read_training_manifest(str(registry_node.get("manifest_path") or ""), repo_root=repo_root)
    registry_meta = _dict_or_empty(registry_manifest.get("metadata"))
    incumbent_source = str(meta.get("incumbent_candidate_source") or "").strip()

    mismatch_keys: list[str] = []
    for key in _RL_SIGNATURE_KEYS:
        expected = training_sig.get(key)
        actual = registry_sig.get(key)
        if expected in (None, "", [], {}) or actual in (None, "", [], {}):
            continue
        if expected != actual:
            mismatch_keys.append(str(key))

    status = "unknown"
    if not registry_node:
        status = "missing_registry_entry"
    elif incumbent_source == "registry":
        status = "aligned_to_registry"
    elif incumbent_source == "disabled_by_metadata":
        status = "research_isolated_signature_aligned" if not mismatch_keys else "research_isolated_signature_mismatch"
    elif incumbent_source.startswith("registry_signature_mismatch"):
        status = "registry_signature_mismatch"
    elif incumbent_source.startswith("registry_missing_artifact_id"):
        status = "registry_missing_artifact_id"
    elif incumbent_source.startswith("registry_formal_ineligible"):
        status = "registry_formal_ineligible"
    elif incumbent_source.endswith("fallback_best_eligible"):
        status = "fallback_best_eligible"
    elif incumbent_source == "none":
        status = "no_incumbent_candidate"

    training_distribution_risk_enabled = bool(meta.get("enable_distribution_risk_candidate_features"))
    registry_distribution_risk_enabled = bool(registry_meta.get("enable_distribution_risk_candidate_features"))
    root_cause_hints: list[str] = []
    if (
        "feature_set_id" in mismatch_keys
        and "observation_feature_count" in mismatch_keys
        and training_distribution_risk_enabled
        and not registry_distribution_risk_enabled
    ):
        root_cause_hints.append(
            "training_manifest_enables_distribution_risk_candidate_features_but_current_registry_incumbent_does_not"
        )
    if "action_space_family" in mismatch_keys:
        root_cause_hints.append("training_and_registry_action_space_family_differ")

    return {
        "status": str(status),
        "trader_type": raw_trader,
        "training_manifest_path": str(training_manifest_path or ""),
        "resolved_training_manifest_path": (
            _normalize_path(resolved_manifest_path) if resolved_manifest_path is not None else ""
        ),
        "incumbent_candidate_source": incumbent_source,
        "seeded_incumbent_registry_path": str(meta.get("seeded_incumbent_registry_path") or ""),
        "schedule_source": str(meta.get("schedule_source") or ""),
        "registry_artifact_id": str(registry_node.get("artifact_id") or ""),
        "registry_as_of_date": str(registry_node.get("as_of_date") or ""),
        "training_signature": {key: training_sig.get(key) for key in _RL_SIGNATURE_KEYS},
        "registry_signature": {key: registry_sig.get(key) for key in _RL_SIGNATURE_KEYS},
        "mismatch_keys": mismatch_keys,
        "training_action_space_family": str(training_sig.get("action_space_family") or ""),
        "registry_action_space_family": str(registry_sig.get("action_space_family") or ""),
        "training_feature_set_id": str(training_sig.get("feature_set_id") or ""),
        "registry_feature_set_id": str(registry_sig.get("feature_set_id") or ""),
        "training_distribution_risk_enabled": training_distribution_risk_enabled,
        "registry_distribution_risk_enabled": registry_distribution_risk_enabled,
        "root_cause_hints": root_cause_hints,
    }


def _build_capability_rows(summary: JsonDict) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in _list_or_empty(summary.get("capabilities")):
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "能力": str(item.get("capability_id") or "-"),
                "状态": str(item.get("status") or "-"),
                "默认启用": _compact_bool(item.get("default_enabled")),
                "当前生效": _compact_bool(item.get("current_effective_enabled")),
                "依赖已声明": _compact_bool(item.get("dependency_declared")),
                "依赖可用": _compact_bool(item.get("dependency_available")),
                "新人提示": str(item.get("newcomer_hint") or "-"),
            }
        )
    return rows


def _build_legacy_hpo_view(summary: JsonDict) -> JsonDict:
    audit = _dict_or_empty(summary.get("legacy_hpo_audit"))
    facts = _dict_or_empty(audit.get("facts"))
    classification = _dict_or_empty(audit.get("classification"))
    delete_candidates = _dict_or_empty(audit.get("physical_delete_candidates"))
    return {
        "status": str(audit.get("status") or "missing"),
        "guidance": str(audit.get("guidance") or "").strip(),
        "cli_entrypoint_exists": bool(facts.get("cli_entrypoint_exists")),
        "retired_marker_detected": bool(facts.get("retired_marker_detected")),
        "hpo_config_declared": bool(facts.get("hpo_config_declared")),
        "hpo_config_merged_into_unified_config": bool(facts.get("hpo_config_merged_into_unified_config")),
        "optuna_declared_in_requirements": bool(facts.get("optuna_declared_in_requirements")),
        "still_referenced": [str(x) for x in _list_or_empty(classification.get("still_referenced")) if str(x).strip()],
        "retired_but_retained": [str(x) for x in _list_or_empty(classification.get("retired_but_retained")) if str(x).strip()],
        "retained_for_research_reuse": [
            str(x) for x in _list_or_empty(classification.get("retained_for_research_reuse")) if str(x).strip()
        ],
        "physical_delete_keep_for_research_reuse": [
            str(x) for x in _list_or_empty(delete_candidates.get("keep_for_research_reuse")) if str(x).strip()
        ],
        "physical_delete_keep_as_retired_compat_surface": [
            str(x) for x in _list_or_empty(delete_candidates.get("keep_as_retired_compat_surface")) if str(x).strip()
        ],
        "physical_delete_candidate_config_field_cleanup": [
            str(x) for x in _list_or_empty(delete_candidates.get("candidate_config_field_cleanup")) if str(x).strip()
        ],
        "physical_delete_candidate_cli_cleanup_after_confirmation": [
            str(x)
            for x in _list_or_empty(delete_candidates.get("candidate_cli_cleanup_after_confirmation"))
            if str(x).strip()
        ],
    }


def _build_latest_optuna_summary(runtime_root: Path, *, repo_root: Path) -> JsonDict:
    last_path = runtime_root / "research" / "optuna" / "optuna_research_last.json"
    payload = _read_json_dict(last_path)
    if not payload:
        return {
            "status": "missing",
            "last_path": _normalize_path(last_path),
            "headline": "当前还没有 Optuna research-only 结果。",
        }
    artifacts = _dict_or_empty(payload.get("artifacts"))
    best_trial = _dict_or_empty(payload.get("best_trial"))
    holding_alignment = _dict_or_empty(best_trial.get("holding_alignment"))
    secondary_acceptance = _dict_or_empty(best_trial.get("secondary_acceptance"))
    incumbent_alignment = _build_rl_optuna_incumbent_alignment(
        runtime_root=runtime_root,
        trader_type=str(payload.get("trader_type") or ""),
        training_manifest_path=str(best_trial.get("training_manifest_path") or ""),
        repo_root=repo_root,
    )
    return {
        "status": str(payload.get("status") or "unknown"),
        "study_id": str(payload.get("study_id") or ""),
        "trader_type": str(payload.get("trader_type") or ""),
        "direction": str(payload.get("direction") or ""),
        "param_section": str(payload.get("param_section") or ""),
        "completed_trial_count": _safe_int(payload.get("completed_trial_count")),
        "failed_trial_count": _safe_int(payload.get("failed_trial_count")),
        "best_value": payload.get("best_value"),
        "best_params": _dict_or_empty(payload.get("best_params")),
        "generated_at_utc": str(payload.get("generated_at_utc") or ""),
        "summary_path": str(artifacts.get("summary_path") or ""),
        "manifest_path": str(artifacts.get("manifest_path") or ""),
        "trials_path": str(artifacts.get("trials_path") or ""),
        "report_summary_path": str(artifacts.get("report_summary_path") or ""),
        "last_path": _normalize_path(last_path),
        "diagnostics": {
            "objective_mode": str(payload.get("objective_mode") or ""),
            "secondary_acceptance_mode": str(payload.get("secondary_acceptance_mode") or ""),
            "study_tag": str(payload.get("study_tag") or ""),
            "write_last_pointer": bool(payload.get("write_last_pointer")),
            "schedule_mode": str(payload.get("schedule_mode") or ""),
            "window_days": _safe_int(payload.get("window_days")),
            "stage1_timesteps": _safe_int(payload.get("stage1_timesteps")),
            "stage2_timesteps": _safe_int(payload.get("stage2_timesteps")),
            "eval_episodes": _safe_int(payload.get("eval_episodes")),
            "symbol_count": len(_list_or_empty(payload.get("symbols"))),
            "objective_source": str(best_trial.get("objective_source") or ""),
            "quality_gate_passed": best_trial.get("quality_gate_passed"),
            "evidence_gate_passed": best_trial.get("evidence_gate_passed"),
            "training_mode": str(best_trial.get("training_mode") or ""),
            "training_run_id": str(best_trial.get("training_run_id") or ""),
            "training_manifest_path": str(best_trial.get("training_manifest_path") or ""),
            "holding_alignment_status": str(holding_alignment.get("status") or ""),
            "holding_alignment_band": str(holding_alignment.get("primary_style_band") or ""),
            "holding_alignment_p50": holding_alignment.get("position_holding_days_p50"),
            "holding_alignment_mean": holding_alignment.get("position_holding_days_mean"),
            "secondary_acceptance_status": str(secondary_acceptance.get("status") or ""),
            "secondary_acceptance_accepted": secondary_acceptance.get("accepted"),
            "best_trial_selection_reason": str(payload.get("best_trial_selection_reason") or ""),
            "caught_error": str(payload.get("caught_error") or ""),
            "incumbent_alignment": incumbent_alignment,
        },
        "headline": (
            f"最近一次 Optuna 研究：{str(payload.get('study_id') or '-')}"
            f"｜completed={_safe_int(payload.get('completed_trial_count'))}"
            f"｜best_value={payload.get('best_value')}"
        ),
        "best_trial_status": str(best_trial.get("status") or ""),
    }


def _build_latest_optuna_batch_summary(
    runtime_root: Path,
    *,
    repo_root: Path,
    pointer_name: str = "optuna_batch_last.json",
    pointer_kind: str = "last_batch",
) -> JsonDict:
    last_path = runtime_root / "experiments" / "optuna_batch" / pointer_name
    payload = _read_json_dict(last_path)
    if not payload:
        return {
            "status": "missing",
            "last_path": _normalize_path(last_path),
            "pointer_kind": str(pointer_kind),
            "headline": (
                "当前还没有 RL Optuna 批量研究结果。"
                if pointer_kind == "last_batch"
                else "当前还没有成功完成的 RL Optuna 批量研究结果。"
            ),
        }
    artifacts = _dict_or_empty(payload.get("artifacts"))
    aggregate = _dict_or_empty(payload.get("aggregate"))
    trader_runs: JsonRows = [_dict_or_empty(item) for item in _list_or_empty(payload.get("trader_runs")) if isinstance(item, dict)]
    failed_traders = [
        str(item.get("trader_type") or "")
        for item in trader_runs
        if _safe_int(item.get("returncode")) != 0 and str(item.get("trader_type") or "")
    ]
    trader_alignment_rows: JsonRows = []
    for item in trader_runs:
        child_summary_path = str(item.get("summary_path") or "")
        child_summary_resolved = _resolve_optuna_child_summary_path(child_summary_path, repo_root=repo_root)
        child_summary = _read_json_dict(child_summary_resolved) if child_summary_resolved is not None else {}
        if not child_summary:
            trader_alignment_rows.append(
                {
                    "status": "missing_child_summary",
                    "trader_type": str(item.get("trader_type") or ""),
                    "child_summary_path": child_summary_path,
                    "resolved_child_summary_path": (
                        _normalize_path(child_summary_resolved)
                        if child_summary_resolved is not None and child_summary_resolved.exists()
                        else ""
                    ),
                    "training_manifest_path": "",
                    "mismatch_keys": [],
                }
            )
            continue
        best_trial = _dict_or_empty(child_summary.get("best_trial"))
        alignment = _build_rl_optuna_incumbent_alignment(
            runtime_root=runtime_root,
            trader_type=str(item.get("trader_type") or ""),
            training_manifest_path=str(best_trial.get("training_manifest_path") or ""),
            repo_root=repo_root,
        )
        alignment["child_summary_path"] = child_summary_path
        alignment["resolved_child_summary_path"] = (
            _normalize_path(child_summary_resolved) if child_summary_resolved is not None else ""
        )
        trader_alignment_rows.append(alignment)
    registry_aligned_trader_count = sum(
        1 for item in trader_alignment_rows if str(item.get("status") or "") == "aligned_to_registry"
    )
    signature_aligned_trader_count = sum(
        1 for item in trader_alignment_rows if str(item.get("status") or "") in _RL_SIGNATURE_ALIGNED_STATUSES
    )
    return {
        "status": str(payload.get("status") or "unknown"),
        "pointer_kind": str(pointer_kind),
        "batch_id": str(payload.get("batch_id") or ""),
        "trace_id": str(payload.get("trace_id") or ""),
        "request_fingerprint": str(payload.get("request_fingerprint") or ""),
        "study_tag": str(payload.get("study_tag") or ""),
        "trader_types": _list_or_empty(payload.get("trader_types")),
        "completed_trader_count": _safe_int(payload.get("completed_trader_count")),
        "failed_trader_count": _safe_int(payload.get("failed_trader_count")),
        "generated_at_utc": str(payload.get("generated_at_utc") or ""),
        "summary_path": str(artifacts.get("summary_path") or ""),
        "manifest_path": str(artifacts.get("manifest_path") or ""),
        "report_summary_path": str(artifacts.get("report_summary_path") or ""),
        "last_path": _normalize_path(last_path),
        "trader_runs": trader_runs,
        "diagnostics": {
            "objective_mode": str(payload.get("objective_mode") or ""),
            "secondary_acceptance_mode": str(payload.get("secondary_acceptance_mode") or ""),
            "schedule_mode": str(payload.get("schedule_mode") or ""),
            "n_trials_requested": _safe_int(payload.get("n_trials_requested")),
            "window_days": _safe_int(payload.get("window_days")),
            "stage1_timesteps": _safe_int(payload.get("stage1_timesteps")),
            "stage2_timesteps": _safe_int(payload.get("stage2_timesteps")),
            "eval_episodes": _safe_int(payload.get("eval_episodes")),
            "requested_max_parallel_traders": _safe_int(payload.get("requested_max_parallel_traders")),
            "effective_max_parallel_traders": _safe_int(payload.get("effective_max_parallel_traders")),
            "aligned_best_trial_count": _safe_int(aggregate.get("aligned_best_trial_count")),
            "registry_aligned_trader_count": registry_aligned_trader_count,
            "signature_aligned_trader_count": signature_aligned_trader_count,
            "quality_gate_passed_count": _safe_int(aggregate.get("quality_gate_passed_count")),
            "failed_traders": failed_traders,
            "incumbent_alignment_rows": trader_alignment_rows,
        },
        "headline": (
            f"{'最近一次 RL Optuna 批量研究' if pointer_kind == 'last_batch' else '最近一次成功完成的 RL Optuna 批量研究'}：{str(payload.get('batch_id') or '-')}"
            f"｜completed={_safe_int(payload.get('completed_trader_count'))}"
            f"｜signature_aligned={signature_aligned_trader_count}"
            f"｜registry_aligned={registry_aligned_trader_count}"
            f"｜best_trial_aligned={_safe_int(aggregate.get('aligned_best_trial_count'))}"
        ),
    }


def _build_latest_optuna_lgbm_summary(runtime_root: Path, *, repo_root: Path) -> JsonDict:
    last_path = runtime_root / "experiments" / "optuna_lgbm" / "optuna_lgbm_research_last.json"
    payload = _read_json_dict(last_path)
    if not payload:
        return {
            "status": "missing",
            "last_path": _normalize_path(last_path),
            "headline": "当前还没有 LGBM Optuna research-only 结果。",
        }
    artifacts = _dict_or_empty(payload.get("artifacts"))
    best_trial = _dict_or_empty(payload.get("best_trial"))
    training_manifest = _read_training_manifest(str(best_trial.get("manifest_path") or ""), repo_root=repo_root)
    models: JsonRows = [_dict_or_empty(item) for item in _list_or_empty(training_manifest.get("models")) if isinstance(item, dict)]
    best_model = dict(models[0]) if models else {}
    trader_key = str(best_model.get("trader_type") or "")
    stats_by_trader = _dict_or_empty(training_manifest.get("dataset_stats_by_trader"))
    trader_stats = _dict_or_empty(stats_by_trader.get(trader_key)) if trader_key else {}
    trader_splits = _dict_or_empty(trader_stats.get("splits"))
    dropped_groups = _dict_or_empty(trader_stats.get("dropped_groups"))
    secondary_acceptance = _dict_or_empty(best_trial.get("secondary_acceptance"))
    return {
        "status": str(payload.get("status") or "unknown"),
        "study_id": str(payload.get("study_id") or ""),
        "trader_types": _list_or_empty(payload.get("trader_types")),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "param_section": str(payload.get("param_section") or ""),
        "completed_trial_count": _safe_int(payload.get("completed_trial_count")),
        "failed_trial_count": _safe_int(payload.get("failed_trial_count")),
        "best_value": payload.get("best_value"),
        "best_params": _dict_or_empty(payload.get("best_params")),
        "generated_at_utc": str(payload.get("generated_at_utc") or ""),
        "summary_path": str(artifacts.get("summary_path") or ""),
        "manifest_path": str(artifacts.get("manifest_path") or ""),
        "trials_path": str(artifacts.get("trials_path") or ""),
        "report_summary_path": str(artifacts.get("report_summary_path") or ""),
        "last_path": _normalize_path(last_path),
        "diagnostics": {
            "objective_mode": str(payload.get("objective_mode") or ""),
            "secondary_acceptance_mode": str(payload.get("secondary_acceptance_mode") or ""),
            "study_tag": str(payload.get("study_tag") or ""),
            "write_last_pointer": bool(payload.get("write_last_pointer")),
            "smoke_profile": str(payload.get("smoke_profile") or ""),
            "window_signature": (
                f"{_safe_int(payload.get('train_window_months'))}/"
                f"{_safe_int(payload.get('val_window_months'))}/"
                f"{_safe_int(payload.get('test_window_months'))}"
            ),
            "train_window_months": _safe_int(payload.get("train_window_months")),
            "val_window_months": _safe_int(payload.get("val_window_months")),
            "test_window_months": _safe_int(payload.get("test_window_months")),
            "caught_error": str(payload.get("caught_error") or ""),
            "objective_source": str(best_trial.get("objective_source") or ""),
            "secondary_acceptance_status": str(secondary_acceptance.get("status") or ""),
            "secondary_acceptance_primary_mean": secondary_acceptance.get("overall_primary_anchor_mean"),
            "secondary_acceptance_support_positive_count": _safe_int(secondary_acceptance.get("support_positive_count")),
            "secondary_acceptance_support_available_count": _safe_int(secondary_acceptance.get("support_available_count")),
            "best_trial_manifest_path": str(best_trial.get("manifest_path") or ""),
            "best_trial_runtime_dir": str(best_trial.get("runtime_dir") or ""),
            "train_group_count": _safe_int(best_model.get("train_group_count")),
            "val_group_count": _safe_int(best_model.get("val_group_count")),
            "test_group_count": _safe_int(best_model.get("test_group_count")),
            "dataset_split_train": _safe_int(trader_splits.get("train")),
            "dataset_split_val": _safe_int(trader_splits.get("val")),
            "dataset_split_test": _safe_int(trader_splits.get("test")),
            "dropped_group_purged": _safe_int(dropped_groups.get("purged")),
            "dropped_group_too_small": _safe_int(dropped_groups.get("too_small")),
        },
        "headline": (
            f"最近一次 LGBM Optuna 研究：{str(payload.get('study_id') or '-')}"
            f"｜completed={_safe_int(payload.get('completed_trial_count'))}"
            f"｜best_value={payload.get('best_value')}"
        ),
        "best_trial_status": str(best_trial.get("status") or ""),
    }


def _build_latest_quantstats_summary(runtime_root: Path) -> JsonDict:
    last_path = runtime_root / "experiments" / "quantstats" / "quantstats_readonly_last.json"
    payload = _read_json_dict(last_path)
    if not payload:
        return {
            "status": "missing",
            "last_path": _normalize_path(last_path),
            "headline": "当前还没有 QuantStats 只读报告。",
        }
    artifacts = _dict_or_empty(payload.get("artifacts"))
    return {
        "status": str(payload.get("status") or "unknown"),
        "report_id": str(payload.get("report_id") or ""),
        "source_report_path": str(payload.get("source_report_path") or ""),
        "result_key": str(payload.get("result_key") or ""),
        "section": str(payload.get("section") or ""),
        "returns_source": str(payload.get("returns_source") or ""),
        "returns_count": _safe_int(payload.get("returns_count")),
        "start_date": str(payload.get("start_date") or ""),
        "end_date": str(payload.get("end_date") or ""),
        "generated_at_utc": str(payload.get("generated_at_utc") or ""),
        "html_path": str(artifacts.get("html_path") or ""),
        "summary_path": str(artifacts.get("summary_path") or ""),
        "manifest_path": str(artifacts.get("manifest_path") or ""),
        "report_summary_path": str(artifacts.get("report_summary_path") or ""),
        "last_path": _normalize_path(last_path),
        "headline": (
            f"最近一次 QuantStats 报告：{str(payload.get('report_id') or '-')}"
            f"｜source={str(payload.get('returns_source') or '-')}"
            f"｜rows={_safe_int(payload.get('returns_count'))}"
        ),
    }


def _build_rl_optuna_batch_readiness(runtime_root: Path) -> JsonDict:
    last_path = runtime_root / "tmp" / "rl_optuna_batch_readiness.json"
    payload = _read_json_dict(last_path)
    if not payload:
        return {
            "status": "missing",
            "path": _normalize_path(last_path),
            "headline": "当前还没有 RL Optuna 较重批次 readiness 摘要。",
        }
    latest_batch = _dict_or_empty(payload.get("latest_optuna_batch"))
    last_completed_batch = _dict_or_empty(payload.get("last_completed_optuna_batch"))
    batch_used_for_readiness = _dict_or_empty(payload.get("batch_used_for_readiness"))
    scan = _dict_or_empty(payload.get("scheduler_iofast_scan"))
    return {
        "status": str(payload.get("status") or "unknown"),
        "path": _normalize_path(last_path),
        "generated_at_utc": str(payload.get("generated_at_utc") or ""),
        "readiness_batch_source": str(payload.get("readiness_batch_source") or ""),
        "headline": (
            f"RL Optuna 较重批次 readiness：{str(payload.get('status') or 'unknown')}"
            f"｜batch={str(latest_batch.get('batch_id') or '-')}"
            f"｜scheduler_iofast={str(scan.get('status') or '-')}"
        ),
        "latest_optuna_batch": latest_batch,
        "last_completed_optuna_batch": last_completed_batch,
        "batch_used_for_readiness": batch_used_for_readiness,
        "scheduler_iofast_scan": scan,
        "blockers": [str(x) for x in _list_or_empty(payload.get("blockers")) if str(x).strip()],
        "warnings": [str(x) for x in _list_or_empty(payload.get("warnings")) if str(x).strip()],
    }


def build_optional_capabilities_view_model(
    *,
    repo_root: Path | None = None,
    runtime_root: Path | None = None,
    include_capability_status: bool = True,
) -> JsonDict:
    resolved_repo_root = Path(repo_root) if repo_root is not None else _repo_root()
    resolved_runtime_root = Path(runtime_root) if runtime_root is not None else _runtime_root(resolved_repo_root)

    capability_status = (
        _dict_or_empty(
            build_capability_status(repo_root=resolved_repo_root, runtime_root=resolved_runtime_root)
        )
        if include_capability_status
        else {}
    )
    pandera_summary = _dict_or_empty(
        summarize_pandera_alerts(path=resolved_runtime_root / "tmp" / "pandera_readonly_alerts.jsonl")
    )
    optuna_batch_summary = _build_latest_optuna_batch_summary(
        resolved_runtime_root,
        repo_root=resolved_repo_root,
        pointer_name="optuna_batch_last.json",
        pointer_kind="last_batch",
    )
    optuna_batch_last_completed_summary = _build_latest_optuna_batch_summary(
        resolved_runtime_root,
        repo_root=resolved_repo_root,
        pointer_name="optuna_batch_last_completed.json",
        pointer_kind="last_completed_batch",
    )
    optuna_summary = _build_latest_optuna_summary(resolved_runtime_root, repo_root=resolved_repo_root)
    optuna_lgbm_summary = _build_latest_optuna_lgbm_summary(resolved_runtime_root, repo_root=resolved_repo_root)
    quantstats_summary = _build_latest_quantstats_summary(resolved_runtime_root)
    rl_optuna_batch_readiness = _build_rl_optuna_batch_readiness(resolved_runtime_root)

    return {
        "status": "ok",
        "repo_root": _normalize_path(resolved_repo_root),
        "runtime_root": _normalize_path(resolved_runtime_root),
        "generated_at_utc": str(capability_status.get("generated_at_utc") or ""),
        "capability_status": capability_status,
        "capability_rows": _build_capability_rows(capability_status),
        "legacy_hpo": _build_legacy_hpo_view(capability_status),
        "pandera_alert_summary": pandera_summary,
        "optuna_batch_latest": optuna_batch_summary,
        "optuna_batch_last_completed": optuna_batch_last_completed_summary,
        "rl_optuna_batch_readiness": rl_optuna_batch_readiness,
        "optuna_latest": optuna_summary,
        "optuna_lgbm_latest": optuna_lgbm_summary,
        "quantstats_latest": quantstats_summary,
    }


__all__ = ["build_optional_capabilities_view_model"]
