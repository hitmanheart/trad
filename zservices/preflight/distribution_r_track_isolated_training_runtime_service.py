"""
文件路径：zservices/preflight/distribution_r_track_isolated_training_runtime_service.py
文件名：distribution_r_track_isolated_training_runtime_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 `R轨` research-only 隔离训练 runtime / manifest 骨架；
- 复用 `distribution_r_track_observation_candidate + distribution_r_track_isolated_training_spec_review`，
  只在 `runtime_data/tmp/rl_distribution_risk_isolated_training/` 下写入候选 observation runtime 与 rollback trace；
- 不启动训练、不注册 runtime profile、不改正式 RL observation/reward/action/label/serving，不写正式 latest/history/manifest。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_observation_runtime_v1"
MANIFEST_SCHEMA_VERSION = "distribution_r_track_isolated_training_manifest_v1"
PRODUCER_VERSION = "distribution_r_track_isolated_training_runtime_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "tmp" / "rl_distribution_risk_isolated_training"
DEFAULT_HISTORY_KEEP = 30
_OBSERVATION_RUNTIME_STEM = "distribution_r_track_observation_runtime"
_MANIFEST_STEM = "distribution_r_track_isolated_training_manifest"
_REQUIRED_MANIFEST_FIELDS = (
    "run_id",
    "source_no_write_readout_path",
    "baseline_observation_schema_version",
    "candidate_observation_schema_version_draft",
    "candidate_feature_set_id_draft",
    "recommended_feature_names",
    "rollback_observation_schema_version",
    "validation_scope_traders",
)


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _dedup_keep_order(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _resolve_research_track_payload(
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


def _resolve_tmp_payload(
    *,
    output_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any], str]:
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=output_root,
        stem=stem,
        as_of_date=as_of_date,
    )
    return _safe_dict(payload), str(path or "")


def _build_run_id(*, as_of_date: str, candidate_feature_set_id_draft: str) -> str:
    normalized_date = normalize_iso_date(as_of_date) or "unknown"
    normalized_candidate = "".join(
        ch if ch.isalnum() or ch in {"_", "-"} else "_"
        for ch in str(candidate_feature_set_id_draft or "candidate").strip()
    ).strip("_")
    candidate_id = normalized_candidate or "candidate"
    return f"{normalized_date}_{candidate_id}_{utc_now_stamp().lower()}"


def _build_feature_count_trace(
    *,
    observation_payload: dict[str, Any],
    recommended_feature_names: list[str],
) -> dict[str, Any]:
    summary = _safe_dict(observation_payload.get("summary"))
    feature_non_null_count = _safe_dict(summary.get("feature_non_null_count"))
    feature_contract = _safe_dict(observation_payload.get("feature_contract"))
    available_feature_names = [
        str(item)
        for item in _safe_list(feature_contract.get("feature_names"))
        if str(item or "").strip()
    ]
    return {
        "recommended_feature_count": int(len(recommended_feature_names)),
        "recommended_feature_names": list(recommended_feature_names),
        "available_feature_names": available_feature_names,
        "available_feature_count": int(len(available_feature_names)),
        "feature_non_null_count": {
            key: int(feature_non_null_count.get(key) or 0)
            for key in recommended_feature_names
        },
        "row_count_total": int(summary.get("row_count_total") or 0),
    }


def _build_candidate_implementation_readiness(
    *,
    candidate_runtime_ready: bool,
    isolated_writer_ready: bool,
) -> dict[str, Any]:
    implemented_change_surfaces = [
        "research_only_observation_candidate_export",
        "isolated_ablation_pre_review",
        "no_write_ablation_readout",
        "isolated_training_spec_review",
    ]
    if candidate_runtime_ready:
        implemented_change_surfaces.extend(
            [
                "candidate_observation_builder_runtime",
                "candidate_feature_count_contract_trace",
            ]
        )
    if isolated_writer_ready:
        implemented_change_surfaces.append("isolated_candidate_manifest_writer")

    missing_change_surfaces: list[str] = []
    if not candidate_runtime_ready:
        missing_change_surfaces.extend(
            [
                "candidate_observation_builder_runtime",
                "candidate_feature_count_contract_trace",
            ]
        )
    if not isolated_writer_ready:
        missing_change_surfaces.append("isolated_candidate_manifest_writer")
    missing_change_surfaces.append("isolated_training_result_readout")

    if candidate_runtime_ready and isolated_writer_ready:
        blocking_reason = "manual_isolated_run_not_started"
    elif not candidate_runtime_ready:
        blocking_reason = "candidate_observation_runtime_missing_or_invalid"
    else:
        blocking_reason = "isolated_candidate_manifest_writer_missing_or_invalid"

    return {
        "candidate_id": "distribution_risk_low_dim_v1_candidate",
        "candidate_implementation_ready": bool(candidate_runtime_ready and isolated_writer_ready),
        "implementation_kind": "research_only_observation_candidate_plus_isolated_training_lane",
        "implemented_change_surfaces": implemented_change_surfaces,
        "missing_change_surfaces": missing_change_surfaces,
        "blocking_reason": blocking_reason,
    }


def read_distribution_r_track_isolated_runtime_readiness(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    output_root_path = Path(output_root)
    target_date = normalize_iso_date(as_of_date)
    runtime_last = output_root_path / f"{_OBSERVATION_RUNTIME_STEM}_last.json"
    manifest_last = output_root_path / f"{_MANIFEST_STEM}_last.json"

    runtime_payload, runtime_path = _resolve_tmp_payload(
        output_root=output_root_path,
        stem=_OBSERVATION_RUNTIME_STEM,
        as_of_date=target_date,
    )
    manifest_payload, manifest_path = _resolve_tmp_payload(
        output_root=output_root_path,
        stem=_MANIFEST_STEM,
        as_of_date=target_date,
    )
    metadata = _safe_dict(manifest_payload.get("metadata"))
    runtime_contract = _safe_dict(runtime_payload.get("runtime_contract"))
    manifest_impl = _safe_dict(metadata.get("candidate_implementation_readiness"))

    runtime_required_fields = (
        "baseline_observation_schema_version",
        "candidate_observation_schema_version_draft",
        "candidate_feature_set_id_draft",
        "recommended_feature_names",
        "rollback_observation_schema_version",
    )
    missing_runtime_fields = [
        field
        for field in runtime_required_fields
        if (
            runtime_contract.get(field) in (None, "", [])
            and runtime_payload.get(field) in (None, "", [])
        )
    ]
    candidate_runtime_ready = bool(
        runtime_payload.get("status") == "candidate_runtime_ready"
        and not missing_runtime_fields
    )
    missing_manifest_fields = [
        field
        for field in _REQUIRED_MANIFEST_FIELDS
        if manifest_payload.get(field) in (None, "", [])
    ]
    isolated_writer_ready = bool(
        manifest_payload.get("status") == "candidate_manifest_ready"
        and not missing_manifest_fields
    )
    impl = dict(manifest_impl) if manifest_impl else _build_candidate_implementation_readiness(
        candidate_runtime_ready=candidate_runtime_ready,
        isolated_writer_ready=isolated_writer_ready,
    )
    impl.setdefault("candidate_id", "distribution_risk_low_dim_v1_candidate")
    impl.setdefault(
        "implementation_kind",
        "research_only_observation_candidate_plus_isolated_training_lane",
    )
    impl["candidate_implementation_ready"] = bool(candidate_runtime_ready and isolated_writer_ready)
    impl.setdefault(
        "blocking_reason",
        (
            "manual_isolated_run_not_started"
            if (candidate_runtime_ready and isolated_writer_ready)
            else (
                "candidate_observation_runtime_missing_or_invalid"
                if not candidate_runtime_ready
                else "isolated_candidate_manifest_writer_missing_or_invalid"
            )
        ),
    )

    status = (
        "candidate_runtime_and_writer_ready"
        if bool(candidate_runtime_ready and isolated_writer_ready)
        else (
            "candidate_runtime_missing"
            if not candidate_runtime_ready
            else "isolated_writer_missing"
        )
    )
    return {
        "status": status,
        "candidate_runtime_ready": candidate_runtime_ready,
        "isolated_writer_ready": isolated_writer_ready,
        "candidate_implementation_ready": bool(candidate_runtime_ready and isolated_writer_ready),
        "blocking_reason": str(impl.get("blocking_reason") or ""),
        "candidate_implementation_readiness": impl,
        "paths": {
            "observation_runtime_last": runtime_last.as_posix(),
            "manifest_last": manifest_last.as_posix(),
            "observation_runtime_resolved": runtime_path,
            "manifest_resolved": manifest_path,
        },
        "missing_runtime_fields": missing_runtime_fields,
        "missing_manifest_fields": missing_manifest_fields,
        "runtime_artifact_read": {
            "status": runtime_payload.get("status"),
            "as_of_date": runtime_payload.get("as_of_date"),
            "source_paths": _safe_dict(runtime_payload.get("input_sources")),
        },
        "manifest_artifact_read": {
            "status": manifest_payload.get("status"),
            "as_of_date": manifest_payload.get("as_of_date"),
            "source_paths": {
                "source_no_write_readout_path": manifest_payload.get("source_no_write_readout_path"),
                "source_spec_review_path": manifest_payload.get("source_spec_review_path"),
                "source_observation_candidate_path": manifest_payload.get("source_observation_candidate_path"),
            },
        },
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


def generate_distribution_r_track_isolated_training_runtime(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    target_date = normalize_iso_date(as_of_date)
    runtime_last = output_root_path / f"{_OBSERVATION_RUNTIME_STEM}_last.json"
    runtime_hist_dir = output_root_path / f"{_OBSERVATION_RUNTIME_STEM}_history"
    manifest_last = output_root_path / f"{_MANIFEST_STEM}_last.json"
    manifest_hist_dir = output_root_path / f"{_MANIFEST_STEM}_history"

    spec_review_payload, spec_review_path = _resolve_research_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_isolated_training_spec_review",
        as_of_date=target_date,
    )
    observation_payload, observation_path = _resolve_research_track_payload(
        runtime_root=runtime_root_path,
        stem="distribution_r_track_observation_candidate",
        as_of_date=target_date,
    )
    spec_candidate_contract = _safe_dict(spec_review_payload.get("candidate_contract"))
    isolated_training_spec = _safe_dict(spec_review_payload.get("isolated_training_spec"))
    compare_scope = _safe_dict(isolated_training_spec.get("compare_scope"))
    input_sources = _safe_dict(spec_review_payload.get("input_sources"))

    first_pass_traders = [
        str(item)
        for item in _safe_list(compare_scope.get("first_pass_traders"))
        if str(item or "").strip()
    ]
    expansion_traders = [
        str(item)
        for item in _safe_list(compare_scope.get("expand_only_if_first_pass_not_clearly_negative"))
        if str(item or "").strip()
    ]
    validation_scope_traders = _dedup_keep_order(first_pass_traders + expansion_traders)
    observation_by_trader = _safe_dict(observation_payload.get("by_trader"))
    scoped_rows = {
        trader: _safe_dict(observation_by_trader.get(trader))
        for trader in validation_scope_traders
        if _safe_dict(observation_by_trader.get(trader))
    }
    available_scope_traders = list(scoped_rows.keys())
    missing_scope_traders = [trader for trader in validation_scope_traders if trader not in scoped_rows]
    first_pass_ready = bool(first_pass_traders) and all(trader in scoped_rows for trader in first_pass_traders)
    recommended_feature_names = [
        str(item)
        for item in _safe_list(spec_candidate_contract.get("added_feature_names"))
        if str(item or "").strip()
    ]
    candidate_feature_set_id_draft = str(
        spec_candidate_contract.get("candidate_feature_set_id_draft")
        or spec_candidate_contract.get("contract_name")
        or "distribution_risk_low_dim_v1_candidate"
    )
    candidate_observation_schema_version_draft = str(
        spec_candidate_contract.get("candidate_observation_schema_version_draft")
        or f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}_distribution_risk_candidate_draft"
    )
    feature_trace = _build_feature_count_trace(
        observation_payload=observation_payload,
        recommended_feature_names=recommended_feature_names,
    )
    available_feature_names = [
        str(item)
        for item in _safe_list(feature_trace.get("available_feature_names"))
        if str(item or "").strip()
    ]
    feature_contract_matches = all(name in available_feature_names for name in recommended_feature_names)

    effective_date = normalize_iso_date(
        target_date
        or spec_review_payload.get("as_of_date")
        or observation_payload.get("as_of_date")
    )
    design_ready = bool(
        spec_review_payload.get("status") == "isolated_training_spec_ready"
        and _safe_dict(spec_review_payload.get("readiness")).get("ready_for_isolated_training_spec") is True
    )
    if not design_ready:
        runtime_status = "blocked_before_spec_review_ready"
    elif observation_payload.get("status") != "ready":
        runtime_status = "blocked_missing_observation_candidate"
    elif not recommended_feature_names or not feature_contract_matches:
        runtime_status = "blocked_candidate_feature_contract_mismatch"
    elif not first_pass_ready:
        runtime_status = "blocked_missing_first_pass_scope_rows"
    else:
        runtime_status = "candidate_runtime_ready"

    candidate_runtime_ready = runtime_status == "candidate_runtime_ready"
    isolated_writer_ready = candidate_runtime_ready
    candidate_impl = _build_candidate_implementation_readiness(
        candidate_runtime_ready=candidate_runtime_ready,
        isolated_writer_ready=isolated_writer_ready,
    )
    candidate_impl.update(
        {
            "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
            "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
        }
    )
    summary = _safe_dict(observation_payload.get("summary"))
    row_count_by_trader = {
        trader: int(_safe_dict(rows).get("row_count") or 0)
        for trader, rows in scoped_rows.items()
    }
    runtime_payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": runtime_status,
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/isolated_runtime",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "as_of_date": effective_date,
        "baseline_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
        "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
        "recommended_feature_names": recommended_feature_names,
        "rollback_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "validation_scope_traders": validation_scope_traders,
        "validation_scope": {
            "first_pass_traders": first_pass_traders,
            "expansion_traders": expansion_traders,
            "available_scope_traders": available_scope_traders,
            "missing_scope_traders": missing_scope_traders,
        },
        "runtime_contract": {
            "baseline_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
            "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
            "recommended_feature_names": recommended_feature_names,
            "rollback_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "validation_scope_traders": validation_scope_traders,
            "source_no_write_readout_path": str(
                input_sources.get("distribution_r_track_no_write_ablation_readout") or ""
            ),
            "source_spec_review_path": spec_review_path,
            "source_observation_candidate_path": observation_path,
        },
        "candidate_feature_count_contract_trace": feature_trace,
        "candidate_implementation_readiness": candidate_impl,
        "summary": {
            "row_count_total": int(
                sum(int(_safe_dict(rows).get("row_count") or 0) for rows in scoped_rows.values())
            ),
            "row_count_by_trader": row_count_by_trader,
            "source_row_count_total": int(summary.get("row_count_total") or 0),
            "high_or_critical_row_count": int(summary.get("high_or_critical_row_count") or 0),
        },
        "by_trader": scoped_rows,
        "input_sources": {
            "distribution_r_track_isolated_training_spec_review": spec_review_path,
            "distribution_r_track_observation_candidate": observation_path,
            "distribution_r_track_no_write_ablation_readout": str(
                input_sources.get("distribution_r_track_no_write_ablation_readout") or ""
            ),
        },
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_observation_space",
            "formal_rl_training_dataset",
            "runtime_profile_registered",
            "model_training_run",
            "candidate_artifact_written",
            "formal_rl_cutover",
            "team_gate_or_position_sizing_signal",
        ],
        "artifacts": {},
    }
    manifest_status = (
        "candidate_manifest_ready"
        if candidate_runtime_ready
        else "blocked_before_candidate_runtime_ready"
    )
    manifest_payload = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": manifest_status,
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/isolated_runtime_manifest",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "as_of_date": effective_date,
        "run_id": _build_run_id(
            as_of_date=effective_date,
            candidate_feature_set_id_draft=candidate_feature_set_id_draft,
        ),
        "source_no_write_readout_path": str(
            input_sources.get("distribution_r_track_no_write_ablation_readout") or ""
        ),
        "source_spec_review_path": spec_review_path,
        "source_observation_candidate_path": observation_path,
        "baseline_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "candidate_observation_schema_version_draft": candidate_observation_schema_version_draft,
        "candidate_feature_set_id_draft": candidate_feature_set_id_draft,
        "recommended_feature_names": recommended_feature_names,
        "rollback_observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "validation_scope_traders": validation_scope_traders,
        "first_pass_traders": first_pass_traders,
        "expansion_traders": expansion_traders,
        "candidate_feature_count_contract_trace": feature_trace,
        "candidate_artifact_root": output_root_path.as_posix(),
        "candidate_model_dir_draft": (
            output_root_path / "models" / "{run_id}"
        ).as_posix(),
        "formal_latest_written": False,
        "formal_history_written": False,
        "formal_manifest_written": False,
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_rl_observation_space",
            "runtime_profile_registered",
            "model_training_run",
            "formal_latest_history_manifest_written",
            "formal_rl_cutover",
        ],
        "metadata": {
            "candidate_implementation_readiness": candidate_impl,
            "validation_scope": runtime_payload.get("validation_scope"),
        },
        "artifacts": {},
    }

    if write:
        runtime_payload["artifacts"] = {
            "last_path": runtime_last.as_posix(),
            "history_dir": runtime_hist_dir.as_posix(),
            "manifest_last": manifest_last.as_posix(),
        }
        manifest_payload["artifacts"] = {
            "last_path": manifest_last.as_posix(),
            "history_dir": manifest_hist_dir.as_posix(),
            "observation_runtime_last": runtime_last.as_posix(),
        }
        safe_write_json(runtime_last, runtime_payload)
        safe_write_json(runtime_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", runtime_payload)
        prune_history(runtime_hist_dir, int(history_keep))
        safe_write_json(manifest_last, manifest_payload)
        safe_write_json(manifest_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", manifest_payload)
        prune_history(manifest_hist_dir, int(history_keep))

    return {
        "status": runtime_status,
        "observation_runtime": runtime_payload,
        "manifest": manifest_payload,
    }


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "MANIFEST_SCHEMA_VERSION",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_isolated_training_runtime",
    "read_distribution_r_track_isolated_runtime_readiness",
]
