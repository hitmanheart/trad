"""
文件路径：zservices/preflight/rl_attribution_service.py
文件名：rl_attribution_service.py
文件职责：
- 基于正式赚钱证据摘要、ICIR 与市场环境切片，生成最小 `RL attribution` 只读归因快照；
- 回答"当前更像上游选股弱、执行弱、风控/治理弱，还是市场环境失配"；
- 只写摘要与指针，不重算正式收益、回撤、胜率、换手等核心指标。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import NotRequired, TypedDict

from zservices.preflight.formal_evidence_summary_core_compacts import _build_offline_eval_compact
from zservices.preflight.formal_evidence_summary_service import build_formal_evidence_summary

SCHEMA_VERSION = "rl_attribution_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
_TRADERS = ("stable", "trend", "opportunistic", "explorer")


class SelectionQualitySummary(TypedDict):
    status: str
    headline: str
    selected_horizon: NotRequired[str]
    ic_ir: NotRequired[object]
    rank_ic_mean: NotRequired[object]
    source: NotRequired[str]


class ExecutionQualitySummary(TypedDict):
    status: str
    headline: str
    reason: NotRequired[str]
    rejected_ratio: NotRequired[object]
    evidence_source: NotRequired[str]
    window_end: NotRequired[str]


class RiskControlSummary(TypedDict):
    status: str
    headline: str
    cand_minus_eq_ret: object
    recommendation_decision: str


class RegimeSliceSide(TypedDict):
    slice_kind: str
    slice_value: str
    ic_ir: float
    rank_ic_mean: float | None


class RegimeSliceSummary(TypedDict):
    status: str
    headline: str
    best_slice: NotRequired[RegimeSliceSide]
    worst_slice: NotRequired[RegimeSliceSide]


class RlAttributionTraderRow(TypedDict):
    trader_type: str
    selection_quality_summary: SelectionQualitySummary
    execution_quality_summary: ExecutionQualitySummary
    risk_control_summary: RiskControlSummary
    regime_slice_summary: RegimeSliceSummary
    root_cause_code: str
    current_claim_boundary: str
    recommended_next_focus: str


class RootCausePriorityRow(TypedDict):
    code: str
    weight: float
    summary: str
    evidence_refs: list[str]


class RlAttributionGlobalSummary(TypedDict):
    headline: str
    claim_boundary: str
    next_focus: str


class RlAttributionRegimeSliceSummary(TypedDict):
    status: str
    summary: str


class RlAttributionUpstreamReferences(TypedDict):
    formal_evaluation: list[str]
    training_explainer: list[str]
    cognitive_review: list[str]


class EvidenceChannelSummary(TypedDict):
    target_source: str
    status: str
    facts_only: bool
    reason: NotRequired[str]
    runtime_path: NotRequired[str]
    replay_last_path: NotRequired[str]
    offline_eval_report_path: NotRequired[str]
    window_end: NotRequired[str]
    alignment_mode: NotRequired[str]
    can_be_used_for_replace_decision: NotRequired[bool]
    rolling_execution_day_count: NotRequired[int]


class RlAttributionPayload(TypedDict):
    schema_version: str
    generated_at: str
    status: str
    read_only: bool
    input_root: str
    output_root: str
    as_of_date: str
    window_end: str
    missing_inputs: list[str]
    global_summary: RlAttributionGlobalSummary
    root_cause_priority: list[RootCausePriorityRow]
    regime_slice_summary: RlAttributionRegimeSliceSummary
    formal_evidence_summary: Mapping[str, object]
    research_evidence_summary: Mapping[str, object]
    evidence_channels: dict[str, EvidenceChannelSummary]
    by_trader: dict[str, RlAttributionTraderRow]
    upstream_references: RlAttributionUpstreamReferences
    evidence_paths: dict[str, str | None]
    note: str


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _latest_evidence_date(*values: object) -> str:
    """Choose the newest valid evidence date instead of a stale review label."""

    dates = sorted(
        {
            str(value).strip()
            for value in values
            if isinstance(value, str)
            and len(value.strip()) == 10
            and value.strip()[4] == "-"
            and value.strip()[7] == "-"
        }
    )
    return dates[-1] if dates else ""


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    float_method = getattr(value, "__float__", None)
    if callable(float_method):
        try:
            float_value = float_method()
        except (TypeError, ValueError, OverflowError):
            return default
        if isinstance(float_value, float):
            return float_value
    index_method = getattr(value, "__index__", None)
    if callable(index_method):
        try:
            index_value = index_method()
        except (TypeError, ValueError, OverflowError):
            return default
        if isinstance(index_value, int):
            return float(index_value)
    return default


def _normalize_score_status(value: object) -> str:
    if not _is_number(value):
        return "missing"
    number = _as_float(value)
    if number >= 0.20:
        return "supportive"
    if number <= -0.20:
        return "weak"
    return "mixed"


def _root_cause_code(
    *,
    selection_status: str,
    execution_status: str,
    risk_status: str,
    regime_status: str,
) -> str:
    if selection_status == "weak":
        return "selection_quality_weak"
    if execution_status in {"fail", "warn"}:
        return "execution_constraint_drag"
    if risk_status in {"fail", "warn"}:
        return "governance_or_risk_drag"
    if regime_status == "mixed":
        return "market_regime_mismatch"
    return "evidence_still_incomplete"


def _build_selection_quality_summary(
    stock_selection_quality: Mapping[str, object] | None,
    trader_type: str,
) -> SelectionQualitySummary:
    by_trader = _as_dict(_as_dict(stock_selection_quality).get("by_trader"))
    payload = by_trader.get(trader_type)
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "headline": "缺少 ICIR / 选股质量快照，当前不能判断上游排序是否仍有信息含量。",
        }
    horizons = _as_dict(payload.get("rank_ic_by_horizon"))
    selected_key = next((item for item in ("20d", "10d", "5d") if item in horizons), "")
    selected = horizons.get(selected_key) if selected_key else {}
    ic_ir = selected.get("ic_ir") if isinstance(selected, dict) else None
    rank_ic_mean = selected.get("rank_ic_mean") if isinstance(selected, dict) else None
    status = _normalize_score_status(ic_ir)
    headline = (
        f"{selected_key} ICIR={_as_float(ic_ir):.3f}，rank_ic={_as_float(rank_ic_mean):.3f}"
        if _is_number(ic_ir) and _is_number(rank_ic_mean)
        else str(payload.get("ic_decay_summary") or "缺少稳定 horizon 摘要")
    )
    return {
        "status": status,
        "selected_horizon": selected_key,
        "ic_ir": ic_ir if _is_number(ic_ir) else None,
        "rank_ic_mean": rank_ic_mean if _is_number(rank_ic_mean) else None,
        "headline": headline,
        "source": str(stock_selection_quality.get("source") or "") if isinstance(stock_selection_quality, dict) else "",
    }


def _build_execution_quality_summary(
    formal_evidence_summary: Mapping[str, object],
    trader_type: str,
) -> ExecutionQualitySummary:
    promotion = _as_dict(formal_evidence_summary.get("promotion_evidence"))
    execution = _as_dict(promotion.get("execution_sanity"))
    by_trader = _as_dict(execution.get("by_trader"))
    row = _as_dict(by_trader.get(trader_type))
    if not row:
        return {
            "status": "missing",
            "headline": "缺少 execution_sanity 按 trader 证据，当前不能确认执行层是否拖累收益。",
        }
    rejected_ratio = row.get("rejected_ratio")
    headline = str(row.get("reason") or row.get("status") or "")
    if _is_number(rejected_ratio):
        headline = f"{headline}，rejected_ratio={_as_float(rejected_ratio):.3f}"
    return {
        "status": str(row.get("status") or "missing"),
        "reason": str(row.get("reason") or ""),
        "rejected_ratio": rejected_ratio if _is_number(rejected_ratio) else None,
        "headline": headline,
        "evidence_source": "formal_current_promotion_evidence",
    }


def _build_research_execution_quality_summary(
    *,
    channel: EvidenceChannelSummary,
    trader_type: str,
    horizon: int = 25,
) -> ExecutionQualitySummary:
    """Read execution facts from the explicit research replay only.

    This is a diagnostic fallback for an unavailable formal-current channel;
    it cannot authorize promotion, capital changes, or formal replacement.
    """

    path_text = channel.get("offline_eval_report_path")
    if not isinstance(path_text, str) or not path_text:
        return {
            "status": "insufficient_data",
            "headline": "缺少 research-only offline_eval 路径。",
            "reason": "research_offline_eval_path_missing",
            "evidence_source": "research_policy_raw_seat_local",
        }
    payload = _try_read_json(Path(path_text))
    results = _as_dict(_as_dict(payload).get("results"))
    row = _as_dict(results.get(f"{trader_type}__{int(horizon)}"))
    candidate = _as_dict(row.get("candidate"))
    execution = _as_dict(candidate.get("execution_diagnostics"))
    if not execution:
        return {
            "status": "insufficient_data",
            "headline": "research-only replay 缺少 candidate.execution_diagnostics。",
            "reason": "research_execution_diagnostics_missing",
            "evidence_source": "research_policy_raw_seat_local",
            "window_end": str(_as_dict(payload).get("window_end") or ""),
        }
    orders = _as_dict(execution.get("orders"))
    total = orders.get("total")
    rejected = orders.get("rejected")
    cash_partial = orders.get("cash_constrained_partial_fill")
    total_value = _as_float(total) if _is_number(total) else None
    rejected_value = _as_float(rejected) if _is_number(rejected) else None
    cash_partial_value = _as_float(cash_partial) if _is_number(cash_partial) else None
    if total_value is None:
        return {
            "status": "insufficient_data",
            "headline": "research-only replay 缺少 orders.total，不能判断执行质量。",
            "reason": "research_orders_total_missing",
            "evidence_source": "research_policy_raw_seat_local",
            "window_end": str(_as_dict(payload).get("window_end") or row.get("window_end") or ""),
        }
    rejected_ratio: float | None = None
    if total_value is not None and total_value > 0 and rejected_value is not None:
        rejected_ratio = rejected_value / total_value
    headline = (
        f"research-only orders={int(total_value) if total_value is not None else 'unknown'}, "
        f"rejected={int(rejected_value) if rejected_value is not None else 'unknown'}, "
        "cash_partial="
        f"{int(cash_partial_value) if cash_partial_value is not None else 'unknown'}"
    )
    return {
        "status": "facts_only",
        "reason": "research_execution_facts_available",
        "headline": headline,
        "rejected_ratio": rejected_ratio,
        "evidence_source": "research_policy_raw_seat_local",
        "window_end": str(_as_dict(payload).get("window_end") or row.get("window_end") or ""),
    }


def _build_risk_control_summary(
    formal_evidence_summary: Mapping[str, object],
    trader_type: str,
    *,
    formal_channel_status: str = "ok",
) -> RiskControlSummary:
    if formal_channel_status != "ok":
        return {
            "status": "unavailable",
            "headline": (
                "formal-current 证据通道当前不可用，不能把旧治理 blocker "
                "解释成该 trader 的 RL 根因。"
            ),
            "cand_minus_eq_ret": None,
            "recommendation_decision": "",
        }
    promotion = _as_dict(formal_evidence_summary.get("promotion_evidence"))
    recommendation = _as_dict(promotion.get("recommendation"))
    blockers = [str(item) for item in _as_list(recommendation.get("blockers")) if str(item or "").strip()]
    row = next(
        (
            item
            for item in _as_list(promotion.get("by_trader"))
            if isinstance(item, dict) and str(item.get("trader_type") or "") == trader_type
        ),
        {},
    )
    cand_minus_eq_ret = row.get("cand_minus_eq_ret") if isinstance(row, dict) else None
    if blockers:
        status = "fail"
        headline = f"当前治理 blocker={','.join(blockers[:3])}"
    elif _is_number(cand_minus_eq_ret) and _as_float(cand_minus_eq_ret) < 0:
        status = "warn"
        headline = f"当前 candidate_vs_equal_weight 为负，delta={_as_float(cand_minus_eq_ret):.4f}"
    else:
        status = "mixed"
        headline = "当前未见明确风险治理 blocker，但正式赚钱证明仍不足。"
    return {
        "status": status,
        "headline": headline,
        "cand_minus_eq_ret": cand_minus_eq_ret if _is_number(cand_minus_eq_ret) else None,
        "recommendation_decision": str(recommendation.get("decision") or ""),
    }


def _build_regime_slice_summary(
    regime_slice: Mapping[str, object] | None,
    trader_type: str,
) -> RegimeSliceSummary:
    rows = [
        row
        for row in _as_list(_as_dict(regime_slice).get("slice_rows"))
        if isinstance(row, dict) and str(row.get("trader_type") or "") == trader_type
    ]
    if not rows:
        return {
            "status": "missing",
            "headline": "缺少按市场环境切片证据，当前不能确认该 trader 是否只在特定盘面有效。",
        }
    preferred = [row for row in rows if str(row.get("horizon") or "") == "20d"] or [row for row in rows if str(row.get("horizon") or "") == "10d"] or rows
    valid = [row for row in preferred if _is_number(row.get("ic_ir"))]
    if not valid:
        return {
            "status": "mixed",
            "headline": "已有 regime 切片，但缺少可读 ICIR 摘要。",
        }
    best = max(valid, key=lambda item: _as_float(item.get("ic_ir")))
    worst = min(valid, key=lambda item: _as_float(item.get("ic_ir")))
    spread = _as_float(best.get("ic_ir")) - _as_float(worst.get("ic_ir"))
    status = "mixed" if spread >= 0.25 else "stable"
    headline = (
        f"best={best.get('slice_kind')}:{best.get('slice_value')} "
        f"ic_ir={_as_float(best.get('ic_ir')):.3f} | "
        f"worst={worst.get('slice_kind')}:{worst.get('slice_value')} "
        f"ic_ir={_as_float(worst.get('ic_ir')):.3f}"
    )
    return {
        "status": status,
        "headline": headline,
        "best_slice": {
            "slice_kind": str(best.get("slice_kind") or ""),
            "slice_value": str(best.get("slice_value") or ""),
            "ic_ir": _as_float(best.get("ic_ir")),
            "rank_ic_mean": _as_float(best.get("rank_ic_mean")) if _is_number(best.get("rank_ic_mean")) else None,
        },
        "worst_slice": {
            "slice_kind": str(worst.get("slice_kind") or ""),
            "slice_value": str(worst.get("slice_value") or ""),
            "ic_ir": _as_float(worst.get("ic_ir")),
            "rank_ic_mean": _as_float(worst.get("rank_ic_mean")) if _is_number(worst.get("rank_ic_mean")) else None,
        },
    }


def _build_claim_boundary(
    *,
    root_cause_code: str,
    formal_evidence_summary: Mapping[str, object],
    formal_channel_status: str,
) -> str:
    promotion = _as_dict(formal_evidence_summary.get("promotion_evidence"))
    recommendation = _as_dict(promotion.get("recommendation"))
    decision = str(recommendation.get("decision") or "")
    if root_cause_code == "selection_quality_weak":
        return "当前不能宣称 RL 已证明更赚钱；更像上游候选排序本身就在减弱。"
    if root_cause_code == "execution_constraint_drag":
        return "当前不能宣称 RL 无效；更像执行/资金约束把潜在优势漏掉了。"
    if root_cause_code == "governance_or_risk_drag":
        return "当前不能宣称 RL 已稳定可放行；治理或风险门禁仍在压制正式赚钱证明。"
    if formal_channel_status == "ok" and decision:
        return f"当前正式建议仍为 {decision}，只能把本摘要当作下一步排查顺序，不是自动放行结论。"
    return "当前正式赚钱证据仍不足，本摘要只用于帮助决定下一步先看哪里。"


def _build_next_focus(*, root_cause_code: str, trader_type: str) -> str:
    if root_cause_code == "selection_quality_weak":
        return f"先回看 `{trader_type}` 的 ICIR / 因子治理，确认上游候选排序是否还有真实信息含量。"
    if root_cause_code == "execution_constraint_drag":
        return f"先回看 `{trader_type}` 的 execution_sanity 与资金约束，确认执行层是否把优势漏掉。"
    if root_cause_code == "governance_or_risk_drag":
        return f"先回看 `{trader_type}` 的 promotion blocker 与风险治理门禁，确认是不是治理层先卡住。"
    if root_cause_code == "market_regime_mismatch":
        return f"先回看 `{trader_type}` 的 regime 切片，确认是否只在特定盘面有效。"
    return f"继续补 `{trader_type}` 的真实窗口与正式赚钱证据，再决定是否继续投入训练预算。"


def _build_root_cause_priority(by_trader: Mapping[str, RlAttributionTraderRow]) -> list[RootCausePriorityRow]:
    weights = {
        "selection_quality_weak": 0.0,
        "execution_constraint_drag": 0.0,
        "governance_or_risk_drag": 0.0,
        "market_regime_mismatch": 0.0,
        "evidence_still_incomplete": 0.0,
    }
    refs: dict[str, list[str]] = {key: [] for key in weights}
    for trader_type, row in by_trader.items():
        if not isinstance(row, dict):
            continue
        code = str(row.get("root_cause_code") or "evidence_still_incomplete")
        if code not in weights:
            continue
        weights[code] += 1.0
        refs[code].append(f"by_trader.{trader_type}")
    total = sum(weights.values()) or 1.0
    summaries = {
        "selection_quality_weak": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
        "execution_constraint_drag": "更多 trader 更像执行或现金约束在拖累正式收益。",
        "governance_or_risk_drag": "更多 trader 当前被治理/风险门禁卡住，暂不能外推成正式优势。",
        "market_regime_mismatch": "更多迹象指向市场环境切换后有效性不稳定。",
        "evidence_still_incomplete": "当前仍有不少关键证据缺口，先补事实再下结论。",
    }
    ordered = sorted(weights.items(), key=lambda item: item[1], reverse=True)
    out: list[RootCausePriorityRow] = []
    for code, weight in ordered:
        if weight <= 0:
            continue
        out.append(
            {
                "code": code,
                "weight": round(float(weight) / float(total), 6),
                "summary": summaries[code],
                "evidence_refs": refs.get(code) or [],
            }
        )
    if out:
        rounded_total = sum(float(item["weight"]) for item in out)
        diff = round(1.0 - rounded_total, 6)
        if diff and out:
            out[0]["weight"] = round(float(out[0]["weight"]) + diff, 6)
    return out or [
        {
            "code": "evidence_still_incomplete",
            "weight": 1.0,
            "summary": summaries["evidence_still_incomplete"],
            "evidence_refs": [],
        }
    ]


def _resolve_evidence_channel(
    *,
    input_root: Path,
    target_source: str,
) -> EvidenceChannelSummary:
    """Record channel-specific resolver facts without mixing RAW and formal semantics."""
    summary: EvidenceChannelSummary = {
        "target_source": target_source,
        "status": "unavailable",
        "facts_only": True,
    }
    if input_root != DEFAULT_INPUT_ROOT:
        summary["reason"] = "custom_input_root_resolution_skipped"
        return summary
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        resolved = resolve_current_research_fair25d_evidence(
            as_of_date="9999-12-31",
            trader_types=list(_TRADERS),
            evaluation_target_source=target_source,
            horizon=25,
            primary_reason="rl_attribution",
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
        summary["reason"] = f"resolver_error:{type(exc).__name__}"
        return summary
    summary["status"] = str(resolved.get("status") or "missing")
    for key in (
        "reason",
        "runtime_path",
        "replay_last_path",
        "offline_eval_report_path",
        "window_end",
        "alignment_mode",
    ):
        value = resolved.get(key)
        if isinstance(value, str) and value:
            summary[key] = value
    can_replace = resolved.get("can_be_used_for_replace_decision")
    if isinstance(can_replace, bool):
        summary["can_be_used_for_replace_decision"] = can_replace
    rolling_days = resolved.get("rolling_execution_day_count")
    if isinstance(rolling_days, int) and not isinstance(rolling_days, bool):
        summary["rolling_execution_day_count"] = rolling_days
    return summary


def _read_research_offline_eval(channel: EvidenceChannelSummary) -> Mapping[str, object] | None:
    """读取已解析 research channel 的 offline-eval，不把它冒充 formal-current。"""

    path_text = channel.get("offline_eval_report_path")
    if not isinstance(path_text, str) or not path_text:
        return None
    compact = _build_offline_eval_compact(_try_read_json(Path(path_text)))
    return compact if isinstance(compact, dict) else None


def generate_rl_attribution(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> RlAttributionPayload:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "rl_attribution_last.json"
    out_hist_dir = output_root_path / "rl_attribution_history"

    formal_evidence_summary, formal_input_sources = build_formal_evidence_summary(input_root=input_root_path)
    stock_selection_quality = _try_read_json(input_root_path / "stock_selection_quality_last.json")
    regime_slice = _try_read_json(input_root_path / "stock_selection_quality_regime_slice_last.json")
    review_case_pack = _try_read_json(input_root_path / "review" / "review_case_pack_last.json")
    evidence_channels = {
        "formal_current": _resolve_evidence_channel(
            input_root=input_root_path,
            target_source="formal_current",
        ),
        "policy_raw_seat_local": _resolve_evidence_channel(
            input_root=input_root_path,
            target_source="policy_raw_seat_local",
        ),
    }
    research_offline_eval = _read_research_offline_eval(evidence_channels["policy_raw_seat_local"])
    research_evidence_summary: dict[str, object] = {
        "facts_only": True,
        "source_channel": "policy_raw_seat_local",
        "status": "ok" if research_offline_eval is not None else "unavailable",
        "offline_eval": research_offline_eval,
        "claim_boundary": "研究 fair25d 只用于 RL 归因与训练假设，不构成 formal-current 晋级或替换证据。",
    }

    missing_inputs = [
        key
        for key, exists in (
            (
                "offline_eval",
                isinstance(formal_evidence_summary.get("offline_eval"), dict)
                or research_offline_eval is not None,
            ),
            ("promotion_evidence", isinstance(formal_evidence_summary.get("promotion_evidence"), dict)),
            ("stock_selection_quality", isinstance(stock_selection_quality, dict)),
        )
        if not exists
    ]

    review_case_meta = _as_dict(_as_dict(review_case_pack).get("case_meta"))
    stock_selection_quality_payload = _as_dict(stock_selection_quality)
    regime_slice_payload = _as_dict(regime_slice)
    offline_eval = _as_dict(formal_evidence_summary.get("offline_eval"))
    as_of_date = _latest_evidence_date(
        review_case_meta.get("as_of_date"),
        stock_selection_quality_payload.get("as_of_date"),
        regime_slice_payload.get("as_of_date"),
        _as_dict(research_offline_eval).get("window_end"),
        offline_eval.get("window_end"),
    )
    window_end = str(
        offline_eval.get("window_end")
        or _as_dict(research_offline_eval).get("window_end")
        or as_of_date
        or ""
    )

    by_trader: dict[str, RlAttributionTraderRow] = {}
    for trader_type in _TRADERS:
        selection_quality_summary = _build_selection_quality_summary(stock_selection_quality, trader_type)
        execution_quality_summary = _build_execution_quality_summary(formal_evidence_summary, trader_type)
        if (
            str(evidence_channels["formal_current"].get("status") or "") != "ok"
            and execution_quality_summary.get("status") in {"missing", "insufficient_data"}
        ):
            execution_quality_summary = _build_research_execution_quality_summary(
                channel=evidence_channels["policy_raw_seat_local"],
                trader_type=trader_type,
            )
        risk_control_summary = _build_risk_control_summary(
            formal_evidence_summary,
            trader_type,
            formal_channel_status=str(
                evidence_channels["formal_current"].get("status") or "unavailable"
            ),
        )
        regime_slice_summary = _build_regime_slice_summary(regime_slice, trader_type)
        root_cause_code = _root_cause_code(
            selection_status=str(selection_quality_summary.get("status") or ""),
            execution_status=str(execution_quality_summary.get("status") or ""),
            risk_status=str(risk_control_summary.get("status") or ""),
            regime_status=str(regime_slice_summary.get("status") or ""),
        )
        by_trader[trader_type] = {
            "trader_type": trader_type,
            "selection_quality_summary": selection_quality_summary,
            "execution_quality_summary": execution_quality_summary,
            "risk_control_summary": risk_control_summary,
            "regime_slice_summary": regime_slice_summary,
            "root_cause_code": root_cause_code,
            "current_claim_boundary": _build_claim_boundary(
                root_cause_code=root_cause_code,
                formal_evidence_summary=formal_evidence_summary,
                formal_channel_status=str(
                    evidence_channels["formal_current"].get("status") or "unavailable"
                ),
            ),
            "recommended_next_focus": _build_next_focus(
                root_cause_code=root_cause_code,
                trader_type=trader_type,
            ),
        }

    root_cause_priority = _build_root_cause_priority(by_trader)
    top_cause = root_cause_priority[0]
    payload: RlAttributionPayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_inputs else "partial_missing_inputs",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "output_root": output_root_path.as_posix(),
        "as_of_date": as_of_date,
        "window_end": window_end,
        "missing_inputs": missing_inputs,
        "global_summary": {
            "headline": str(top_cause.get("summary") or ""),
            "claim_boundary": "该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。",
            "next_focus": "先按 root_cause_priority 的第一项回看对应来源证据，再决定是补训练、补执行还是补治理。",
        },
        "root_cause_priority": root_cause_priority,
        "regime_slice_summary": {
            "status": "ok" if isinstance(regime_slice, dict) else "missing",
            "summary": "按 trader 汇总市场环境切片，只回答‘哪个盘面更灵/更弱’，不重算正式赚钱指标。",
        },
        "formal_evidence_summary": formal_evidence_summary,
        "research_evidence_summary": research_evidence_summary,
        "evidence_channels": evidence_channels,
        "by_trader": by_trader,
        "upstream_references": {
            "formal_evaluation": ["trading_plan_offline_eval", "promotion_evidence"],
            "training_explainer": ["stock_selection_quality", "stock_selection_quality_regime_slice"],
            "cognitive_review": ["review_case_pack"],
        },
        "evidence_paths": {
            **formal_input_sources,
            "stock_selection_quality": (input_root_path / "stock_selection_quality_last.json").as_posix() if isinstance(stock_selection_quality, dict) else None,
            "stock_selection_quality_regime_slice": (input_root_path / "stock_selection_quality_regime_slice_last.json").as_posix() if isinstance(regime_slice, dict) else None,
            "review_case_pack": (input_root_path / "review" / "review_case_pack_last.json").as_posix() if isinstance(review_case_pack, dict) else None,
            "research_offline_eval": str(evidence_channels["policy_raw_seat_local"].get("offline_eval_report_path") or "") or None,
        },
        "note": "该摘要分别读取 formal-current 与 policy_raw_seat_local 证据做归因导航；研究 fair25d 不冒充正式晋级证据，不重算收益/回撤/胜率/换手，不自动改参数、不自动晋级。",
    }

    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_rl_attribution"]
