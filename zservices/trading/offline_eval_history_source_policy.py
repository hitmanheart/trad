"""
文件路径：zservices/trading/offline_eval_history_source_policy.py
文件名：offline_eval_history_source_policy.py
文件职责：在离线评估加载边界统一判断产物用途/生命周期身份。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from share.utils.json_mapping import as_json_dict as _json_dict

JsonDict = dict[str, object]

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


def _input_text(inputs: Mapping[str, object], key: str) -> str:
    return str(inputs.get(key) or "").strip().lower()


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
) -> JsonDict:
    """Attach the resolved identity to newly written replay scorecards."""
    payload = dict(report)
    inputs = _json_dict(payload.get("inputs"))
    inputs["evaluation_target_source"] = str(evaluation_target_source or "").strip().lower()
    inputs["runtime_channel"] = str(runtime_channel or "").strip().lower()
    inputs["alignment_mode"] = str(alignment_mode or "").strip().lower()
    inputs["artifact_identity"] = _identity_for_new_report(inputs)
    payload["inputs"] = inputs
    return payload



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
    "FORMAL_ARTIFACT_IDENTITIES",
    "filter_formal_artifact_reports",
    "get_offline_eval_plan_root",
    "is_formal_artifact_identity",
    "resolve_offline_eval_artifact_identity",
    "stamp_offline_eval_artifact_identity",
    "summarize_offline_eval_history_sources",
]
