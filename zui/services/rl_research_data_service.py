"""
文件路径：zui/services/rl_research_data_service.py
文件名：rl_research_data_service.py
文件职责：
- 为 `RL研究专项` 页面提供只读研究链视图模型；
- 显式白名单读取 research/shadow/system-review 产物；
- 明确排除 formal-only 来源，避免研究页混入正式生产口径。
"""

from __future__ import annotations

import json
from pathlib import Path

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

RUNTIME_ROOT = Path("runtime_data")

_WHITELIST_SOURCES: tuple[dict[str, str], ...] = (
    {
        "key": "review_case_pack",
        "label": "review_case_pack",
        "path": "runtime_data/review/review_case_pack_last.json",
        "history": "runtime_data/review/review_case_pack_history",
        "owner": "zservices/preflight/review_case_pack_service.py",
        "boundary": "research_only",
        "main_metric_allowed": "yes",
        "purpose": "研究链总案卷；提供影子事实与 RL 输入边界摘要。",
    },
    {
        "key": "distribution_phase5_gate_review",
        "label": "distribution Phase 5 gate review",
        "path": "runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json",
        "history": "runtime_data/research/distribution_phase5/distribution_phase5_gate_review_history",
        "owner": "zservices/preflight/distribution_phase5_gate_review_service.py",
        "boundary": "research_only",
        "main_metric_allowed": "yes",
        "purpose": "出货风险 T轨活跃门槛读板；S/R/D轨只保留退役历史标记，不代表正式放行。",
    },
    {
        "key": "distribution_t_track_formal_pre_review",
        "label": "distribution T-track formal pre-review",
        "path": "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
        "history": "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_history",
        "owner": "zservices/preflight/distribution_t_track_formal_pre_review_service.py",
        "boundary": "research_only/pre_review",
        "main_metric_allowed": "yes",
        "purpose": "T轨手动入口预检卡；09:00 自动正式修订已在生产链固定运行，本卡只回答页面手动补跑入口是否具备进入 formal_candidate 的条件，不等于人工可以绕过护栏直接切正式。",
    },
)

_FORMAL_ONLY_EXCLUSIONS: tuple[dict[str, str], ...] = (
    {
        "source": "resolve_current_research_fair25d_evidence(...)",
        "reason": "这是当前冠军 fair25d 的统一解析入口，不允许在研究页冒充 challenger 晋级证据。",
    },
    {
        "source": "runtime_data/promotion_evidence_last.json",
        "reason": "这是正式晋级证据，不允许在研究页混成正式结论。",
    },
    {
        "source": "reports/trader_plans/YYYY-MM-DD/trading_plan_final.json",
        "reason": "这是当前正式计划主产物；历史 default 样本也不得在 RL 研究页冒充正式主展示来源。",
    },
)


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        payload = json.loads(raw)
        return dict(payload) if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _yes_no(value: object) -> str:
    return "是" if bool(value) else "否"


def _yes_no_unknown(value: object) -> str:
    if value is None:
        return "-"
    return "是" if bool(value) else "否"


def _number_text(value: object) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _status_text(payload: JsonDict | None) -> str:
    if not isinstance(payload, dict):
        return "missing"
    return str(payload.get("status") or payload.get("system_review_status") or "ok")


