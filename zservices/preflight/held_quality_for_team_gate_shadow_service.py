"""
文件路径：zservices/preflight/held_quality_for_team_gate_shadow_service.py
文件名：held_quality_for_team_gate_shadow_service.py
文件职责：
- 生成 H3 Step 3 的 Team Gate held 聚合 shadow 读板；
- 只聚合 trader 级 held 稳定度、冲突率、同向率、样本覆盖度；
- 不输出单票 held 建议，不改变 Team Gate 正式权重、订单、仓位或 RL 标签。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import NotRequired, TypedDict

from share.contracts.model_version_contracts import get_held_action_rl_feedback_policy_contract

SCHEMA_VERSION = "held_quality_for_team_gate_shadow_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
_RUNTIME_TMP_DIR = "tmp"
TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")


class HeldQualityTraderRow(TypedDict):
    trader_type: str
    held_action_count: int
    supervised_action_count: int
    same_direction_count: int
    conflict_count: int
    formal_candidate_allowed_count: int
    rule_fallback_count: int
    same_direction_rate: float | None
    conflict_rate: float | None
    supervised_action_rate: float | None
    formal_candidate_allowed_rate: float | None
    sample_count: int
    sample_coverage_rate: float | None
    h3_candidate: bool
    h3_primary_block_reason: str
    stability_bucket: str
    team_gate_shadow_usable: bool


class HeldQualityTraderSummaryRow(TypedDict):
    held_action_count: int
    same_direction_count: int
    conflict_count: int
    same_direction_rate: object
    conflict_rate: object
    sample_count: int
    sample_coverage_rate: object
    stability_bucket: str
    team_gate_shadow_usable: bool


class HeldQualitySummaryBlock(TypedDict):
    headline: str
    usable_trader_count: int
    blocked_trader_count: int
    usable_traders: list[str]
    blocked_traders: list[str]
    same_direction_rate: float | None
    conflict_rate: float | None


class HeldQualityTotals(TypedDict):
    held_action_count: int
    same_direction_count: int
    conflict_count: int
    sample_count: int


class HeldQualityEvidenceRefs(TypedDict):
    held_action_formal_candidate_evidence: str
    held_action_h3_independent_override_readiness: str


class HeldQualityConsumerBoundaries(TypedDict):
    allowed: list[str]
    forbidden: list[str]


class HeldQualityArtifacts(TypedDict):
    last_path: str
    history_dir: str


class HeldQualityShadowPayload(TypedDict):
    schema_version: str
    generated_at: str
    status: str
    producer_task_type: str
    current_stage: str
    apply_path: str
    rl_feedback_policy: str
    default_rl_feedback_allowed: bool
    formal_rl_feedback_allowed: bool
    allowed_rl_research_mode: str
    forbidden_rl_feedback_surfaces: list[str]
    team_gate_shadow_allowed: bool
    team_gate_formal_weight_allowed: bool
    behavior_changed: bool
    formal_holding_decision_override: bool
    team_gate_policy_unchanged: bool
    summary: HeldQualitySummaryBlock
    metric_semantics: dict[str, object]
    global_blockers: list[str]
    totals: HeldQualityTotals
    by_trader: dict[str, HeldQualityTraderRow]
    allowed_aggregation_scope: list[str]
    forbidden_scope: list[str]
    evidence_refs: HeldQualityEvidenceRefs
    consumer_boundaries: HeldQualityConsumerBoundaries
    artifacts: NotRequired[HeldQualityArtifacts]


class HeldQualityShadowCompactSummary(TypedDict):
    status: str
    current_stage: str
    apply_path: str
    rl_feedback_policy: str
    default_rl_feedback_allowed: bool
    team_gate_shadow_allowed: bool
    team_gate_formal_weight_allowed: bool
    behavior_changed: bool
    formal_holding_decision_override: bool
    metric_semantics: dict[str, object]
    headline: str
    usable_trader_count: int
    blocked_trader_count: int
    global_blockers: list[str]
    by_trader: dict[str, HeldQualityTraderSummaryRow]
    artifacts: dict[str, object]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _rate(numerator: int, denominator: int) -> float | None:
    if int(denominator) <= 0:
        return None
    return round(float(numerator) / float(denominator), 6)


def _coerce_int(value: object) -> int:
    try:
        if value is None or (isinstance(value, str) and value == ""):
            return 0
        if not isinstance(value, (str, bytes, int, float)):
            return 0
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _stability_bucket(*, held_action_count: int, same_direction_rate: float | None, conflict_rate: float | None) -> str:
    if held_action_count <= 0:
        return "no_held_actions"
    if same_direction_rate is None or conflict_rate is None:
        return "insufficient_rate"
    if same_direction_rate >= 0.5 and conflict_rate <= 0.5:
        return "stable_enough_for_shadow_watch"
    if same_direction_rate > 0.0:
        return "mixed_needs_more_evidence"
    return "conflict_or_no_same_direction"


def _build_trader_quality(
    *,
    trader: str,
    formal_row: Mapping[str, object],
    h3_row: Mapping[str, object],
    max_sample_count: int,
) -> HeldQualityTraderRow:
    held_action_count = _coerce_int(formal_row.get("held_action_count"))
    supervised_action_count = _coerce_int(formal_row.get("supervised_action_count"))
    same_direction_count = _coerce_int(formal_row.get("same_direction_count"))
    formal_candidate_allowed_count = _coerce_int(formal_row.get("formal_candidate_allowed_count"))
    rule_fallback_count = _coerce_int(formal_row.get("rule_fallback_count"))
    conflict_count = max(0, held_action_count - same_direction_count)
    sample_count = _coerce_int(h3_row.get("sample_count"))
    same_direction_rate = _rate(same_direction_count, held_action_count)
    conflict_rate = _rate(conflict_count, held_action_count)
    supervised_action_rate = _rate(supervised_action_count, held_action_count)
    formal_candidate_allowed_rate = _rate(formal_candidate_allowed_count, held_action_count)
    sample_coverage_rate = _rate(sample_count, max_sample_count) if max_sample_count > 0 else None
    stability_bucket = _stability_bucket(
        held_action_count=held_action_count,
        same_direction_rate=same_direction_rate,
        conflict_rate=conflict_rate,
    )
    return {
        "trader_type": trader,
        "held_action_count": held_action_count,
        "supervised_action_count": supervised_action_count,
        "same_direction_count": same_direction_count,
        "conflict_count": conflict_count,
        "formal_candidate_allowed_count": formal_candidate_allowed_count,
        "rule_fallback_count": rule_fallback_count,
        "same_direction_rate": same_direction_rate,
        "conflict_rate": conflict_rate,
        "supervised_action_rate": supervised_action_rate,
        "formal_candidate_allowed_rate": formal_candidate_allowed_rate,
        "sample_count": sample_count,
        "sample_coverage_rate": sample_coverage_rate,
        "h3_candidate": bool(h3_row.get("h3_candidate")),
        "h3_primary_block_reason": str(h3_row.get("primary_block_reason") or ""),
        "stability_bucket": stability_bucket,
        "team_gate_shadow_usable": bool(held_action_count > 0 and same_direction_count > 0),
    }


def build_held_quality_for_team_gate_shadow_summary(
    raw: Mapping[str, object] | None,
) -> HeldQualityShadowCompactSummary:
    payload = raw if isinstance(raw, dict) else {}
    summary = _as_dict(payload.get("summary"))
    by_trader_raw = _as_dict(payload.get("by_trader"))
    by_trader: dict[str, HeldQualityTraderSummaryRow] = {}
    for trader in TRADERS:
        item = _as_dict(by_trader_raw.get(trader))
        by_trader[trader] = {
            "held_action_count": _coerce_int(item.get("held_action_count")),
            "same_direction_count": _coerce_int(item.get("same_direction_count")),
            "conflict_count": _coerce_int(item.get("conflict_count")),
            "same_direction_rate": item.get("same_direction_rate"),
            "conflict_rate": item.get("conflict_rate"),
            "sample_count": _coerce_int(item.get("sample_count")),
            "sample_coverage_rate": item.get("sample_coverage_rate"),
            "stability_bucket": str(item.get("stability_bucket") or "missing"),
            "team_gate_shadow_usable": bool(item.get("team_gate_shadow_usable")),
        }
    return {
        "status": str(payload.get("status") or "missing"),
        "current_stage": str(payload.get("current_stage") or ""),
        "apply_path": str(payload.get("apply_path") or ""),
        "rl_feedback_policy": str(payload.get("rl_feedback_policy") or ""),
        "default_rl_feedback_allowed": bool(payload.get("default_rl_feedback_allowed")),
        "team_gate_shadow_allowed": bool(payload.get("team_gate_shadow_allowed")),
        "team_gate_formal_weight_allowed": bool(payload.get("team_gate_formal_weight_allowed")),
        "behavior_changed": bool(payload.get("behavior_changed")),
        "formal_holding_decision_override": bool(payload.get("formal_holding_decision_override")),
        "metric_semantics": dict(_as_dict(payload.get("metric_semantics"))),
        "headline": str(summary.get("headline") or ""),
        "usable_trader_count": _coerce_int(summary.get("usable_trader_count")),
        "blocked_trader_count": _coerce_int(summary.get("blocked_trader_count")),
        "global_blockers": [str(item) for item in list(payload.get("global_blockers") or []) if str(item)],
        "by_trader": by_trader,
        "artifacts": dict(payload.get("artifacts") or {}) if isinstance(payload.get("artifacts"), dict) else {},
    }


def generate_held_quality_for_team_gate_shadow(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> HeldQualityShadowPayload:
    generated_at = _utc_now_iso()
    formal_evidence = _try_read_json(input_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json") or {}
    h3_readiness = _try_read_json(input_root / _RUNTIME_TMP_DIR / "held_action_h3_independent_override_readiness_last.json") or {}
    formal_by_trader = _as_dict(formal_evidence.get("by_trader"))
    h3_by_trader = _as_dict(h3_readiness.get("by_trader"))
    sample_counts = [
        _coerce_int(_as_dict(h3_by_trader.get(trader)).get("sample_count"))
        for trader in TRADERS
        if isinstance(h3_by_trader.get(trader), dict)
    ]
    max_sample_count = max(sample_counts) if sample_counts else 0
    by_trader: dict[str, HeldQualityTraderRow] = {
        trader: _build_trader_quality(
            trader=trader,
            formal_row=_as_dict(formal_by_trader.get(trader)),
            h3_row=_as_dict(h3_by_trader.get(trader)),
            max_sample_count=max_sample_count,
        )
        for trader in TRADERS
    }
    usable_traders = [
        trader for trader, row in by_trader.items() if bool(row.get("team_gate_shadow_usable"))
    ]
    blocked_traders = [trader for trader in TRADERS if trader not in usable_traders]
    totals: HeldQualityTotals = {
        "held_action_count": sum(row["held_action_count"] for row in by_trader.values()),
        "same_direction_count": sum(row["same_direction_count"] for row in by_trader.values()),
        "conflict_count": sum(row["conflict_count"] for row in by_trader.values()),
        "sample_count": sum(row["sample_count"] for row in by_trader.values()),
    }
    global_blockers: list[str] = []
    if not formal_evidence:
        global_blockers.append("held_action_formal_candidate_evidence_missing")
    if not h3_readiness:
        global_blockers.append("held_action_h3_readiness_missing")
    if blocked_traders:
        global_blockers.append("not_all_traders_have_usable_held_quality_shadow")
    global_blockers.append("team_gate_formal_weight_change_forbidden")
    rl_feedback_contract = get_held_action_rl_feedback_policy_contract()
    forbidden_surfaces = rl_feedback_contract.get("forbidden_surfaces")
    forbidden_rl_feedback_surfaces = (
        [str(item) for item in forbidden_surfaces if str(item)]
        if isinstance(forbidden_surfaces, list)
        else []
    )
    payload: HeldQualityShadowPayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "status": "shadow_ready" if usable_traders else "shadow_insufficient_data",
        "producer_task_type": "held_quality_for_team_gate_shadow_refresh",
        "current_stage": "h3_team_gate_held_shadow",
        "apply_path": "capital_behavior_change",
        "rl_feedback_policy": str(rl_feedback_contract.get("policy_id") or ""),
        "default_rl_feedback_allowed": bool(rl_feedback_contract.get("default_rl_feedback_allowed")),
        "formal_rl_feedback_allowed": bool(rl_feedback_contract.get("formal_rl_feedback_allowed")),
        "allowed_rl_research_mode": str(rl_feedback_contract.get("allowed_research_mode") or ""),
        "forbidden_rl_feedback_surfaces": forbidden_rl_feedback_surfaces,
        "team_gate_shadow_allowed": True,
        "team_gate_formal_weight_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "team_gate_policy_unchanged": True,
        "summary": {
            "headline": (
                "Team Gate held 聚合 shadow 已生成："
                f"usable={len(usable_traders)}/4，blocked={len(blocked_traders)}/4；"
                "只读聚合，不改变正式权重。"
            ),
            "usable_trader_count": int(len(usable_traders)),
            "blocked_trader_count": int(len(blocked_traders)),
            "usable_traders": usable_traders,
            "blocked_traders": blocked_traders,
            "same_direction_rate": _rate(totals["same_direction_count"], totals["held_action_count"]),
            "conflict_rate": _rate(totals["conflict_count"], totals["held_action_count"]),
        },
        "metric_semantics": dict(_as_dict(rl_feedback_contract.get("metric_semantics"))),
        "global_blockers": global_blockers,
        "totals": totals,
        "by_trader": by_trader,
        "allowed_aggregation_scope": [
            "trader_level_held_stability",
            "trader_level_conflict_rate",
            "trader_level_same_direction_rate",
            "trader_level_sample_coverage",
        ],
        "forbidden_scope": [
            "single_symbol_held_override",
            "team_gate_formal_weight",
            "order_generation",
            "target_position",
            "rl_training_label",
            "rl_reward",
            "rl_observation",
            "rl_serving",
        ],
        "evidence_refs": {
            "held_action_formal_candidate_evidence": (
                (input_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix()
                if formal_evidence
                else ""
            ),
            "held_action_h3_independent_override_readiness": (
                (input_root / _RUNTIME_TMP_DIR / "held_action_h3_independent_override_readiness_last.json").as_posix()
                if h3_readiness
                else ""
            ),
        },
        "consumer_boundaries": {
            "allowed": ["formal_evidence_summary", "trading_plan_brief", "review_case_pack", "cloud_review", "manual diagnosis"],
            "forbidden": ["Team Gate formal weight", "formal holding decision", "order generation", "RL training label"],
        },
    }
    if write:
        last_path = output_root / _RUNTIME_TMP_DIR / "held_quality_for_team_gate_shadow_last.json"
        history_dir = output_root / _RUNTIME_TMP_DIR / "held_quality_for_team_gate_shadow_history"
        history_name = f"{generated_at.replace(':', '').replace('+', '_')}_held_quality_for_team_gate_shadow.json"
        payload["artifacts"] = {
            "last_path": last_path.as_posix(),
            "history_dir": history_dir.as_posix(),
        }
        _safe_write_json(last_path, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "SCHEMA_VERSION",
    "build_held_quality_for_team_gate_shadow_summary",
    "generate_held_quality_for_team_gate_shadow",
]
