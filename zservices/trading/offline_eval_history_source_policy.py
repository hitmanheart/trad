"""
文件路径：zservices/trading/offline_eval_history_source_policy.py
文件名：offline_eval_history_source_policy.py
文件职责：统一判断 trading_plan_offline_eval_history 的计划根是否可进入正式治理证据。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

JsonDict = dict[str, object]


def _json_dict(raw: object) -> JsonDict:
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): value for key, value in raw.items()}


def _norm_path(value: object) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    return raw.rstrip("/")


def get_offline_eval_plan_root(report: Mapping[str, object]) -> str:
    inputs = _json_dict(report.get("inputs"))
    return _norm_path(inputs.get("plan_root"))


def classify_offline_eval_history_source(report: Mapping[str, object]) -> JsonDict:
    plan_root = get_offline_eval_plan_root(report)
    normalized = plan_root
    lower = normalized.lower()

    lane = "unknown"
    formal_like = False
    reason = "unknown_plan_root"

    if lower in {"reports/trader_plans", "/app/reports/trader_plans"}:
        lane = "official_live"
        formal_like = True
        reason = "official_trader_plans"
    elif "runtime_data/reset_archives/" in lower and (
        lower.endswith("/reports__trader_plans") or "/reports__trader_plans/" in lower
    ):
        lane = "reset_archive"
        formal_like = True
        reason = "reset_archive_official_trader_plans"
    elif "runtime_data/held_action_replay_sandboxes/" in lower:
        lane = "held_action_replay_sandbox"
        formal_like = False
        reason = "research_replay_sandbox"
    elif "runtime_data/test/" in lower:
        lane = "test_sandbox"
        formal_like = False
        reason = "test_or_smoke_sandbox"
    elif not normalized:
        inputs = _json_dict(report.get("inputs"))
        mode = str(inputs.get("evidence_mode") or "").strip().lower()
        if mode in {"", "real_weekly"}:
            lane = "legacy_official_assumed"
            formal_like = True
            reason = "missing_plan_root_legacy_real_weekly"
        else:
            lane = "unknown"
            formal_like = False
            reason = "missing_plan_root_non_real_weekly"

    return {
        "plan_root": normalized,
        "source_lane": lane,
        "formal_like": bool(formal_like),
        "reason": reason,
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
    "summarize_offline_eval_history_sources",
]
