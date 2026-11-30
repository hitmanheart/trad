"""
文件路径：zservices/trading/offline_eval_history_source_policy.py
文件名：offline_eval_history_source_policy.py
文件职责：在离线评估加载边界统一判断产物用途/生命周期身份。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from share.utils.json_mapping import as_json_dict as _json_dict

JsonDict = dict[str, object]
OFFLINE_EVAL_SCORECARD_CONTENT_REVISION = "offline_eval_scorecard_v1"
OFFLINE_EVAL_SCORECARD_CONTENT_IDENTITY_SCOPE = "offline_eval_scorecard_content_sha256_v1"
REPORT_PROVENANCE_SCHEMA_VERSION = "replay_report_provenance_v1"

_OFFICIAL_RUNTIME_CHANNEL = "official"
_ARTIFACT_IDENTITIES = frozenset(
    {
        "formal_official_historical",
        "formal_reset_archive_historical",
        "research_policy_raw_protected",
        "research_formal_current_protected",
        "research_scoped",
        "research_sandbox",
        "test_sandbox",
        "unknown_unclassified",
    }
)
FORMAL_ARTIFACT_IDENTITIES = frozenset(
    identity for identity in _ARTIFACT_IDENTITIES if identity.startswith("formal_")
)
ACTIVE_ARTIFACT_IDENTITIES = frozenset(
    {
        "research_policy_raw_protected",
        "research_formal_current_protected",
    }
)
HISTORICAL_ARTIFACT_IDENTITIES = frozenset(
    identity for identity in _ARTIFACT_IDENTITIES if identity != "unknown_unclassified"
)


def _input_text(inputs: Mapping[str, object], key: str) -> str:
    return str(inputs.get(key) or "").strip().lower()


def build_incumbent_snapshot_override_digest(snapshot: Mapping[str, object]) -> str:
    """Preserve the digest already used by replay requests and their fingerprints."""
    encoded = json.dumps(dict(snapshot), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _embedded_model_snapshot_digest(snapshot: Mapping[str, object]) -> str:
    encoded = json.dumps(
        dict(snapshot), ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _text_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def resolve_offline_eval_artifact_identity(report: Mapping[str, object]) -> JsonDict:
    """Resolve one purpose/lifecycle identity before governance reads a report."""
    inputs = _json_dict(report.get("inputs"))
    explicit_identity = _input_text(inputs, "artifact_identity")
    if explicit_identity:
        if explicit_identity in _ARTIFACT_IDENTITIES:
            return {
                "artifact_identity": explicit_identity,
                "reason": "explicit_artifact_identity",
                "identity_source": "artifact_identity",
            }
        return {
            "artifact_identity": "unknown_unclassified",
            "reason": "invalid_artifact_identity",
            "identity_source": "artifact_identity",
        }

    return {
        "artifact_identity": "unknown_unclassified",
        "reason": "missing_artifact_identity",
        "identity_source": "artifact_identity",
    }


def resolve_offline_eval_artifact_view(
    report: Mapping[str, object],
    *,
    view: str,
) -> JsonDict:
    """Resolve an artifact for one explicit lifecycle view.

    ``active`` is reserved for protected research artifacts that a current
    resolver may consume. ``history`` accepts any explicitly identified
    artifact, including an active snapshot used for audit, but never an
    unclassified payload. This keeps a history file from silently becoming a
    current plan or qualification input.
    """
    normalized_view = str(view or "").strip().lower()
    if normalized_view not in {"active", "history"}:
        return {
            "status": "invalid",
            "reason": "offline_eval_artifact_view_invalid",
            "view": normalized_view,
            "facts_only": True,
        }
    identity = resolve_offline_eval_artifact_identity(report)
    artifact_identity = str(identity.get("artifact_identity") or "unknown_unclassified")
    allowed = (
        artifact_identity in ACTIVE_ARTIFACT_IDENTITIES
        if normalized_view == "active"
        else artifact_identity in HISTORICAL_ARTIFACT_IDENTITIES
    )
    return {
        **identity,
        "status": "ok" if allowed else "unavailable",
        "reason": (
            "active_artifact_identity_allowed"
            if normalized_view == "active" and allowed
            else "historical_artifact_identity_allowed"
            if normalized_view == "history" and allowed
            else "artifact_identity_not_allowed_for_view"
        ),
        "view": normalized_view,
        "facts_only": True,
    }


def resolve_offline_eval_artifact_path(
    artifacts: Mapping[str, object],
    *,
    view: str,
) -> tuple[str, JsonDict, JsonDict]:
    """Read one scorecard path through the active/history boundary.

    The writer may expose both a run-scoped research snapshot and a history
    path. An active consumer reads only the run-scoped snapshot; a history
    consumer reads only the history path. No mtime, filename, or cross-view
    fallback is allowed.
    """
    normalized_view = str(view or "").strip().lower()
    if normalized_view not in {"active", "history"}:
        return "", {}, {
            "status": "invalid",
            "reason": "offline_eval_artifact_view_invalid",
            "view": normalized_view,
            "facts_only": True,
        }
    keys = ("research_snapshot",) if normalized_view == "active" else ("history",)
    for key in keys:
        path_text = str(artifacts.get(key) or "").strip()
        if not path_text:
            continue
        try:
            from pathlib import Path

            path = Path(path_text)
            if not path.is_file():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            continue
        if not isinstance(payload, Mapping):
            continue
        view_result = resolve_offline_eval_artifact_view(payload, view=normalized_view)
        if str(view_result.get("status") or "") != "ok":
            continue
        return str(path), dict(payload), view_result
    return "", {}, {
        "status": "unavailable",
        "reason": "offline_eval_artifact_for_view_missing",
        "view": normalized_view,
        "facts_only": True,
    }


def iter_offline_eval_history_reports(
    history_dir: str | Path,
    *,
    pattern: str = "*_trading_plan_offline_eval.json",
) -> list[JsonDict]:
    """Read an explicit offline-eval history directory through one path policy.

    This is a bulk historical reader for research/diagnostic consumers. It does
    not infer business identity from filenames; callers must still apply
    ``resolve_offline_eval_artifact_identity`` or ``filter_formal_artifact_reports``
    before using a report for a formal purpose.
    """
    root = Path(history_dir)
    if not root.is_dir():
        return []
    reports: list[JsonDict] = []
    try:
        paths = sorted(path for path in root.glob(str(pattern)) if path.is_file())
    except (OSError, TypeError, ValueError):
        return []
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            continue
        if not isinstance(payload, Mapping):
            continue
        report = dict(payload)
        report["_path"] = str(path).replace("\\", "/")
        reports.append(report)
    return reports


def _identity_for_new_report(inputs: Mapping[str, object]) -> str:
    plan_root = _norm_path(inputs.get("plan_root"))
    lower_root = plan_root.lower()
    target_source = _input_text(inputs, "evaluation_target_source")
    runtime_channel = _input_text(inputs, "runtime_channel")
    alignment_mode = _input_text(inputs, "alignment_mode")

    if target_source == "policy_raw_seat_local":
        return "research_policy_raw_protected"

    if runtime_channel and runtime_channel != _OFFICIAL_RUNTIME_CHANNEL:
        return (
            "research_formal_current_protected"
            if target_source == "formal_current" and alignment_mode == "formal-current"
            else "research_scoped"
        )

    if "runtime_data/held_action_replay_sandboxes/" in lower_root:
        return "research_sandbox"

    if "runtime_data/test/" in lower_root:
        return "test_sandbox"

    if "runtime_data/production_aligned_replay_generated_plans__" in lower_root:
        return "research_scoped"

    if lower_root in {"reports/trader_plans", "/app/reports/trader_plans"}:
        return "formal_official_historical"

    if "runtime_data/reset_archives/" in lower_root and (
        lower_root.endswith("/reports__trader_plans")
        or "/reports__trader_plans/" in lower_root
    ):
        return "formal_reset_archive_historical"

    return "unknown_unclassified"


def stamp_offline_eval_artifact_identity(
    report: Mapping[str, object],
    *,
    evaluation_target_source: str,
    runtime_channel: str,
    alignment_mode: str,
    provenance_context: Mapping[str, object] | None = None,
) -> JsonDict:
    """Attach the resolved identity to newly written replay scorecards."""
    payload = dict(report)
    inputs = _json_dict(payload.get("inputs"))
    inputs["evaluation_target_source"] = str(evaluation_target_source or "").strip().lower()
    inputs["runtime_channel"] = str(runtime_channel or "").strip().lower()
    inputs["alignment_mode"] = str(alignment_mode or "").strip().lower()
    inputs["artifact_identity"] = _identity_for_new_report(inputs)
    payload["inputs"] = inputs
    artifacts = _json_dict(payload.get("artifacts"))
    artifacts.pop("report_content_identity", None)
    identity_payload = dict(payload)
    # Provenance is derived metadata and is excluded by the reader when
    # validating the content identity. Exclude an older copy as well so
    # repeated stamping remains idempotent.
    identity_payload.pop("report_provenance", None)
    identity_payload["artifacts"] = artifacts
    encoded = json.dumps(
        identity_payload,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    artifacts["report_content_identity"] = {
        "identity_scope": OFFLINE_EVAL_SCORECARD_CONTENT_IDENTITY_SCOPE,
        "report_revision": OFFLINE_EVAL_SCORECARD_CONTENT_REVISION,
        "content_digest": hashlib.sha256(encoded).hexdigest(),
        "facts_only": True,
    }
    payload["artifacts"] = artifacts
    if provenance_context is not None:
        payload["report_provenance"] = build_report_provenance(
            payload,
            evaluation_target_source=evaluation_target_source,
            runtime_channel=runtime_channel,
            alignment_mode=alignment_mode,
            provenance_context=provenance_context,
        )
    return payload


def build_report_provenance(
    report: Mapping[str, object],
    *,
    evaluation_target_source: str | None = None,
    runtime_channel: str | None = None,
    alignment_mode: str | None = None,
    provenance_context: Mapping[str, object] | None = None,
) -> JsonDict:
    """Project existing report/request identities into one read-only view."""
    context = _json_dict(provenance_context)
    context_request = _json_dict(context.get("request"))
    context_results = _json_dict(context.get("results"))
    request = _json_dict(report.get("request"))
    inputs = _json_dict(report.get("inputs"))
    results = _json_dict(report.get("results"))

    def _first_text(*values: object) -> str:
        for value in values:
            text = str(value or "").strip()
            if text:
                return text
        return ""

    target_source = _first_text(
        evaluation_target_source,
        report.get("evaluation_target_source"),
        request.get("evaluation_target_source"),
        inputs.get("evaluation_target_source"),
        context_request.get("evaluation_target_source"),
    ).lower()
    channel = _first_text(
        runtime_channel,
        report.get("runtime_channel"),
        request.get("runtime_channel"),
        inputs.get("runtime_channel"),
        context.get("runtime_channel"),
    ).lower()
    window_end = _first_text(
        report.get("window_end"),
        request.get("evaluation_window_end"),
        request.get("end_date"),
        inputs.get("window_end"),
    )
    shared = _json_dict(request.get("shared_execution_condition_identity"))
    if not shared:
        shared = _json_dict(context_request.get("shared_execution_condition_identity"))
    alignment = _json_dict(
        _json_dict(results.get("lane_comparability_evidence")).get("actual_execution_alignment")
    )
    if not alignment:
        alignment = _json_dict(
            _json_dict(context_results.get("lane_comparability_evidence")).get(
                "actual_execution_alignment"
            )
        )

    selector_digest = _first_text(
        request.get("selector_snapshot_content_digest"),
        inputs.get("selector_snapshot_content_digest"),
        context_request.get("selector_snapshot_content_digest"),
    )
    account_digest = _first_text(
        request.get("account_seed_content_digest"),
        inputs.get("account_seed_content_digest"),
        context_request.get("account_seed_content_digest"),
    )
    policy_digest = _first_text(
        request.get("trader_rl_serving_registry_override_digest"),
        context_request.get("trader_rl_serving_registry_override_digest"),
        _json_dict(shared.get("evaluation_policy_config_snapshot")).get("config_sha256"),
    )
    model_digest = _first_text(
        request.get("current_incumbents_snapshot_override_digest"),
        context_request.get("current_incumbents_snapshot_override_digest"),
    )
    if not model_digest:
        model_snapshot = results.get("current_incumbents_snapshot")
        if not isinstance(model_snapshot, Mapping):
            model_snapshot = context_results.get("current_incumbents_snapshot")
        if isinstance(model_snapshot, Mapping):
            model_digest = _embedded_model_snapshot_digest(model_snapshot)
    cost_profile = {
        "commission": shared.get("commission"),
        "slippage": shared.get("slippage"),
        "cost_model_id": _first_text(shared.get("cost_model_id")),
    }
    execution_identity = {
        "execution_semantics": _first_text(
            shared.get("execution_semantics"),
            alignment.get("execution_semantics"),
        ),
        "execution_identity_scopes": _text_list(alignment.get("execution_identity_scopes")),
    }
    artifacts = _json_dict(report.get("artifacts"))
    content_identity = _json_dict(artifacts.get("report_content_identity"))
    provenance: JsonDict = {
        "schema_version": REPORT_PROVENANCE_SCHEMA_VERSION,
        "revision": REPORT_PROVENANCE_SCHEMA_VERSION,
        "status": "ok",
        "channel": channel,
        "lane": target_source,
        "alignment_mode": _first_text(
            alignment_mode,
            report.get("alignment_mode"),
            request.get("alignment_mode"),
            inputs.get("alignment_mode"),
            context.get("alignment_mode"),
        ).lower(),
        "window_end": window_end,
        "generated_at": _first_text(report.get("generated_at")),
        "run_id": _first_text(report.get("run_id")),
        "parent_run_id": _first_text(context.get("run_id")),
        "trace_id": _first_text(report.get("trace_id"), context.get("trace_id")),
        "request_fingerprint": _first_text(
            report.get("request_fingerprint"), context.get("request_fingerprint")
        ),
        "selector_content_digest": selector_digest,
        "policy_content_digest": policy_digest,
        "model_content_digest": model_digest,
        "account_seed_content_digest": account_digest,
        "account_seed_contract_version": _first_text(
            request.get("account_seed_contract_version"),
            context_request.get("account_seed_contract_version"),
        ),
        "cost_profile": cost_profile,
        "execution_identity": execution_identity,
        "content_identity": content_identity,
        "facts_only": True,
    }
    required_paths = (
        "channel",
        "lane",
        "window_end",
        "generated_at",
        "run_id",
        "trace_id",
        "request_fingerprint",
        "selector_content_digest",
        "account_seed_content_digest",
        "policy_content_digest",
        "model_content_digest",
    )
    unavailable = [key for key in required_paths if not str(provenance.get(key) or "").strip()]
    if not content_identity.get("content_digest"):
        unavailable.append("content_identity")
    if not execution_identity["execution_semantics"]:
        unavailable.append("execution_identity.execution_semantics")
    if not execution_identity["execution_identity_scopes"]:
        unavailable.append("execution_identity.execution_identity_scopes")
    if unavailable:
        provenance["status"] = "incomplete"
        provenance["unavailable_fields"] = sorted(set(unavailable))
    return provenance


def validate_report_provenance(payload: Mapping[str, object]) -> JsonDict:
    """Validate the non-authoritative projection without rewriting history."""
    raw = payload.get("report_provenance")
    if raw is None:
        return {"status": "legacy", "facts_only": True}
    if not isinstance(raw, Mapping):
        return {"status": "invalid", "reason": "report_provenance_not_object", "facts_only": True}
    if str(raw.get("schema_version") or "") != REPORT_PROVENANCE_SCHEMA_VERSION:
        return {"status": "invalid", "reason": "report_provenance_schema_invalid", "facts_only": True}
    artifacts = _json_dict(payload.get("artifacts"))
    content_identity = artifacts.get("report_content_identity")
    projected_identity = raw.get("content_identity")
    if not isinstance(content_identity, Mapping) or not isinstance(projected_identity, Mapping):
        return {"status": "invalid", "reason": "report_provenance_content_identity_missing", "facts_only": True}
    if dict(content_identity) != dict(projected_identity):
        return {"status": "invalid", "reason": "report_provenance_content_identity_mismatch", "facts_only": True}
    request = _json_dict(payload.get("request"))
    results = _json_dict(payload.get("results"))
    shared = _json_dict(request.get("shared_execution_condition_identity"))
    alignment = _json_dict(
        _json_dict(results.get("lane_comparability_evidence")).get("actual_execution_alignment")
    )
    expected_projection = {
        "selector_content_digest": str(request.get("selector_snapshot_content_digest") or "").strip(),
        "account_seed_content_digest": str(request.get("account_seed_content_digest") or "").strip(),
        "account_seed_contract_version": str(request.get("account_seed_contract_version") or "").strip(),
        "policy_content_digest": str(
            request.get("trader_rl_serving_registry_override_digest")
            or _json_dict(shared.get("evaluation_policy_config_snapshot")).get("config_sha256")
            or ""
        ).strip(),
    }
    model_snapshot = results.get("current_incumbents_snapshot")
    override_digest = str(request.get("current_incumbents_snapshot_override_digest") or "").strip()
    if override_digest:
        if (
            isinstance(model_snapshot, Mapping)
            and build_incumbent_snapshot_override_digest(model_snapshot) != override_digest
        ):
            return {"status": "invalid", "reason": "report_provenance_model_content_digest_mismatch", "facts_only": True}
        expected_projection["model_content_digest"] = override_digest
    elif isinstance(model_snapshot, Mapping):
        expected_projection["model_content_digest"] = _embedded_model_snapshot_digest(model_snapshot)
    expected_execution = {
        "execution_semantics": str(
            shared.get("execution_semantics") or alignment.get("execution_semantics") or ""
        ).strip(),
        "execution_identity_scopes": _text_list(alignment.get("execution_identity_scopes")),
    }
    for key, expected in expected_projection.items():
        if expected and str(raw.get(key) or "") != expected:
            return {"status": "invalid", "reason": f"report_provenance_{key}_mismatch", "facts_only": True}
    raw_execution = raw.get("execution_identity")
    if not isinstance(raw_execution, Mapping):
        return {"status": "invalid", "reason": "report_provenance_execution_identity_missing", "facts_only": True}
    if any(
        raw_execution.get(key) != expected
        for key, expected in expected_execution.items()
        if expected
    ):
        return {"status": "invalid", "reason": "report_provenance_execution_identity_mismatch", "facts_only": True}
    raw_cost = raw.get("cost_profile")
    if not isinstance(raw_cost, Mapping):
        return {"status": "invalid", "reason": "report_provenance_cost_profile_missing", "facts_only": True}
    for key in ("commission", "slippage", "cost_model_id"):
        shared_value = shared.get(key)
        if shared_value not in (None, "") and raw_cost.get(key) != shared_value:
            return {"status": "invalid", "reason": f"report_provenance_cost_profile_{key}_mismatch", "facts_only": True}
    inputs = _json_dict(payload.get("inputs"))
    direct_expectations = {
        "lane": str(inputs.get("evaluation_target_source") or "").strip().lower(),
        "channel": str(inputs.get("runtime_channel") or "").strip().lower(),
        "alignment_mode": str(inputs.get("alignment_mode") or "").strip().lower(),
        "window_end": str(payload.get("window_end") or "").strip(),
        "generated_at": str(payload.get("generated_at") or "").strip(),
        "run_id": str(payload.get("run_id") or "").strip(),
    }
    for key, expected in direct_expectations.items():
        if expected and str(raw.get(key) or "") != expected:
            return {
                "status": "invalid",
                "reason": f"report_provenance_{key}_mismatch",
                "facts_only": True,
            }
    if str(raw.get("status") or "") != "ok":
        return {
            "status": "invalid",
            "reason": "report_provenance_incomplete",
            "unavailable_fields": list(raw.get("unavailable_fields") or []),
            "facts_only": True,
        }
    return {"status": "ok", "facts_only": True}



def _norm_path(value: object) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    return raw.rstrip("/")


def get_offline_eval_plan_root(report: Mapping[str, object]) -> str:
    inputs = _json_dict(report.get("inputs"))
    return _norm_path(inputs.get("plan_root"))


def is_formal_artifact_identity(value: object) -> bool:
    return str(value or "").strip().lower() in FORMAL_ARTIFACT_IDENTITIES


def summarize_offline_eval_history_sources(reports: Sequence[Mapping[str, object]]) -> JsonDict:
    counts: dict[str, int] = {}
    ignored_samples: list[JsonDict] = []
    formal_total = 0
    research_total = 0
    for rep in reports or []:
        if not isinstance(rep, dict):
            continue
        identity = resolve_offline_eval_artifact_identity(rep)
        artifact_identity = str(identity.get("artifact_identity") or "unknown_unclassified")
        counts[artifact_identity] = int(counts.get(artifact_identity, 0)) + 1
        if is_formal_artifact_identity(artifact_identity):
            formal_total += 1
        else:
            research_total += 1
            if len(ignored_samples) < 8:
                ignored_samples.append(
                    {
                        "window_end": str(rep.get("window_end") or ""),
                        "path": str(rep.get("_path") or ""),
                        "artifact_identity": artifact_identity,
                        "reason": str(identity.get("reason") or ""),
                    }
                )

    return {
        "facts_only": True,
        "formal_artifact_reports_total": int(formal_total),
        "research_artifact_reports_total": int(research_total),
        "artifact_identity_counts": dict(sorted(counts.items())),
        "research_only_ignored_samples": list(ignored_samples),
        "policy": "formal consumers allow only canonical formal artifact identities; other artifacts stay diagnostics-only",
    }


def filter_formal_artifact_reports(
    reports: Sequence[Mapping[str, object]],
) -> list[JsonDict]:
    out: list[JsonDict] = []
    for rep in reports or []:
        row = _json_dict(rep)
        if not row:
            continue
        identity = resolve_offline_eval_artifact_identity(row)
        if is_formal_artifact_identity(identity.get("artifact_identity")):
            out.append(row)
    return out


__all__ = [
    "ACTIVE_ARTIFACT_IDENTITIES",
    "FORMAL_ARTIFACT_IDENTITIES",
    "HISTORICAL_ARTIFACT_IDENTITIES",
    "REPORT_PROVENANCE_SCHEMA_VERSION",
    "OFFLINE_EVAL_SCORECARD_CONTENT_IDENTITY_SCOPE",
    "OFFLINE_EVAL_SCORECARD_CONTENT_REVISION",
    "build_incumbent_snapshot_override_digest",
    "build_report_provenance",
    "filter_formal_artifact_reports",
    "get_offline_eval_plan_root",
    "iter_offline_eval_history_reports",
    "is_formal_artifact_identity",
    "resolve_offline_eval_artifact_identity",
    "resolve_offline_eval_artifact_path",
    "resolve_offline_eval_artifact_view",
    "stamp_offline_eval_artifact_identity",
    "summarize_offline_eval_history_sources",
    "validate_report_provenance",
]
