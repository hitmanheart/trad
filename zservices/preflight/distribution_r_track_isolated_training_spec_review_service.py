"""
文件路径：zservices/preflight/distribution_r_track_isolated_training_spec_review_service.py
文件名：distribution_r_track_isolated_training_spec_review_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 `R轨` isolated training spec review 只读承接产物；
- 复用 `isolated_ablation_pre_review + no_write_ablation_readout`，定义首轮隔离训练实验的候选 observation 草案、隔离路径、验证口径与 rollback 边界；
- 不启动训练、不写 candidate artifact、不注册 runtime profile、不改正式 RL observation/reward/action/label/serving。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_ISOLATED_OUTPUT_ROOT,
    read_distribution_r_track_isolated_runtime_readiness,
)
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_isolated_training_spec_review_v1"
PRODUCER_VERSION = "distribution_r_track_isolated_training_spec_review_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
_DEFAULT_FIRST_PASS_TRADERS = ("stable", "trend")
_DEFAULT_EXPANSION_TRADERS = ("opportunistic", "explorer")
_DEFAULT_STAGE1_TIMESTEPS = 1_000_000
_DEFAULT_STAGE2_TIMESTEPS = 400_000
_DEFAULT_EVAL_EPISODES = 20
_MIN_RECOMMENDED_FEATURE_COUNT = 3
_DEFAULT_ISOLATED_OUTPUT_ROOT_TEXT = DEFAULT_ISOLATED_OUTPUT_ROOT.as_posix()


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _resolve_track_payload(
    *,
    runtime_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root / "research" / "distribution_r_track",
        stem=stem,
        as_of_date=as_of_date,
    )
    return _safe_dict(payload), str(path or "")


def _build_candidate_observation_schema_version_draft(baseline_schema_version: str) -> str:
    normalized = str(baseline_schema_version or "").strip()
    if not normalized:
        return "d1_observation_distribution_risk_candidate_draft"
    return f"{normalized}_distribution_risk_candidate_draft"


def _build_preflight_readiness(
    *,
    no_write_payload: dict[str, Any],
    pre_review_payload: dict[str, Any],
    candidate_observation_schema_version_draft: str,
    candidate_feature_set_id_draft: str,
    recommended_feature_names: list[str],
    runtime_state: dict[str, Any],
) -> dict[str, Any]:
    verdict = _safe_dict(no_write_payload.get("verdict"))
    pre_review_summary = _safe_dict(pre_review_payload.get("review_summary"))
    observation_proxy_metrics = _safe_dict(no_write_payload.get("observation_proxy_metrics"))
    candidate_pack_coverage_mean = _coerce_float(observation_proxy_metrics.get("candidate_pack_coverage_mean"))

    verdict_ready = str(verdict.get("status") or "") == "worth_isolated_training_experiment"
    pre_review_ready = bool(pre_review_summary.get("ready_for_isolated_ablation_design") is True)
    feature_pack_ready = len(recommended_feature_names) >= _MIN_RECOMMENDED_FEATURE_COUNT
    isolated_root_defined = True
    scope_defined = True
    formal_boundary_preserved = (
        bool(no_write_payload.get("ready_for_training_run") is False)
        and bool(no_write_payload.get("ready_for_runtime_profile") is False)
        and bool(pre_review_payload.get("ready_for_training_run") is False)
    )
    candidate_runtime_ready = bool(runtime_state.get("candidate_runtime_ready") is True)
    isolated_writer_ready = bool(runtime_state.get("isolated_writer_ready") is True)
    design_prereqs_ready = (
        verdict_ready
        and pre_review_ready
        and feature_pack_ready
        and isolated_root_defined
        and scope_defined
        and formal_boundary_preserved
    )
    implementation_readiness = _safe_dict(runtime_state.get("candidate_implementation_readiness"))
    implementation_ready = bool(implementation_readiness.get("candidate_implementation_ready") is True)

    checks = [
        {
            "check_id": "no_write_verdict_supports_isolated_training",
            "passed": verdict_ready,
            "detail": str(verdict.get("status") or "missing_verdict"),
        },
        {
            "check_id": "pre_review_ready_for_design",
            "passed": pre_review_ready,
            "detail": str(pre_review_summary.get("review_status") or "missing_review_status"),
        },
        {
            "check_id": "recommended_feature_pack_ready",
            "passed": feature_pack_ready,
            "recommended_feature_count": int(len(recommended_feature_names)),
            "minimum_required": _MIN_RECOMMENDED_FEATURE_COUNT,
        },
        {
            "check_id": "candidate_pack_coverage_mean_observed",
            "passed": candidate_pack_coverage_mean is not None,
            "candidate_pack_coverage_mean": candidate_pack_coverage_mean,
        },
        {
            "check_id": "stable_trend_first_pass_scope_defined",
            "passed": scope_defined,
            "first_pass_traders": list(_DEFAULT_FIRST_PASS_TRADERS),
            "expansion_traders": list(_DEFAULT_EXPANSION_TRADERS),
        },
        {
            "check_id": "isolated_artifact_root_defined",
            "passed": isolated_root_defined,
            "root": f"{_DEFAULT_ISOLATED_OUTPUT_ROOT_TEXT}/",
        },
        {
            "check_id": "formal_boundary_preserved",
            "passed": formal_boundary_preserved,
            "detail": "no_write_and_pre_review_both_keep_ready_for_training_run_false",
        },
        {
            "check_id": "candidate_observation_runtime_implemented",
            "passed": candidate_runtime_ready,
            "detail": str(
                _safe_dict(runtime_state.get("runtime_artifact_read")).get("status")
                or "candidate_observation_runtime_missing"
            ),
            "artifact_path": str(
                _safe_dict(runtime_state.get("paths")).get("observation_runtime_last") or ""
            ),
        },
        {
            "check_id": "isolated_writer_ready",
            "passed": isolated_writer_ready,
            "detail": str(
                _safe_dict(runtime_state.get("manifest_artifact_read")).get("status")
                or "isolated_candidate_manifest_writer_missing"
            ),
            "artifact_path": str(_safe_dict(runtime_state.get("paths")).get("manifest_last") or ""),
        },
        {
            "check_id": "training_still_blocked",
            "passed": True,
            "detail": "spec_review_only_never_starts_training",
        },
    ]

    blocking_reasons: list[str] = []
    if not verdict_ready:
        blocking_reasons.append("no_write_verdict_not_ready_for_isolated_training")
    if not pre_review_ready:
        blocking_reasons.append("pre_review_not_ready_for_isolated_training_design")
    if not feature_pack_ready:
        blocking_reasons.append("recommended_feature_pack_below_minimum")
    if not candidate_runtime_ready:
        blocking_reasons.append("candidate_observation_runtime_not_implemented")
    if not isolated_writer_ready:
        blocking_reasons.append("isolated_candidate_manifest_writer_not_implemented")

    status = (
        "manual_isolated_run_approval_prereqs_ready"
        if (design_prereqs_ready and implementation_ready)
        else (
            "design_ready_pending_candidate_runtime"
            if design_prereqs_ready
            else "blocked_before_isolated_training_spec"
        )
    )
    return {
        "review_version": "distribution_r_track_isolated_training_run_preflight_readiness_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "design_prereqs_ready": bool(design_prereqs_ready),
        "design_ready_for_manual_isolated_run_approval": bool(design_prereqs_ready and implementation_ready),
        "ready_for_training_run": False,
        "ready_for_candidate_artifact_write": False,
        "ready_for_formal_promotion": False,
        "checks": checks,
        "candidate_implementation_readiness": {
            "candidate_id": str(
                implementation_readiness.get("candidate_id") or "distribution_risk_low_dim_v1_candidate"
            ),
            "candidate_implementation_ready": bool(implementation_ready),
            "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
            "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
            "implementation_kind": str(
                implementation_readiness.get("implementation_kind")
                or "research_only_observation_candidate_plus_isolated_training_lane"
            ),
            "implemented_change_surfaces": [
                str(item)
                for item in _safe_list(implementation_readiness.get("implemented_change_surfaces"))
                if str(item or "").strip()
            ],
            "missing_change_surfaces": [
                str(item)
                for item in _safe_list(implementation_readiness.get("missing_change_surfaces"))
                if str(item or "").strip()
            ],
            "blocking_reason": str(
                implementation_readiness.get("blocking_reason")
                or "explicit_candidate_observation_runtime_not_implemented"
            ),
        },
        "runtime_artifact_read": _safe_dict(runtime_state.get("runtime_artifact_read")),
        "manifest_artifact_read": _safe_dict(runtime_state.get("manifest_artifact_read")),
        "manual_isolated_run_command_draft": {
            "container": "scheduler_iofast",
            "status": (
                "manual_explicit_approval_required"
                if implementation_ready
                else "blocked_until_candidate_runtime_exists"
            ),
            "future_entrypoint_options": [
                "tools/run_distribution_r_track_isolated_training.py",
            ],
            "required_future_flags": [
                f"--trader-types {','.join(_DEFAULT_FIRST_PASS_TRADERS)}",
                "--as-of-date <selection_window_end>",
                f"--isolated-output-root {_DEFAULT_ISOLATED_OUTPUT_ROOT_TEXT}",
            ],
        },
        "required_before_any_isolated_run": [
            "user_explicit_approval",
            "candidate_observation_runtime_implemented",
            "isolated_candidate_manifest_writer_implemented",
            "rollback_trace_fields_wired",
            "same_window_same_reward_same_eval_compare_plan_locked",
        ],
        "blocking_reasons": blocking_reasons,
        "formal_consumers": [],
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "reward_or_action_label_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def generate_distribution_r_track_isolated_training_spec_review(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_isolated_training_spec_review_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_isolated_training_spec_review_history"
    target_date = normalize_iso_date(as_of_date)

    pre_review_payload, pre_review_path = _resolve_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_isolated_ablation_pre_review",
        as_of_date=target_date,
    )
    no_write_payload, no_write_path = _resolve_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_no_write_ablation_readout",
        as_of_date=target_date,
    )

    review_summary = _safe_dict(pre_review_payload.get("review_summary"))
    candidate_contract = _safe_dict(no_write_payload.get("candidate_contract"))
    observation_proxy_metrics = _safe_dict(no_write_payload.get("observation_proxy_metrics"))
    recommended_feature_names = [
        str(item)
        for item in _safe_list(candidate_contract.get("recommended_feature_names"))
        if str(item or "").strip()
    ]
    deferred_feature_names = [
        str(item)
        for item in _safe_list(candidate_contract.get("deferred_feature_names"))
        if str(item or "").strip()
    ]
    baseline_observation_schema_version = RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    candidate_observation_schema_version_draft = _build_candidate_observation_schema_version_draft(
        baseline_observation_schema_version
    )
    candidate_feature_set_id_draft = str(candidate_contract.get("contract_name") or "distribution_risk_low_dim_v1_candidate")
    no_write_ready = str(_safe_dict(no_write_payload.get("verdict")).get("status") or "") == (
        "worth_isolated_training_experiment"
    )
    pre_review_ready = bool(review_summary.get("ready_for_isolated_ablation_design") is True)
    feature_pack_ready = len(recommended_feature_names) >= _MIN_RECOMMENDED_FEATURE_COUNT
    design_ready = no_write_ready and pre_review_ready and feature_pack_ready
    status = "isolated_training_spec_ready" if design_ready else "isolated_training_spec_blocked"
    runtime_state = read_distribution_r_track_isolated_runtime_readiness(
        runtime_root=runtime_root_path,
        output_root=runtime_root_path / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to(DEFAULT_RUNTIME_ROOT),
        as_of_date=target_date,
    )
    preflight = _build_preflight_readiness(
        no_write_payload=no_write_payload,
        pre_review_payload=pre_review_payload,
        candidate_observation_schema_version_draft=candidate_observation_schema_version_draft,
        candidate_feature_set_id_draft=candidate_feature_set_id_draft,
        recommended_feature_names=recommended_feature_names,
        runtime_state=runtime_state,
    )

    effective_date = normalize_iso_date(
        no_write_payload.get("as_of_date")
        or pre_review_payload.get("as_of_date")
        or target_date
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": status if (pre_review_payload and no_write_payload) else "missing_inputs",
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/spec_review",
        "claim_boundary": "isolated_training_spec_review_only",
        "as_of_date": effective_date,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.preflight.distribution_r_track_isolated_training_spec_review_service.generate_distribution_r_track_isolated_training_spec_review",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "runtime_data/research/distribution_r_track/*",
            "zui/services/rl_research_data_service.py",
            "future_explicit_distribution_r_track_isolated_training_run",
        ],
        "source_reviews": {
            "distribution_r_track_isolated_ablation_pre_review": pre_review_payload.get("schema_version"),
            "distribution_r_track_no_write_ablation_readout": no_write_payload.get("schema_version"),
        },
        "baseline_contract": {
            "observation_schema_version": baseline_observation_schema_version,
            "distribution_risk_feature_count": 0,
            "runtime_profile_changed": False,
            "training_started": False,
        },
        "candidate_contract": {
            "contract_name": candidate_feature_set_id_draft,
            "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
            "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
            "added_feature_names": recommended_feature_names,
            "deferred_feature_names": deferred_feature_names,
            "feature_count_delta": int(len(recommended_feature_names)),
            "source_fact_version": str(candidate_contract.get("source_fact_version") or ""),
        },
        "isolated_training_spec": {
            "spec_version": "distribution_r_track_isolated_training_spec_v1_readonly",
            "training_run_allowed_now": False,
            "trigger_policy": "manual_explicit_approval_required",
            "compare_scope": {
                "first_pass_traders": list(_DEFAULT_FIRST_PASS_TRADERS),
                "expand_only_if_first_pass_not_clearly_negative": list(_DEFAULT_EXPANSION_TRADERS),
                "same_window_required": True,
                "same_reward_required": True,
                "same_eval_required": True,
                "only_difference_allowed": "distribution_risk_low_dim_candidate_features",
            },
            "training_budget_draft": {
                "stage1_timesteps": _DEFAULT_STAGE1_TIMESTEPS,
                "stage2_timesteps": _DEFAULT_STAGE2_TIMESTEPS,
                "eval_episodes": _DEFAULT_EVAL_EPISODES,
                "formal_repeat_runs": 1,
                "budget_source": "tools/run_rl_manual_compat_training.py default profile",
            },
            "candidate_versions": {
                "baseline_observation_schema_version": baseline_observation_schema_version,
                "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
                "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
                "candidate_manifest_schema_version_draft": (
                    "distribution_r_track_isolated_training_manifest_v1_readonly"
                ),
            },
            "model_should_learn": [
                "distribution_risk_low_dim_context_as_research_only_observation_candidate",
                "high_distribution_risk_hold_or_exposure_reduction_hint",
            ],
            "model_must_not_learn": [
                "formal_reward_change",
                "formal_action_space_change",
                "formal_label_change",
                "trader_plan_or_order_gate",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "data_isolation_policy": {
            "write_policy": "no_write_in_spec_review",
            "research_or_shadow_only_root_draft": f"{_DEFAULT_ISOLATED_OUTPUT_ROOT_TEXT}/",
            "must_not_write_paths": [
                "runtime_data/trader_rl_incumbent_registry.json",
                "runtime_data/training_history.json",
                "runtime_data/tmp/rl_training_batch_last.json",
            ],
            "formal_data_pollution_guard": [
                "candidate artifacts must stay under tmp or dedicated isolated root",
                "candidate manifest must carry source_no_write_readout_path",
                "candidate run must not update incumbent registry or formal serving snapshot",
            ],
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": (
                (
                    DEFAULT_ISOLATED_OUTPUT_ROOT
                    / "distribution_r_track_isolated_training_manifest_last.json"
                ).as_posix()
            ),
            "candidate_history_dir_draft": (
                f"{(DEFAULT_ISOLATED_OUTPUT_ROOT / 'distribution_r_track_isolated_training_manifest_history').as_posix()}/"
            ),
            "candidate_observation_runtime_last_path_draft": (
                (
                    DEFAULT_ISOLATED_OUTPUT_ROOT
                    / "distribution_r_track_observation_runtime_last.json"
                ).as_posix()
            ),
            "candidate_observation_runtime_history_dir_draft": (
                f"{(DEFAULT_ISOLATED_OUTPUT_ROOT / 'distribution_r_track_observation_runtime_history').as_posix()}/"
            ),
            "candidate_model_dir_draft": (
                f"{(DEFAULT_ISOLATED_OUTPUT_ROOT / 'models').as_posix()}/{{run_id}}/"
            ),
            "candidate_manifest_required_fields": [
                "run_id",
                "source_no_write_readout_path",
                "baseline_observation_schema_version",
                "candidate_observation_schema_version_draft",
                "candidate_feature_set_id_draft",
                "recommended_feature_names",
                "rollback_observation_schema_version",
                "validation_scope_traders",
            ],
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
            "candidate_artifact_written_now": False,
        },
        "isolated_validation_plan": {
            "plan_version": "distribution_r_track_isolated_training_validation_plan_v1_readonly",
            "primary_metrics": [
                "profitability_after_fee",
                "max_drawdown",
                "sharpe_ratio",
                "turnover_cost_ratio",
            ],
            "behavior_or_proxy_checks": [
                "high_distribution_risk_hold_days_not_worse",
                "next_day_exposure_after_high_distribution_signal_not_worse",
            ],
            "minimum_pass_conditions": [
                "stable_and_trend do not show clear negative direction on profitability_after_fee",
                "max_drawdown does not materially worsen",
                "turnover_cost_ratio does not materially worsen",
                "candidate artifacts stay isolated from formal latest/history/manifest",
            ],
            "expansion_rule": (
                "only_when_stable_and_trend_are_not_clearly_negative_expand_to_opportunistic_and_explorer"
            ),
        },
        "shadow_run_preflight_readiness": preflight,
        "readiness": {
            "ready_for_isolated_training_spec": bool(design_ready),
            "ready_for_training_run": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "blocking_reason": (
                str(_safe_dict(preflight.get("candidate_implementation_readiness")).get("blocking_reason") or "")
                if (design_ready and bool(preflight.get("design_ready_for_manual_isolated_run_approval")))
                else (
                    "candidate_runtime_missing_even_though_spec_ready"
                    if design_ready
                    else "no_write_or_pre_review_prereqs_not_ready"
                )
            ),
        },
        "runtime_artifacts": {
            "observation_runtime_last": str(_safe_dict(runtime_state.get("paths")).get("observation_runtime_last") or ""),
            "manifest_last": str(_safe_dict(runtime_state.get("paths")).get("manifest_last") or ""),
        },
        "recommended_next_step": (
            "runtime / writer 已齐；下一步若用户继续显式批准，才可在 scheduler_iofast 内跑 stable+trend 首轮隔离对照。"
            if bool(_safe_dict(preflight.get("candidate_implementation_readiness")).get("candidate_implementation_ready") is True)
            else (
                "若继续推进，下一步才是显式实现 candidate observation runtime 与 isolated writer；"
                "本 spec review 不启动训练。"
            )
        ),
        "input_observations": {
            "candidate_ready_count": int(observation_proxy_metrics.get("candidate_ready_count") or 0),
            "candidate_pack_coverage_mean": _coerce_float(
                observation_proxy_metrics.get("candidate_pack_coverage_mean")
            ),
            "review_summary": str(review_summary.get("review_status") or ""),
        },
        "ready_for_formal_promotion": False,
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "formal_latest_history_manifest_written",
            "reward_or_action_label_change",
            "team_gate_or_position_sizing_signal",
        ],
        "input_sources": {
            "distribution_r_track_isolated_ablation_pre_review": pre_review_path,
            "distribution_r_track_no_write_ablation_readout": no_write_path,
        },
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_isolated_training_spec_review",
]
