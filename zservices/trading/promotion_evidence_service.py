"""
文件路径：zservices/trading/promotion_evidence_service.py
文件名：promotion_evidence_service.py
主要功能/职责：从 TradingPlan 离线评估 SSOT 生成“晋升/切换建议”的可回放证据（facts-only），供人工审核(ack)。

设计约束（来自 DESIGN.md）：
- 本模块只读取本地 SSOT（runtime_data/*.json），不触网取数；
- 只输出“证据与建议”，不改变任何生产交易行为（不做自动切换/不做 enforce）；
- 建议必须可回放：记录输入来源、窗口、统计汇总与缺失原因。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RUNTIME_DIR = Path("runtime_data")
OFFLINE_EVAL_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"

OUT_LAST = RUNTIME_DIR / "promotion_evidence_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "promotion_evidence_history"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_float(x: Any) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None


@dataclass(frozen=True)
class TraderCompareRow:
    trader_type: str
    horizon_used: int | None
    cand_ret: float | None
    gov_ret: float | None
    eq_ret: float | None
    gov_minus_cand_ret: float | None
    gov_minus_eq_ret: float | None
    cand_minus_eq_ret: float | None
    reason: str


def _pick_metrics(
    *,
    results: dict[str, Any],
    trader_type: str,
    preferred_horizon: int,
) -> tuple[int | None, dict[str, Any] | None]:
    for h in (preferred_horizon, 60, 20, 5):
        key = f"{trader_type}__{int(h)}"
        item = results.get(key)
        if isinstance(item, dict):
            return int(h), item
    return None, None


def _extract_metrics(item: dict[str, Any], *, block_key: str) -> dict[str, Any] | None:
    blk = item.get(block_key)
    if not isinstance(blk, dict):
        return None
    m = blk.get("metrics")
    return m if isinstance(m, dict) else None


def _extract_eq_metrics(item: dict[str, Any]) -> dict[str, Any] | None:
    base = item.get("baselines")
    if not isinstance(base, dict):
        return None
    eq = base.get("equal_weight")
    if not isinstance(eq, dict):
        return None
    m = eq.get("metrics")
    return m if isinstance(m, dict) else None


def generate_promotion_evidence_report(
    *,
    offline_eval_last_path: str | Path = OFFLINE_EVAL_LAST,
    preferred_horizon: int = 60,
    min_traders_with_governed: int = 2,
    write: bool = True,
) -> dict[str, Any]:
    """生成“是否考虑把 governed artifacts 纳入下一阶段 enforce 评估”的证据快照。

    注意：本函数只生成证据与建议（facts-only），不改变任何交易/执行行为。
    """

    src_path = Path(str(offline_eval_last_path))
    report = _try_read_json_dict(src_path)
    if report is None:
        raise RuntimeError(f"offline eval last missing/invalid: {src_path}")

    results = report.get("results")
    if not isinstance(results, dict) or not results:
        raise RuntimeError("offline eval last missing results")

    window_end = str(report.get("window_end") or "").strip() or None
    run_id = str(report.get("run_id") or "").strip() or None

    rows: list[TraderCompareRow] = []
    trader_types = ["stable", "trend", "opportunistic", "explorer"]
    for tt in trader_types:
        h_used, item = _pick_metrics(
            results=results, trader_type=tt, preferred_horizon=int(preferred_horizon)
        )
        if item is None:
            rows.append(
                TraderCompareRow(
                    trader_type=tt,
                    horizon_used=h_used,
                    cand_ret=None,
                    gov_ret=None,
                    eq_ret=None,
                    gov_minus_cand_ret=None,
                    gov_minus_eq_ret=None,
                    cand_minus_eq_ret=None,
                    reason="missing_result_item",
                )
            )
            continue

        cand = _extract_metrics(item, block_key="candidate")
        gov = _extract_metrics(item, block_key="candidate_governed")
        eq = _extract_eq_metrics(item)

        m_cand = cand if isinstance(cand, dict) and bool(cand.get("success")) else None
        m_gov = gov if isinstance(gov, dict) and bool(gov.get("success")) else None
        m_eq = eq if isinstance(eq, dict) and bool(eq.get("success")) else None

        cand_ret = _safe_float(m_cand.get("total_return") if m_cand else None)
        gov_ret = _safe_float(m_gov.get("total_return") if m_gov else None)
        eq_ret = _safe_float(m_eq.get("total_return") if m_eq else None)

        reason = ""
        if m_cand is None:
            reason = "candidate_missing_or_failed"
        elif m_eq is None:
            reason = "equal_weight_missing_or_failed"
        elif gov is None or (isinstance(gov, dict) and (gov.get("metrics") or {}).get("reason") == "governed_missing"):
            reason = "governed_missing"
        elif m_gov is None:
            reason = "governed_missing_or_failed"
        else:
            reason = "ok"

        gov_minus_cand = None
        gov_minus_eq = None
        cand_minus_eq = None
        if cand_ret is not None and gov_ret is not None:
            gov_minus_cand = float(gov_ret - cand_ret)
        if eq_ret is not None and gov_ret is not None:
            gov_minus_eq = float(gov_ret - eq_ret)
        if eq_ret is not None and cand_ret is not None:
            cand_minus_eq = float(cand_ret - eq_ret)

        rows.append(
            TraderCompareRow(
                trader_type=tt,
                horizon_used=h_used,
                cand_ret=cand_ret,
                gov_ret=gov_ret,
                eq_ret=eq_ret,
                gov_minus_cand_ret=gov_minus_cand,
                gov_minus_eq_ret=gov_minus_eq,
                cand_minus_eq_ret=cand_minus_eq,
                reason=reason,
            )
        )

    valid = [r for r in rows if r.gov_minus_cand_ret is not None]
    avg_gov_minus_cand = (
        sum(float(r.gov_minus_cand_ret or 0.0) for r in valid) / float(len(valid))
        if valid
        else None
    )

    recommendation: dict[str, Any] = {
        "status": "insufficient_data",
        "decision": "no_action",
        "reason": "",
        "min_traders_with_governed": int(min_traders_with_governed),
        "traders_with_governed": int(len(valid)),
    }
    if len(valid) < int(min_traders_with_governed):
        recommendation["reason"] = "insufficient_governed_metrics"
    else:
        recommendation["status"] = "pending_review"
        # 只给“建议复核方向”，不做强业务规则；是否进入 enforce 必须走发布级决策。
        if avg_gov_minus_cand is not None and avg_gov_minus_cand > 0:
            recommendation["decision"] = "propose_enforce_governed"
            recommendation["reason"] = "governed_outperforms_default_on_average"
        else:
            recommendation["decision"] = "propose_keep_default"
            recommendation["reason"] = "governed_not_better_than_default_on_average"
        recommendation["avg_gov_minus_cand_ret"] = avg_gov_minus_cand

    out: dict[str, Any] = {
        "run_id": f"promotion_evidence_{run_id or 'last'}",
        "generated_at": _utc_now_iso(),
        "inputs": {
            "offline_eval_last_path": str(src_path).replace("\\", "/"),
            "offline_eval_run_id": run_id,
            "offline_eval_window_end": window_end,
            "preferred_horizon": int(preferred_horizon),
        },
        "summary": {
            "avg_gov_minus_cand_ret": avg_gov_minus_cand,
            "traders_with_governed": int(len(valid)),
            "traders_total": int(len(rows)),
        },
        "rows": [r.__dict__ for r in rows],
        "recommendation": recommendation,
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        suffix = f"{(window_end or 'unknown')}_{(run_id or 'last')}".replace(":", "_")
        _safe_write_json(OUT_HIST_DIR / f"{suffix}_promotion_evidence.json", out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\", "/")

    return out


__all__ = ["generate_promotion_evidence_report", "OUT_LAST", "OUT_HIST_DIR"]
