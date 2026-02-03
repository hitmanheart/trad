"""
文件路径：zui/services/manual_review_data_service.py
文件名：manual_review_data_service.py
主要功能/职责：为 Web UI 提供“人工审核中心”的数据读取与状态判断（只读事实优先；需要时写入审核确认 ack）。

说明：
- 本模块不改变任何生产交易行为；仅聚合各域的“需要人工介入/建议复核”的落盘事实（SSOT）。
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
    paper_auto_evolution_item_id,
    promotion_evidence_autogen_preview_item_id,
    promotion_evidence_item_id,
)

RUNTIME_DIR = Path("runtime_data")

# ---- TradeGate: 离线对照报告（对比 preview recommendation vs backtest/实际表现） ----
TRADE_GATE_OFFLINE_COMPARE_LAST = RUNTIME_DIR / "trade_gate_offline_compare_last.json"

# ---- MarketEnv: 自动回滚需要人工审批的事件（pending） ----
MARKET_ENV_ROLLBACK_APPROVAL_LAST = RUNTIME_DIR / "market_env_auto_rollback_last.json"

# ---- StockSelection: MoE shadow 周对照报告（建议纳入/建议废弃提示） ----
STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST = (
    RUNTIME_DIR / "stock_selection_moe_weekly_compare_last.json"
)

# ---- TradingPlan: 晋升/切换证据（例如 cap_factor governed artifacts 是否值得进入下一阶段） ----
PROMOTION_EVIDENCE_LAST = RUNTIME_DIR / "promotion_evidence_last.json"

# ---- Paper lane: TradingPolicy 自动进化（强流程：必须人工 ack 才可 apply） ----
PAPER_AUTO_EVOLUTION_LAST = RUNTIME_DIR / "paper_active" / "paper_auto_evolution_last.json"

# ---- 审核确认（避免忘记人工介入） ----
MANUAL_REVIEW_ACK_PATH = RUNTIME_DIR / "manual_review_ack.json"
PROMOTION_ACK_HISTORY_JSONL = RUNTIME_DIR / "promotion_ack_history.jsonl"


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
    except Exception:
        return None


def _safe_mtime_iso(path: Path) -> str | None:
    try:
        if not path.exists():
            return None
        ts = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        return ts.replace(microsecond=0).isoformat()
    except Exception:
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
            summary = reason or "MarketEnv 自动回滚需要人工审批（pending）"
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

    # 只返回“待审核”；已 ack 的由 UI 决定是否隐藏（避免在数据未更新时误删提醒）

    # 3) StockSelection: MoE shadow 周对照报告（仅当建议“纳入生产/废弃”时提示需要人工介入）
    ss_cmp = _read_json(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST)
    if ss_cmp is not None:
        rec = ss_cmp.get("recommendation") if isinstance(ss_cmp.get("recommendation"), dict) else {}
        decision = str(rec.get("decision") or "").strip().lower()
        if decision in {"propose_promote", "propose_deprecate"}:
            report_id = (
                str(ss_cmp.get("generated_at") or "").strip()
                or _safe_mtime_iso(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST)
                or "last"
            )
            item_id = f"stock_selection_moe_weekly_compare:{report_id}"
            updated = str(ss_cmp.get("generated_at") or "").strip() or _safe_mtime_iso(
                STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST
            )
            severity = "warning" if decision == "propose_promote" else "error"
            title = "选股 MoE shadow 周对照：建议申请纳入生产" if decision == "propose_promote" else "选股 MoE shadow 周对照：建议考虑废弃/降级"
            summary = str(rec.get("reason") or "").strip() or "存在新的 MoE 周对照结论（需人工确认）"
            items.append(
                ManualReviewItem(
                    item_id=item_id,
                    title=title,
                    status="pending",
                    severity=severity,
                    updated_at_utc=updated,
                    page_key="stock_selection_moe_weekly_compare",
                    summary=summary,
                    detail_hint=str(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST).replace("\\", "/"),
                )
            )

    # 4) TradingPlan: 晋升/切换证据（facts-only；需要人工确认 ack，不触发自动切换）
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
            summary = reason or "存在新的晋升/切换证据（需人工确认）"
            if decision2 == "propose_pause_and_investigate":
                severity = "error"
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
                )
            )

        # AutoGen preview lane recommendation (shadow consumption)
        rec_ap = (
            pe.get("autogen_preview_recommendation")
            if isinstance(pe.get("autogen_preview_recommendation"), dict)
            else {}
        )
        status3 = str(rec_ap.get("status") or "").strip().lower() or "unknown"
        decision3 = str(rec_ap.get("decision") or "").strip().lower()
        if status3 in {"pending_review"} and decision3 in {
            "propose_promote_autogen_preview",
            "propose_keep_default",
            "propose_pause_and_investigate",
        }:
            item_id = promotion_evidence_autogen_preview_item_id(pe)
            updated = str(pe.get("generated_at") or "").strip() or _safe_mtime_iso(PROMOTION_EVIDENCE_LAST)
            reason = str(rec_ap.get("reason") or "").strip()
            summary = reason or "存在新的 AutoGen preview 晋升证据（需人工确认）"
            if decision3 == "propose_pause_and_investigate":
                severity = "error"
            else:
                severity = "warning" if decision3 == "propose_promote_autogen_preview" else "info"
            title = (
                "TradingPlan 晋升证据：建议纳入 AutoGen preview"
                if decision3 == "propose_promote_autogen_preview"
                else "TradingPlan 晋升证据：AutoGen preview 建议保持默认"
            )
            if decision3 == "propose_pause_and_investigate":
                title = "TradingPlan 晋升证据：AutoGen preview 建议暂停并排查"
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
                )
            )

    return items


def list_optional_review_snapshots() -> list[ManualReviewItem]:
    """列出“建议复核”的自动治理快照（不属于必须人工审批）。"""
    items: list[ManualReviewItem] = []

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
                summary=str((cg.get("decision") or {}).get("reason") or "").strip()
                or "最近一次 CandidateGeneration 治理快照",
                detail_hint=str(cg_last).replace("\\", "/"),
            )
        )

    # MoE Canary 治理快照（自动回滚 champion）
    moe_last = RUNTIME_DIR / "moe_canary_last.json"
    moe = _read_json(moe_last)
    if moe is not None:
        as_of_date = str(moe.get("as_of_date") or "").strip()
        item_id = f"moe_canary_last:{as_of_date or 'last'}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="MoE Canary 治理（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=str(moe.get("generated_at") or "").strip() or _safe_mtime_iso(moe_last),
                page_key="system_introspection",
                summary=str(moe.get("decision") or "").strip() or "最近一次 MoE Canary 治理快照",
                detail_hint=str(moe_last).replace("\\", "/"),
            )
        )

    # StockSelection MoE shadow 周对照报告（常态为“建议复核”，仅当推荐动作触发时才进入待审核）
    ss_cmp = _read_json(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST)
    if ss_cmp is not None:
        gen = str(ss_cmp.get("generated_at") or "").strip()
        item_id = f"stock_selection_moe_weekly_compare_last:{gen or 'last'}"
        rec = ss_cmp.get("recommendation") if isinstance(ss_cmp.get("recommendation"), dict) else {}
        decision = str(rec.get("decision") or "").strip() or "keep_shadow"
        summary = f"decision={decision}"
        reason = str(rec.get("reason") or "").strip()
        if reason:
            summary += f" | reason={reason}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="选股 MoE shadow 周对照（建议复核）",
                status="info",
                severity="info",
                updated_at_utc=gen or _safe_mtime_iso(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST),
                page_key="stock_selection_moe_weekly_compare",
                summary=summary,
                detail_hint=str(STOCK_SELECTION_MOE_WEEKLY_COMPARE_LAST).replace("\\", "/"),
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
                summary=str(pae.get("reason") or "").strip()
                or str(pae.get("decision") or "").strip()
                or "paper 自动进化回执",
                detail_hint=str(pae_last).replace("\\", "/"),
            )
        )

    # Paper AutoGen 晋升回执（建议复核）
    pap_last = RUNTIME_DIR / "paper_active" / "paper_autogen_promotion_last.json"
    pap = _read_json(pap_last)
    if pap is not None:
        item_id = f"paper_autogen_promotion_last:{str(pap.get('window_end') or 'last')}"
        items.append(
            ManualReviewItem(
                item_id=item_id,
                title="Paper AutoGen 晋升回执（建议复核）",
                status=str(pap.get("decision") or "N/A"),
                severity="info",
                updated_at_utc=str(pap.get("generated_at") or "").strip() or _safe_mtime_iso(pap_last),
                page_key="promotion_review",
                summary=str(pap.get("reason") or "").strip() or "paper AutoGen 晋升回执",
                detail_hint=str(pap_last).replace("\\", "/"),
            )
        )

    return items
