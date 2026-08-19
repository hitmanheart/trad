"""
文件路径：zservices/trading/offline_eval_history_source_policy.py
文件名：offline_eval_history_source_policy.py
文件职责：在离线评估加载边界统一判断产物身份；旧 source_lane/formal_like 仅作兼容适配输出。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from share.utils.json_mapping import as_json_dict as _json_dict

JsonDict = dict[str, object]

_OFFICIAL_RUNTIME_CHANNEL = "official"


def _report_inputs(report: Mapping[str, object]) -> JsonDict:
    inputs = _json_dict(report.get("inputs"))
    if inputs:
        return inputs
    # Older reports sometimes flattened request metadata at the root.  This is
    # read-only compatibility; new writers must keep the explicit inputs block.
    return {
        key: report.get(key)
        for key in (
            "alignment_mode",
            "evidence_mode",
            "evaluation_target_source",
            "runtime_channel",
        )
        if key in report
    }


def _input_text(inputs: Mapping[str, object], key: str) -> str:
    return str(inputs.get(key) or "").strip().lower()


def resolve_offline_eval_artifact_identity(report: Mapping[str, object]) -> JsonDict:
    """Resolve one purpose/lifecycle identity before governance reads a report."""
    inputs = _report_inputs(report)
    plan_root = get_offline_eval_plan_root(report)
    lower_root = plan_root.lower()
    target_source = _input_text(inputs, "evaluation_target_source")
    runtime_channel = _input_text(inputs, "runtime_channel")
    alignment_mode = _input_text(inputs, "alignment_mode")

    # Explicit replay identity wins over a reused physical plan root.
    if target_source == "policy_raw_seat_local":
        return {
            "artifact_identity": "research_policy_raw_protected",
            "reason": "explicit_policy_raw_target",
            "identity_source": "explicit_evaluation_target_source",
        }

    if runtime_channel and runtime_channel != _OFFICIAL_RUNTIME_CHANNEL:
        return {
            "artifact_identity": (
                "research_formal_current_protected"
                if target_source == "formal_current" and alignment_mode == "formal-current"
                else "research_scoped"
            ),
            "reason": "explicit_non_official_runtime_channel",
            "identity_source": "explicit_runtime_channel",
        }

    if "runtime_data/held_action_replay_sandboxes/" in lower_root:
        return {
            "artifact_identity": "research_sandbox",
            "reason": "research_replay_sandbox",
            "identity_source": "plan_root",
        }

    if "runtime_data/test/" in lower_root:
        return {
            "artifact_identity": "test_sandbox",
            "reason": "test_or_smoke_sandbox",
            "identity_source": "plan_root",
        }

    if "runtime_data/production_aligned_replay_generated_plans__" in lower_root:
        return {
            "artifact_identity": "research_scoped",
            "reason": "isolated_replay_generated_plan_root",
            "identity_source": "plan_root",
        }

    if lower_root in {"reports/trader_plans", "/app/reports/trader_plans"}:
        return {
            "artifact_identity": "formal_official_historical",
            "reason": "official_trader_plans",
            "identity_source": "plan_root",
        }

    if "runtime_data/reset_archives/" in lower_root and (
        lower_root.endswith("/reports__trader_plans")
        or "/reports__trader_plans/" in lower_root
    ):
        return {
            "artifact_identity": "formal_reset_archive_historical",
            "reason": "reset_archive_official_trader_plans",
            "identity_source": "plan_root",
        }

    if not plan_root:
        return {
            "artifact_identity": "legacy_compat_unknown",
            "reason": "missing_explicit_artifact_identity",
            "identity_source": "compatibility_adapter",
        }

    return {
        "artifact_identity": "unknown_unclassified",
        "reason": "unrecognized_plan_root",
        "identity_source": "plan_root",
    }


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
    payload["inputs"] = inputs
    identity = resolve_offline_eval_artifact_identity(payload)
    inputs["artifact_identity"] = str(identity.get("artifact_identity") or "unknown_unclassified")
    return payload



def _norm_path(value: object) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    return raw.rstrip("/")


def get_offline_eval_plan_root(report: Mapping[str, object]) -> str:
    inputs = _json_dict(report.get("inputs"))
    return _norm_path(inputs.get("plan_root"))


def classify_offline_eval_history_source(report: Mapping[str, object]) -> JsonDict:
    identity = resolve_offline_eval_artifact_identity(report)
    if str(identity.get("artifact_identity") or "") == "legacy_compat_unknown":
        # Compatibility adapter for pre-identity history only.  New writers
        # must provide explicit metadata and are handled by the resolver above.
        mode = _input_text(_report_inputs(report), "evidence_mode")
        if mode in {"", "real_weekly"}:
            identity = {
                "artifact_identity": "legacy_official_assumed",
                "reason": "missing_plan_root_legacy_real_weekly",
                "identity_source": "compatibility_adapter",
            }
    artifact_identity = str(identity.get("artifact_identity") or "unknown_unclassified")
    legacy_fields = {
        "research_policy_raw_protected": ("research_fair25d_policy_raw", False),
        "research_formal_current_protected": ("research_fair25d_formal_current", False),
        "research_scoped": ("research_scoped", False),
        "research_sandbox": ("held_action_replay_sandbox", False),
        "test_sandbox": ("test_sandbox", False),
        "formal_official_historical": ("official_live", True),
        "formal_reset_archive_historical": ("reset_archive", True),
        "legacy_compat_unknown": ("legacy_compat_unknown", False),
        "legacy_official_assumed": ("legacy_official_assumed", True),
        "unknown_unclassified": ("unknown", False),
    }
    source_lane, formal_like = legacy_fields.get(artifact_identity, ("unknown", False))
    return {
        "plan_root": get_offline_eval_plan_root(report),
        **identity,
        "source_lane": source_lane,
        "formal_like": formal_like,
    }


def summarize_offline_eval_history_sources(reports: Sequence[Mapping[str, object]]) -> JsonDict:
    counts: dict[str, int] = {}
    ignored_samples: list[JsonDict] = []
    formal_like_total = 0
    research_only_total = 0
    for rep in reports or []:
        if not isinstance(rep, dict):
            continue
        cls = classify_offline_eval_history_source(rep)
        lane = str(cls.get("source_lane") or "unknown")
        counts[lane] = int(counts.get(lane, 0)) + 1
        if bool(cls.get("formal_like")):
            formal_like_total += 1
        else:
            research_only_total += 1
            if len(ignored_samples) < 8:
                ignored_samples.append(
                    {
                        "window_end": str(rep.get("window_end") or ""),
                        "path": str(rep.get("_path") or ""),
                        "plan_root": str(cls.get("plan_root") or ""),
                        "artifact_identity": str(cls.get("artifact_identity") or ""),
                        "source_lane": lane,
                        "reason": str(cls.get("reason") or ""),
                    }
                )

    return {
        "facts_only": True,
        "formal_like_reports_total": int(formal_like_total),
        "research_only_reports_total": int(research_only_total),
        "source_lane_counts": dict(sorted(counts.items())),
        "research_only_ignored_samples": list(ignored_samples),
        "policy": "formal latest gates consume official_like only; research sandboxes stay diagnostics-only",
    }


def filter_official_like_offline_eval_reports(
    reports: Sequence[Mapping[str, object]],
) -> list[JsonDict]:
    out: list[JsonDict] = []
    for rep in reports or []:
        row = _json_dict(rep)
        if not row:
            continue
        if bool(classify_offline_eval_history_source(row).get("formal_like")):
            out.append(row)
    return out


__all__ = [
    "classify_offline_eval_history_source",
    "filter_official_like_offline_eval_reports",
    "get_offline_eval_plan_root",
    "resolve_offline_eval_artifact_identity",
    "stamp_offline_eval_artifact_identity",
    "summarize_offline_eval_history_sources",
]
