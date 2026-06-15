"""
文件路径: zui/pages/promotion_review_page.py
文件名: promotion_review_page.py
主要功能/职责: TradingPlan 晋升/切换证据审核详情页（从人工审核中心跳转）。

约束：
- 本页只读展示 runtime_data 落盘事实（SSOT），并记录人工审核确认(ack)；
- 不在 UI 内发明门禁/晋升规则；不触发自动切换/不启用 enforce。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zservices.governance.manual_review_item_ids import (
    paper_auto_evolution_item_id,
    promotion_evidence_item_id,
    stock_selector_auto_promotion_item_id,
)
from zservices.preflight.cloud_review_payload_service import describe_cloud_review_scene
from zservices.trading.promotion_evidence_service import (
    OUT_LAST,
    describe_execution_sanity_scope_caption,
    humanize_rejection_reason_category,
)
from zui.base import ZBasePage
from zui.services.manual_review_data_service import (
    acknowledge,
    format_ack_status_caption,
    get_ack_info,
    is_acknowledged,
)

PAPER_AUTO_EVOLUTION_LAST = Path("runtime_data/paper_active/paper_auto_evolution_last.json")
STOCK_SELECTOR_AUTO_PROMOTION_LAST = Path("runtime_data/stock_selector_auto_promotion_last.json")
TRADING_PLAN_OFFLINE_EVAL_LAST = Path("runtime_data/trading_plan_offline_eval_last.json")
REVIEW_ROOT = Path("runtime_data") / "review"

_STATUS_LABELS: dict[str, str] = {
    "ok": "正常",
    "ready": "已就绪",
    "success": "成功",
    "completed": "已完成",
    "pass": "通过",
    "passed": "通过",
    "fail": "失败",
    "failed": "失败",
    "warn": "需关注",
    "warning": "需关注",
    "pending": "等待中",
    "pending_review": "等待人工审核",
    "error": "错误",
    "missing": "暂缺",
    "unknown": "未知",
    "partial": "部分完成",
}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _status_text(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "暂缺"
    return _STATUS_LABELS.get(text.lower(), text)


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


def _load_review_artifact_snapshot(
    *,
    file_name: str,
    history_dir_name: str,
    as_of_date: str | None = None,
) -> dict[str, Any] | None:
    if as_of_date:
        hist_dir = REVIEW_ROOT / history_dir_name
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _read_json(latest)
            if isinstance(obj, dict):
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = REVIEW_ROOT / file_name
    obj = _read_json(path)
    if isinstance(obj, dict):
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _load_review_case_pack_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="review_case_pack_last.json",
        history_dir_name="review_case_pack_history",
        as_of_date=as_of_date,
    )


def _load_review_memory_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="review_memory_last.json",
        history_dir_name="review_memory_history",
        as_of_date=as_of_date,
    )


def _load_strategy_quality_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="strategy_quality_last.json",
        history_dir_name="strategy_quality_history",
        as_of_date=as_of_date,
    )


def _load_cloud_review_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="cloud_review_last.json",
        history_dir_name="cloud_review_history",
        as_of_date=as_of_date,
    )


def _load_rl_attribution_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    root = Path("runtime_data")
    if as_of_date:
        hist_dir = root / "rl_attribution_history"
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _read_json(latest)
            if isinstance(obj, dict):
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = root / "rl_attribution_last.json"
    obj = _read_json(path)
    if isinstance(obj, dict):
        obj["_snapshot_path"] = str(path.as_posix())
    return obj if isinstance(obj, dict) else None


def _build_review_cognitive_summary(
    *,
    review_case_pack: dict[str, Any] | None,
    review_memory: dict[str, Any] | None,
    strategy_quality: dict[str, Any] | None,
    cloud_review: dict[str, Any] | None = None,
    rl_attribution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    case_meta = (
        review_case_pack.get("case_meta")
        if isinstance(review_case_pack, dict) and isinstance(review_case_pack.get("case_meta"), dict)
        else {}
    )
    hypotheses = (
        list(review_case_pack.get("local_hypothesis_candidates") or [])
        if isinstance(review_case_pack, dict)
        else []
    )
    warnings = (
        list(review_memory.get("active_experience_warnings") or [])[:3]
        if isinstance(review_memory, dict)
        else []
    )
    quality_summary = (
        strategy_quality.get("summary")
        if isinstance(strategy_quality, dict) and isinstance(strategy_quality.get("summary"), dict)
        else {}
    )
    memory_summary = (
        review_memory.get("summary")
        if isinstance(review_memory, dict) and isinstance(review_memory.get("summary"), dict)
        else {}
    )
    primary_cause = (
        cloud_review.get("primary_cause")
        if isinstance(cloud_review, dict) and isinstance(cloud_review.get("primary_cause"), dict)
        else {}
    )
    rl_global_summary = (
        rl_attribution.get("global_summary")
        if isinstance(rl_attribution, dict) and isinstance(rl_attribution.get("global_summary"), dict)
        else {}
    )
    governance_summary = (
        review_case_pack.get("governance_summary")
        if isinstance(review_case_pack, dict) and isinstance(review_case_pack.get("governance_summary"), dict)
        else {}
    )
    governance_market_env = (
        governance_summary.get("current_market_env_governance_summary")
        if isinstance(governance_summary.get("current_market_env_governance_summary"), dict)
        else {}
    )
    governance_t_track_pre_review = (
        governance_summary.get("distribution_t_track_formal_pre_review")
        if isinstance(governance_summary.get("distribution_t_track_formal_pre_review"), dict)
        else {}
    )
    governance_d_track_pre_review = (
        governance_summary.get("distribution_d_track_formal_pre_review")
        if isinstance(governance_summary.get("distribution_d_track_formal_pre_review"), dict)
        else {}
    )
    governance_phase5_gate_review = (
        governance_summary.get("distribution_phase5_gate_review")
        if isinstance(governance_summary.get("distribution_phase5_gate_review"), dict)
        else {}
    )
    governance_market_env_metrics = (
        governance_market_env.get("metrics")
        if isinstance(governance_market_env.get("metrics"), dict)
        else {}
    )
    return {
        "case_id": str(case_meta.get("case_id") or ""),
        "as_of_date": str(case_meta.get("as_of_date") or ""),
        "source_lane": str(case_meta.get("source_lane") or ""),
        "local_hypothesis_count": int(len(hypotheses)),
        "local_hypothesis_codes": [
            str(item.get("code") or "")
            for item in hypotheses[:3]
            if isinstance(item, dict) and str(item.get("code") or "").strip()
        ],
        "warning_count": int(len(warnings)),
        "warnings": warnings,
        "case_count": int(quality_summary.get("case_count") or 0),
        "issue_type_count": int(quality_summary.get("issue_type_count") or 0),
        "primary_focus_code": str(quality_summary.get("primary_focus_code") or ""),
        "primary_focus_summary": str(quality_summary.get("primary_focus_summary") or ""),
        "source_lane_priority_order": (
            list(memory_summary.get("source_lane_priority_order") or [])
            if isinstance(memory_summary.get("source_lane_priority_order"), list)
            else list(quality_summary.get("source_lane_priority_order") or [])
        ),
        "cloud_guard_grade": str(cloud_review.get("guard_grade") or "") if isinstance(cloud_review, dict) else "",
        "cloud_review_scene": str(cloud_review.get("review_scene") or "") if isinstance(cloud_review, dict) else "",
        "cloud_evidence_level": str(cloud_review.get("evidence_level") or "") if isinstance(cloud_review, dict) else "",
        "cloud_window_end": str(cloud_review.get("window_end") or "") if isinstance(cloud_review, dict) else "",
        "cloud_primary_cause_code": str(primary_cause.get("code") or ""),
        "cloud_primary_cause_summary": str(primary_cause.get("summary") or ""),
        "cloud_attribution_breakdown": (
            list(cloud_review.get("attribution_breakdown") or [])[:3]
            if isinstance(cloud_review, dict) and isinstance(cloud_review.get("attribution_breakdown"), list)
            else []
        ),
        "cloud_recommendations": (
            [str(x) for x in (cloud_review.get("recommendations") or []) if str(x)][:3]
            if isinstance(cloud_review, dict)
            else []
        ),
        "rl_attribution_status": str(rl_attribution.get("status") or "") if isinstance(rl_attribution, dict) else "",
        "rl_attribution_headline": str(rl_global_summary.get("headline") or ""),
        "rl_attribution_claim_boundary": str(rl_global_summary.get("claim_boundary") or ""),
        "rl_attribution_next_focus": str(rl_global_summary.get("next_focus") or ""),
        "rl_attribution_root_cause_priority": (
            [item for item in list(rl_attribution.get("root_cause_priority") or [])[:3] if isinstance(item, dict)]
            if isinstance(rl_attribution, dict)
            else []
        ),
        "rl_attribution_by_trader": (
            rl_attribution.get("by_trader")
            if isinstance(rl_attribution, dict) and isinstance(rl_attribution.get("by_trader"), dict)
            else {}
        ),
        "governance_market_env_status": str(governance_market_env.get("status") or ""),
        "governance_market_env_scope": str(governance_market_env.get("scope") or ""),
        "governance_market_env_summary_boundary": str(governance_market_env.get("summary_boundary") or ""),
        "governance_market_env_as_of_date_max": str(governance_market_env.get("as_of_date_max") or ""),
        "governance_market_env_feature_profile": str(governance_market_env.get("feature_profile") or ""),
        "governance_market_env_model_feature_count": governance_market_env.get("model_feature_count"),
        "governance_market_env_model_version_id": str(governance_market_env.get("model_version_id") or ""),
        "governance_market_env_daily_facts_pointer_path": str(governance_market_env.get("daily_facts_pointer_path") or ""),
        "governance_market_env_generated_at_utc": str(governance_market_env.get("generated_at_utc") or ""),
        "governance_market_env_semantic_agreement_rate_mean": governance_market_env_metrics.get("semantic_agreement_rate_mean"),
        "governance_market_env_turn_capture_rate_mean": governance_market_env_metrics.get("turn_capture_rate_mean"),
        "governance_market_env_calibrated_low_confidence_rate_mean": governance_market_env_metrics.get("calibrated_low_confidence_rate_mean"),
        "governance_market_env_confidence_overconfidence_rate_mean": governance_market_env_metrics.get("confidence_overconfidence_rate_mean"),
        "governance_t_track_review_status": str(governance_t_track_pre_review.get("review_status") or ""),
        "governance_t_track_recommended_usage_boundary": str(
            governance_t_track_pre_review.get("recommended_usage_boundary") or ""
        ),
        "governance_t_track_formal_candidate_ready": bool(
            governance_t_track_pre_review.get("formal_candidate_ready")
        ),
        "governance_t_track_manual_signoff_required": bool(
            governance_t_track_pre_review.get("manual_signoff_required")
        ),
        "governance_t_track_summary_line": str(governance_t_track_pre_review.get("summary_line") or ""),
        "governance_t_track_blocking_reasons": (
            list(governance_t_track_pre_review.get("blocking_reasons") or [])
            if isinstance(governance_t_track_pre_review.get("blocking_reasons"), list)
            else []
        ),
        "governance_d_track_review_status": str(governance_d_track_pre_review.get("review_status") or ""),
        "governance_d_track_recommended_usage_boundary": str(
            governance_d_track_pre_review.get("recommended_usage_boundary") or ""
        ),
        "governance_d_track_ready_for_manual_formal_review": bool(
            governance_d_track_pre_review.get("ready_for_manual_formal_review")
        ),
        "governance_d_track_manual_signoff_required": bool(
            governance_d_track_pre_review.get("manual_signoff_required")
        ),
        "governance_d_track_summary_line": str(governance_d_track_pre_review.get("summary_line") or ""),
        "governance_d_track_blocking_reasons": (
            list(governance_d_track_pre_review.get("blocking_reasons") or [])
            if isinstance(governance_d_track_pre_review.get("blocking_reasons"), list)
            else []
        ),
        "governance_phase5_status": str(governance_phase5_gate_review.get("status") or ""),
        "governance_phase5_decision_hint": str(governance_phase5_gate_review.get("decision_hint") or ""),
        "governance_phase5_summary_line": str(governance_phase5_gate_review.get("summary_line") or ""),
        "governance_phase5_positive_tracks": (
            list(governance_phase5_gate_review.get("positive_tracks") or [])
            if isinstance(governance_phase5_gate_review.get("positive_tracks"), list)
            else []
        ),
        "governance_phase5_blocker_tracks": (
            list(governance_phase5_gate_review.get("blocker_tracks") or [])
            if isinstance(governance_phase5_gate_review.get("blocker_tracks"), list)
            else []
        ),
        "governance_phase5_caution_tracks": (
            list(governance_phase5_gate_review.get("caution_tracks") or [])
            if isinstance(governance_phase5_gate_review.get("caution_tracks"), list)
            else []
        ),
        "governance_phase5_ready_for_manual_review_tracks": (
            list(governance_phase5_gate_review.get("ready_for_manual_review_tracks") or [])
            if isinstance(governance_phase5_gate_review.get("ready_for_manual_review_tracks"), list)
            else []
        ),
        "governance_phase5_track_review_summaries": (
            list(governance_phase5_gate_review.get("track_review_summaries") or [])
            if isinstance(governance_phase5_gate_review.get("track_review_summaries"), list)
            else []
        ),
        "review_case_pack_path": str(review_case_pack.get("_snapshot_path") or "") if isinstance(review_case_pack, dict) else "",
        "review_memory_path": str(review_memory.get("_snapshot_path") or "") if isinstance(review_memory, dict) else "",
        "strategy_quality_path": str(strategy_quality.get("_snapshot_path") or "") if isinstance(strategy_quality, dict) else "",
        "cloud_review_path": str(cloud_review.get("_snapshot_path") or "") if isinstance(cloud_review, dict) else "",
        "rl_attribution_path": str(rl_attribution.get("_snapshot_path") or "") if isinstance(rl_attribution, dict) else "",
    }


def _format_review_warning_line(item: dict[str, Any]) -> str:
    source_lane = str(item.get("source_lane") or "unknown")
    research_candidate = bool(item.get("research_candidate"))
    return (
        f"  - {str(item.get('summary') or '暂无摘要')}"
        f"｜影响范围：{str(item.get('scope') or 'scope=unknown')}"
        f"｜来源：{_humanize_cognitive_source_lane(source_lane)}"
        f"｜性质：{'研究候选' if research_candidate else '正式优先'}"
        f"｜命中次数：{int(item.get('hit_count') or 0)}"
        + (f"｜最近命中：{str(item.get('last_hit_date') or '')}" if str(item.get('last_hit_date') or '').strip() else "")
    )


def _humanize_cognitive_source_lane(source_lane: str) -> str:
    lane = str(source_lane or "").strip().lower()
    if lane == "real":
        return "正式真实(real)"
    if lane == "paper":
        return "纸面验证(paper)"
    if lane == "backfill":
        return "历史回放(backfill)"
    if lane == "replay":
        return "历史回放(replay)"
    return f"未知({lane or 'unknown'})"


def _build_cognitive_lane_priority_line(priority_order: list[str]) -> str:
    normalized = [str(item or "").strip().lower() for item in priority_order if str(item or "").strip()]
    if not normalized:
        return ""
    return "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"


def _join_track_ids(raw: object) -> str:
    if not isinstance(raw, list):
        return ""
    values = [str(item).strip() for item in raw if str(item).strip()]
    return "、".join(values)


def _humanize_rl_root_cause_code(code: str) -> str:
    mapping = {
        "selection_quality_weak": "上游选股质量偏弱",
        "execution_constraint_drag": "执行/现金约束拖累",
        "governance_or_risk_drag": "治理/风控门禁拖累",
        "market_regime_mismatch": "市场环境失配",
        "evidence_still_incomplete": "证据仍不完整",
    }
    return mapping.get(str(code or ""), str(code or "unknown"))


def _build_rl_attribution_trader_lines(
    *,
    priority_items: list[dict[str, Any]],
    by_trader: dict[str, Any],
) -> list[str]:
    ordered: list[str] = []
    for item in priority_items[:2]:
        refs = item.get("evidence_refs") if isinstance(item.get("evidence_refs"), list) else []
        for ref in refs:
            trader_type = str(ref).split(".")[-1].strip().lower()
            if trader_type and trader_type in by_trader and trader_type not in ordered:
                ordered.append(trader_type)
            if len(ordered) >= 2:
                break
        if len(ordered) >= 2:
            break
    if not ordered:
        ordered = [str(x) for x in list(by_trader.keys())[:2] if str(x).strip()]

    lines: list[str] = []
    for trader_type in ordered[:2]:
        row = by_trader.get(trader_type) if isinstance(by_trader.get(trader_type), dict) else {}
        if not row:
            continue
        root_cause_code = str(row.get("root_cause_code") or "")
        next_focus = str(row.get("recommended_next_focus") or "").strip()
        label = _humanize_rl_root_cause_code(root_cause_code)
        line = f"  - {trader_type}：{label}"
        if next_focus:
            line += f"｜下一步：{next_focus}"
        lines.append(line)
    return lines


def _humanize_cloud_review_scene(scene: str) -> str:
    mapping = {
        "governance_case": "治理案卷复盘",
        "live_plan_case": "正式计划/执行案卷",
        "training_post_eval": "训练后复盘",
        "paper_trading_window": "纸面交易窗口复盘",
        "live_trading_window": "真实交易窗口复盘",
    }
    return mapping.get(str(scene or ""), str(scene or "unknown"))


def _describe_cloud_review_scene(scene: str) -> str:
    return str(describe_cloud_review_scene(scene) or "").strip()


def _build_review_cognitive_display_blocks(cognitive_summary: dict[str, Any]) -> dict[str, Any]:
    case_bits: list[str] = []
    if str(cognitive_summary.get("as_of_date") or "").strip():
        case_bits.append(f"复盘日期={str(cognitive_summary.get('as_of_date') or '')}")
    if str(cognitive_summary.get("source_lane") or "").strip():
        lane = str(cognitive_summary.get("source_lane") or "")
        case_bits.append(f"来源链路={_humanize_cognitive_source_lane(lane)}")
        case_bits.append(f"性质={'研究候选' if lane in {'backfill', 'replay'} else '正式优先'}")
    if int(cognitive_summary.get("local_hypothesis_count") or 0) > 0:
        case_bits.append(f"候选原因数={int(cognitive_summary.get('local_hypothesis_count') or 0)}")

    hypothesis_codes = (
        cognitive_summary.get("local_hypothesis_codes")
        if isinstance(cognitive_summary.get("local_hypothesis_codes"), list)
        else []
    )
    warnings = cognitive_summary.get("warnings") if isinstance(cognitive_summary.get("warnings"), list) else []
    cloud_recommendations = (
        cognitive_summary.get("cloud_recommendations")
        if isinstance(cognitive_summary.get("cloud_recommendations"), list)
        else []
    )
    primary_focus_summary = str(cognitive_summary.get("primary_focus_summary") or "").strip()
    cloud_primary_cause_summary = str(cognitive_summary.get("cloud_primary_cause_summary") or "").strip()
    cloud_scene = str(cognitive_summary.get("cloud_review_scene") or "").strip()
    cloud_scene_desc = _describe_cloud_review_scene(cloud_scene)
    cloud_evidence = str(cognitive_summary.get("cloud_evidence_level") or "").strip()
    cloud_window_end = str(cognitive_summary.get("cloud_window_end") or "").strip()
    cloud_attribution_breakdown = (
        cognitive_summary.get("cloud_attribution_breakdown")
        if isinstance(cognitive_summary.get("cloud_attribution_breakdown"), list)
        else []
    )
    rl_headline = str(cognitive_summary.get("rl_attribution_headline") or "").strip()
    rl_claim_boundary = str(cognitive_summary.get("rl_attribution_claim_boundary") or "").strip()
    rl_next_focus = str(cognitive_summary.get("rl_attribution_next_focus") or "").strip()
    rl_root_cause_priority = (
        cognitive_summary.get("rl_attribution_root_cause_priority")
        if isinstance(cognitive_summary.get("rl_attribution_root_cause_priority"), list)
        else []
    )
    rl_by_trader = (
        cognitive_summary.get("rl_attribution_by_trader")
        if isinstance(cognitive_summary.get("rl_attribution_by_trader"), dict)
        else {}
    )
    rl_priority_lines = []
    for item in rl_root_cause_priority[:3]:
        if not isinstance(item, dict):
            continue
        summary = str(item.get("summary") or "").strip()
        code = str(item.get("code") or "").strip()
        weight = item.get("weight")
        weight_label = f"{float(weight) * 100:.0f}%" if isinstance(weight, (int, float)) else "-"
        humanized = _humanize_rl_root_cause_code(code)
        if summary or humanized:
            rl_priority_lines.append(f"  - {humanized}｜权重：{weight_label}｜{summary or code}")
    rl_trader_lines = _build_rl_attribution_trader_lines(
        priority_items=[item for item in rl_root_cause_priority if isinstance(item, dict)],
        by_trader=rl_by_trader,
    )
    governance_market_env_profile = str(cognitive_summary.get("governance_market_env_feature_profile") or "").strip()
    governance_market_env_feature_count = cognitive_summary.get("governance_market_env_model_feature_count")
    governance_market_env_as_of = str(cognitive_summary.get("governance_market_env_as_of_date_max") or "").strip()
    governance_market_env_model_version = str(cognitive_summary.get("governance_market_env_model_version_id") or "").strip()
    governance_market_env_boundary = str(cognitive_summary.get("governance_market_env_summary_boundary") or "").strip()
    governance_market_env_pointer = str(cognitive_summary.get("governance_market_env_daily_facts_pointer_path") or "").strip()
    governance_market_env_generated_at = str(cognitive_summary.get("governance_market_env_generated_at_utc") or "").strip()
    governance_market_env_bits: list[str] = []
    if governance_market_env_profile:
        if governance_market_env_feature_count is not None:
            governance_market_env_bits.append(
                f"特征画像={governance_market_env_profile}/{int(governance_market_env_feature_count)}维"
            )
        else:
            governance_market_env_bits.append(f"特征画像={governance_market_env_profile}")
    if governance_market_env_as_of:
        governance_market_env_bits.append(f"数据日期={governance_market_env_as_of}")
    if governance_market_env_model_version:
        governance_market_env_bits.append(f"模型版本={governance_market_env_model_version}")

    governance_metric_bits: list[str] = []
    semantic_agreement = cognitive_summary.get("governance_market_env_semantic_agreement_rate_mean")
    turn_capture = cognitive_summary.get("governance_market_env_turn_capture_rate_mean")
    calibrated_low_confidence = cognitive_summary.get("governance_market_env_calibrated_low_confidence_rate_mean")
    overconfidence = cognitive_summary.get("governance_market_env_confidence_overconfidence_rate_mean")
    if isinstance(semantic_agreement, (int, float)):
        governance_metric_bits.append(f"语义一致率={float(semantic_agreement) * 100:.2f}%")
    if isinstance(turn_capture, (int, float)):
        governance_metric_bits.append(f"转折捕获={float(turn_capture) * 100:.2f}%")
    if isinstance(calibrated_low_confidence, (int, float)):
        governance_metric_bits.append(f"校准后低置信度={float(calibrated_low_confidence) * 100:.2f}%")
    if isinstance(overconfidence, (int, float)):
        governance_metric_bits.append(f"过度自信={float(overconfidence) * 100:.2f}%")

    t_track_review_status = str(cognitive_summary.get("governance_t_track_review_status") or "").strip()
    t_track_summary_line = str(cognitive_summary.get("governance_t_track_summary_line") or "").strip()
    t_track_boundary = str(cognitive_summary.get("governance_t_track_recommended_usage_boundary") or "").strip()
    t_track_blockers = [
        str(item).strip()
        for item in list(cognitive_summary.get("governance_t_track_blocking_reasons") or [])
        if str(item).strip()
    ]
    d_track_review_status = str(cognitive_summary.get("governance_d_track_review_status") or "").strip()
    d_track_summary_line = str(cognitive_summary.get("governance_d_track_summary_line") or "").strip()
    d_track_boundary = str(cognitive_summary.get("governance_d_track_recommended_usage_boundary") or "").strip()
    d_track_blockers = [
        str(item).strip()
        for item in list(cognitive_summary.get("governance_d_track_blocking_reasons") or [])
        if str(item).strip()
    ]
    phase5_status = str(cognitive_summary.get("governance_phase5_status") or "").strip()
    phase5_decision_hint = str(cognitive_summary.get("governance_phase5_decision_hint") or "").strip()
    phase5_summary_line = str(cognitive_summary.get("governance_phase5_summary_line") or "").strip()
    phase5_positive_tracks = _join_track_ids(cognitive_summary.get("governance_phase5_positive_tracks"))
    phase5_blocker_tracks = _join_track_ids(cognitive_summary.get("governance_phase5_blocker_tracks"))
    phase5_caution_tracks = _join_track_ids(cognitive_summary.get("governance_phase5_caution_tracks"))
    phase5_ready_tracks = _join_track_ids(cognitive_summary.get("governance_phase5_ready_for_manual_review_tracks"))
    phase5_track_lines = [
        "  - "
        + "｜".join(
            [
                str(item.get("track_id") or "").strip(),
                f"promotion_view={str(item.get('promotion_view') or '-').strip()}",
                str(item.get("summary_line") or "").strip(),
            ]
        ).strip("｜")
        for item in list(cognitive_summary.get("governance_phase5_track_review_summaries") or [])
        if isinstance(item, dict)
        and (
            str(item.get("track_id") or "").strip()
            or str(item.get("promotion_view") or "").strip()
            or str(item.get("summary_line") or "").strip()
        )
    ]

    blocks: dict[str, Any] = {
        "case_summary_line": "- 案卷摘要：" + "；".join(case_bits) if case_bits else "",
        "lane_priority_line": _build_cognitive_lane_priority_line(
            cognitive_summary.get("source_lane_priority_order")
            if isinstance(cognitive_summary.get("source_lane_priority_order"), list)
            else []
        ),
        "hypothesis_line": "- 本地候选原因：" + "、".join([str(x) for x in hypothesis_codes if str(x)]) if any(str(x) for x in hypothesis_codes) else "",
        "primary_focus_line": f"- 当前最该优先修： {primary_focus_summary}" if primary_focus_summary else "",
        "cloud_scene_line": (
            "- 云端归因场景："
            + "；".join(
                [
                    f"场景={_humanize_cloud_review_scene(cloud_scene)}" if cloud_scene else "",
                    f"证据等级={cloud_evidence}" if cloud_evidence else "",
                    f"窗口终点={cloud_window_end}" if cloud_window_end else "",
                ]
            ).strip("；")
            if cloud_scene or cloud_evidence or cloud_window_end
            else ""
        ),
        "cloud_scene_desc_line": f"- 场景说明：{cloud_scene_desc}" if cloud_scene_desc else "",
        "cloud_primary_cause_line": f"- 云端主因判断： {cloud_primary_cause_summary}" if cloud_primary_cause_summary else "",
        "cloud_attribution_header": "- 云端关键归因："
        if any(isinstance(item, dict) for item in cloud_attribution_breakdown[:3])
        else "",
        "cloud_attribution_lines": [
            f"  - {str(item.get('summary') or item.get('code') or '')}｜权重={str(item.get('weight') or '-')}"
            for item in cloud_attribution_breakdown[:3]
            if isinstance(item, dict) and str(item.get("summary") or item.get("code") or "").strip()
        ],
        "cloud_recommendation_header": "- 云端建议（只读）："
        if any(str(item).strip() for item in cloud_recommendations[:3])
        else "",
        "cloud_recommendation_lines": [
            f"  - {str(item)}"
            for item in cloud_recommendations[:3]
            if str(item).strip()
        ],
        "warning_header": "- 活跃经验提醒：" if warnings else "",
        "warning_lines": [
            _format_review_warning_line(item)
            for item in warnings[:3]
            if isinstance(item, dict)
        ],
        "governance_market_env_header": "- 当前治理市场环境（只读）："
        if governance_market_env_bits or governance_metric_bits or governance_market_env_boundary
        else "",
        "governance_market_env_summary_line": "- 当前治理市场环境：" + "；".join(governance_market_env_bits)
        if governance_market_env_bits
        else "",
        "governance_market_env_metric_line": "- 当前治理关键指标：" + "；".join(governance_metric_bits)
        if governance_metric_bits
        else "",
        "governance_market_env_boundary_line": f"- 边界说明：{governance_market_env_boundary}"
        if governance_market_env_boundary
        else "",
        "governance_market_env_source_line": "- 数据来源："
        + "；".join(
            [
                f"指针文件={governance_market_env_pointer}" if governance_market_env_pointer else "",
                f"生成时间={governance_market_env_generated_at}" if governance_market_env_generated_at else "",
            ]
        ).strip("；")
        if governance_market_env_pointer or governance_market_env_generated_at
        else "",
        "distribution_phase5_header": "- Phase 5 分轨门槛摘要（只读）："
        if (
            phase5_status
            or phase5_decision_hint
            or phase5_summary_line
            or phase5_positive_tracks
            or phase5_blocker_tracks
            or phase5_caution_tracks
            or phase5_ready_tracks
            or phase5_track_lines
        )
        else "",
        "distribution_phase5_summary_line": "- Phase 5 当前结论："
        + "；".join(
            [
                f"状态={phase5_status}" if phase5_status else "",
                f"决策提示={phase5_decision_hint}" if phase5_decision_hint else "",
                phase5_summary_line,
            ]
        ).strip("；")
        if phase5_status or phase5_decision_hint or phase5_summary_line
        else "",
        "distribution_phase5_track_bucket_line": "- Phase 5 轨道分层："
        + "；".join(
            [
                item
                for item in [
                    f"正向轨道={phase5_positive_tracks}" if phase5_positive_tracks else "",
                    f"阻塞轨道={phase5_blocker_tracks}" if phase5_blocker_tracks else "",
                    f"谨慎观察轨道={phase5_caution_tracks}" if phase5_caution_tracks else "",
                    f"可进人工复核轨道={phase5_ready_tracks}" if phase5_ready_tracks else "",
                ]
                if item
            ]
        )
        if phase5_positive_tracks or phase5_blocker_tracks or phase5_caution_tracks or phase5_ready_tracks
        else "",
        "distribution_phase5_track_lines": phase5_track_lines,
        "distribution_track_review_header": "- 出货风险复核摘要（只读）："
        if (
            t_track_review_status
            or t_track_summary_line
            or d_track_review_status
            or d_track_summary_line
        )
        else "",
        "distribution_track_review_lines": [
            line
            for line in [
                (
                    "- T轨 formal pre-review："
                    + "；".join(
                        [
                            f"状态={t_track_review_status}" if t_track_review_status else "",
                            f"建议边界={t_track_boundary}" if t_track_boundary else "",
                            "已满足正式候选=true"
                            if bool(cognitive_summary.get("governance_t_track_formal_candidate_ready"))
                            else "",
                            "需要人工签收=true"
                            if bool(cognitive_summary.get("governance_t_track_manual_signoff_required"))
                            else "",
                            t_track_summary_line,
                            (
                                "阻塞原因=" + "、".join(t_track_blockers)
                                if t_track_blockers
                                else ""
                            ),
                        ]
                    ).strip("；")
                    if (
                        t_track_review_status
                        or t_track_summary_line
                        or t_track_boundary
                        or bool(cognitive_summary.get("governance_t_track_formal_candidate_ready"))
                        or bool(cognitive_summary.get("governance_t_track_manual_signoff_required"))
                        or t_track_blockers
                    )
                    else ""
                ),
                (
                    "- D轨 formal pre-review："
                    + "；".join(
                        [
                            f"状态={d_track_review_status}" if d_track_review_status else "",
                            f"建议边界={d_track_boundary}" if d_track_boundary else "",
                            "可进人工正式复核=true"
                            if bool(cognitive_summary.get("governance_d_track_ready_for_manual_formal_review"))
                            else "",
                            "需要人工签收=true"
                            if bool(cognitive_summary.get("governance_d_track_manual_signoff_required"))
                            else "",
                            d_track_summary_line,
                            (
                                "阻塞原因=" + "、".join(d_track_blockers)
                                if d_track_blockers
                                else ""
                            ),
                        ]
                    ).strip("；")
                    if (
                        d_track_review_status
                        or d_track_summary_line
                        or d_track_boundary
                        or bool(cognitive_summary.get("governance_d_track_ready_for_manual_formal_review"))
                        or bool(cognitive_summary.get("governance_d_track_manual_signoff_required"))
                        or d_track_blockers
                    )
                    else ""
                ),
            ]
            if str(line).strip()
        ],
        "rl_attribution_header": "- RL 归因摘要（只读）："
        if rl_headline or rl_claim_boundary or rl_next_focus or rl_priority_lines or rl_trader_lines
        else "",
        "rl_attribution_headline_line": f"  - 当前判断：{rl_headline}" if rl_headline else "",
        "rl_attribution_claim_boundary_line": f"  - 结论边界：{rl_claim_boundary}" if rl_claim_boundary else "",
        "rl_attribution_next_focus_line": f"  - 下一步：{rl_next_focus}" if rl_next_focus else "",
        "rl_attribution_priority_header": "- RL 根因优先级：" if rl_priority_lines else "",
        "rl_attribution_priority_lines": rl_priority_lines,
        "rl_attribution_trader_header": "- RL 按 Trader 提示：" if rl_trader_lines else "",
        "rl_attribution_trader_lines": rl_trader_lines,
        "source_caption": "",
    }

    path_bits = []
    if str(cognitive_summary.get("review_case_pack_path") or "").strip():
        path_bits.append(f"案卷=`{str(cognitive_summary.get('review_case_pack_path') or '')}`")
    if str(cognitive_summary.get("review_memory_path") or "").strip():
        path_bits.append(f"长期记忆=`{str(cognitive_summary.get('review_memory_path') or '')}`")
    if str(cognitive_summary.get("strategy_quality_path") or "").strip():
        path_bits.append(f"策略质量=`{str(cognitive_summary.get('strategy_quality_path') or '')}`")
    if str(cognitive_summary.get("cloud_review_path") or "").strip():
        path_bits.append(f"云端归因=`{str(cognitive_summary.get('cloud_review_path') or '')}`")
    if str(cognitive_summary.get("rl_attribution_path") or "").strip():
        path_bits.append(f"RL归因=`{str(cognitive_summary.get('rl_attribution_path') or '')}`")
    if path_bits:
        blocks["source_caption"] = "来源：" + "；".join(path_bits)
    return blocks


def _load_team_seat_feedback_review() -> dict[str, Any] | None:
    payload = _read_json(TRADING_PLAN_OFFLINE_EVAL_LAST)
    if not isinstance(payload, dict) or not payload:
        return None
    try:
        from zui.pages.system_overview_page import _extract_team_seat_readout_from_offline_eval
    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return None
    out = _extract_team_seat_readout_from_offline_eval(payload)
    return dict(out) if isinstance(out, dict) and out else None


def _fmt_float(x: object) -> str:
    try:
        if x is None:
            return "-"
        return f"{float(x):.4f}"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def _render_stock_selector_auto_promotion_notice(payload: dict[str, Any] | None) -> None:
    st.subheader("LGBM 自动晋级通知（已生效）")
    if not isinstance(payload, dict) or not payload:
        st.info("尚未生成 LGBM 自动晋级通知。")
        st.caption(f"期望文件：`{STOCK_SELECTOR_AUTO_PROMOTION_LAST.as_posix()}`")
        return

    decision = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
    current_after = payload.get("current_after") if isinstance(payload.get("current_after"), dict) else {}
    gate = payload.get("gate") if isinstance(payload.get("gate"), dict) else {}
    recent_window = payload.get("recent_window") if isinstance(payload.get("recent_window"), dict) else {}
    version_change = payload.get("version_change") if isinstance(payload.get("version_change"), dict) else {}
    notice = payload.get("notice") if isinstance(payload.get("notice"), dict) else {}
    cleanup = payload.get("artifact_cleanup") if isinstance(payload.get("artifact_cleanup"), dict) else {}

    cols = st.columns(4)
    cols[0].metric("通知状态", _status_text(payload.get("status")))
    cols[1].metric("是否已自动采用", _yes_no_text(decision.get("auto_adopted")))
    cols[2].metric("采用后版本", _text_or_dash(decision.get("version_id_after") or current_after.get("version_id")))
    cols[3].metric("最近8周样本天数", str(recent_window.get("history_days_found") or 0))

    if notice.get("summary"):
        st.caption(str(notice.get("summary") or ""))
    changed_fields = version_change.get("changed_fields") if isinstance(version_change.get("changed_fields"), list) else []
    if changed_fields:
        st.write("- 版本变化：" + "、".join([str(x) for x in changed_fields if str(x).strip()]))
    st.write(
        "- 结构门禁："
        f"要求覆盖 Trader 数={len(gate.get('required_traders') or [])}，"
        f"已成功={len(gate.get('successful_traders') or [])}，"
        f"缺失={len(gate.get('missing_traders') or [])}"
    )
    if recent_window:
        st.caption(
            "最近 8 周上下文："
            f"状态={_status_text(recent_window.get('status'))}，"
            f"样本天数={recent_window.get('history_days_found')}，"
            f"最新日期={recent_window.get('latest_history_as_of_date')}"
        )
    if cleanup:
        st.caption(
            "旧模型清理："
            f"状态={_status_text(cleanup.get('status'))}，"
            f"已删文件数={len(cleanup.get('deleted_model_files') or [])}"
        )

    item_id = stock_selector_auto_promotion_item_id(payload)
    acked = bool(is_acknowledged(item_id=item_id))
    ack_info = get_ack_info(item_id=item_id) or {}
    ack_at = str(ack_info.get("ack_at") or "").strip()
    st.write(f"记录ID：`{item_id}`")
    st.caption(format_ack_status_caption(acked=acked, ack_at=ack_at))
    note = st.text_input("备注(可选)-LGBM 自动晋级", value="", key="ack_note_stock_selector_auto_promotion")
    if st.button("记录 LGBM 自动晋级通知为已知悉", type="primary", use_container_width=True, key="ack_btn_stock_selector_auto_promotion"):
        ok = acknowledge(item_id=item_id, note=note)
        if ok:
            st.success("已记录 LGBM 自动晋级通知为已知悉。")
        else:
            st.error("写入知悉记录失败（请检查 runtime_data 是否可写）。")

    with st.expander("查看 LGBM 自动晋级通知全文（只读）", expanded=False):
        st.json(payload)


def _render_execution_sanity_summary(payload: dict[str, Any]) -> None:
    ex = payload.get("execution_sanity") if isinstance(payload.get("execution_sanity"), dict) else {}
    if not ex:
        return

    st.subheader("执行可交易性/成本（只读摘要）")
    st.caption(describe_execution_sanity_scope_caption())
    status = str(ex.get("status") or "")
    summ = ex.get("summary") if isinstance(ex.get("summary"), dict) else {}
    orders_total = summ.get("orders_total")
    orders_rejected = summ.get("orders_rejected")
    cash_partial = summ.get("cash_constrained_partial_fill")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("执行可交易性状态", _status_text(status))
    with c2:
        st.metric("订单总数", str(orders_total) if orders_total is not None else "-")
    with c3:
        st.metric("拒单数 / 现金不足部分成交", f"{orders_rejected or 0} / {cash_partial or 0}")

    if str(status).strip().lower() == "fail":
        st.warning("建议：先排查拒单原因/可交易性口径/成本模型，再考虑晋升（本页不自动切换）。")
    elif str(status).strip().lower() == "warn":
        st.info("提示：存在少量拒单，请重点关注拒单原因是否来自口径/数据/市场状态。")

    top_cat = summ.get("top_rejection_reason_categories") if isinstance(summ.get("top_rejection_reason_categories"), list) else []
    if top_cat:
        txt = ", ".join(f"{humanize_rejection_reason_category(str((it or {}).get('key') or ''))}:{int((it or {}).get('count') or 0)}" for it in top_cat if isinstance(it, dict))
        if txt.strip():
            st.caption(f"拒单原因分类（汇总，top）：{txt}")

    by_trader = ex.get("by_trader") if isinstance(ex.get("by_trader"), dict) else {}
    if by_trader:
        rows: list[dict[str, Any]] = []
        for tt in sorted(by_trader.keys()):
            info = by_trader.get(tt) if isinstance(by_trader.get(tt), dict) else {}
            orders = info.get("orders") if isinstance(info.get("orders"), dict) else {}
            cost = info.get("cost") if isinstance(info.get("cost"), dict) else {}
            top_reasons = orders.get("top_rejection_reasons") if isinstance(orders.get("top_rejection_reasons"), list) else []
            top_reason = ""
            if top_reasons and isinstance(top_reasons[0], dict):
                top_reason = str(top_reasons[0].get("reason") or "")
            top_cats = orders.get("top_rejection_reason_categories") if isinstance(orders.get("top_rejection_reason_categories"), list) else []
            top_cat = ""
            if top_cats and isinstance(top_cats[0], dict):
                top_cat = humanize_rejection_reason_category(str(top_cats[0].get("key") or ""))
            rows.append(
                {
                    "Trader": tt,
                    "执行状态": _status_text(info.get("status")),
                    "执行原因": str(info.get("reason") or ""),
                    "订单总数": orders.get("total"),
                    "拒单数": orders.get("rejected"),
                    "拒单占比": orders.get("rejected_ratio"),
                    "现金不足部分成交": orders.get("cash_constrained_partial_fill"),
                    "主要拒单原因": top_reason,
                    "主要拒单分类": top_cat,
                    "换手率": cost.get("turnover"),
                    "总费用": cost.get("fees_total"),
                    "滑点成本": cost.get("slippage_cost_abs"),
                }
            )
        if rows:
            st.caption("分 Trader 摘要（只读）")
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    calib = (
        payload.get("execution_sanity_calibration")
        if isinstance(payload.get("execution_sanity_calibration"), dict)
        else {}
    )
    if calib:
        st.subheader("阈值校准（只读事实：基于已有离线评估历史）")
        obs = calib.get("observed") if isinstance(calib.get("observed"), dict) else {}
        thr = calib.get("thresholds_current") if isinstance(calib.get("thresholds_current"), dict) else {}
        cc1, cc2, cc3 = st.columns(3)
        with cc1:
            st.metric("已观测报告数", str(obs.get("reports_seen") if obs else "-"))
        with cc2:
            st.metric("含执行诊断样本数", str(obs.get("samples_with_execution_diagnostics") if obs else "-"))
        with cc3:
            st.metric(
                "当前阈值",
                f"ratio_fail={thr.get('rejected_ratio_fail')}, min_total={thr.get('min_total_orders_for_ratio')}",
            )
        top_cat2 = obs.get("top_rejection_reason_categories") if isinstance(obs.get("top_rejection_reason_categories"), list) else []
        if top_cat2:
            txt = ", ".join(f"{str((it or {}).get('key') or '')}:{int((it or {}).get('count') or 0)}" for it in top_cat2 if isinstance(it, dict))
            if txt.strip():
                st.caption(f"历史拒单分类（top）：{txt}")


def _render_fitness_summary(payload: dict[str, Any]) -> None:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    if not summary:
        return

    st.subheader("统一评分（FitnessPolicy，只读监控）")
    avg_ret = summary.get("avg_gov_minus_cand_ret")
    avg_fit = summary.get("avg_gov_minus_cand_fitness")
    c1, c2 = st.columns(2)
    with c1:
        st.metric("平均收益差(governed-candidate)", _fmt_float(avg_ret))
    with c2:
        st.metric("平均评分差(governed-candidate)", _fmt_float(avg_fit))

    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    fp = inputs.get("fitness_policy") if isinstance(inputs.get("fitness_policy"), dict) else {}
    if fp:
        st.caption(
            "统一评分策略(fitness_policy，只读快照): "
            f"版本(version)={fp.get('policy_version_id')}, 模式(mode)={fp.get('mode')}"
        )

    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        return

    view: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        view.append(
                {
                    "Trader": r.get("trader_type"),
                    "持有窗口": r.get("horizon_used"),
                    "收益差(governed-candidate)": r.get("gov_minus_cand_ret"),
                    "评分差(governed-candidate)": r.get("gov_minus_cand_fitness"),
                    "原因": r.get("reason"),
                }
            )
    if view:
        st.caption("分 Trader 对照（只读）")
        st.dataframe(pd.DataFrame(view), use_container_width=True, hide_index=True)


class PromotionReviewPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="promotion_review", title="晋升证据审核详情")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "说明：本页展示 TradingPlan 晋升/切换证据（只读事实），并记录人工确认（ack）；"
            "不在这里自动切换，也不会启用 enforce。"
        )

        st.subheader("页面操作")
        if st.button("返回人工审核中心", use_container_width=True):
            st.session_state.current_page = "manual_review"
            st.rerun()

        payload = _read_json(Path(OUT_LAST))
        auto_promotion_payload = _read_json(STOCK_SELECTOR_AUTO_PROMOTION_LAST)
        if payload is None:
            st.info("尚未生成晋升证据。")
            st.caption(f"期望文件：`{Path(OUT_LAST).as_posix()}`")
            _render_stock_selector_auto_promotion_notice(auto_promotion_payload)
            return

        # Contract: keep item_id generation aligned with zservices consumers.
        item_id = promotion_evidence_item_id(payload)
        st.subheader("摘要（只读）")
        cols = st.columns(3)
        rec = payload.get("recommendation") if isinstance(payload.get("recommendation"), dict) else {}
        cols[0].metric("晋升建议", _text_or_dash(rec.get("decision")))
        cols[1].metric("晋升状态", _status_text(rec.get("status")))
        cols[2].metric("生成时间（UTC）", _text_or_dash(payload.get("generated_at")))

        if rec.get("reason"):
            st.write(f"建议原因：`{rec.get('reason')}`")

        inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
        pg = inputs.get("profitability_gate") if isinstance(inputs.get("profitability_gate"), dict) else {}
        if pg:
            st.caption(
                "赚钱门槛(profitability_gate，只读阈值快照): "
                f"最少周数(min_weeks)={pg.get('min_weeks')}, "
                f"窗口(horizons)={pg.get('horizons')}, "
                f"最小收益差(epsilon_ret)={pg.get('epsilon_ret')}"
            )
        pg_obj = payload.get("profitability_gate") if isinstance(payload.get("profitability_gate"), dict) else {}
        if pg_obj:
            pg_inputs = pg_obj.get("inputs") if isinstance(pg_obj.get("inputs"), dict) else {}
            st.caption(
                "赚钱门槛(profitability_gate，只读结果): "
                f"状态(status)={pg_obj.get('status')}，原因(reason)={pg_obj.get('reason')}，"
                f"历史样本数(history_total)={pg_inputs.get('history_reports_total')}，"
                f"去重窗口数(unique_window_ends)={pg_inputs.get('history_reports_unique_window_ends')}"
            )
        if "trader_evidence_complete" in inputs:
            missing = inputs.get("trader_evidence_missing_traders")
            st.caption(
                "Trader 证据（只读完整性）: "
                f"完整齐备(complete)={inputs.get('trader_evidence_complete')}，缺失席位(missing)={missing}"
            )

        _render_execution_sanity_summary(payload)

        team_review = _load_team_seat_feedback_review()
        if isinstance(team_review, dict) and team_review:
            st.subheader("团队席位反馈（只读验收卡片）")
            st.caption("这块用于辅助晋升/切换复核：最近一轮离线评估对应的团队计划里，哪些 Trader 当天已受限、原因是什么。")
            rows = team_review.get("trader_feedback_rows") if isinstance(team_review.get("trader_feedback_rows"), list) else []
            if rows:
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Trader": str(r.get("trader") or ""),
                            "今日状态": _status_text(r.get("status")),
                            "限制原因": str(r.get("constraints") or ""),
                            "可动现金": str(r.get("deployable_cash") or ""),
                            "表现证据": str(r.get("performance") or ""),
                        }
                        for r in rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            action_rows = team_review.get("seat_state_action_rows") if isinstance(team_review.get("seat_state_action_rows"), list) else []
            if action_rows:
                st.caption("这块补充回答：今天少买/不买，到底是 Trader 自己过滤，还是席位预算/冻结在起作用。")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Trader": str(r.get("trader") or ""),
                            "今日动作结论": str(r.get("headline") or ""),
                            "动作摘要": str(r.get("summary_line") or ""),
                            "非买入主因": str(r.get("note") or ""),
                        }
                        for r in action_rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            seat_state_rows = team_review.get("seat_state_snapshot_rows") if isinstance(team_review.get("seat_state_snapshot_rows"), list) else []
            if seat_state_rows:
                st.caption("这块补充回答：团队批准后，每个席位今天理论上还能动多少、已占用多少资本。")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Trader": str(r.get("trader") or ""),
                            "今日状态": _status_text(r.get("status")),
                            "今日可批新增": str(r.get("approved_buying_power") or ""),
                            "可动现金": str(r.get("deployable_cash") or ""),
                            "已占用资本": str(r.get("committed_capital") or ""),
                            "持仓摘要": str(r.get("positions") or ""),
                        }
                        for r in seat_state_rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            seat_state_action_rows = team_review.get("seat_state_action_rows") if isinstance(team_review.get("seat_state_action_rows"), list) else []
            if seat_state_action_rows:
                st.write("- Trader 席位动作：" + "；".join([
                    f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                    + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
                    for r in seat_state_action_rows[:3]
                    if isinstance(r, dict)
                ]))
            action_evidence_rows = team_review.get("seat_state_action_evidence_rows") if isinstance(team_review.get("seat_state_action_evidence_rows"), list) else []
            if action_evidence_rows:
                st.caption("结构化 held 证据：这能帮助审核时直接看出仓位、目标和预算事实。")
                st.table(action_evidence_rows[:6])
            comparison_rows = team_review.get("seat_state_action_comparison_rows") if isinstance(team_review.get("seat_state_action_comparison_rows"), list) else []
            comparison_summary_line = str(team_review.get("seat_state_action_comparison_summary_line") or "").strip()
            alert_summary_line = str(team_review.get("seat_state_action_alert_summary_line") or "").strip()
            if comparison_rows:
                st.caption("4 个 Trader 并排对比：更适合快速看出谁偏保守、谁预算更紧。")
                if comparison_summary_line:
                    st.write("- Held 动作对比：" + comparison_summary_line)
                if alert_summary_line:
                    st.write("- 异常高亮：" + alert_summary_line)
                st.table(comparison_rows[:4])
            held_add_summary_line = str(team_review.get("held_add_summary_line") or "").strip()
            if held_add_summary_line:
                st.write("- 加仓动作摘要：" + held_add_summary_line)
            phase25_readout = team_review.get("phase25_verify_readout") if isinstance(team_review.get("phase25_verify_readout"), dict) else {}
            if phase25_readout:
                st.write("- 学习/赚钱验收：" + str(phase25_readout.get("headline") or ""))
                phase25_summary_line = str(phase25_readout.get("summary_line") or "").strip()
                if phase25_summary_line:
                    st.caption("验收摘要：" + phase25_summary_line)
                phase25_rows = phase25_readout.get("rows") if isinstance(phase25_readout.get("rows"), list) else []
                if phase25_rows:
                    st.write("- Trader 赚钱验证：" + "；".join([
                        f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                        for r in phase25_rows[:3]
                        if isinstance(r, dict) and str(r.get('headline') or '').strip()
                    ]))
            evidence_status_line = str(team_review.get("evidence_status_line") or "").strip()
            if evidence_status_line:
                st.caption("证据来源：" + evidence_status_line)
            order_policy_scope_summary = team_review.get("order_policy_scope_summary") if isinstance(team_review.get("order_policy_scope_summary"), dict) else {}
            if order_policy_scope_summary:
                st.caption("这块补充回答：今天下单到底主要是席位自主，还是被全局护栏/覆盖改过。")
                bits = [
                    f"席位自主(seat)={int(order_policy_scope_summary.get('seat_count') or 0)}",
                    f"全局覆盖(global)={int(order_policy_scope_summary.get('global_count') or 0)}",
                ]
                if int(order_policy_scope_summary.get('missing_count') or 0) > 0:
                    bits.append(f"未标作用域={int(order_policy_scope_summary.get('missing_count') or 0)}")
                st.write("- 订单动作归因：" + "；".join(bits))
                override_summary_line = str(order_policy_scope_summary.get("override_reason_summary_line") or "").strip()
                if not override_summary_line:
                    override_counts_human = (
                        order_policy_scope_summary.get("override_reason_counts_human")
                        if isinstance(order_policy_scope_summary.get("override_reason_counts_human"), dict)
                        else {}
                    )
                    override_counts = (
                        override_counts_human
                        if override_counts_human
                        else (
                            order_policy_scope_summary.get("override_reason_counts")
                            if isinstance(order_policy_scope_summary.get("override_reason_counts"), dict)
                            else {}
                        )
                    )
                    if override_counts:
                        ordered = sorted(override_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
                        override_summary_line = "；".join([f"{str(k)}={int(v or 0)}" for k, v in ordered[:3]])
                if override_summary_line:
                    st.caption("全局覆盖主因：" + override_summary_line)
            explicit_sell_summary = team_review.get("explicit_sell_summary") if isinstance(team_review.get("explicit_sell_summary"), dict) else {}
            if explicit_sell_summary:
                st.caption("这块补充回答：最近一轮团队计划里，显式清仓有没有真正落成卖单。")
                bits = [
                    f"显式卖出 {int(explicit_sell_summary.get('sell_signal_count') or 0)} 条",
                    f"已落卖单 {int(explicit_sell_summary.get('sell_order_count') or 0)} 条",
                ]
                missing_count = int(explicit_sell_summary.get('missing_sell_order_count') or 0)
                if missing_count > 0:
                    bits.append(f"未落卖单 {missing_count} 条")
                bypass_count = int(explicit_sell_summary.get('explicit_sell_bypass_count') or 0)
                if bypass_count > 0:
                    bits.append(f"直通清仓 {bypass_count} 条")
                st.write("- 卖出执行证据：" + "；".join(bits))
                reason_human = str(explicit_sell_summary.get('execution_reason_human') or '').strip()
                reason_code = str(explicit_sell_summary.get('execution_reason_code') or '').strip()
                if reason_human:
                    st.caption("卖出执行摘要：" + reason_human)
                elif reason_code:
                    st.caption("卖出执行摘要：" + reason_code)
            reduce_summary = team_review.get("reduce_summary") if isinstance(team_review.get("reduce_summary"), dict) else {}
            if reduce_summary:
                st.caption("这块补充回答：最近一轮团队计划里，减仓建议有没有真正落成卖单。")
                bits = [
                    f"减仓信号 {int(reduce_summary.get('reduce_signal_count') or 0)} 条",
                    f"已落减仓卖单 {int(reduce_summary.get('reduce_order_count') or 0)} 条",
                ]
                missing_count = int(reduce_summary.get('missing_reduce_order_count') or 0)
                if missing_count > 0:
                    bits.append(f"未落减仓卖单 {missing_count} 条")
                preview_rows = reduce_summary.get('target_positions_preview') if isinstance(reduce_summary.get('target_positions_preview'), list) else []
                preview_bits = []
                for row in preview_rows[:2]:
                    if not isinstance(row, dict):
                        continue
                    symbol = str(row.get('symbol') or '').strip()
                    try:
                        target_position = float(row.get('target_position') or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if symbol:
                        preview_bits.append(f"{symbol}→{target_position * 100:.1f}%")
                if preview_bits:
                    bits.append("目标=" + ", ".join(preview_bits))
                st.write("- 减仓执行证据：" + "；".join(bits))
                reason_human = str(reduce_summary.get('execution_reason_human') or '').strip()
                reason_code = str(reduce_summary.get('execution_reason_code') or '').strip()
                if reason_human:
                    st.caption("减仓执行摘要：" + reason_human)
                elif reason_code:
                    st.caption("减仓执行摘要：" + reason_code)
            learned_fields_verify_readout = team_review.get("learned_fields_verify_readout") if isinstance(team_review.get("learned_fields_verify_readout"), dict) else {}
            if learned_fields_verify_readout:
                st.caption("这块补充回答：卖出影子快照没出现 sell 时，是否只是 snapshot 口径偏保守。")
                headline = str(learned_fields_verify_readout.get("headline") or "").strip()
                if headline:
                    st.write("- 学习层卖出验收：" + headline)
                summary_line = str(learned_fields_verify_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.caption("学习层验收摘要：" + summary_line)
                note = str(learned_fields_verify_readout.get("note") or "").strip()
                if note:
                    st.caption("学习层边界提示：" + note)
            seat_state_summary_line = str(team_review.get("seat_state_snapshot_summary_line") or "").strip()
            if seat_state_summary_line:
                st.caption("批准后席位状态口径：" + seat_state_summary_line)
            if team_review.get("window_end"):
                st.caption(f"评估窗口终点：`{team_review.get('window_end')}`")

        review_as_of_date = str(payload.get("window_end") or "").strip() or None
        review_case_pack = _load_review_case_pack_snapshot(as_of_date=review_as_of_date)
        review_memory = _load_review_memory_snapshot(as_of_date=review_as_of_date)
        strategy_quality = _load_strategy_quality_snapshot(as_of_date=review_as_of_date)
        cloud_review = _load_cloud_review_snapshot(as_of_date=review_as_of_date)
        rl_attribution = _load_rl_attribution_snapshot(as_of_date=review_as_of_date)
        cognitive_summary = _build_review_cognitive_summary(
            review_case_pack=review_case_pack,
            review_memory=review_memory,
            strategy_quality=strategy_quality,
            cloud_review=cloud_review,
            rl_attribution=rl_attribution,
        )

        st.subheader("🧠 复盘案卷与长期记忆（只读）")
        st.info("这里集中回答：这次为什么没赚钱、是不是在重复犯同一种错、云端只读归因怎么看；只读展示，不自动改策略。")
        if not review_case_pack and not review_memory and not strategy_quality and not cloud_review and not rl_attribution:
            st.info("暂无复盘案卷/长期记忆摘要。")
            st.caption(
                "期望路径：`runtime_data/review/review_case_pack_last.json` / "
                "`review_memory_last.json` / `strategy_quality_last.json` / "
                "`cloud_review_last.json` / `runtime_data/rl_attribution_last.json`"
            )
        else:
            cc1, cc2, cc3, cc4 = st.columns(4)
            with cc1:
                st.metric("案卷ID", _text_or_dash(cognitive_summary.get("case_id")))
            with cc2:
                st.metric("活跃经验提醒", int(cognitive_summary.get("warning_count") or 0))
            with cc3:
                st.metric("当前首要修复点", _text_or_dash(cognitive_summary.get("primary_focus_code")))
            with cc4:
                st.metric("云端结论等级", _text_or_dash(cognitive_summary.get("cloud_guard_grade")))
            display_blocks = _build_review_cognitive_display_blocks(cognitive_summary)
            if str(display_blocks.get("lane_priority_line") or "").strip():
                st.write(str(display_blocks.get("lane_priority_line") or ""))
            if str(display_blocks.get("case_summary_line") or "").strip():
                st.write(str(display_blocks.get("case_summary_line") or ""))
            if str(display_blocks.get("hypothesis_line") or "").strip():
                st.write(str(display_blocks.get("hypothesis_line") or ""))
            if str(display_blocks.get("primary_focus_line") or "").strip():
                st.write(str(display_blocks.get("primary_focus_line") or ""))
            if str(display_blocks.get("cloud_scene_line") or "").strip():
                st.write(str(display_blocks.get("cloud_scene_line") or ""))
            if str(display_blocks.get("cloud_scene_desc_line") or "").strip():
                st.write(str(display_blocks.get("cloud_scene_desc_line") or ""))
            if str(display_blocks.get("cloud_primary_cause_line") or "").strip():
                st.write(str(display_blocks.get("cloud_primary_cause_line") or ""))
            if str(display_blocks.get("cloud_attribution_header") or "").strip():
                st.write(str(display_blocks.get("cloud_attribution_header") or ""))
                for line in display_blocks.get("cloud_attribution_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("cloud_recommendation_header") or "").strip():
                st.write(str(display_blocks.get("cloud_recommendation_header") or ""))
                for line in display_blocks.get("cloud_recommendation_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("warning_header") or "").strip():
                st.write(str(display_blocks.get("warning_header") or ""))
                for line in display_blocks.get("warning_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("governance_market_env_header") or "").strip():
                st.write(str(display_blocks.get("governance_market_env_header") or ""))
            if str(display_blocks.get("governance_market_env_summary_line") or "").strip():
                st.write(str(display_blocks.get("governance_market_env_summary_line") or ""))
            if str(display_blocks.get("governance_market_env_metric_line") or "").strip():
                st.write(str(display_blocks.get("governance_market_env_metric_line") or ""))
            if str(display_blocks.get("governance_market_env_boundary_line") or "").strip():
                st.write(str(display_blocks.get("governance_market_env_boundary_line") or ""))
            if str(display_blocks.get("governance_market_env_source_line") or "").strip():
                st.caption(str(display_blocks.get("governance_market_env_source_line") or ""))
            if str(display_blocks.get("distribution_phase5_header") or "").strip():
                st.write(str(display_blocks.get("distribution_phase5_header") or ""))
            if str(display_blocks.get("distribution_phase5_summary_line") or "").strip():
                st.write(str(display_blocks.get("distribution_phase5_summary_line") or ""))
            if str(display_blocks.get("distribution_phase5_track_bucket_line") or "").strip():
                st.write(str(display_blocks.get("distribution_phase5_track_bucket_line") or ""))
            for line in display_blocks.get("distribution_phase5_track_lines") or []:
                if str(line).strip():
                    st.write(str(line))
            if str(display_blocks.get("distribution_track_review_header") or "").strip():
                st.write(str(display_blocks.get("distribution_track_review_header") or ""))
                for line in display_blocks.get("distribution_track_review_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("rl_attribution_header") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_header") or ""))
            if str(display_blocks.get("rl_attribution_headline_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_headline_line") or ""))
            if str(display_blocks.get("rl_attribution_claim_boundary_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_claim_boundary_line") or ""))
            if str(display_blocks.get("rl_attribution_next_focus_line") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_next_focus_line") or ""))
            if str(display_blocks.get("rl_attribution_priority_header") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_priority_header") or ""))
                for line in display_blocks.get("rl_attribution_priority_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("rl_attribution_trader_header") or "").strip():
                st.write(str(display_blocks.get("rl_attribution_trader_header") or ""))
                for line in display_blocks.get("rl_attribution_trader_lines") or []:
                    st.write(str(line))
            if str(display_blocks.get("source_caption") or "").strip():
                st.caption(str(display_blocks.get("source_caption") or ""))

        st.subheader("Paper lane 自动演进回执（只读）")
        pae = _read_json(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        c5 = st.columns(1)[0]
        with c5:
            st.metric("Paper 自动进化状态", _status_text(pae.get("status")))
            if pae.get("window_end"):
                st.caption(f"窗口终点：`{pae.get('window_end')}`")

        with st.expander("查看 Paper 回执全文（只读）", expanded=False):
            st.write(
                {
                    "paper_auto_evolution_last": str(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json"),
                }
            )
            if pae:
                st.json(pae)

        st.subheader("证据正文（只读 JSON）")
        st.json(payload)

        st.subheader("人工确认（ack）")
        st.write("人工确认只记录“人已审核 / 已知悉”，不会触发任何自动切换或晋升。")

        c1, c2 = st.columns(2)
        with c1:
            acked = bool(is_acknowledged(item_id=item_id))
            ack_info = get_ack_info(item_id=item_id) or {}
            ack_at = str(ack_info.get("ack_at") or "").strip()
            st.write(f"主线晋升证据记录ID：`{item_id}`")
            st.write(format_ack_status_caption(acked=acked, ack_at=ack_at))
            note = st.text_input("备注(可选)-主线", value="", key="ack_note_promotion_main")
            if st.button("记录主线为已审核", type="primary", use_container_width=True, key="ack_btn_promotion_main"):
                ok = acknowledge(item_id=item_id, note=note)
                if ok:
                    st.success("已记录主线审核确认。")
                else:
                    st.error("写入审核确认失败（请检查 runtime_data 是否可写）。")

        with c2:
            st.info("本次仅保留主线晋升证据审核。")

        st.divider()
        _render_stock_selector_auto_promotion_notice(auto_promotion_payload)

        # Paper lane: TradingPolicy 自动进化需要独立 ack（强流程）。
        st.divider()
        st.subheader("Paper 自动进化（TradingPolicy）审核")
        pae = _read_json(PAPER_AUTO_EVOLUTION_LAST)
        if isinstance(pae, dict) and pae:
            status_pae = str(pae.get("status") or "").strip().lower() or "unknown"
            decision_pae = pae.get("decision") if isinstance(pae.get("decision"), dict) else {}
            window_end = str(pae.get("window_end") or "").strip()
            if status_pae == "pending_review" and str(decision_pae.get("reason") or "") == "awaiting_manual_ack":
                pae_item_id = paper_auto_evolution_item_id(window_end=window_end)
                acked_pae = bool(is_acknowledged(item_id=pae_item_id))
                ack_info_pae = get_ack_info(item_id=pae_item_id) or {}
                ack_at_pae = str(ack_info_pae.get("ack_at") or "").strip()
                st.write(f"记录ID：`{pae_item_id}`")
                st.caption(format_ack_status_caption(acked=acked_pae, ack_at=ack_at_pae))
                st.caption(f"来源文件：`{PAPER_AUTO_EVOLUTION_LAST.as_posix()}`")
                note_pae = st.text_input("备注(可选)-Paper 自动进化", value="", key="ack_note_paper_auto_evolution")
                if st.button(
                    "记录 Paper 自动进化为已审核",
                    type="primary",
                    use_container_width=True,
                    key="ack_btn_paper_auto_evolution",
                ):
                    ok = acknowledge(item_id=pae_item_id, note=note_pae)
                    if ok:
                        st.success("已记录 Paper 自动进化审核确认。")
                    else:
                        st.error("写入审核确认失败（请检查 runtime_data 是否可写）。")
            else:
                st.info("当前没有待审核的 Paper 自动进化建议（或尚未生成）。")
        else:
            st.info("尚未生成 Paper 自动进化回执。")
