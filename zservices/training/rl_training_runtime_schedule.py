"""
文件路径：zservices/training/rl_training_runtime_schedule.py
文件名：rl_training_runtime_schedule.py
文件职责：
- 承载 `rl_training_runtime.py` 中与训练安排/重复轮次有关的纯 helper；
- 保持主 runtime 文件作为正式入口；
- 不直接参与模型训练或工件写入。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
)
from share.utils.runtime_parse_utils import normalize_trader_type, safe_int, safe_str

READONLY_SCHEDULE_EXCEPTIONS = (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _safe_int_value(value: object, default: int = 0) -> int:
    parsed = safe_int(value, default)
    return int(default if parsed is None else parsed)


def _dict_at(row: object, key: str) -> JsonDict:
    if not isinstance(row, Mapping):
        return {}
    value = row.get(key)
    return dict(value) if isinstance(value, Mapping) else {}


def _list_at(row: object, key: str) -> list[object]:
    if not isinstance(row, Mapping):
        return []
    value = row.get(key)
    return list(value) if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) else []


def extract_policy_raw_consensus_identity(summary: object) -> JsonDict:
    """Normalize the policy RAW facts shared by seed launch and consensus gates."""
    node = dict(summary) if isinstance(summary, Mapping) else {}
    compare = _dict_at(node, "policy_raw_compare")
    if not compare and (
        str(node.get("evaluation_target_source") or "") == "policy_raw_seat_local"
        or bool(str(node.get("status") or "").strip())
        or bool(str(node.get("winner") or "").strip())
    ):
        compare = node
    rolling_account = _dict_at(compare, "rolling_research_account_evidence")
    return {
        "status": str(compare.get("status") or ""),
        "winner": str(compare.get("winner") or ""),
        "promotion_metric_scope": str(compare.get("promotion_metric_scope") or ""),
        "incumbent_artifact_id": str(compare.get("incumbent_artifact_id") or ""),
        "window_start": str(compare.get("compare_window_start") or ""),
        "window_end": str(compare.get("compare_window_end") or ""),
        "account_seed_content_digest": str(compare.get("account_seed_content_digest") or ""),
        "account_seed_contract_version": str(
            compare.get("account_seed_contract_version") or ""
        ),
        "selector_snapshot_content_digest": str(
            compare.get("selector_snapshot_content_digest") or ""
        ),
        "rolling_account_status": str(rolling_account.get("status") or ""),
        "rolling_account_semantics_version": str(
            rolling_account.get("semantics_version") or ""
        ),
        "rolling_account_effective_execution_day_count": _safe_int_value(
            rolling_account.get("effective_execution_day_count"), 0
        ),
        "rolling_account_continuity_contract_digest": str(
            rolling_account.get("continuity_contract_digest") or ""
        ),
    }


def normalize_training_schedule_mode(raw: object) -> str:
    mode = str(safe_str(raw)).lower()
    if mode == "regression":
        return "formal"
    if mode in {"formal", "smoke"}:
        return mode
    return "formal"


def resolve_training_repeat_runs(*, metadata: Mapping[str, object] | None, mode: str | None = None) -> int:
    meta = metadata if isinstance(metadata, Mapping) else {}
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    mode_key = f"{normalized_mode}_repeat_runs"
    fallback = _safe_int_value(meta.get("repeat_runs"), 1)
    value = _safe_int_value(meta.get(mode_key), fallback)
    if normalized_mode == "formal" and value > 2:
        raise ValueError("formal_repeat_runs_must_be_one_or_two")
    return max(1, min(16, int(value)))


def resolve_training_repeat_seed_stride(metadata: Mapping[str, object] | None) -> int:
    meta = metadata if isinstance(metadata, Mapping) else {}
    value = _safe_int_value(meta.get("repeat_seed_stride"), 1)
    return max(1, min(100_000, int(value)))


def normalize_repeat_selection_mode(raw: object) -> str:
    mode = str(safe_str(raw)).strip().lower()
    if mode in {"same_pool", "new_pool"}:
        return mode
    return "new_pool"


def _has_explicit_same_pool_reuse_metadata(meta: Mapping[str, object], normalized_mode: str) -> bool:
    mode_key = f"{normalized_mode}_repeat_selection_mode"
    requested_mode = meta.get(mode_key)
    if requested_mode is None:
        requested_mode = meta.get("repeat_selection_mode")
    if normalize_repeat_selection_mode(requested_mode) != "same_pool":
        return False
    selection_reuse_run_id = str(safe_str(meta.get("selection_reuse_run_id"))).strip()
    selection_artifact_path = str(safe_str(meta.get("selection_artifact_path"))).strip()
    return bool(selection_reuse_run_id or selection_artifact_path)


def resolve_training_repeat_selection_mode(
    *,
    metadata: Mapping[str, object] | None,
    mode: str | None = None,
    repeat_index: int | None = None,
) -> str:
    meta = metadata if isinstance(metadata, Mapping) else {}
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    normalized_repeat_index = _safe_int_value(repeat_index, 1)
    if normalized_repeat_index <= 1 and _has_explicit_same_pool_reuse_metadata(meta, normalized_mode):
        return "same_pool"
    if normalized_repeat_index <= 1:
        return "new_pool"
    mode_key = f"{normalized_mode}_repeat_selection_mode"
    raw = meta.get(mode_key)
    if raw is None:
        raw = meta.get("repeat_selection_mode")
    return normalize_repeat_selection_mode(raw)


def build_training_schedule_arrangement_summary(
    *,
    trader_type: str,
    mode: str,
    repeat_runs: int,
    repeat_seed_stride: int,
    goal_summary: str = "",
) -> str:
    summary = (
        f"训练安排={normalize_training_schedule_mode(mode)}×{int(repeat_runs)}轮"
        f"｜seed步进={int(repeat_seed_stride)}"
        f"｜trader={normalize_trader_type(trader_type)}"
    )
    goal = str(safe_str(goal_summary))
    if goal:
        summary = f"{summary}｜目标={goal}"
    return summary


def build_training_repeat_metadata(
    *,
    trader_type: str,
    normalized_mode: str,
    base_metadata: Mapping[str, object],
    base_seed: int,
    repeat_index: int,
    repeat_total: int,
    repeat_seed_stride: int,
    repeat_selection_mode: str,
    repeat_group_id: str,
) -> tuple[int, JsonDict]:
    seed_offset = int((repeat_index - 1) * repeat_seed_stride)
    seed = int(base_seed + seed_offset)
    goal_summary = safe_str(base_metadata.get("schedule_goal_summary") or base_metadata.get("training_arrangement_goal"))
    arrangement_summary = build_training_schedule_arrangement_summary(
        trader_type=trader_type,
        mode=normalized_mode,
        repeat_runs=repeat_total,
        repeat_seed_stride=repeat_seed_stride,
        goal_summary=goal_summary,
    )
    run_meta = dict(base_metadata)
    run_meta["seed"] = int(seed)
    run_meta["schedule_mode"] = str(normalized_mode)
    run_meta["mode"] = str(normalized_mode)
    run_meta["repeat_index"] = int(repeat_index)
    run_meta["repeat_total"] = int(repeat_total)
    run_meta["repeat_seed_offset"] = int(seed_offset)
    run_meta["repeat_seed_stride"] = int(repeat_seed_stride)
    run_meta["repeat_selection_mode"] = str(repeat_selection_mode)
    run_meta["repeat_group_id"] = str(repeat_group_id)
    run_meta["schedule_execution_context"] = f"{normalized_mode}_repeat_{repeat_index}_of_{repeat_total}"
    run_meta["training_schedule_arrangement"] = {
        "mode": str(normalized_mode),
        "trader_type": str(normalize_trader_type(trader_type)),
        "repeat_runs": int(repeat_total),
        "repeat_seed_stride": int(repeat_seed_stride),
        "repeat_selection_mode": str(repeat_selection_mode),
        "repeat_group_id": str(repeat_group_id),
        "base_seed": int(base_seed),
        "goal_summary": str(goal_summary),
        "summary_line": str(arrangement_summary),
    }
    run_meta["training_schedule_arrangement_summary"] = str(arrangement_summary)
    return seed, run_meta


def build_training_repeat_plan(
    *,
    trader_type: str,
    mode: str,
    base_seed: int,
    metadata: Mapping[str, object] | None,
    repeat_group_id: str,
) -> JsonRows:
    meta = dict(metadata or {})
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    repeat_runs = resolve_training_repeat_runs(metadata=meta, mode=normalized_mode)
    repeat_seed_stride = resolve_training_repeat_seed_stride(meta)
    plan: JsonRows = []
    for index in range(repeat_runs):
        repeat_selection_mode = resolve_training_repeat_selection_mode(
            metadata=meta,
            mode=normalized_mode,
            repeat_index=int(index + 1),
        )
        seed, run_meta = build_training_repeat_metadata(
            trader_type=trader_type,
            normalized_mode=normalized_mode,
            base_metadata=meta,
            base_seed=base_seed,
            repeat_index=int(index + 1),
            repeat_total=repeat_runs,
            repeat_seed_stride=repeat_seed_stride,
            repeat_selection_mode=repeat_selection_mode,
            repeat_group_id=repeat_group_id,
        )
        if normalized_mode == "formal":
            if repeat_runs < 2:
                run_meta["registry_write_enabled"] = False
                run_meta["registry_write_disabled_reason"] = "formal_requires_cross_seed_confirmation"
            else:
                run_meta["formal_repeat_confirmation_required"] = True
                run_meta["formal_repeat_promotion_final"] = bool(index + 1 == repeat_runs)
                if index + 1 < repeat_runs:
                    run_meta["registry_write_enabled"] = False
                    run_meta["registry_write_deferred_reason"] = (
                        "formal_repeat_waits_for_cross_seed_consensus"
                    )
                else:
                    release_lane = str(run_meta.get("training_release_lane") or "").strip().lower()
                    diagnostic_only = bool(run_meta.get("diagnostic_only"))
                    research_only = bool(run_meta.get("research_only")) or release_lane == "research_only"
                    if diagnostic_only or research_only:
                        run_meta["registry_write_enabled"] = False
                        run_meta["registry_write_disabled_reason"] = (
                            "diagnostic_or_research_schedule_forbids_registry_write"
                        )
                    else:
                        # The final repeat still has to pass the runtime registry
                        # gate; enable only that repeat to perform the atomic
                        # incumbent and serving publication after consensus.
                        run_meta["registry_write_enabled"] = True
                        run_meta.pop("registry_write_deferred_reason", None)
        plan.append(
            {
                "repeat_index": int(index + 1),
                "repeat_total": int(repeat_runs),
                "repeat_seed_offset": _safe_int_value(run_meta.get("repeat_seed_offset"), 0),
                "repeat_seed_stride": int(repeat_seed_stride),
                "seed": int(seed),
                "repeat_selection_mode": str(repeat_selection_mode),
                "repeat_group_id": str(repeat_group_id),
                "schedule_execution_context": str(run_meta["schedule_execution_context"]),
                "extra_metadata": run_meta,
            }
        )
    return plan


def primary_policy_raw_repeat_preliminary_passed(*, result: Mapping[str, object]) -> bool:
    """Return whether repeat 1 earned an independent-seed confirmation run."""
    if result.get("success") is not True:
        return False
    promotion = _dict_at(result, "promotion_decision")
    policy_raw_compare = _dict_at(promotion, "policy_raw_compare")
    identity = extract_policy_raw_consensus_identity(policy_raw_compare)
    return bool(
        str(identity.get("status") or "") == "ready"
        and str(identity.get("winner") or "") == "challenger"
        and str(identity.get("promotion_metric_scope") or "") == "post_training_oos"
        and bool(str(identity.get("incumbent_artifact_id") or "").strip())
        and bool(str(identity.get("window_start") or "").strip())
        and bool(str(identity.get("window_end") or "").strip())
        and bool(str(identity.get("account_seed_content_digest") or "").strip())
        and str(identity.get("account_seed_contract_version") or "")
        == POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
        and bool(str(identity.get("selector_snapshot_content_digest") or "").strip())
        and str(identity.get("rolling_account_status") or "") == "ok"
        and str(identity.get("rolling_account_semantics_version") or "")
        == "account_epoch_events_continuous_t1_v1"
        and _safe_int_value(
            identity.get("rolling_account_effective_execution_day_count"), 0
        )
        == 25
        and bool(
            str(identity.get("rolling_account_continuity_contract_digest") or "").strip()
        )
    )


def build_relative_cross_seed_prior(
    *,
    result: Mapping[str, object],
    manifest: Mapping[str, object],
) -> JsonDict:
    """Build immutable seed-1 lineage used by the seed-2 consensus check."""
    manifest_path = str(result.get("manifest_path") or "").strip()
    metadata = _dict_at(manifest, "metadata")
    selection = _dict_at(manifest, "selection")
    binding = _dict_at(metadata, "formal_candidate_snapshot_alignment")
    promotion = _dict_at(result, "promotion_decision")
    summary = _dict_at(metadata, "compare_summary")
    policy_raw_compare = _dict_at(promotion, "policy_raw_compare")
    if not manifest_path or not promotion or not policy_raw_compare:
        return {}
    identity: JsonDict = {
        "trader_type": str(result.get("trader_type") or metadata.get("trader_type") or ""),
        "as_of_date": str(metadata.get("as_of_date") or ""),
        "seed": metadata.get("seed"),
        "repeat_group_id": str(metadata.get("repeat_group_id") or ""),
        "repeat_index": metadata.get("repeat_index"),
        "repeat_total": metadata.get("repeat_total"),
        "candidate_snapshot_path": str(
            metadata.get("candidate_snapshot_path")
            or selection.get("candidate_snapshot_path")
            or binding.get("candidate_snapshot_path")
            or ""
        ),
        "candidate_snapshot_as_of_date": str(
            metadata.get("candidate_snapshot_as_of_date")
            or selection.get("candidate_snapshot_as_of_date")
            or binding.get("candidate_snapshot_as_of_date")
            or ""
        ),
        "incumbent_artifact_id": str(promotion.get("incumbent_artifact_id") or ""),
    }
    required_identity = (
        "trader_type",
        "as_of_date",
        "repeat_group_id",
        "candidate_snapshot_path",
        "candidate_snapshot_as_of_date",
        "incumbent_artifact_id",
    )
    if not all(str(identity.get(key) or "") for key in required_identity):
        return {}
    return {
        "provenance": "batch_policy_raw_repeat_result_v2",
        "run_id": str(result.get("run_id") or ""),
        "artifact_id": str(result.get("artifact_id") or ""),
        "manifest_path": manifest_path,
        "identity": identity,
        "challenger_compare_summary": summary,
        "policy_raw_compare": policy_raw_compare,
        "promotion_decision": {"policy_raw_compare": policy_raw_compare},
    }


def build_skipped_training_repeat_result_entry(
    *,
    repeat_item: Mapping[str, object],
    trader_type: str,
    repeat_search_signature: Mapping[str, object],
    reason: str,
) -> JsonDict:
    return {
        "repeat_index": _safe_int_value(repeat_item.get("repeat_index"), 0),
        "repeat_total": _safe_int_value(repeat_item.get("repeat_total"), 0),
        "seed": _safe_int_value(repeat_item.get("seed"), 0),
        "repeat_seed_offset": _safe_int_value(repeat_item.get("repeat_seed_offset"), 0),
        "repeat_seed_stride": _safe_int_value(repeat_item.get("repeat_seed_stride"), 0),
        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
        "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
        "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
        "search_signature": dict(repeat_search_signature),
        "status": "skipped",
        "skip_reason": str(reason),
        "result": {
            "success": False,
            "trader_type": str(trader_type),
            "status": "skipped",
            "reason": str(reason),
        },
    }


def _coerce_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(str(v).strip())
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_compare_summary(result: Mapping[str, object] | None) -> JsonDict:
    payload = result if isinstance(result, Mapping) else {}
    metrics = _dict_at(payload, "metrics")
    compare = _dict_at(metrics, "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if challenger:
        return dict(challenger)
    promotion = _dict_at(payload, "promotion_decision")
    fallback = _dict_at(promotion, "challenger_compare_summary")
    return dict(fallback)


def _read_manifest_metadata(manifest_path: str) -> JsonDict:
    raw = str(safe_str(manifest_path))
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists() and raw.startswith("/app/"):
        path = Path(raw[len("/app/") :])
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_SCHEDULE_EXCEPTIONS:
        return {}
    if not isinstance(payload, dict):
        return {}
    meta = payload.get("metadata")
    return dict(meta) if isinstance(meta, dict) else {}


def _read_manifest_payload(manifest_path: str) -> JsonDict:
    raw = str(safe_str(manifest_path))
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists() and raw.startswith("/app/"):
        path = Path(raw[len("/app/") :])
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_SCHEDULE_EXCEPTIONS:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _rehydrate_result_from_manifest(result: Mapping[str, object] | None) -> JsonDict:
    payload = dict(result) if isinstance(result, Mapping) else {}
    manifest_path = str(payload.get("manifest_path") or "")
    manifest = _read_manifest_payload(manifest_path)
    if not manifest:
        return payload
    metadata = _dict_at(manifest, "metadata")
    manifest_metrics = _dict_at(manifest, "metrics")
    if not str(payload.get("run_id") or "").strip():
        payload["run_id"] = str(manifest.get("run_id") or "")
    if not str(payload.get("trader_type") or "").strip():
        payload["trader_type"] = str(manifest.get("trader_type") or "")
    if not str(payload.get("artifact_id") or "").strip():
        artifact_node = _dict_at(manifest, "stages")
        artifact_meta = _dict_at(artifact_node, "artifact")
        payload["artifact_id"] = str(
            payload.get("artifact_id")
            or manifest.get("artifact_id")
            or artifact_meta.get("artifact_id")
            or ""
        )
    payload_metrics = _dict_at(payload, "metrics")
    metrics = dict(payload_metrics) if payload_metrics else dict(manifest_metrics)
    compare_node = _dict_at(metrics, "compare")
    if not compare_node and manifest_metrics:
        compare_node = _dict_at(manifest_metrics, "compare")
    challenger_summary = _dict_at(compare_node, "challenger_summary")
    if not challenger_summary and isinstance(metadata.get("compare_summary"), dict):
        compare_node = dict(compare_node)
        compare_node["challenger_summary"] = _dict_at(metadata, "compare_summary")
    if not isinstance(compare_node.get("promotion_decision"), dict) and isinstance(metadata.get("promotion_decision"), dict):
        compare_node = dict(compare_node)
        compare_node["promotion_decision"] = _dict_at(metadata, "promotion_decision")
    if compare_node:
        metrics["compare"] = dict(compare_node)
    payload["metrics"] = metrics
    if not isinstance(payload.get("promotion_decision"), dict) and isinstance(metadata.get("promotion_decision"), dict):
        payload["promotion_decision"] = _dict_at(metadata, "promotion_decision")
    if not isinstance(payload.get("evidence_gate"), dict):
        evidence_gate = _dict_at(manifest_metrics, "evidence_gate")
        if isinstance(evidence_gate, dict):
            payload["evidence_gate"] = dict(evidence_gate)
    if isinstance(metadata.get("policy_raw_compare"), dict):
        payload["policy_raw_compare"] = _dict_at(metadata, "policy_raw_compare")
    if isinstance(metadata.get("evaluation_alignment_review"), dict):
        payload["evaluation_alignment_review"] = _dict_at(metadata, "evaluation_alignment_review")
    if "registry_write_applied" not in payload and isinstance(metadata.get("registry_write_applied"), bool):
        payload["registry_write_applied"] = metadata["registry_write_applied"]
    if "registry_write_skip_reason" not in payload and isinstance(metadata.get("registry_write_skip_reason"), str):
        payload["registry_write_skip_reason"] = metadata["registry_write_skip_reason"]
    return payload


def build_repeat_candidate_report_from_training_result(
    *,
    trader_type: str,
    result: Mapping[str, object] | None,
    continue_source_label: str = "repeat_previous_result",
) -> JsonDict:
    payload = _rehydrate_result_from_manifest(result)
    compare_summary = _extract_compare_summary(payload)
    promotion = _dict_at(payload, "promotion_decision")
    manifest_path = str(payload.get("manifest_path") or "")
    manifest_meta = _read_manifest_metadata(manifest_path)
    return {
        "trader_type": str(normalize_trader_type(trader_type)),
        "run_id": str(payload.get("run_id") or ""),
        "artifact_id": str(payload.get("artifact_id") or ""),
        "manifest_path": str(manifest_path),
        "selection_artifact_path": str(manifest_meta.get("selection_artifact_path") or ""),
        "selection_reuse_run_id": str(manifest_meta.get("selection_reuse_run_id") or ""),
        "selection_reuse_summary_line": str(manifest_meta.get("selection_reuse_summary_line") or ""),
        "quality_gate_passed": extract_repeat_quality_gate_passed(payload),
        "evidence_gate_passed": extract_repeat_evidence_gate_passed(payload),
        "compare_score": _coerce_float(promotion.get("challenger_compare_score")),
        "continue_source_label": str(continue_source_label or "repeat_previous_result"),
        "metrics": {
            "profitability_mean": _coerce_float(compare_summary.get("profitability_mean")),
            "risk_adjusted_return_mean": _coerce_float(compare_summary.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _coerce_float(compare_summary.get("max_drawdown_mean")),
            "trade_win_rate_mean": _coerce_float(compare_summary.get("trade_win_rate_mean")),
            "turnover_cost_ratio": _coerce_float(compare_summary.get("turnover_cost_ratio")),
            "profitability_after_fee": _coerce_float(compare_summary.get("profitability_after_fee")),
        },
    }


def extract_repeat_quality_gate_passed(result: Mapping[str, object] | None) -> bool | None:
    if not isinstance(result, Mapping):
        return None
    result = _rehydrate_result_from_manifest(result)
    compare = _dict_at(_dict_at(result, "metrics"), "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if isinstance(challenger.get("quality_gate_passed"), bool):
        return bool(challenger.get("quality_gate_passed"))
    promotion = _dict_at(result, "promotion_decision")
    promotion_challenger = _dict_at(promotion, "challenger_compare_summary")
    if isinstance(promotion_challenger.get("quality_gate_passed"), bool):
        return bool(promotion_challenger.get("quality_gate_passed"))
    return None


def extract_repeat_evidence_gate_passed(result: Mapping[str, object] | None) -> bool | None:
    if not isinstance(result, Mapping):
        return None
    result = _rehydrate_result_from_manifest(result)
    evidence = _dict_at(result, "evidence_gate")
    if isinstance(evidence.get("passed"), bool):
        return bool(evidence.get("passed"))
    compare = _dict_at(_dict_at(result, "metrics"), "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if isinstance(challenger.get("evidence_gate_passed"), bool):
        return bool(challenger.get("evidence_gate_passed"))
    return None


def _repeat_result_payload(item: Mapping[str, object]) -> JsonDict:
    result = _dict_at(item, "result")
    return _rehydrate_result_from_manifest(result if isinstance(result, dict) else {})


def _build_repeat_candidate_rank(
    *,
    item: Mapping[str, object],
    result: Mapping[str, object],
) -> tuple[tuple[int, int, int, float, float, float], int, str, float | None]:
    run_id = str(safe_str(result.get("run_id")))
    candidate = build_repeat_candidate_report_from_training_result(
        trader_type=str(result.get("trader_type") or ""),
        result=result,
    )
    metrics = _dict_at(candidate, "metrics")
    compare_score = candidate.get("compare_score")
    profitability_after_fee = metrics.get("profitability_after_fee")
    profitability = metrics.get("profitability_mean")
    rank = (
        1 if bool(candidate.get("artifact_id")) and bool(candidate.get("manifest_path")) else 0,
        1 if candidate.get("quality_gate_passed") is True else 0,
        1 if candidate.get("evidence_gate_passed") is True else 0,
        float(compare_score if isinstance(compare_score, (int, float)) else float("-inf")),
        float(profitability_after_fee if isinstance(profitability_after_fee, (int, float)) else float("-inf")),
        float(profitability if isinstance(profitability, (int, float)) else float("-inf")),
    )
    return (
        rank,
        _safe_int_value(item.get("repeat_index"), 0),
        str(run_id or ""),
        float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None,
    )


def summarize_training_repeat_results(
    *,
    repeat_plan: Sequence[Mapping[str, object]] | None,
    repeat_results: Sequence[Mapping[str, object]] | None,
    primary_repeat_index: int = 1,
) -> JsonDict:
    plan = [item for item in list(repeat_plan or []) if isinstance(item, Mapping)]
    results = [item for item in list(repeat_results or []) if isinstance(item, Mapping)]
    planned = int(len(plan))
    completed = int(len(results))
    first_plan = plan[0] if plan else {}
    latest = results[-1] if results else {}
    primary = next(
        (
            item
            for item in results
            if _safe_int_value(item.get("repeat_index"), 0) == int(primary_repeat_index)
        ),
        (results[0] if results else {}),
    )
    success_count = 0
    quality_count = 0
    evidence_count = 0
    promoted_count = 0
    run_ids: list[str] = []
    best_repeat_index = 0
    best_repeat_run_id = ""
    best_repeat_net5: float | None = None
    best_rank: tuple[int, int, int, float, float, float] | None = None
    repeat_selection_modes: list[str] = []
    for item in results:
        result = _repeat_result_payload(item)
        if bool(result.get("success")):
            success_count += 1
        if extract_repeat_quality_gate_passed(result) is True:
            quality_count += 1
        if extract_repeat_evidence_gate_passed(result) is True:
            evidence_count += 1
        promotion = _dict_at(result, "promotion_decision")
        if (
            str(promotion.get("decision") or "") == "promote"
            and result.get("registry_write_applied") is True
        ):
            promoted_count += 1
        run_id = str(safe_str(result.get("run_id")))
        if run_id:
            run_ids.append(run_id)
        selection_mode = normalize_repeat_selection_mode(item.get("repeat_selection_mode"))
        if selection_mode not in repeat_selection_modes:
            repeat_selection_modes.append(selection_mode)
        rank, candidate_repeat_index, candidate_run_id, candidate_net5 = _build_repeat_candidate_rank(
            item=item,
            result=result,
        )
        if best_rank is None or rank >= best_rank:
            best_rank = rank
            best_repeat_index = candidate_repeat_index
            best_repeat_run_id = candidate_run_id
            best_repeat_net5 = candidate_net5
    return {
        "repeat_runs_planned": int(planned),
        "repeat_runs_completed": int(completed),
        "repeat_seed_stride": _safe_int_value(first_plan.get("repeat_seed_stride"), 0),
        "repeat_group_id": str(first_plan.get("repeat_group_id") or ""),
        "base_seed": _safe_int_value(first_plan.get("seed"), 0) if first_plan else None,
        "primary_repeat_index": _safe_int_value(
            primary.get("repeat_index"),
            1 if results else int(primary_repeat_index),
        ),
        "primary_run_id": str(_dict_at(primary, "result").get("run_id") or "") if primary else "",
        "primary_repeat_selection_mode": normalize_repeat_selection_mode(primary.get("repeat_selection_mode")),
        "latest_run_id": str(_dict_at(latest, "result").get("run_id") or "") if latest else "",
        "latest_repeat_index": _safe_int_value(latest.get("repeat_index"), 0) if latest else 0,
        "latest_repeat_selection_mode": normalize_repeat_selection_mode(latest.get("repeat_selection_mode")),
        "best_repeat_index": int(best_repeat_index),
        "best_repeat_run_id": str(best_repeat_run_id),
        "best_repeat_net5": float(best_repeat_net5) if best_repeat_net5 is not None else None,
        "repeat_selection_modes": list(repeat_selection_modes),
        "successful_runs": int(success_count),
        "quality_gate_passed_runs": int(quality_count),
        "evidence_gate_passed_runs": int(evidence_count),
        "promoted_runs": int(promoted_count),
        "run_ids": list(run_ids),
    }


def resolve_canonical_repeat_result(
    *,
    batch_node: Mapping[str, object] | None,
) -> JsonDict:
    node = batch_node if isinstance(batch_node, Mapping) else {}
    result = _dict_at(node, "result")
    repeat_summary = _dict_at(node, "repeat_summary")
    repeat_results = _list_at(node, "repeat_results")
    for item in reversed(repeat_results):
        if not isinstance(item, Mapping):
            continue
        repeat_result = _repeat_result_payload(item)
        promotion = _dict_at(repeat_result, "promotion_decision")
        if (
            promotion.get("cross_seed_confirmation_required") is True
            and promotion.get("cross_seed_promotion_final") is True
        ):
            return dict(repeat_result)
    best_repeat_run_id = str(repeat_summary.get("best_repeat_run_id") or "").strip()
    if best_repeat_run_id:
        for item in repeat_results:
            if not isinstance(item, dict):
                continue
            repeat_result = _repeat_result_payload(item)
            if str(repeat_result.get("run_id") or "").strip() == best_repeat_run_id:
                return dict(repeat_result)
    return _rehydrate_result_from_manifest(result if isinstance(result, dict) else {})


def _rank_repeat_candidate_report(node: Mapping[str, object]) -> tuple[int, int, int, float, float, float, float]:
    metrics = _dict_at(node, "metrics")
    compare_score = _coerce_float(node.get("compare_score"))
    profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
    profitability = _coerce_float(metrics.get("profitability_mean"))
    max_drawdown = _coerce_float(metrics.get("max_drawdown_mean"))
    return (
        1 if bool(node.get("artifact_id")) and bool(node.get("manifest_path")) else 0,
        1 if node.get("quality_gate_passed") is True else 0,
        1 if node.get("evidence_gate_passed") is True else 0,
        float(compare_score if compare_score is not None else float("-inf")),
        float(profitability_after_fee if profitability_after_fee is not None else float("-inf")),
        float(profitability if profitability is not None else float("-inf")),
        float(max_drawdown if max_drawdown is not None else float("-inf")),
    )


def _repeat_candidate_is_continue_eligible(node: Mapping[str, object]) -> bool:
    return (
        bool(node.get("artifact_id"))
        and bool(node.get("manifest_path"))
        and node.get("quality_gate_passed") is True
        and node.get("evidence_gate_passed") is True
    )


def merge_best_repeat_candidate_reports(
    *,
    current_best: Mapping[str, Mapping[str, object]],
    candidate_reports: Mapping[str, Mapping[str, object]],
    best_source_label: str = "repeat_best_so_far",
) -> dict[str, JsonDict]:
    merged: dict[str, JsonDict] = {str(k): dict(v) for k, v in current_best.items() if isinstance(v, Mapping)}
    for trader, node in candidate_reports.items():
        if not isinstance(node, dict):
            continue
        if not _repeat_candidate_is_continue_eligible(node):
            continue
        existing = merged.get(str(trader))
        if not isinstance(existing, dict) or _rank_repeat_candidate_report(node) >= _rank_repeat_candidate_report(existing):
            best_node = dict(node)
            best_node["continue_source_label"] = str(best_source_label)
            merged[str(trader)] = best_node
    return merged


def build_continue_overrides_from_candidate_reports(
    *,
    trader_reports: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> dict[str, JsonDict]:
    normalized_selection_mode = normalize_repeat_selection_mode(repeat_selection_mode)
    overrides: dict[str, JsonDict] = {}
    for trader, node in trader_reports.items():
        if not isinstance(node, dict):
            continue
        if not _repeat_candidate_is_continue_eligible(node):
            continue
        artifact_id = str(node.get("artifact_id") or "").strip()
        manifest_path = str(node.get("manifest_path") or "").strip()
        if not artifact_id or not manifest_path:
            continue
        overrides[str(trader)] = {
            "force_continue_artifact_id": str(artifact_id),
            "force_continue_manifest_path": str(manifest_path),
            "force_continue_source": str(node.get("continue_source_label") or "repeat_previous_result"),
            "repeat_selection_mode": str(normalized_selection_mode),
        }
        if normalized_selection_mode == "same_pool":
            selection_artifact_path = str(node.get("selection_artifact_path") or "").strip()
            selection_reuse_run_id = str(node.get("selection_reuse_run_id") or "").strip()
            if not selection_reuse_run_id:
                selection_reuse_run_id = str(node.get("run_id") or "").strip()
            if selection_artifact_path:
                overrides[str(trader)]["selection_artifact_path"] = str(selection_artifact_path)
            if selection_reuse_run_id:
                overrides[str(trader)]["selection_reuse_run_id"] = str(selection_reuse_run_id)
            overrides[str(trader)]["selection_reuse_required"] = True
    return overrides


def build_repeat_selection_reuse_overrides_from_candidate_reports(
    *,
    trader_reports: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> dict[str, JsonDict]:
    """Return only the immutable selection identity needed by a paired repeat.

    A formal repeat validates seed stability.  It may reuse the first run's
    selection artifact, but must never inherit that run's challenger weights.
    Selection availability is intentionally independent of quality/promotion
    gates: a poor candidate is still a valid fixed pool for the paired run.
    """
    if normalize_repeat_selection_mode(repeat_selection_mode) != "same_pool":
        return {}

    overrides: dict[str, JsonDict] = {}
    for trader, node in trader_reports.items():
        if not isinstance(node, Mapping):
            continue
        selection_artifact_path = str(node.get("selection_artifact_path") or "").strip()
        selection_reuse_run_id = str(node.get("selection_reuse_run_id") or "").strip()
        if not selection_reuse_run_id:
            # The first repeat owns the fixed-pool artifact. Preserve that run as
            # the immutable selection lineage for the independent-seed repeat.
            selection_reuse_run_id = str(node.get("run_id") or "").strip()
        if not selection_artifact_path and not selection_reuse_run_id:
            continue
        override: JsonDict = {
            "repeat_selection_mode": "same_pool",
            "selection_reuse_required": True,
        }
        if selection_artifact_path:
            override["selection_artifact_path"] = selection_artifact_path
        if selection_reuse_run_id:
            override["selection_reuse_run_id"] = selection_reuse_run_id
        overrides[str(trader)] = override
    return overrides


def build_repeat_search_signature(
    *,
    repeat_seed: int,
    continue_overrides: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> JsonDict:
    artifact_map = {
        str(trader): str((node or {}).get("force_continue_artifact_id") or "")
        for trader, node in sorted((continue_overrides or {}).items())
        if str((node or {}).get("force_continue_artifact_id") or "")
    }
    selection_reuse_map = {
        str(trader): str((node or {}).get("selection_reuse_run_id") or "")
        for trader, node in sorted((continue_overrides or {}).items())
        if str((node or {}).get("selection_reuse_run_id") or "")
    }
    signature_core = {
        "repeat_seed": int(repeat_seed),
        "repeat_selection_mode": normalize_repeat_selection_mode(repeat_selection_mode),
        "continue_override_artifacts": dict(artifact_map),
        "selection_reuse_run_ids": dict(selection_reuse_map),
    }
    signature_key = json.dumps(signature_core, ensure_ascii=False, sort_keys=True)
    return {
        "repeat_seed": int(repeat_seed),
        "repeat_selection_mode": normalize_repeat_selection_mode(repeat_selection_mode),
        "continue_override_artifacts": dict(artifact_map),
        "selection_reuse_run_ids": dict(selection_reuse_map),
        "signature_key": str(signature_key),
    }


def build_repeat_search_reuse_diagnostics(
    *,
    repeat_reports: Sequence[Mapping[str, object]],
) -> JsonDict:
    if not repeat_reports:
        return {
            "duplicate_signature_count": 0,
            "duplicate_signatures": [],
            "same_seed_repeat_groups": {},
            "status": "ok",
            "summary_line": "当前没有 repeat 级搜索签名可分析。",
        }
    seen: dict[str, int] = {}
    duplicate_signatures: JsonRows = []
    same_seed_groups: dict[str, list[int]] = {}
    for node in repeat_reports:
        signature = _dict_at(node, "search_signature")
        repeat_index = _safe_int_value(node.get("repeat_index"), 0)
        repeat_seed = _safe_int_value(signature.get("repeat_seed") or node.get("seed"), 0)
        same_seed_groups.setdefault(str(repeat_seed), []).append(repeat_index)
        signature_key = str(signature.get("signature_key") or "")
        if not signature_key:
            continue
        previous = seen.get(signature_key)
        if previous is not None:
            duplicate_signatures.append(
                {
                    "signature_key": str(signature_key),
                    "first_seen_repeat_index": int(previous),
                    "repeated_repeat_index": int(repeat_index),
                    "repeat_seed": int(repeat_seed),
                    "continue_override_artifacts": _dict_at(signature, "continue_override_artifacts"),
                }
            )
        else:
            seen[signature_key] = repeat_index
    repeated_seed_groups = {
        seed: repeats
        for seed, repeats in same_seed_groups.items()
        if len(repeats) > 1
    }
    status = "warning" if duplicate_signatures else "ok"
    if duplicate_signatures:
        summary_line = (
            f"检测到 {len(duplicate_signatures)} 组重复搜索签名；"
            "人话：至少有若干 repeat 在同 seed + 同续训起点下重复搜索，需警惕结果机械重复。"
        )
    elif repeated_seed_groups:
        summary_line = (
            "存在重复 seed，但续训起点不完全相同；"
            "人话：这不一定有问题，但后续分析时要确认是否真的走出了新轨迹。"
        )
    else:
        summary_line = "本轮 repeats 的 seed/续训起点组合未见重复搜索签名。"
    return {
        "duplicate_signature_count": int(len(duplicate_signatures)),
        "duplicate_signatures": list(duplicate_signatures),
        "same_seed_repeat_groups": dict(repeated_seed_groups),
        "status": status,
        "summary_line": summary_line,
    }
