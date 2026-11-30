"""
文件路径：zui/services/manual_review_data_service.py
文件名：manual_review_data_service.py
主要功能/职责：为 Web UI 提供"人工审核中心"的数据读取与状态判断（只读事实优先；需要时写入审核确认 ack）。

说明：
- 本模块不改变任何生产交易行为；仅聚合各域的"需要人工介入/建议复核"的落盘事实（SSOT）。
- SSOT 以 runtime_data 下的 JSON 为准；ack 单独写入 runtime_data/manual_review_ack.json。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from zservices.governance.manual_review_ack_service import (
    acknowledge as _acknowledge,
    is_acknowledged as _is_acknowledged,
)
from zservices.governance.manual_review_item_ids import (
    distribution_phase5_track_manual_review_item_id,
    distribution_t_track_formal_pre_review_item_id,
    paper_auto_evolution_item_id,
    promotion_evidence_item_id,
    stock_selector_auto_promotion_item_id,
    stock_selector_quality_repair_item_id,
)

JsonDict = dict[str, object]

_summarize_d1d2_evidence_chain_issues: Callable[[Mapping[str, object]], Mapping[str, object]] | None
try:
    from zservices.preflight.readout.index_service import (
        summarize_d1d2_evidence_chain_issues as _summarize_d1d2_evidence_chain_issues_impl,
    )
    _summarize_d1d2_evidence_chain_issues = _summarize_d1d2_evidence_chain_issues_impl
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _summarize_d1d2_evidence_chain_issues = None

RUNTIME_DIR = Path("runtime_data")
AI_TRADING_RETRO_ROOT = Path("ai_trading") / "runtime" / "retro"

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

# ---- Distribution risk tracks: research-only manual review prompts ----
DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST = (
    RUNTIME_DIR / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json"
)
DISTRIBUTION_PHASE5_GATE_REVIEW_LAST = (
    RUNTIME_DIR / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json"
)

# ---- Paper lane: TradingPolicy 自动进化（强流程：必须人工 ack 才可 apply） ----
PAPER_AUTO_EVOLUTION_LAST = RUNTIME_DIR / "paper_active" / "paper_auto_evolution_last.json"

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
}


def _label_trader(trader: object) -> str:
    key = str(trader or "").strip()
    return _TRADER_LABELS.get(key, key or "未知席位")


def _clean_string_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if str(item).strip()]


def _dict_or_empty(raw: object) -> JsonDict:
    if isinstance(raw, Mapping):
        return {str(key): item for key, item in raw.items()}
    return {}


def _list_or_empty(raw: object) -> list[object]:
    return list(raw) if isinstance(raw, list) else []


def _int_or_zero(raw: object) -> int:
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        try:
            return int(raw)
        except (ValueError, OverflowError):
            return 0
    if not isinstance(raw, str):
        return 0
    value = raw.strip()
    if not value:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _summarize_backtest_validity_for_review(backtest_validity: Mapping[str, object]) -> str:
    if not backtest_validity:
        return ""
    if not bool(backtest_validity.get("manual_review_required")):
        return ""

    reasons = _clean_string_list(backtest_validity.get("reasons"))
    symbols = _clean_string_list(backtest_validity.get("delisting_affected_symbols_sample"))[:5]
    delisting_count = _int_or_zero(backtest_validity.get("delisting_affected_count"))
    parts = ["回测有效性需要人工复核"]
    if reasons:
        parts.append(f"原因={','.join(reasons)}")
    if delisting_count > 0:
        parts.append(f"退市/非上市标的数={delisting_count}")
    if symbols:
        parts.append(f"样例={','.join(symbols)}")
    return "；".join(parts)


def _promotion_backtest_validity_review_line(payload: Mapping[str, object]) -> str:
    execution_sanity = _dict_or_empty(payload.get("execution_sanity"))
    by_trader = _dict_or_empty(execution_sanity.get("by_trader"))
    lines: list[str] = []
    for trader in sorted(by_trader.keys()):
        row = _dict_or_empty(by_trader.get(trader))
        validity = _dict_or_empty(row.get("backtest_validity"))
        line = _summarize_backtest_validity_for_review(validity)
        if line:
            lines.append(f"{_label_trader(trader)}：{line}")
    return "；".join(lines[:4])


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


def _read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return _dict_or_empty(obj) if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def load_ai_trading_retro_review(item: ManualReviewItem) -> tuple[JsonDict, JsonDict] | None:
    """只读打开已列出的周/月候选及其冻结证据，不执行审核或规则发布。"""
    if item.page_key != "manual_review" or not item.item_id.startswith("ai_trading_retro:"):
        return None
    try:
        path = Path(item.detail_hint or "").resolve()
        relative = path.relative_to(AI_TRADING_RETRO_ROOT.resolve())
    except (OSError, ValueError, RuntimeError):
        return None
    if (
        len(relative.parts) != 3
        or relative.parts[0] not in {"weekly", "monthly"}
        or relative.name != "review.validated.json"
        or item.item_id != f"ai_trading_retro:{relative.parts[1]}"
    ):
        return None
    review = _read_json(path)
    evidence = _read_json(path.parent / "evidence.json")
    manifest = _read_json(path.parent / "manifest.json")
    if not review or not evidence or not manifest:
        return None
    base = {key: value for key, value in evidence.items() if key != "evidence_sha256"}
    digest = hashlib.sha256(
        json.dumps(base, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    period = _dict_or_empty(evidence.get("period"))
    if (
        manifest.get("ai_review_status") != "validated"
        or manifest.get("status") != "ready"
        or period != _dict_or_empty(manifest.get("period"))
        or period.get("kind") != relative.parts[0]
        or period.get("key") != relative.parts[1]
        or review.get("period_kind") != period.get("kind")
        or review.get("period_key") != period.get("key")
        or review.get("status") != "ready"
        or _dict_or_empty(evidence.get("forward_evaluation")).get("status") != "ready"
        or any(obj.get("evidence_sha256") != digest for obj in (review, evidence, manifest))
    ):
        return None
    return review, evidence


def _safe_mtime_iso(path: Path) -> str | None:
    try:
        if not path.exists():
            return None
        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return ts.replace(microsecond=0).isoformat()
    except (OSError, ValueError, OverflowError):
        return None


def _load_ack() -> JsonDict:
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


def get_ack_info(*, item_id: str) -> JsonDict | None:
    """Best-effort ack detail for UI display (facts-only; no behavior changes)."""
    try:
        obj = _load_ack()
        ack = obj.get("ack")
        if not isinstance(ack, dict):
            return None
        ent = ack.get(str(item_id))
        return _dict_or_empty(ent) if isinstance(ent, dict) else None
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
        rec = _dict_or_empty(pe.get("recommendation"))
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
            validity_line = _promotion_backtest_validity_review_line(pe)
            if validity_line:
                summary = f"{summary}；{validity_line}"
            if decision2 == "propose_pause_and_investigate":
                severity = "error"
                action_hint = (
                    "建议：先排查原因（常见：证据缺失、门禁失败、数据覆盖问题、计划产物缺失）；"
                    "必要时先补齐数据/计划产物，再复跑证据链。"
                )
                if validity_line:
                    action_hint = (
                        "建议：先核对回测有效性里列出的退市/非上市标的样例；"
                        "确认数据生命周期与复权事实后，再决定是否采信该窗口收益。"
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
        decision = _dict_or_empty(pae.get("decision"))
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
        decision = _dict_or_empty(auto_promotion.get("decision"))
        if bool(decision.get("auto_adopted")) and bool(decision.get("notice_ack_required", True)):
            item_id = stock_selector_auto_promotion_item_id(auto_promotion)
            updated = str(auto_promotion.get("generated_at") or "").strip() or _safe_mtime_iso(STOCK_SELECTOR_AUTO_PROMOTION_LAST)
            notice = _dict_or_empty(auto_promotion.get("notice"))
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
                    page_key="stock_selection_info",
                    summary=summary,
                    detail_hint=str(STOCK_SELECTOR_AUTO_PROMOTION_LAST).replace("\\", "/"),
                    action_hint="建议：进入「选股总览」查看当前正式版本、训练验证指标和已生效回执；确认后仅记录已知悉，不会阻塞或回退当前正式模型。",
                )
            )

    # 7) Selector quality repair：建议人工介入修 selector（只读编排报告）
    selector_quality_repair = _read_json(STOCK_SELECTOR_QUALITY_REPAIR_LAST)
    if isinstance(selector_quality_repair, dict) and selector_quality_repair:
        decision = _dict_or_empty(selector_quality_repair.get("decision"))
        if bool(decision.get("manual_review_required")):
            intervention_summary = _dict_or_empty(selector_quality_repair.get("intervention_summary"))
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

    # 8) T轨 formal pre-review：09:00 自动入口已在生产链接线；这里只保留手动入口提示
    t_track_pre_review = _read_json(DISTRIBUTION_T_TRACK_FORMAL_PRE_REVIEW_LAST)
    if isinstance(t_track_pre_review, dict) and t_track_pre_review:
        review = _dict_or_empty(t_track_pre_review.get("review_summary"))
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

    # 9) Phase 5 分轨门槛：已具备下一步人工研究复核条件的轨
    phase5_gate_review = _read_json(DISTRIBUTION_PHASE5_GATE_REVIEW_LAST)
    if isinstance(phase5_gate_review, dict) and phase5_gate_review:
        phase5_summary = _dict_or_empty(phase5_gate_review.get("summary"))
        track_reviews = _dict_or_empty(phase5_gate_review.get("track_reviews"))
        ready_tracks = _clean_string_list(phase5_summary.get("ready_for_manual_review_tracks"))
        for track_id in ready_tracks:
            track_review = _dict_or_empty(track_reviews.get(track_id))
            track_label = _label_distribution_track(track_id)
            updated = str(phase5_gate_review.get("generated_at") or "").strip() or _safe_mtime_iso(
                DISTRIBUTION_PHASE5_GATE_REVIEW_LAST
            )
            summary_line = (
                str(track_review.get("summary_line") or "").strip()
                or str(phase5_summary.get("summary_line") or "").strip()
            )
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

    # AI 交易体系候选：复用 performance-retro 已验证产物，只读提示，不自动发布规则。
    retro_root = AI_TRADING_RETRO_ROOT
    if retro_root.exists():
        validated = sorted(
            (path for kind in ("weekly", "monthly") for path in retro_root.glob(f"{kind}/*/review.validated.json")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for path in validated:
            payload = _read_json(path)
            if not isinstance(payload, dict):
                continue
            proposals = payload.get("proposals")
            count = len(proposals) if isinstance(proposals, list) else 0
            if count <= 0:
                continue
            item = ManualReviewItem(
                item_id=f"ai_trading_retro:{path.parent.name}",
                title="AI 交易规则候选（只读审核）",
                status="pending",
                severity="warning",
                updated_at_utc=str(payload.get("generated_at") or "").strip() or _safe_mtime_iso(path),
                page_key="manual_review",
                summary=f"performance-retro 已验证候选 {count} 条；请查看证据、反例和回滚条件后决定。",
                detail_hint=str(path).replace("\\", "/"),
            )
            loaded = load_ai_trading_retro_review(item)
            if loaded is not None and loaded[0] == payload:
                items.append(item)

    return items


def _summarize_team_seat_feedback_snapshot(payload: Mapping[str, object] | None) -> str:
    obj = payload if isinstance(payload, dict) else {}
    inputs = _dict_or_empty(obj.get("inputs"))
    trader_evidence_window_end = _dict_or_empty(inputs.get("trader_evidence_window_end"))
    default_trader_evidence = _dict_or_empty(trader_evidence_window_end.get("default"))
    plan_diag = _dict_or_empty(inputs.get("plan_diagnostics_window_end"))
    by_trader = _dict_or_empty(plan_diag.get("by_trader"))
    default_node = _dict_or_empty(by_trader.get("default"))
    diagnostics = _dict_or_empty(default_node.get("diagnostics"))
    team_budget = _dict_or_empty(diagnostics.get("team_seat_budget_summary"))
    per_trader = _dict_or_empty(default_trader_evidence.get("seat_state_snapshot_summary_by_trader"))
    limited = _int_or_zero(team_budget.get("limited_seat_count"))
    frozen = _int_or_zero(team_budget.get("frozen_seat_count"))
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



def _summarize_phase25_profitability_snapshot(payload: Mapping[str, object] | None) -> str:
    obj = payload if isinstance(payload, dict) else {}
    inputs = _dict_or_empty(obj.get("inputs"))
    plan_diag = _dict_or_empty(inputs.get("plan_diagnostics_window_end"))
    by_trader = _dict_or_empty(plan_diag.get("by_trader"))
    default_node = _dict_or_empty(by_trader.get("default"))
    diagnostics = _dict_or_empty(default_node.get("diagnostics"))
    phase25 = _dict_or_empty(diagnostics.get("phase25_verify_summary"))
    if not phase25:
        return ""
    offline = _dict_or_empty(phase25.get("offline_eval_verify_summary"))
    readout = _dict_or_empty(phase25.get("business_readout"))
    bits: list[str] = []
    headline = str(readout.get("headline") or "").strip()
    if headline:
        bits.append(f"P2.5={headline}")
    beat_eq = _int_or_zero(offline.get("traders_beating_equal_weight"))
    traders_total = _int_or_zero(offline.get("traders_total"))
    if traders_total > 0:
        bits.append(f"跑赢基准={beat_eq}/{traders_total}")
    by_trader_offline = _dict_or_empty(offline.get("by_trader"))
    winners: list[str] = []
    for trader_name in ["stable", "trend", "opportunistic", "explorer"]:
        item = _dict_or_empty(by_trader_offline.get(trader_name))
        decision = str(item.get("decision") or "").strip().lower()
        if decision == "pass":
            winners.append(str(trader_name))
    if winners:
        bits.append("当前跑赢席位=" + "、".join([_label_trader(x) for x in winners[:4]]))
    return " | ".join(bits)

def list_optional_review_snapshots(
    *,
    fair25d_report_path: str | Path | None = None,
) -> list[ManualReviewItem]:
    """列出"建议复核"的自动治理快照（不属于必须人工审批）。"""
    items: list[ManualReviewItem] = []

    # D1/D2 证据链完整性（facts-only；daily_workflow 有 fail-fast 护栏，这里只做"建议复核"可视化）
    d1d2_last = RUNTIME_DIR / "d1d2_evidence_chain_last.json"
    d1d2 = _read_json(d1d2_last)
    if d1d2 is not None:
        try:
            if _summarize_d1d2_evidence_chain_issues is None:
                raise RuntimeError("d1d2 evidence chain summarizer unavailable")

            issues = _summarize_d1d2_evidence_chain_issues(
                d1d2 if isinstance(d1d2, dict) else {}
            )
            hard_failed = bool(issues.get("hard_failed"))
            hard_missing = _list_or_empty(issues.get("hard_missing"))
            warnings = _list_or_empty(issues.get("warnings"))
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
        cg_decision = _dict_or_empty(cg.get("decision"))
        cg_reason = str(cg_decision.get("reason") or "").strip()
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="CandidateGeneration 治理（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=str(cg.get("generated_at") or "").strip() or _safe_mtime_iso(cg_last),
                page_key="system_introspection",
                summary=(
                    f"原因={cg_reason}" if cg_reason else "最近一次 CandidateGeneration 治理快照"
                ),
                detail_hint=str(cg_last).replace("\\", "/"),
            )
        )

    # 团队席位反馈只允许读取 current-incumbents fair25d；显式路径仅供隔离测试。
    resolved_fair25d_path = Path(fair25d_report_path) if fair25d_report_path is not None else None
    resolved_fair25d_payload: dict[str, object] | None = None
    if resolved_fair25d_path is None:
        try:
            from zservices.trading.trading_plan_generation_service import (
                resolve_current_research_fair25d_evidence,
            )

            fair25d_source = resolve_current_research_fair25d_evidence(
                as_of_date=datetime.now(timezone.utc).date().isoformat(),
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                evaluation_target_source="policy_raw_seat_local",
                horizon=25,
                primary_reason="manual_review_team_seat_feedback",
            )
            source_path = str(fair25d_source.get("offline_eval_report_path") or "").strip()
            if str(fair25d_source.get("status") or "") == "ok" and source_path:
                resolved_fair25d_path = Path(source_path)
                candidate_payload = fair25d_source.get("offline_eval_payload")
                if isinstance(candidate_payload, dict):
                    resolved_fair25d_payload = dict(candidate_payload)
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
            resolved_fair25d_path = None
    tp_eval = (
        resolved_fair25d_payload
        if resolved_fair25d_payload is not None
        else (_read_json(resolved_fair25d_path) if resolved_fair25d_path is not None else None)
    )
    if tp_eval is not None and resolved_fair25d_path is not None:
        generated_at = str(tp_eval.get("generated_at") or "").strip()
        item_id = f"team_seat_feedback_last:{str(tp_eval.get('window_end') or generated_at or 'last')}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="团队席位反馈（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=generated_at or _safe_mtime_iso(resolved_fair25d_path),
                page_key="promotion_review",
                summary=_summarize_team_seat_feedback_snapshot(tp_eval),
                detail_hint=str(resolved_fair25d_path).replace("\\", "/"),
            )
        )

    # Paper 自动进化（周频 apply/skip 回执，建议复核）
    pae_last = RUNTIME_DIR / "paper_active" / "paper_auto_evolution_last.json"
    pae = _read_json(pae_last)
    if pae is not None:
        item_id = f"paper_auto_evolution_last:{str(pae.get('window_end') or 'last')}"
        pae_decision = pae.get("decision")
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
                        f"结论={str(pae_decision or '').strip()}"
                        if str(pae_decision or "").strip()
                        else "paper 自动进化回执"
                    )
                ),
                detail_hint=str(pae_last).replace("\\", "/"),
            )
        )

    return items