def _build_whitelist_rows(payloads: dict[str, JsonDict | None]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in _WHITELIST_SOURCES:
        source_path = Path(str(item["path"]))
        payload = payloads.get(str(item["key"]))
        rows.append(
            {
                "来源": str(item["label"]),
                "路径": str(item["path"]),
                "History": str(item.get("history") or "-"),
                "Owner": str(item.get("owner") or "-"),
                "状态": _status_text(payload),
                "边界": str(item["boundary"]),
                "主指标区": "是" if str(item.get("main_metric_allowed") or "") == "yes" else "否",
                "存在": _yes_no(source_path.exists()),
                "用途": str(item["purpose"]),
            }
        )
    return rows


def _join_text_list(values: object) -> str:
    items = [str(item).strip() for item in _safe_list(values) if str(item).strip()]
    return "、".join(items) if items else "-"


def _build_distribution_phase5_cards(payloads: dict[str, JsonDict | None]) -> JsonRows:
    payload = _safe_dict(payloads.get("distribution_phase5_gate_review"))
    if not payload:
        return []
    reviews = _safe_dict(payload.get("track_reviews"))
    cards: JsonRows = []
    for track_id in ("t_track",):
        review = _safe_dict(reviews.get(track_id))
        metrics = _safe_dict(review.get("key_metrics"))
        cards.append(
            {
                "track_id": track_id,
                "status": str(review.get("status") or "missing"),
                "promotion_view": str(review.get("promotion_view") or "insufficient_evidence"),
                "summary_line": str(review.get("summary_line") or ""),
                "source_path": str(review.get("source_path") or ""),
                "metrics_text": _join_text_list([f"{k}={v}" for k, v in metrics.items()]),
            }
        )
    summary = _safe_dict(payload.get("summary"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "summary_line": str(summary.get("summary_line") or ""),
            "positive_tracks": _join_text_list(summary.get("positive_tracks")),
            "insufficient_tracks": _join_text_list(summary.get("insufficient_tracks")),
            "blocker_tracks": _join_text_list(summary.get("blocker_tracks")),
            "caution_tracks": _join_text_list(summary.get("caution_tracks")),
            "ready_for_manual_review_tracks": _join_text_list(summary.get("ready_for_manual_review_tracks")),
            "optional_retired_candidate_tracks": _join_text_list(summary.get("optional_retired_candidate_tracks")),
            "formal_promotion_allowed": bool(summary.get("formal_promotion_allowed")),
            "decision_hint": str(summary.get("decision_hint") or "-"),
            "track_cards": cards,
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_t_track_pre_review_cards(payloads: dict[str, JsonDict | None]) -> JsonRows:
    payload = _safe_dict(payloads.get("distribution_t_track_formal_pre_review"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    candidate_preview = _safe_dict(readiness_checks.get("formal_candidate_preview"))
    active_preview = _safe_dict(readiness_checks.get("formal_active_preview"))
    thresholds = _safe_dict(readiness_checks.get("long_window_thresholds"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "-"),
            "formal_candidate_ready": bool(review_summary.get("formal_candidate_ready")),
            "formal_active_ready": bool(review_summary.get("formal_active_ready")),
            "manual_signoff_required": bool(review_summary.get("manual_signoff_required")),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "human_read_focus": "09:00 自动正式修订入口已在生产链固定运行；这张卡只说明页面手动补跑入口能不能放开。",
            "human_read_boundary": (
                "它不是给 09:00 自动入口签字；手动入口仍受 pre-review、签出字段和执行端降级护栏约束。"
            ),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "candidate_preview_status": str(candidate_preview.get("status") or "-"),
            "candidate_preview_adjustment_status": str(candidate_preview.get("adjustment_status") or "-"),
            "candidate_preview_baseline_boundary": _yes_no(candidate_preview.get("baseline_kept_as_adopted_formal")),
            "candidate_preview_fact_path": str(candidate_preview.get("distribution_risk_fact_path") or ""),
            "candidate_preview_fact_snapshot_path": str(candidate_preview.get("distribution_risk_fact_snapshot_path") or ""),
            "active_preview_status": str(active_preview.get("status") or "-"),
            "active_preview_adjustment_status": str(active_preview.get("adjustment_status") or "-"),
            "active_preview_fact_path": str(active_preview.get("distribution_risk_fact_path") or ""),
            "active_preview_fact_snapshot_path": str(active_preview.get("distribution_risk_fact_snapshot_path") or ""),
            "formal_active_scheduler_status": str(
                _safe_dict(readiness_checks.get("formal_active_scheduler_path")).get("status") or "-"
            ),
            "formal_active_scheduler_human_read": str(
                _safe_dict(readiness_checks.get("formal_active_scheduler_path")).get("human_read") or ""
            ),
            "thresholds_text": _join_text_list([f"{k}={v}" for k, v in thresholds.items()]),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def build_rl_research_view_model() -> JsonDict:
    payloads: dict[str, JsonDict | None] = {}
    for item in _WHITELIST_SOURCES:
        key = str(item["key"])
        payloads[key] = _read_json_dict(Path(str(item["path"])))

    review_case_pack = _safe_dict(payloads.get("review_case_pack"))
    governance = _safe_dict(review_case_pack.get("governance_summary"))
    market_env = _safe_dict(governance.get("current_market_env_governance_summary"))
    stable_shadow = _safe_dict(market_env.get("stable_env_shadow_summary"))
    case_meta = _safe_dict(review_case_pack.get("case_meta"))

    return {
        "status": "ok" if review_case_pack else "missing_review_case_pack",
        "generated_at": str(review_case_pack.get("generated_at") or ""),
        "case_meta": {
            "case_id": str(case_meta.get("case_id") or ""),
            "as_of_date": str(case_meta.get("as_of_date") or ""),
            "source_lane": str(case_meta.get("source_lane") or ""),
            "facts_only": bool(case_meta.get("facts_only")),
        },
        "whitelist_rows": _build_whitelist_rows(payloads),
        "formal_only_rows": [dict(item) for item in _FORMAL_ONLY_EXCLUSIONS],
        "distribution_phase5_cards": _build_distribution_phase5_cards(payloads),
        "distribution_t_track_pre_review_cards": _build_distribution_t_track_pre_review_cards(payloads),
        "stable_env_shadow": {
            "status": str(stable_shadow.get("status") or "missing"),
            "hint": str(stable_shadow.get("stable_env_shadow_hint") or ""),
            "facts_only": bool(stable_shadow.get("facts_only")),
            "no_behavior_change": bool(stable_shadow.get("no_behavior_change")),
            "formal_consumers_changed": bool(stable_shadow.get("formal_consumers_changed")),
            "usage_boundary": str(stable_shadow.get("usage_boundary") or ""),
            "source_path": str(stable_shadow.get("source_path") or review_case_pack.get("_snapshot_path") or ""),
        },
        "rl_input_boundary": {
            "status": "retired_stage_cards_not_a_current_business_contract",
            "removed_now": [],
            "retained_now": [],
        },
    }


__all__ = ["build_rl_research_view_model"]
