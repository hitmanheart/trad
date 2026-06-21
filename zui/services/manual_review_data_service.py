"""
文件路径：zui/services/manual_review_data_service.py
文件名：manual_review_data_service.py
主要功能/职责：为 Web UI 提供"人工审核中心"的数据读取与状态判断（只读事实优先；需要时写入审核确认 ack）。

说明：
- 本模块不改变任何生产交易行为；仅聚合各域的"需要人工介入/建议复核"的落盘事实（SSOT）。
- SSOT 以 runtime_data 下的 JSON 为准；ack 单独写入 runtime_data/manual_review_ack.json。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_ack_service import (
    acknowledge as _acknowledge,
    is_acknowledged as _is_acknowledged,
)
from zservices.governance.manual_review_item_ids import (
    distribution_d_track_formal_pre_review_item_id,
    distribution_phase5_track_manual_review_item_id,
    distribution_r_track_isolated_training_result_item_id,
    distribution_t_track_formal_pre_review_item_id,
    paper_auto_evolution_item_id,
    promotion_evidence_item_id,
    rl_step_c_bounded_transfer_item_id,
    stock_selector_auto_promotion_item_id,
    stock_selector_quality_repair_item_id,
)

try:
    from zservices.preflight.readout.index_service import summarize_d1d2_evidence_chain_issues
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    summarize_d1d2_evidence_chain_issues = None  # type: ignore[assignment]

RUNTIME_DIR = Path("runtime_data")

# ---- TradeGate: 离线对照报告（对比 preview recommendation vs backtest/实际表现） ----
TRADE_GATE_OFFLINE_COMPARE_LAST = RUNTIME_DIR / "trade_gate_offline_compare_last.json"

# ---- MarketEnv: 自动回滚需要人工审批的事件（pending） ----
MARKET_ENV_ROLLBACK_APPROVAL_LAST = RUNTIME_DIR / "market_env_auto_rollback_last.json"

# ---- TradingPlan: 晋升/切换证据（例如 cap_factor governed artifacts 是否值得进入下一阶段） ----
PROMOTION_EVIDENCE_LAST = RUNTIME_DIR / "promotion_evidence_last.json"

# ---- LGBM: 正式周训自动晋级通知（已生效，仅需人工知悉） ----
STOCK_SELECTOR_AUTO_PROMOTION_LAST = RUNTIME_DIR / "stock_selector_auto_promotion_last.json"

# ---- Selector quality repair：建议人工介入修 selector（只读编排报告） ----
STOCK_SELECTOR_QUALITY_REPAIR_LAST = RUNTIME_DIR / "stock_selector_quality_repair_last.json"

# ---- RL Step C：有界职责迁移人工评审（只读，不代表正式删除） ----
RL_STEP_C_EFFECTIVE_SCORES_SYSTEM_REVIEW_LAST = (
    RUNTIME_DIR / "tmp" / "rl_step_c_effective_scores_system_review_last.json"
)

# ---- Distribution risk tracks: research-only manual review prompts ----
DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST = (
    RUNTIME_DIR / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json"
)
DISTRIBUTION_D_TRACK_FORMAL_PRE_REVIEW_LAST = (
    RUNTIME_DIR / "research" / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json"
)
DISTRIBUTION_PHASE5_GATE_REVIEW_LAST = (
    RUNTIME_DIR / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json"
)
DISTRIBUTION_R_TRACK_ISOLATED_TRAINING_RESULT_READOUT_LAST = (
    RUNTIME_DIR
    / "research"
    / "distribution_r_track"
    / "distribution_r_track_isolated_training_result_readout_last.json"
)

# ---- Paper lane: TradingPolicy 自动进化（强流程：必须人工 ack 才可 apply） ----
PAPER_AUTO_EVOLUTION_LAST = RUNTIME_DIR / "paper_active" / "paper_auto_evolution_last.json"

# ---- TradingPlan offline_eval：团队席位反馈（建议复核） ----
TRADING_PLAN_OFFLINE_EVAL_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"

# ---- 审核确认（避免忘记人工介入） ----
MANUAL_REVIEW_ACK_PATH = RUNTIME_DIR / "manual_review_ack.json"
PROMOTION_ACK_HISTORY_JSONL = RUNTIME_DIR / "promotion_ack_history.jsonl"

_TRADER_LABELS: dict[str, str] = {
    "stable": "稳健席位",
    "trend": "趋势席位",
    "opportunistic": "机会席位",
    "explorer": "探索席位",
}
_DISTRIBUTION_TRACK_LABELS: dict[str, str] = {
    "t_track": "T轨",
    "s_track": "S轨",
    "r_track": "R轨",
    "d_track": "D轨",
}


def _label_trader(trader: object) -> str:
    key = str(trader or "").strip()
    return _TRADER_LABELS.get(key, key or "未知席位")


def _clean_string_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if str(item).strip()]


def _label_distribution_track(track_id: object) -> str:
    key = str(track_id or "").strip().lower()
    return _DISTRIBUTION_TRACK_LABELS.get(key, key or "未知轨")


@dataclass(frozen=True)
class ManualReviewItem:
    item_id: str
    title: str
    status: str
    severity: str  # info | warning | error
    updated_at_utc: str | None
    page_key: str
    summary: str
    detail_hint: str | None = None
    action_hint: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_mtime_iso(path: Path) -> str | None:
    try:
        if not path.exists():
            return None
        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return ts.replace(microsecond=0).isoformat()
    except (OSError, ValueError, OverflowError):
        return None


def _load_ack() -> dict[str, Any]:
    obj = _read_json(MANUAL_REVIEW_ACK_PATH) or {}
    if not isinstance(obj, dict):
        return {"version": 1, "ack": {}}
    ack = obj.get("ack")
    if not isinstance(ack, dict):
        obj["ack"] = {}
    obj.setdefault("version", 1)
    return obj


def is_acknowledged(*, item_id: str) -> bool:
    # Delegate to canonical zservices ack service (zui -> zservices allowed).
    return bool(_is_acknowledged(item_id=str(item_id)))


def format_ack_status_caption(*, acked: bool, ack_at: str | None = None) -> str:
    """统一 ack 展示文案：只表示已阅/已知悉，不表示已放行或已生效。"""
    if not bool(acked):
        return "未确认（仍需人工查看/知悉）"
    ts = str(ack_at or "").strip()
    base = "已确认（仅表示已阅/已知悉）"
    return base + (f"（ack_at={ts}）" if ts else "")


def get_ack_info(*, item_id: str) -> dict[str, Any] | None:
    """Best-effort ack detail for UI display (facts-only; no behavior changes)."""
    try:
        obj = _load_ack()
        ack = obj.get("ack")
        if not isinstance(ack, dict):
            return None
        ent = ack.get(str(item_id))
        return dict(ent) if isinstance(ent, dict) else None
    except (OSError, TypeError, ValueError):
        return None


def acknowledge(*, item_id: str, note: str | None = None) -> bool:
    # Evidence-only ack. No behavior changes should be triggered here.
    return bool(_acknowledge(item_id=str(item_id), note=note, source="ui"))


def list_pending_manual_reviews() -> list[ManualReviewItem]:
    items: list[ManualReviewItem] = []

    # 1) TradeGate 离线对照报告
    tg = _read_json(TRADE_GATE_OFFLINE_COMPARE_LAST)
    if tg is not None:
        report_id = (
            str(tg.get("run_id") or "").strip()
            or str(tg.get("generated_at") or "").strip()
            or "last"
        )
        item_id = f"trade_gate_offline_compare:{report_id}"
        updated = str(tg.get("generated_at") or "").strip() or _safe_mtime_iso(TRADE_GATE_OFFLINE_COMPARE_LAST)
        status = str(tg.get("review_status") or "pending").strip() or "pending"
        summary = str(tg.get("summary") or "").strip()
        if not summary:
            summary = "存在新的离线对照报告（待人工审核）"
        severity = "warning" if status.lower() in {"pending", "needs_review"} else "info"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="TradeGate 离线对照报告",
                status=status,
                severity=severity,
                updated_at_utc=updated,
                page_key="trade_gate_review",
                summary=summary,
                detail_hint=str(TRADE_GATE_OFFLINE_COMPARE_LAST).replace("\\", "/"),
            )
        )

    # 2) MarketEnv 回滚人工审批
    me = _read_json(MARKET_ENV_ROLLBACK_APPROVAL_LAST)
    if me is not None:
        approval_status = str(me.get("approval_status") or "").lower().strip()
        if approval_status == "pending":
            event_id = str(me.get("event_id") or "last").strip() or "last"
            item_id = f"market_env_rollback_approval:{event_id}"
            updated = str(me.get("requested_at") or "").strip() or _safe_mtime_iso(MARKET_ENV_ROLLBACK_APPROVAL_LAST)
            reason = str(me.get("reason") or "").strip()
            summary = (f"原因={reason}" if reason else "MarketEnv 自动回滚需要人工审批")
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title="MarketEnv 回滚人工审批",
                    status="pending",
                    severity="error",
                    updated_at_utc=updated,
                    page_key="market_env_review",
                    summary=summary,
                    detail_hint=str(MARKET_ENV_ROLLBACK_APPROVAL_LAST).replace("\\", "/"),
                )
            )

    # 只返回"待审核"；已 ack 的由 UI 决定是否隐藏（避免在数据未更新时误删提醒）

    # 3) TradingPlan: 晋升/切换证据（facts-only；需要人工确认 ack，不触发自动切换）
    pe = _read_json(PROMOTION_EVIDENCE_LAST)
    if pe is not None:
        rec = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
        status2 = str(rec.get("status") or "").strip().lower() or "unknown"
        decision2 = str(rec.get("decision") or "").strip().lower()
        if status2 in {"pending_review"} and decision2 in {
            "propose_enforce_governed",
            "propose_keep_default",
            "propose_pause_and_investigate",
        }:
            item_id = promotion_evidence_item_id(pe)
            updated = str(pe.get("generated_at") or "").strip() or _safe_mtime_iso(PROMOTION_EVIDENCE_LAST)
            reason = str(rec.get("reason") or "").strip()
            summary = (f"原因={reason}" if reason else "存在新的晋升/切换证据")
            action_hint = "建议：进入「晋升证据审核详情」查看门禁/证据；确认后仅记录 ack（不会自动切换/晋升）。"
            if decision2 == "propose_pause_and_investigate":
                severity = "error"
                action_hint = (
                    "建议：先排查原因（常见：证据缺失、门禁失败、数据覆盖问题、计划产物缺失）；"
                    "必要时先补齐数据/计划产物，再复跑证据链。"
                )
            else:
                severity = "warning" if decision2 == "propose_enforce_governed" else "info"
            title = (
                "TradingPlan 晋升证据：建议考虑纳入 governed"
                if decision2 == "propose_enforce_governed"
                else "TradingPlan 晋升证据：建议保持默认"
            )
            if decision2 == "propose_pause_and_investigate":
                title = "TradingPlan 晋升证据：建议暂停并排查"
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title=title,
                    status="pending",
                    severity=severity,
                    updated_at_utc=updated,
                    page_key="promotion_review",
                    summary=summary,
                    detail_hint=str(PROMOTION_EVIDENCE_LAST).replace("\\", "/"),
                    action_hint=action_hint,
                )
            )

    # 5) Paper lane: TradingPolicy 自动进化（强流程：必须人工 ack 才可 apply）
    pae = _read_json(PAPER_AUTO_EVOLUTION_LAST)
    if isinstance(pae, dict) and pae:
        status = str(pae.get("status") or "").strip().lower() or "unknown"
        decision = pae.get("decision") if isinstance(pae.get("decision"), dict) else {}
        if status in {"pending_review"} and str(decision.get("reason") or "") == "awaiting_manual_ack":
            window_end = str(pae.get("window_end") or "").strip() or "unknown"
            item_id = paper_auto_evolution_item_id(window_end=window_end)
            updated = str(pae.get("generated_at") or "").strip() or _safe_mtime_iso(PAPER_AUTO_EVOLUTION_LAST)
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title="Paper 自动进化：TradingPolicy 待人工确认",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="promotion_review",
                    summary="存在新的 TradingPolicy paper 自动进化建议（需人工确认后才会落地到 paper_active）。",
                    detail_hint=str(PAPER_AUTO_EVOLUTION_LAST).replace("\\", "/"),
                    action_hint="建议：进入「晋升证据审核详情」查看 paper_auto_evolution 回执；确认后记录 ack，才允许写入 paper_active。",
                )
            )

    # 6) LGBM 自动晋级通知（已生效，只要求已知悉）
    auto_promotion = _read_json(STOCK_SELECTOR_AUTO_PROMOTION_LAST)
    if isinstance(auto_promotion, dict) and auto_promotion:
        decision = auto_promotion.get("decision") if isinstance(auto_promotion.get("decision"), dict) else {}
        if bool(decision.get("auto_adopted")) and bool(decision.get("notice_ack_required", True)):
            item_id = stock_selector_auto_promotion_item_id(auto_promotion)
            updated = str(auto_promotion.get("generated_at") or "").strip() or _safe_mtime_iso(STOCK_SELECTOR_AUTO_PROMOTION_LAST)
            notice = auto_promotion.get("notice") if isinstance(auto_promotion.get("notice"), dict) else {}
            summary = str(notice.get("summary") or "").strip()
            if not summary:
                summary = (
                    f"LGBM 已自动晋级到 {str(decision.get('version_id_after') or '').strip() or 'unknown'}，"
                    "当前只需人工已知悉。"
                )
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title="LGBM 自动晋级通知",
                    status="pending",
                    severity="info",
                    updated_at_utc=updated,
                    page_key="promotion_review",
                    summary=summary,
                    detail_hint=str(STOCK_SELECTOR_AUTO_PROMOTION_LAST).replace("\\", "/"),
                    action_hint="建议：进入「晋升证据审核详情」查看已生效版本；确认后仅记录已知悉，不会阻塞或回退当前正式模型。",
                )
            )

    # 7) Selector quality repair：建议人工介入修 selector（只读编排报告）
    selector_quality_repair = _read_json(STOCK_SELECTOR_QUALITY_REPAIR_LAST)
    if isinstance(selector_quality_repair, dict) and selector_quality_repair:
        decision = selector_quality_repair.get("decision") if isinstance(selector_quality_repair.get("decision"), dict) else {}
        if bool(decision.get("manual_review_required")):
            intervention_summary = (
                selector_quality_repair.get("intervention_summary")
                if isinstance(selector_quality_repair.get("intervention_summary"), dict)
                else {}
            )
            item_id = stock_selector_quality_repair_item_id(selector_quality_repair)
            updated = str(selector_quality_repair.get("generated_at") or "").strip() or _safe_mtime_iso(STOCK_SELECTOR_QUALITY_REPAIR_LAST)
            summary = str(intervention_summary.get("summary") or "").strip()
            if not summary:
                summary = "当前建议人工介入修 selector，先定位弱组，再决定是否重训与 adopt。"
            severity = str(intervention_summary.get("severity") or "warning").strip().lower() or "warning"
            if severity not in {"info", "warning", "error"}:
                severity = "warning"
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title="选股质量修复建议",
                    status="pending",
                    severity=severity,
                    updated_at_utc=updated,
                    page_key="stock_selection_quality",
                    summary=summary,
                    detail_hint=str(STOCK_SELECTOR_QUALITY_REPAIR_LAST).replace("\\", "/"),
                    action_hint="建议：进入「ICIR 选股质量」页查看人工介入提示，按弱组 -> 重训 selector -> adopt 的顺序执行。",
                )
            )

    # 8) RL Step C：effective_scores 有界职责迁移人工评审（只读，不等于正式删除）
    step_c_effective_scores_review = _read_json(RL_STEP_C_EFFECTIVE_SCORES_SYSTEM_REVIEW_LAST)
    if isinstance(step_c_effective_scores_review, dict) and step_c_effective_scores_review:
        bounded_review = (
            step_c_effective_scores_review.get("bounded_transfer_review")
            if isinstance(step_c_effective_scores_review.get("bounded_transfer_review"), dict)
            else {}
        )
        if (
            str(step_c_effective_scores_review.get("field") or "").strip() == "effective_scores"
            and str(step_c_effective_scores_review.get("apply_path") or "").strip()
            == "bounded_responsibility_transfer"
            and str(step_c_effective_scores_review.get("apply_path_status") or "").strip()
            == "ready_for_bounded_transfer_review"
            and bool(bounded_review.get("manual_review_required"))
        ):
            policy = str(bounded_review.get("replacement_policy") or "").strip() or "unknown"
            source = str(bounded_review.get("replacement_source") or "").strip() or "unknown"
            allowed = (
                bounded_review.get("behavior_delta_scope", {}).get("allowed_changes")
                if isinstance(bounded_review.get("behavior_delta_scope"), dict)
                else []
            )
            allowed_text = " / ".join([str(item) for item in allowed if str(item).strip()])
            if not allowed_text:
                allowed_text = "confidence / raw_strength / effective_selection_score"
            closure_contract = (
                bounded_review.get("manual_review_closure_contract")
                if isinstance(bounded_review.get("manual_review_closure_contract"), dict)
                else {}
            )
            ack_meaning = (
                str(closure_contract.get("ack_meaning") or "").strip()
                or "effective_scores_bounded_transfer_review_closed_not_deletion"
            )
            path_human_read = (
                str(step_c_effective_scores_review.get("path_human_read") or "").strip()
                or "effective_scores 只允许人工评审强弱解释供货方，不允许删除正式 RL serving 输入"
            )
            must_not_read_as = _clean_string_list(step_c_effective_scores_review.get("must_not_read_as"))
            if not must_not_read_as:
                must_not_read_as = [
                    "formal_deletion_allowed",
                    "orders_or_positions_change_allowed",
                    "rl_mainline_released",
                ]
            must_not_text = " / ".join(must_not_read_as[:4])
            updated = (
                str(step_c_effective_scores_review.get("generated_at") or "").strip()
                or _safe_mtime_iso(RL_STEP_C_EFFECTIVE_SCORES_SYSTEM_REVIEW_LAST)
            )
            items.append(
                ManualReviewItem(
                    item_id=rl_step_c_bounded_transfer_item_id(step_c_effective_scores_review),
                    title="RL Step C：effective_scores 有界职责迁移评审",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="trading_plan",
                    summary=(
                        f"{path_human_read}；替代来源={source}，策略={policy}；"
                        f"允许变化仅限 {allowed_text}。"
                    ),
                    detail_hint=str(RL_STEP_C_EFFECTIVE_SCORES_SYSTEM_REVIEW_LAST).replace("\\", "/"),
                    action_hint=(
                        "建议：只审核强弱解释供货方是否可继续评审；"
                        f"ack 仅表示 {ack_meaning}；"
                        f"不得误读为 {must_not_text}；"
                        "不得把本项 ack 解读成删除 effective_scores、改订单/仓位或放权 RL 主线。"
                    ),
                )
            )

    # 9) T轨 formal pre-review：09:00 自动入口已在生产链接线；这里只保留手动入口提示
    t_track_pre_review = _read_json(DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST)
    if isinstance(t_track_pre_review, dict) and t_track_pre_review:
        review = (
            t_track_pre_review.get("review_summary")
            if isinstance(t_track_pre_review.get("review_summary"), dict)
            else {}
        )
        if (
            str(review.get("review_status") or "").strip()
            == "ready_for_manual_formal_candidate_review"
            and bool(review.get("formal_candidate_ready"))
            and bool(review.get("manual_signoff_required"))
        ):
            updated = str(t_track_pre_review.get("generated_at") or "").strip() or _safe_mtime_iso(
                DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST
            )
            items.append(
                ManualReviewItem(
                    item_id=distribution_t_track_formal_pre_review_item_id(t_track_pre_review),
                    title="T轨手动入口预检提示",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="trading_plan",
                    summary=(
                        str(review.get("summary_line") or "").strip()
                        or "T轨手动入口已具备进入 formal_candidate 的受控试跑条件。"
                    ),
                    detail_hint=str(DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST).replace("\\", "/"),
                    action_hint=(
                        "建议：进入「交易计划」页查看 T轨 手动入口预检摘要；"
                        "09:00 自动正式修订已经在生产链固定运行；"
                        "这条提醒只说明页面手动补跑入口是否放开，不需要你给自动入口签字，也不允许手工绕过护栏直切 formal_active。"
                    ),
                )
            )

    # 10) D轨 formal pre-review：已具备进入人工正式复核的解释层条件
    d_track_pre_review = _read_json(DISTRIBUTION_D_TRACK_FORMAL_PRE_REVIEW_LAST)
    if isinstance(d_track_pre_review, dict) and d_track_pre_review:
        review = (
            d_track_pre_review.get("review_summary")
            if isinstance(d_track_pre_review.get("review_summary"), dict)
            else {}
        )
        if bool(review.get("ready_for_manual_formal_review")) and bool(review.get("manual_signoff_required")):
            updated = str(d_track_pre_review.get("generated_at") or "").strip() or _safe_mtime_iso(
                DISTRIBUTION_D_TRACK_FORMAL_PRE_REVIEW_LAST
            )
            items.append(
                ManualReviewItem(
                    item_id=distribution_d_track_formal_pre_review_item_id(d_track_pre_review),
                    title="D轨 formal pre-review 待人工解释复核",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="rl_research",
                    summary=(
                        str(review.get("summary_line") or "").strip()
                        or "D轨已具备进入人工正式复核的只读条件。"
                    ),
                    detail_hint=str(DISTRIBUTION_D_TRACK_FORMAL_PRE_REVIEW_LAST).replace("\\", "/"),
                    action_hint=(
                        "建议：进入「RL研究专项」页查看 D轨 formal pre-review；"
                        "当前只允许把它作为人工解释层复核输入，不允许直接接 held/exit 正式执行链。"
                    ),
                )
            )

    # 11) R轨 isolated training result readout：首轮隔离训练结果待人工复核
    r_track_result = _read_json(DISTRIBUTION_R_TRACK_ISOLATED_TRAINING_RESULT_READOUT_LAST)
    if isinstance(r_track_result, dict) and r_track_result:
        review = (
            r_track_result.get("review_summary")
            if isinstance(r_track_result.get("review_summary"), dict)
            else {}
        )
        if bool(review.get("ready_for_manual_result_review")):
            updated = str(r_track_result.get("generated_at") or "").strip() or _safe_mtime_iso(
                DISTRIBUTION_R_TRACK_ISOLATED_TRAINING_RESULT_READOUT_LAST
            )
            ready_for_expansion = bool(review.get("ready_for_expansion_discussion"))
            items.append(
                ManualReviewItem(
                    item_id=distribution_r_track_isolated_training_result_item_id(r_track_result),
                    title="R轨 isolated training result 待人工复核",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="rl_research",
                    summary=(
                        str(review.get("summary_line") or "").strip()
                        or "R轨首轮 isolated training result 已具备人工复核条件。"
                    ),
                    detail_hint=str(DISTRIBUTION_R_TRACK_ISOLATED_TRAINING_RESULT_READOUT_LAST).replace(
                        "\\", "/"
                    ),
                    action_hint=(
                        "建议：进入「RL研究专项」页查看 stable/trend 隔离结果与隔离边界；"
                        + (
                            "当前可以讨论是否扩圈，但仍不得读成正式 RL promotion/cutover。"
                            if ready_for_expansion
                            else "当前只允许人工结果复核，不得读成正式 RL promotion/cutover。"
                        )
                    ),
                )
            )

    # 12) Phase 5 分轨门槛：已具备下一步人工研究复核条件的轨
    phase5_gate_review = _read_json(DISTRIBUTION_PHASE5_GATE_REVIEW_LAST)
    if isinstance(phase5_gate_review, dict) and phase5_gate_review:
        summary = (
            phase5_gate_review.get("summary")
            if isinstance(phase5_gate_review.get("summary"), dict)
            else {}
        )
        track_reviews = (
            phase5_gate_review.get("track_reviews")
            if isinstance(phase5_gate_review.get("track_reviews"), dict)
            else {}
        )
        ready_tracks = _clean_string_list(summary.get("ready_for_manual_review_tracks"))
        for track_id in ready_tracks:
            track_review = track_reviews.get(track_id) if isinstance(track_reviews.get(track_id), dict) else {}
            track_label = _label_distribution_track(track_id)
            updated = str(phase5_gate_review.get("generated_at") or "").strip() or _safe_mtime_iso(
                DISTRIBUTION_PHASE5_GATE_REVIEW_LAST
            )
            summary_line = str(track_review.get("summary_line") or "").strip() or str(summary.get("summary_line") or "").strip()
            promotion_view = str(track_review.get("promotion_view") or "").strip()
            items.append(
                ManualReviewItem(
                    item_id=distribution_phase5_track_manual_review_item_id(
                        payload=phase5_gate_review,
                        track_id=track_id,
                    ),
                    title=f"Phase 5：{track_label} 待人工研究复核",
                    status="pending",
                    severity="warning",
                    updated_at_utc=updated,
                    page_key="promotion_review",
                    summary=(
                        f"{summary_line or f'{track_label} 已具备进入下一步人工研究复核的条件。'}"
                        + (f"（promotion_view={promotion_view}）" if promotion_view else "")
                    ),
                    detail_hint=str(DISTRIBUTION_PHASE5_GATE_REVIEW_LAST).replace("\\", "/"),
                    action_hint=(
                        "建议：进入「晋升审核」页查看 Phase 5 分轨门槛摘要；"
                        "当前只允许人工判断是否进入下一步研究复核，不允许把本提醒读成正式晋级、正式放行或自动接线。"
                    ),
                )
            )

    return items


def _summarize_team_seat_feedback_snapshot(payload: dict[str, Any] | None) -> str:
    obj = payload if isinstance(payload, dict) else {}
    inputs = obj.get("inputs") if isinstance(obj.get("inputs"), dict) else {}
    trader_evidence_window_end = (
        inputs.get("trader_evidence_window_end")
        if isinstance(inputs.get("trader_evidence_window_end"), dict)
        else {}
    )
    default_trader_evidence = (
        trader_evidence_window_end.get("default")
        if isinstance(trader_evidence_window_end.get("default"), dict)
        else {}
    )
    plan_diag = inputs.get("plan_diagnostics_window_end") if isinstance(inputs.get("plan_diagnostics_window_end"), dict) else {}
    by_trader = plan_diag.get("by_trader") if isinstance(plan_diag.get("by_trader"), dict) else {}
    default_node = by_trader.get("default") if isinstance(by_trader.get("default"), dict) else {}
    diagnostics = default_node.get("diagnostics") if isinstance(default_node.get("diagnostics"), dict) else {}
    team_budget = diagnostics.get("team_seat_budget_summary") if isinstance(diagnostics.get("team_seat_budget_summary"), dict) else {}
    per_trader = (
        default_trader_evidence.get("seat_state_snapshot_summary_by_trader")
        if isinstance(default_trader_evidence.get("seat_state_snapshot_summary_by_trader"), dict)
        else {}
    )
    limited = int(team_budget.get("limited_seat_count") or 0)
    frozen = int(team_budget.get("frozen_seat_count") or 0)
    affected: list[str] = []
    for trader_key, info in per_trader.items():
        if not isinstance(info, dict):
            continue
        status = str(info.get("status") or "").strip().lower()
        if status in {"limited", "frozen"}:
            affected.append(str(trader_key))
    summary = f"受限={limited}，冻结={frozen}"
    if affected:
        affected_labels = [_label_trader(x) for x in affected[:4] if str(x).strip()]
        if affected_labels:
            summary += " | 受影响席位=" + "、".join(affected_labels)
    window_end = str(obj.get("window_end") or "").strip()
    if window_end:
        summary += f" | 窗口结束={window_end}"
    phase25_summary = _summarize_phase25_profitability_snapshot(obj)
    if phase25_summary:
        summary += " | " + phase25_summary
    return summary



def _summarize_phase25_profitability_snapshot(payload: dict[str, Any] | None) -> str:
    obj = payload if isinstance(payload, dict) else {}
    inputs = obj.get("inputs") if isinstance(obj.get("inputs"), dict) else {}
    plan_diag = inputs.get("plan_diagnostics_window_end") if isinstance(inputs.get("plan_diagnostics_window_end"), dict) else {}
    by_trader = plan_diag.get("by_trader") if isinstance(plan_diag.get("by_trader"), dict) else {}
    default_node = by_trader.get("default") if isinstance(by_trader.get("default"), dict) else {}
    diagnostics = default_node.get("diagnostics") if isinstance(default_node.get("diagnostics"), dict) else {}
    phase25 = diagnostics.get("phase25_verify_summary") if isinstance(diagnostics.get("phase25_verify_summary"), dict) else {}
    if not phase25:
        return ""
    offline = phase25.get("offline_eval_verify_summary") if isinstance(phase25.get("offline_eval_verify_summary"), dict) else {}
    readout = phase25.get("business_readout") if isinstance(phase25.get("business_readout"), dict) else {}
    bits: list[str] = []
    headline = str(readout.get("headline") or "").strip()
    if headline:
        bits.append(f"P2.5={headline}")
    beat_eq = int(offline.get("traders_beating_equal_weight") or 0)
    traders_total = int(offline.get("traders_total") or 0)
    if traders_total > 0:
        bits.append(f"跑赢基准={beat_eq}/{traders_total}")
    by_trader_offline = offline.get("by_trader") if isinstance(offline.get("by_trader"), dict) else {}
    winners: list[str] = []
    for trader_name in ["stable", "trend", "opportunistic", "explorer"]:
        item = by_trader_offline.get(trader_name) if isinstance(by_trader_offline.get(trader_name), dict) else {}
        decision = str(item.get("decision") or "").strip().lower()
        if decision == "pass":
            winners.append(str(trader_name))
    if winners:
        bits.append("当前跑赢席位=" + "、".join([_label_trader(x) for x in winners[:4]]))
    return " | ".join(bits)

def list_optional_review_snapshots() -> list[ManualReviewItem]:
    """列出"建议复核"的自动治理快照（不属于必须人工审批）。"""
    items: list[ManualReviewItem] = []

    # D1/D2 证据链完整性（facts-only；daily_workflow 有 fail-fast 护栏，这里只做"建议复核"可视化）
    d1d2_last = RUNTIME_DIR / "d1d2_evidence_chain_last.json"
    d1d2 = _read_json(d1d2_last)
    if d1d2 is not None:
        try:
            if summarize_d1d2_evidence_chain_issues is None:
                raise RuntimeError("d1d2 evidence chain summarizer unavailable")

            issues = summarize_d1d2_evidence_chain_issues(d1d2 if isinstance(d1d2, dict) else {})
            hard_failed = bool(issues.get("hard_failed"))
            hard_missing = list(issues.get("hard_missing") or [])
            warnings = list(issues.get("warnings") or [])
            as_of = str(issues.get("as_of_date") or "").strip()

            item_id = f"d1d2_evidence_chain_last:{as_of or str(d1d2.get('generated_at') or 'last')}"
            sev = "warning" if hard_failed else "info"
            status = "hard_fail" if hard_failed else "ok"
            summary = "D1/D2 证据链检查通过"
            if hard_failed:
                summary = "hard_missing=" + ",".join([str(x) for x in hard_missing])
            elif warnings:
                summary = "warnings=" + ",".join([str(x) for x in warnings])

            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title="D1/D2 证据链完整性（建议复核）",
                    status=status,
                    severity=sev,
                    updated_at_utc=str(d1d2.get("generated_at") or "").strip() or _safe_mtime_iso(d1d2_last),
                    page_key="system_introspection",
                    summary=summary,
                    detail_hint=str(d1d2_last).replace("\\", "/"),
                )
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            # Best-effort: show the file even if the summarizer import fails.
            items.append(
                ManualReviewItem(
                    item_id="d1d2_evidence_chain_last:last",
                    title="D1/D2 证据链完整性（建议复核）",
                    status="info",
                    severity="info",
                    updated_at_utc=str(d1d2.get("generated_at") or "").strip() or _safe_mtime_iso(d1d2_last),
                    page_key="system_introspection",
                    summary="已生成 d1d2_evidence_chain_last.json（建议复核）",
                    detail_hint=str(d1d2_last).replace("\\", "/"),
                )
            )

    # CandidateGeneration 治理快照（自动晋升/不影响生产选股链路）
    cg_last = RUNTIME_DIR / "candidate_generation_governance_last.json"
    cg = _read_json(cg_last)
    if cg is not None:
        as_of_date = str(cg.get("as_of_date") or "").strip()
        item_id = f"candidate_generation_governance_last:{as_of_date or 'last'}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="CandidateGeneration 治理（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=str(cg.get("generated_at") or "").strip() or _safe_mtime_iso(cg_last),
                page_key="system_introspection",
                summary=(
                    f"原因={str((cg.get('decision') or {}).get('reason') or '').strip()}"
                    if str((cg.get("decision") or {}).get("reason") or "").strip()
                    else "最近一次 CandidateGeneration 治理快照"
                ),
                detail_hint=str(cg_last).replace("\\", "/"),
            )
        )

    # 团队席位反馈（离线评估 window_end 只读摘要；建议复核）
    tp_eval = _read_json(TRADING_PLAN_OFFLINE_EVAL_LAST)
    if tp_eval is not None:
        generated_at = str(tp_eval.get("generated_at") or "").strip()
        item_id = f"team_seat_feedback_last:{str(tp_eval.get('window_end') or generated_at or 'last')}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="团队席位反馈（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=generated_at or _safe_mtime_iso(TRADING_PLAN_OFFLINE_EVAL_LAST),
                page_key="promotion_review",
                summary=_summarize_team_seat_feedback_snapshot(tp_eval),
                detail_hint=str(TRADING_PLAN_OFFLINE_EVAL_LAST).replace("\\", "/"),
            )
        )

    # Paper 自动进化（周频 apply/skip 回执，建议复核）
    pae_last = RUNTIME_DIR / "paper_active" / "paper_auto_evolution_last.json"
    pae = _read_json(pae_last)
    if pae is not None:
        item_id = f"paper_auto_evolution_last:{str(pae.get('window_end') or 'last')}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="Paper 自动进化（TradingPolicy）回执（建议复核）",
                status=str(pae.get("status") or "N/A"),
                severity="info",
                updated_at_utc=str(pae.get("generated_at") or "").strip() or _safe_mtime_iso(pae_last),
                page_key="promotion_review",
                summary=(
                    f"原因={str(pae.get('reason') or '').strip()}"
                    if str(pae.get("reason") or "").strip()
                    else (
                        f"结论={str(pae.get('decision') or '').strip()}"
                        if str(pae.get("decision") or "").strip()
                        else "paper 自动进化回执"
                    )
                ),
                detail_hint=str(pae_last).replace("\\", "/"),
            )
        )

    return items

