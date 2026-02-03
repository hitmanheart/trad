"""
文件路径：zservices/trading/paper_autogen_promotion_service.py
文件名：paper_autogen_promotion_service.py
主要功能/职责：paper lane 自动晋升（AutoGen champions）——基于 promotion_evidence（含 autogen preview 对照）
自动把“应当启用 AutoGen champion 信号”的决策落地到 runtime_data/paper_active/（可审计+可回滚）。

设计原则（与 DESIGN.md 对齐）：
- 只影响 paper（runtime_data/paper_active），不改写 git 跟踪的生产配置；
- 必须证据驱动：输入来自 runtime_data/promotion_evidence_last.json 与 runtime_data/autogen_champions_last.json；
- 必须可回滚/可审计：输出 last + history；
- 不触发外网，不发明 UI 业务规则。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_ack_service import is_acknowledged
from zservices.governance.manual_review_item_ids import promotion_evidence_autogen_preview_item_id

RUNTIME_DIR = Path("runtime_data")
ACTIVE_DIR = RUNTIME_DIR / "paper_active"
HIST_DIR = ACTIVE_DIR / "paper_autogen_promotion_history"

PROMOTION_EVIDENCE_LAST = RUNTIME_DIR / "promotion_evidence_last.json"
AUTOGEN_CHAMPIONS_LAST = RUNTIME_DIR / "autogen_champions_last.json"

# Active SSOT consumed by trading_plan_generation_service (paper-only override).
ACTIVE_OVERRIDE_PATH = ACTIVE_DIR / "trader_model_overrides.json"

# Receipt/decision SSOT (paper-only).
STATE_LAST_PATH = ACTIVE_DIR / "paper_autogen_promotion_last.json"

CONFIG_PATH = Path("config/system/paper_autogen_promotion_config.json")


def _now_utc_iso() -> str:
    # timezone-aware UTC (avoid datetime.utcnow() deprecation)
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    try:
        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        path.parent.mkdir(parents=True, exist_ok=True)
        AtomicFileWriter.write_text(
            path,
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            backup=False,
        )
    except Exception:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_config() -> dict[str, Any]:
    """Load static config (git-tracked). Missing file is allowed (fallback defaults)."""

    default: dict[str, Any] = {
        "schema_version": 1,
        "enabled": False,
        "scope": "paper_only",
        "schedule": "weekly_after_promotion_evidence",
        # Require enough traders to have autogen preview metrics before we auto-apply.
        "min_traders_with_autogen_preview": 3,
        # Per-trader gate: require preview to beat candidate by at least this margin.
        "min_ret_improve": 0.0,
        "min_fitness_improve": 0.0,
        # Apply mode:
        # - per_trader: promote only traders that pass per-trader gates
        # - all_or_nothing: promote all traders only if ALL pass
        "mode": "per_trader",
        "apply_overrides": True,
    }

    raw = _safe_read_json_dict(CONFIG_PATH)
    if isinstance(raw, dict) and raw:
        out = dict(default)
        out.update(dict(raw))
        return out
    return dict(default)


@dataclass(frozen=True)
class _Row:
    trader_type: str
    autogen_preview_minus_cand_ret: float | None
    autogen_preview_minus_cand_fitness: float | None
    reason: str


def _parse_rows(payload: dict[str, Any]) -> list[_Row]:
    rows_raw = payload.get("rows")
    if not isinstance(rows_raw, list):
        return []
    out: list[_Row] = []
    for r in rows_raw:
        if not isinstance(r, dict):
            continue
        tt = str(r.get("trader_type") or "").strip().lower()
        if not tt:
            continue
        try:
            dret = r.get("autogen_preview_minus_cand_ret")
            dret_f = float(dret) if dret is not None else None
        except Exception:
            dret_f = None
        try:
            df = r.get("autogen_preview_minus_cand_fitness")
            df_f = float(df) if df is not None else None
        except Exception:
            df_f = None
        reason = str(r.get("reason") or "")
        out.append(
            _Row(
                trader_type=tt,
                autogen_preview_minus_cand_ret=dret_f,
                autogen_preview_minus_cand_fitness=df_f,
                reason=reason,
            )
        )
    return out


def maybe_apply_paper_autogen_promotion(*, write: bool = True) -> dict[str, Any]:
    """Apply AutoGen champion overrides to paper lane when evidence gates pass.

    Returns a decision payload (apply/skip + reasons + pointers).
    """

    cfg = _load_config()
    enabled = bool(cfg.get("enabled"))

    run_id = uuid.uuid4().hex[:10]
    out: dict[str, Any] = {
        "run_id": f"paper_autogen_promotion_{run_id}",
        "generated_at": _now_utc_iso(),
        "status": "skipped",
        "decision": "no_action",
        "reason": "",
        "config": {
            "enabled": bool(enabled),
            "mode": str(cfg.get("mode") or "per_trader"),
            "min_traders_with_autogen_preview": int(cfg.get("min_traders_with_autogen_preview") or 0),
            "min_ret_improve": float(cfg.get("min_ret_improve") or 0.0),
            "min_fitness_improve": float(cfg.get("min_fitness_improve") or 0.0),
        },
    }

    if not enabled:
        out["reason"] = "disabled"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    pe = _safe_read_json_dict(PROMOTION_EVIDENCE_LAST)
    if not isinstance(pe, dict) or not pe:
        out["reason"] = "promotion_evidence_missing"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    out["inputs"] = {
        "promotion_evidence_path": str(PROMOTION_EVIDENCE_LAST).replace("\\", "/"),
        "promotion_evidence_run_id": str(pe.get("run_id") or ""),
    }

    ap = pe.get("autogen_preview_recommendation") if isinstance(pe.get("autogen_preview_recommendation"), dict) else {}
    decision = str(ap.get("decision") or "")
    status = str(ap.get("status") or "")
    blockers = ap.get("blockers") if isinstance(ap.get("blockers"), list) else []
    profit_gate = str(ap.get("profitability_gate_status") or "")
    exec_gate = str(ap.get("execution_sanity_status") or "")

    inputs = pe.get("inputs") if isinstance(pe.get("inputs"), dict) else {}
    window_end = inputs.get("offline_eval_window_end")
    if not isinstance(window_end, str) or not window_end.strip():
        window_end = None

    out["window_end"] = window_end
    out["autogen_preview_recommendation"] = {
        "status": status,
        "decision": decision,
        "reason": str(ap.get("reason") or ""),
        "profitability_gate_status": profit_gate,
        "execution_sanity_status": exec_gate,
        "blockers": list(blockers),
        "traders_with_autogen_preview": ap.get("traders_with_autogen_preview"),
        "min_traders_with_autogen_preview": ap.get("min_traders_with_autogen_preview"),
    }

    if decision != "propose_promote_autogen_preview":
        out["reason"] = "evidence_not_recommending_promote"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    if blockers:
        out["reason"] = f"blockers_present:{blockers[0]}"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    # Conservative: require profitability gate to pass; allow exec_sanity warn but not fail.
    if profit_gate and profit_gate != "pass":
        out["reason"] = f"profitability_gate_not_pass:{profit_gate}"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out
    if exec_gate and exec_gate == "fail":
        out["reason"] = "execution_sanity_fail"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    # Idempotency: if already applied for the same evidence, skip.
    prev = _safe_read_json_dict(STATE_LAST_PATH)
    if isinstance(prev, dict):
        try:
            if (
                str(prev.get("decision") or "") == "applied"
                and str((prev.get("inputs") or {}).get("promotion_evidence_run_id") or "") == str(pe.get("run_id") or "")
                and str(prev.get("window_end") or "") == str(window_end or "")
            ):
                out["reason"] = "already_applied_for_same_evidence"
                if write:
                    _atomic_write_json(STATE_LAST_PATH, out)
                return out
        except Exception:
            pass

    rows = _parse_rows(pe)

    min_tr = int(cfg.get("min_traders_with_autogen_preview") or 0)
    try:
        min_tr = int(ap.get("min_traders_with_autogen_preview") or min_tr)
    except Exception:
        min_tr = int(min_tr)

    eligible_rows = [r for r in rows if r.autogen_preview_minus_cand_ret is not None and r.reason == ""]
    out["evidence_summary"] = {
        "rows_total": int(len(rows)),
        "rows_eligible": int(len(eligible_rows)),
        "min_traders_with_autogen_preview": int(min_tr),
    }

    if len(eligible_rows) < int(min_tr):
        out["reason"] = "insufficient_trader_rows_with_autogen_preview"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    min_ret = float(cfg.get("min_ret_improve") or 0.0)
    min_fit = float(cfg.get("min_fitness_improve") or 0.0)

    def _row_pass(r: _Row) -> bool:
        if r.autogen_preview_minus_cand_ret is None:
            return False
        if float(r.autogen_preview_minus_cand_ret) < float(min_ret):
            return False
        if r.autogen_preview_minus_cand_fitness is not None and float(r.autogen_preview_minus_cand_fitness) < float(min_fit):
            return False
        return True

    passing = [r for r in eligible_rows if _row_pass(r)]
    mode = str(cfg.get("mode") or "per_trader")
    if mode == "all_or_nothing":
        if len(passing) != len(eligible_rows):
            out["reason"] = "not_all_traders_pass_gates"
            if write:
                _atomic_write_json(STATE_LAST_PATH, out)
            return out
        chosen = [r.trader_type for r in eligible_rows]
    else:
        chosen = [r.trader_type for r in passing]

    if not chosen:
        out["reason"] = "no_traders_pass_gates"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    champions = _safe_read_json_dict(AUTOGEN_CHAMPIONS_LAST)
    if not isinstance(champions, dict) or not champions:
        out["reason"] = "autogen_champions_missing"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    if str(champions.get("status") or "").lower() != "success":
        out["reason"] = f"autogen_champions_status:{champions.get('status')}"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out
    if champions.get("is_stub") is True:
        out["reason"] = "autogen_champions_is_stub"
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    by_tt = champions.get("champions_by_trader_type") if isinstance(champions.get("champions_by_trader_type"), dict) else {}

    overrides: dict[str, Any] = {}
    missing_champ: list[str] = []
    for tt in chosen:
        entry = by_tt.get(str(tt)) if isinstance(by_tt, dict) else None
        if not isinstance(entry, dict):
            missing_champ.append(str(tt))
            continue
        params = entry.get("parameters_summary")
        if not isinstance(params, dict) or not params:
            missing_champ.append(str(tt))
            continue
        overrides[str(tt)] = {
            "source": "autogen_champion",
            "strategy_id": str(entry.get("strategy_id") or ""),
            "parameters_summary": dict(params),
            "champions_run_id": str(champions.get("run_id") or ""),
            "champions_generated_at": str(champions.get("generated_at") or ""),
        }

    if missing_champ:
        out["reason"] = "missing_champion_for_some_traders"
        out["missing_champion_traders"] = sorted(list({str(x) for x in missing_champ if str(x)}))
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
        return out

    active_payload: dict[str, Any] = {
        "schema_version": 1,
        "enabled": True,
        "mode": "autogen_champion_override",
        "applied_at": _now_utc_iso(),
        "window_end": str(window_end or ""),
        "promotion_evidence_run_id": str(pe.get("run_id") or ""),
        "promotion_evidence_generated_at": str(pe.get("generated_at") or ""),
        "overrides": overrides,
    }

    # Step-2 强流程（paper-only）：需要人工 ack 才允许落地 paper_active override。
    required_item_id = promotion_evidence_autogen_preview_item_id(pe)
    acked = bool(is_acknowledged(item_id=required_item_id))
    out["manual_review"] = {
        "required": True,
        "item_id": str(required_item_id),
        "acked": bool(acked),
        "ack_service_ssot": "runtime_data/manual_review_ack.json",
    }
    if not acked:
        out["status"] = "pending_review"
        out["decision"] = "awaiting_manual_ack"
        out["reason"] = "awaiting_manual_ack"
        out["proposed"] = {
            "traders": sorted(list(overrides.keys())),
            "active_override_path": str(ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
        }
        if write:
            _atomic_write_json(STATE_LAST_PATH, out)
            try:
                ACTIVE_DIR.mkdir(parents=True, exist_ok=True)
                HIST_DIR.mkdir(parents=True, exist_ok=True)
                suffix = str(window_end or "unknown").replace(":", "_")
                hist = HIST_DIR / f"{suffix}_{run_id}_paper_autogen_promotion_pending.json"
                hist_payload = dict(out)
                hist_payload["active_override_snapshot"] = active_payload
                _atomic_write_json(hist, hist_payload)
            except Exception:
                pass
        return out

    out["status"] = "ok"
    out["decision"] = "applied"
    out["reason"] = "applied_paper_autogen_overrides"
    out["applied"] = {
        "traders": sorted(list(overrides.keys())),
        "active_override_path": str(ACTIVE_OVERRIDE_PATH).replace("\\", "/"),
    }

    if write and bool(cfg.get("apply_overrides", True)):
        ACTIVE_DIR.mkdir(parents=True, exist_ok=True)
        HIST_DIR.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(ACTIVE_OVERRIDE_PATH, active_payload)
        _atomic_write_json(STATE_LAST_PATH, out)
        try:
            suffix = str(window_end or "unknown").replace(":", "_")
            hist = HIST_DIR / f"{suffix}_{run_id}_paper_autogen_promotion.json"
            hist_payload = dict(out)
            hist_payload["active_override_snapshot"] = active_payload
            _atomic_write_json(hist, hist_payload)
        except Exception:
            pass

    return out


__all__ = [
    "PROMOTION_EVIDENCE_LAST",
    "AUTOGEN_CHAMPIONS_LAST",
    "ACTIVE_OVERRIDE_PATH",
    "STATE_LAST_PATH",
    "maybe_apply_paper_autogen_promotion",
]
