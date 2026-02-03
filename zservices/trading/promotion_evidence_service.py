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

from zcore.evaluation.fitness_policy import FitnessPolicyConfig, compute_trading_fitness
from zservices.preflight.paper_trading_feedback_service import (
    OUT_LAST_DEFAULT as PAPER_FEEDBACK_LAST,
    load_paper_feedback_gate_config,
)
from zservices.preflight.raw_snapshot_coverage_audit_service import OUT_LAST_DEFAULT as RAW_SNAPSHOT_COVERAGE_LAST

RUNTIME_DIR = Path("runtime_data")
OFFLINE_EVAL_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
OFFLINE_EVAL_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"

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


def _read_raw_snapshot_coverage_gate(*, path: Path) -> dict[str, Any]:
    """Facts-only gate input: raw snapshot coverage audit.

    Missing file should not hard-block: scheduler may not have produced it yet.
    """

    obj = _try_read_json_dict(path)
    if not isinstance(obj, dict) or not obj:
        return {"status": "missing", "missing_required_total": None, "generated_at": None}

    status = str(obj.get("status") or "unknown")
    summ = obj.get("summary") if isinstance(obj.get("summary"), dict) else {}
    missing_required_total = None
    try:
        if isinstance(summ, dict) and "missing_required_total" in summ:
            missing_required_total = int(summ.get("missing_required_total", 0) or 0)
    except Exception:
        missing_required_total = None

    return {
        "status": status,
        "missing_required_total": missing_required_total,
        "generated_at": obj.get("generated_at"),
    }


def _read_paper_trading_feedback_gate(*, path: Path) -> dict[str, Any]:
    """Facts-only gate input: paper trading feedback summary."""

    obj = _try_read_json_dict(path)
    if not isinstance(obj, dict) or not obj:
        return {"status": "missing"}

    paper = obj.get("paper") if isinstance(obj.get("paper"), dict) else {}
    summ = obj.get("summary") if isinstance(obj.get("summary"), dict) else {}
    mb = obj.get("metrics_basic") if isinstance(obj.get("metrics_basic"), dict) else {}

    out: dict[str, Any] = {
        "status": str(obj.get("status") or "unknown"),
        "generated_at": obj.get("generated_at"),
        "window_end": paper.get("window_end"),
        "plan_coverage_ratio": summ.get("plan_coverage_ratio"),
        "portfolio_days": summ.get("portfolio_days"),
        "metrics_basic_success": mb.get("success"),
        "paper_last_status": paper.get("paper_status"),
        "paper_last_reasons": paper.get("reasons") if isinstance(paper.get("reasons"), list) else [],
    }
    return out


def _safe_float(x: Any) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None


def _safe_int(x: Any) -> int | None:
    try:
        if x is None:
            return None
        return int(x)
    except Exception:
        return None


def _sorted_top_counts(d: dict[str, int], *, limit: int = 10) -> list[dict[str, Any]]:
    pairs = sorted([(str(k), int(v)) for k, v in (d or {}).items()], key=lambda kv: kv[1], reverse=True)
    out: list[dict[str, Any]] = []
    for k, v in pairs[: max(0, int(limit))]:
        if not k.strip() or int(v) <= 0:
            continue
        out.append({"key": k, "count": int(v)})
    return out


def _categorize_rejection_reason(reason: str) -> str:
    """Coarse mapping for human review; always keep raw reasons as SSOT."""

    r = str(reason or "").strip().lower()
    if not r:
        return "unknown"

    if "insufficient cash" in r or "cash" in r or "资金不足" in r:
        return "cash"
    if "t+1" in r or "shares bought today" in r or "t1" in r or "tplus1" in r:
        return "t_plus_1"
    if "multiple of 100" in r or "lot" in r or "一手" in r or "100" in r:
        return "lot_size"
    if "price limit" in r or "涨停" in r or "跌停" in r or "limit up" in r or "limit down" in r:
        return "price_limit"
    if "insufficient position" in r or "position" in r:
        return "position"
    if "invalid order" in r or "invalid" in r:
        return "invalid_order"

    return "other"


def _aggregate_rejection_reason_categories(rejection_reasons: dict[str, int]) -> dict[str, int]:
    out: dict[str, int] = {}
    for k, v in (rejection_reasons or {}).items():
        cat = _categorize_rejection_reason(str(k))
        out[cat] = int(out.get(cat, 0)) + int(_safe_int(v) or 0)
    return dict(sorted(out.items(), key=lambda kv: kv[1], reverse=True))


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if q <= 0:
        return float(min(values))
    if q >= 1:
        return float(max(values))
    vals = sorted(float(v) for v in values)
    pos = (len(vals) - 1) * float(q)
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    frac = float(pos - lo)
    return float(vals[lo] * (1.0 - frac) + vals[hi] * frac)


@dataclass(frozen=True)
class TraderCompareRow:
    trader_type: str
    horizon_used: int | None
    cand_ret: float | None
    gov_ret: float | None
    autogen_preview_ret: float | None
    eq_ret: float | None
    gov_minus_cand_ret: float | None
    gov_minus_eq_ret: float | None
    cand_minus_eq_ret: float | None
    autogen_preview_minus_cand_ret: float | None
    autogen_preview_minus_eq_ret: float | None
    # B-line (monitoring-only): unified fitness score derived from evidence metrics.
    cand_fitness: float | None
    gov_fitness: float | None
    autogen_preview_fitness: float | None
    eq_fitness: float | None
    gov_minus_cand_fitness: float | None
    gov_minus_eq_fitness: float | None
    cand_minus_eq_fitness: float | None
    autogen_preview_minus_cand_fitness: float | None
    autogen_preview_minus_eq_fitness: float | None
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


def _extract_execution_diagnostics(item: dict[str, Any], *, block_key: str) -> dict[str, Any] | None:
    cand = item.get(str(block_key))
    if not isinstance(cand, dict):
        return None
    diag = cand.get("execution_diagnostics")
    return diag if isinstance(diag, dict) else None


def _compute_execution_sanity(
    *,
    results: dict[str, Any],
    trader_types: list[str],
    preferred_horizon: int,
    block_key: str = "candidate",
    rejected_ratio_fail: float = 0.2,
    min_total_orders_for_ratio: int = 10,
) -> dict[str, Any]:
    """Summarize execution tradability/cost diagnostics from offline-eval SSOT (facts-only).

    Design goal: human-reviewable "pause vs continue" hint without inventing trading rules.
    """

    by_trader: dict[str, Any] = {}
    total_orders = 0
    total_rejected = 0
    total_cash_partial = 0
    rejection_reason_counts_overall: dict[str, int] = {}
    rejection_reason_categories_overall: dict[str, int] = {}
    any_warn = False
    any_fail = False

    for tt in trader_types:
        h_used, item = _pick_metrics(results=results, trader_type=tt, preferred_horizon=int(preferred_horizon))
        if not isinstance(item, dict):
            by_trader[tt] = {"status": "insufficient_data", "reason": "missing_result_item", "horizon_used": h_used}
            continue

        diag = _extract_execution_diagnostics(item, block_key=str(block_key))
        if not isinstance(diag, dict):
            by_trader[tt] = {
                "status": "insufficient_data",
                "reason": f"missing_execution_diagnostics:{block_key}",
                "horizon_used": h_used,
            }
            continue

        orders = diag.get("orders") if isinstance(diag.get("orders"), dict) else {}
        cost = diag.get("cost") if isinstance(diag.get("cost"), dict) else {}

        o_total = _safe_int(orders.get("total"))
        o_rejected = _safe_int(orders.get("rejected")) or 0
        o_cash_partial = _safe_int(orders.get("cash_constrained_partial_fill")) or 0

        rejected_ratio: float | None = None
        if isinstance(o_total, int) and o_total > 0:
            rejected_ratio = float(o_rejected) / float(o_total)
        cash_partial_ratio: float | None = None
        if isinstance(o_total, int) and o_total > 0:
            cash_partial_ratio = float(o_cash_partial) / float(o_total)

        rejection_reasons = orders.get("rejection_reasons") if isinstance(orders.get("rejection_reasons"), dict) else {}
        top_reasons: list[dict[str, Any]] = []
        if isinstance(rejection_reasons, dict):
            for k, v in rejection_reasons.items():
                kk = str(k).strip() or "unknown"
                vv = _safe_int(v) or 0
                rejection_reason_counts_overall[kk] = int(rejection_reason_counts_overall.get(kk, 0)) + int(vv)
            top_reasons = [{"reason": it["key"], "count": int(it["count"])} for it in _sorted_top_counts(rejection_reasons, limit=5)]

        rejection_reason_categories = (
            _aggregate_rejection_reason_categories(rejection_reasons)
            if isinstance(rejection_reasons, dict)
            else {}
        )
        for k, v in rejection_reason_categories.items():
            rejection_reason_categories_overall[k] = int(rejection_reason_categories_overall.get(k, 0)) + int(v)
        top_categories = _sorted_top_counts(rejection_reason_categories, limit=5)

        status = "pass"
        reason = "ok"
        if o_total is None:
            status = "insufficient_data"
            reason = "missing_orders_total"
        elif o_cash_partial > 0:
            # Cash constraint is usually a sizing/capital issue (not necessarily “untradable”).
            # Treat as WARN unless it is frequent enough to be a strong signal.
            cash_partial_fail = False
            if o_cash_partial >= 2:
                cash_partial_fail = True
            if (
                cash_partial_ratio is not None
                and o_total >= int(min_total_orders_for_ratio)
                and cash_partial_ratio >= 0.2
            ):
                cash_partial_fail = True
            if cash_partial_fail:
                status = "fail"
                reason = "cash_constrained_partial_fill_too_frequent"
            else:
                status = "warn"
                reason = "cash_constrained_partial_fill_present"
        elif rejected_ratio is not None and o_total >= int(min_total_orders_for_ratio) and rejected_ratio >= float(rejected_ratio_fail):
            status = "fail"
            reason = "rejected_ratio_too_high"
        elif isinstance(o_total, int) and o_total < int(min_total_orders_for_ratio) and o_rejected >= 2:
            # Small-sample fallback: when total orders are few, ratio-based gating is noisy.
            status = "fail"
            reason = "rejected_count_too_high"
        elif o_rejected > 0:
            status = "warn"
            reason = "rejected_orders_present"

        by_trader[tt] = {
            "status": status,
            "reason": reason,
            "horizon_used": h_used,
            "orders": {
                "total": o_total,
                "rejected": int(o_rejected),
                "cash_constrained_partial_fill": int(o_cash_partial),
                "rejected_ratio": rejected_ratio,
                "top_rejection_reasons": top_reasons,
                "rejection_reason_categories": rejection_reason_categories,
                "top_rejection_reason_categories": top_categories,
            },
            "cost": {
                "turnover": _safe_float(cost.get("turnover")),
                "fees_total": _safe_float(cost.get("fees_total")),
                "slippage_cost_abs": _safe_float(cost.get("slippage_cost_abs")),
            },
        }

        if isinstance(o_total, int):
            total_orders += int(o_total)
        total_rejected += int(o_rejected)
        total_cash_partial += int(o_cash_partial)
        any_warn = any_warn or (status == "warn")
        any_fail = any_fail or (status == "fail")

    if any_fail:
        overall_status = "fail"
    elif any_warn:
        overall_status = "warn"
    else:
        overall_status = "pass" if any(by_trader.get(tt, {}).get("status") == "pass" for tt in trader_types) else "insufficient_data"

    return {
        "facts_only": True,
        "status": overall_status,
        "config": {
            "preferred_horizon": int(preferred_horizon),
            "rejected_ratio_fail": float(rejected_ratio_fail),
            "min_total_orders_for_ratio": int(min_total_orders_for_ratio),
            "trader_types": list(trader_types),
        },
        "summary": {
            "orders_total": int(total_orders),
            "orders_rejected": int(total_rejected),
            "cash_constrained_partial_fill": int(total_cash_partial),
            "top_rejection_reasons": _sorted_top_counts(rejection_reason_counts_overall, limit=10),
            "top_rejection_reason_categories": _sorted_top_counts(rejection_reason_categories_overall, limit=10),
        },
        "by_trader": by_trader,
    }


def _compute_execution_sanity_calibration(
    *,
    reports: list[dict[str, Any]],
    trader_types: list[str],
    preferred_horizon: int,
    rejected_ratio_fail: float,
    min_total_orders_for_ratio: int,
) -> dict[str, Any]:
    """Summarize observed distributions from available offline-eval reports (facts-only).

    This helps humans decide whether thresholds are too strict/too loose, without adding
    runtime-only configs or hidden UI switches.
    """

    orders_totals: list[float] = []
    rejected_ratios: list[float] = []
    rejected_counts: list[float] = []
    cash_partial_flags = 0
    samples = 0
    diag_samples = 0
    rejection_reason_categories_overall: dict[str, int] = {}

    def _sort_key(r: dict[str, Any]) -> tuple[str, str]:
        return (str(r.get("window_end") or ""), str(r.get("_path") or ""))

    ordered = sorted([r for r in (reports or []) if isinstance(r, dict)], key=_sort_key)
    for rep in ordered:
        res = rep.get("results")
        if not isinstance(res, dict) or not res:
            continue
        for tt in trader_types:
            samples += 1
            _h_used, item = _pick_metrics(results=res, trader_type=tt, preferred_horizon=int(preferred_horizon))
            if not isinstance(item, dict):
                continue
            diag = _extract_execution_diagnostics(item, block_key="candidate")
            if not isinstance(diag, dict):
                continue
            diag_samples += 1
            orders = diag.get("orders") if isinstance(diag.get("orders"), dict) else {}
            o_total = _safe_int(orders.get("total"))
            o_rejected = _safe_int(orders.get("rejected")) or 0
            o_cash_partial = _safe_int(orders.get("cash_constrained_partial_fill")) or 0
            if o_cash_partial > 0:
                cash_partial_flags += 1

            if isinstance(o_total, int) and o_total >= 0:
                orders_totals.append(float(o_total))
                rejected_counts.append(float(o_rejected))
                if o_total > 0:
                    rejected_ratios.append(float(o_rejected) / float(o_total))

            rejection_reasons = orders.get("rejection_reasons") if isinstance(orders.get("rejection_reasons"), dict) else {}
            cats = _aggregate_rejection_reason_categories(rejection_reasons) if isinstance(rejection_reasons, dict) else {}
            for k, v in cats.items():
                rejection_reason_categories_overall[k] = int(rejection_reason_categories_overall.get(k, 0)) + int(v)

    return {
        "facts_only": True,
        "config": {
            "preferred_horizon": int(preferred_horizon),
            "trader_types": list(trader_types),
        },
        "thresholds_current": {
            "rejected_ratio_fail": float(rejected_ratio_fail),
            "min_total_orders_for_ratio": int(min_total_orders_for_ratio),
        },
        "observed": {
            "reports_seen": int(len(ordered)),
            "samples_total": int(samples),
            "samples_with_execution_diagnostics": int(diag_samples),
            "orders_total": {
                "count": int(len(orders_totals)),
                "p50": _percentile(orders_totals, 0.5),
                "p90": _percentile(orders_totals, 0.9),
            },
            "rejected_ratio": {
                "count": int(len(rejected_ratios)),
                "p50": _percentile(rejected_ratios, 0.5),
                "p90": _percentile(rejected_ratios, 0.9),
                "p95": _percentile(rejected_ratios, 0.95),
            },
            "rejected_count": {
                "count": int(len(rejected_counts)),
                "p50": _percentile(rejected_counts, 0.5),
                "p90": _percentile(rejected_counts, 0.9),
            },
            "cash_constrained_partial_fill_samples": int(cash_partial_flags),
            "top_rejection_reason_categories": _sorted_top_counts(rejection_reason_categories_overall, limit=10),
        },
    }


def _iter_offline_eval_history_reports(
    *, hist_dir: Path = OFFLINE_EVAL_HIST_DIR
) -> list[dict[str, Any]]:
    """Load offline-eval history reports (best-effort, facts-only)."""
    out: list[dict[str, Any]] = []
    try:
        if not hist_dir.exists() or not hist_dir.is_dir():
            return []
        for p in sorted(hist_dir.glob("*.json")):
            obj = _try_read_json_dict(p)
            if isinstance(obj, dict) and isinstance(obj.get("results"), dict):
                r = dict(obj)
                r["_path"] = str(p).replace("\\", "/")
                out.append(r)
    except Exception:
        return out
    return out


def _compute_profitability_gate(
    *,
    reports: list[dict[str, Any]],
    trader_types: list[str],
    horizons: list[int],
    min_weeks: int,
    epsilon_ret: float,
    block_key: str = "candidate",
    mean_key: str = "mean_cand_minus_eq_ret",
    reason_prefix: str = "candidate",
) -> dict[str, Any]:
    """Compute a conservative profitability gate using offline-eval history.

    Gate rule (conservative default):
    - For each required horizon, for the most recent N reports ("weeks"), the
      average(cand_total_return - equal_weight_total_return) across trader_types
      must be >= -epsilon_ret.
    - Missing data yields "insufficient_data".
    """
    horizons_i = [int(h) for h in horizons if int(h) > 0]
    if not horizons_i:
        return {"facts_only": True, "status": "insufficient_data", "reason": "no_horizons"}
    if min_weeks <= 0:
        return {"facts_only": True, "status": "insufficient_data", "reason": "invalid_min_weeks"}

    def _sort_key(r: dict[str, Any]) -> tuple[str, str]:
        return (str(r.get("window_end") or ""), str(r.get("_path") or ""))

    raw_ordered = sorted([r for r in reports if isinstance(r, dict)], key=_sort_key)

    def _try_parse_generated_at(r: dict[str, Any]) -> datetime | None:
        try:
            s = str(r.get("generated_at") or "").strip()
            if not s:
                return None
            # Be tolerant: allow both "Z" and "+00:00"
            s2 = s.replace("Z", "+00:00")
            return datetime.fromisoformat(s2)
        except Exception:
            return None

    # IMPORTANT: offline-eval history can contain multiple reports for the same
    # window_end (reruns). For profitability gates, we treat a "week" as a unique
    # window_end; duplicates must not inflate min_weeks.
    by_window_end: dict[str, dict[str, Any]] = {}
    for rep in raw_ordered:
        we = str(rep.get("window_end") or "").strip()
        if not we:
            continue
        prev = by_window_end.get(we)
        if prev is None:
            by_window_end[we] = rep
            continue
        t_new = _try_parse_generated_at(rep)
        t_old = _try_parse_generated_at(prev)
        if t_new is not None and t_old is not None:
            if t_new > t_old:
                by_window_end[we] = rep
            continue
        if t_new is not None and t_old is None:
            by_window_end[we] = rep
            continue
        if t_new is None and t_old is None:
            if str(rep.get("_path") or "") > str(prev.get("_path") or ""):
                by_window_end[we] = rep

    ordered = sorted(by_window_end.values(), key=_sort_key)

    by_horizon: dict[int, dict[str, Any]] = {}
    for h in horizons_i:
        weeks: list[dict[str, Any]] = []
        for rep in ordered:
            results = rep.get("results")
            if not isinstance(results, dict):
                continue
            window_end = str(rep.get("window_end") or "").strip() or None
            diffs: list[float] = []
            missing_traders: list[str] = []
            for tt in trader_types:
                key = f"{tt}__{int(h)}"
                item = results.get(key)
                if not isinstance(item, dict):
                    missing_traders.append(tt)
                    continue
                cand_m = _extract_metrics(item, block_key=str(block_key))
                eq_m = _extract_eq_metrics(item)
                if not (isinstance(cand_m, dict) and bool(cand_m.get("success"))):
                    missing_traders.append(tt)
                    continue
                if not (isinstance(eq_m, dict) and bool(eq_m.get("success"))):
                    missing_traders.append(tt)
                    continue
                cand_ret = _safe_float(cand_m.get("total_return"))
                eq_ret = _safe_float(eq_m.get("total_return"))
                if cand_ret is None or eq_ret is None:
                    missing_traders.append(tt)
                    continue
                diffs.append(float(cand_ret - eq_ret))

            mean_diff = (sum(diffs) / float(len(diffs))) if diffs else None
            weeks.append(
                {
                    "window_end": window_end,
                    mean_key: mean_diff,
                    "traders_used": int(len(diffs)),
                    "traders_missing": missing_traders,
                }
            )
        by_horizon[int(h)] = {"weeks": weeks}

    missing_horizons: list[int] = []
    failed_horizons: list[int] = []
    for h, payload in by_horizon.items():
        weeks = payload.get("weeks")
        if not isinstance(weeks, list) or not weeks:
            missing_horizons.append(int(h))
            continue
        valid = [w for w in weeks if isinstance(w, dict) and w.get(mean_key) is not None]
        if len(valid) < int(min_weeks):
            missing_horizons.append(int(h))
            continue
        tail = valid[-int(min_weeks) :]
        if any(float(w[mean_key]) < -float(epsilon_ret) for w in tail):  # type: ignore[arg-type]
            failed_horizons.append(int(h))

    if missing_horizons:
        status = "insufficient_data"
        reason = f"missing_required_weeks_or_data: horizons={missing_horizons}"
    elif failed_horizons:
        status = "fail"
        reason = f"{str(reason_prefix)}_worse_than_equal_weight: horizons={failed_horizons}"
    else:
        status = "pass"
        reason = "ok"

    return {
        "facts_only": True,
        "status": status,
        "reason": reason,
        "config": {
            "block_key": str(block_key),
            "mean_key": str(mean_key),
            "reason_prefix": str(reason_prefix),
            "min_weeks": int(min_weeks),
            "horizons": horizons_i,
            "epsilon_ret": float(epsilon_ret),
            "trader_types": list(trader_types),
        },
        "inputs": {
            "history_reports_total": int(len(raw_ordered)),
            "history_reports_unique_window_ends": int(len(ordered)),
            "dedupe_strategy": "max(generated_at) per window_end; fallback=_path",
        },
        "by_horizon": by_horizon,
        "history_reports_used": [
            {"window_end": str(r.get("window_end") or ""), "path": str(r.get("_path") or "")}
            for r in ordered[-max(0, min(50, len(ordered))) :]
        ],
    }


def generate_promotion_evidence_report(
    *,
    offline_eval_last_path: str | Path = OFFLINE_EVAL_LAST,
    offline_eval_history_dir: str | Path = OFFLINE_EVAL_HIST_DIR,
    preferred_horizon: int = 60,
    min_traders_with_governed: int = 2,
    min_traders_with_autogen_preview: int = 2,
    profit_gate_min_weeks: int = 4,
    profit_gate_horizons: list[int] | None = None,
    profit_gate_epsilon_ret: float = 0.0,
    execution_sanity_rejected_ratio_fail: float = 0.2,
    execution_sanity_min_total_orders_for_ratio: int = 10,
    paper_feedback_min_plan_coverage_ratio: float | None = None,
    paper_feedback_min_portfolio_days: int | None = None,
    paper_feedback_enforce_missing: bool | None = None,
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

    # Trader evidence completeness (facts-only): used to prevent promote decisions
    # based on metrics that cannot be replayed/audited.
    report_inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    trader_evidence_complete: bool | None = None
    if isinstance(report_inputs, dict) and "trader_evidence_complete" in report_inputs:
        trader_evidence_complete = bool(report_inputs.get("trader_evidence_complete"))
    trader_evidence_missing = (
        list(report_inputs.get("trader_evidence_missing_traders") or [])
        if isinstance(report_inputs, dict) and isinstance(report_inputs.get("trader_evidence_missing_traders"), list)
        else []
    )
    trader_evidence_window_end = (
        dict(report_inputs.get("trader_evidence_window_end") or {})
        if isinstance(report_inputs, dict) and isinstance(report_inputs.get("trader_evidence_window_end"), dict)
        else {}
    )

    # B-line (monitoring-only): unified fitness policy snapshot for UI/governance.
    # Phase-1: computed scores do NOT change recommendation logic.
    fitness_policy = FitnessPolicyConfig()

    # Paper feedback gate config (git-tracked). Missing file is allowed.
    pf_cfg = load_paper_feedback_gate_config()
    pf_min_cov = (
        float(paper_feedback_min_plan_coverage_ratio)
        if paper_feedback_min_plan_coverage_ratio is not None
        else float(pf_cfg.get("min_plan_coverage_ratio", 0.90) or 0.90)
    )
    pf_min_days = (
        int(paper_feedback_min_portfolio_days)
        if paper_feedback_min_portfolio_days is not None
        else int(pf_cfg.get("min_portfolio_days", 20) or 20)
    )
    pf_enforce_missing = (
        bool(paper_feedback_enforce_missing)
        if paper_feedback_enforce_missing is not None
        else bool(pf_cfg.get("enforce_missing_feedback", False))
    )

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
                    autogen_preview_ret=None,
                    eq_ret=None,
                    gov_minus_cand_ret=None,
                    gov_minus_eq_ret=None,
                    cand_minus_eq_ret=None,
                    autogen_preview_minus_cand_ret=None,
                    autogen_preview_minus_eq_ret=None,
                    cand_fitness=None,
                    gov_fitness=None,
                    autogen_preview_fitness=None,
                    eq_fitness=None,
                    gov_minus_cand_fitness=None,
                    gov_minus_eq_fitness=None,
                    cand_minus_eq_fitness=None,
                    autogen_preview_minus_cand_fitness=None,
                    autogen_preview_minus_eq_fitness=None,
                    reason="missing_result_item",
                )
            )
            continue

        cand = _extract_metrics(item, block_key="candidate")
        gov = _extract_metrics(item, block_key="candidate_governed")
        ap = _extract_metrics(item, block_key="candidate_autogen_preview")
        eq = _extract_eq_metrics(item)

        m_cand = cand if isinstance(cand, dict) and bool(cand.get("success")) else None
        m_gov = gov if isinstance(gov, dict) and bool(gov.get("success")) else None
        m_ap = ap if isinstance(ap, dict) and bool(ap.get("success")) else None
        m_eq = eq if isinstance(eq, dict) and bool(eq.get("success")) else None

        cand_ret = _safe_float(m_cand.get("total_return") if m_cand else None)
        gov_ret = _safe_float(m_gov.get("total_return") if m_gov else None)
        ap_ret = _safe_float(m_ap.get("total_return") if m_ap else None)
        eq_ret = _safe_float(m_eq.get("total_return") if m_eq else None)

        cand_fit_res = compute_trading_fitness(m_cand, policy=fitness_policy)
        gov_fit_res = compute_trading_fitness(m_gov, policy=fitness_policy)
        ap_fit_res = compute_trading_fitness(m_ap, policy=fitness_policy)
        eq_fit_res = compute_trading_fitness(m_eq, policy=fitness_policy)
        cand_fitness = cand_fit_res.score if cand_fit_res.status == "ok" else None
        gov_fitness = gov_fit_res.score if gov_fit_res.status == "ok" else None
        ap_fitness = ap_fit_res.score if ap_fit_res.status == "ok" else None
        eq_fitness = eq_fit_res.score if eq_fit_res.status == "ok" else None

        reason = ""
        if m_cand is None:
            reason = "candidate_missing_or_failed"
        elif m_eq is None:
            reason = "equal_weight_missing_or_failed"
        elif gov is None or (isinstance(gov, dict) and (gov.get("metrics") or {}).get("reason") == "governed_missing"):
            reason = "governed_missing"
        elif m_gov is None:
            reason = "governed_missing_or_failed"
        elif ap is None or (isinstance(ap, dict) and (ap.get("metrics") or {}).get("reason") == "autogen_preview_missing_or_insufficient_coverage"):
            reason = "autogen_preview_missing"
        elif m_ap is None:
            reason = "autogen_preview_missing_or_failed"
        else:
            reason = "ok"

        gov_minus_cand = None
        gov_minus_eq = None
        cand_minus_eq = None
        ap_minus_cand = None
        ap_minus_eq = None
        if cand_ret is not None and gov_ret is not None:
            gov_minus_cand = float(gov_ret - cand_ret)
        if eq_ret is not None and gov_ret is not None:
            gov_minus_eq = float(gov_ret - eq_ret)
        if eq_ret is not None and cand_ret is not None:
            cand_minus_eq = float(cand_ret - eq_ret)
        if cand_ret is not None and ap_ret is not None:
            ap_minus_cand = float(ap_ret - cand_ret)
        if eq_ret is not None and ap_ret is not None:
            ap_minus_eq = float(ap_ret - eq_ret)

        gov_minus_cand_fitness = None
        gov_minus_eq_fitness = None
        cand_minus_eq_fitness = None
        ap_minus_cand_fitness = None
        ap_minus_eq_fitness = None
        if cand_fitness is not None and gov_fitness is not None:
            gov_minus_cand_fitness = float(gov_fitness - cand_fitness)
        if eq_fitness is not None and gov_fitness is not None:
            gov_minus_eq_fitness = float(gov_fitness - eq_fitness)
        if eq_fitness is not None and cand_fitness is not None:
            cand_minus_eq_fitness = float(cand_fitness - eq_fitness)
        if cand_fitness is not None and ap_fitness is not None:
            ap_minus_cand_fitness = float(ap_fitness - cand_fitness)
        if eq_fitness is not None and ap_fitness is not None:
            ap_minus_eq_fitness = float(ap_fitness - eq_fitness)

        rows.append(
            TraderCompareRow(
                trader_type=tt,
                horizon_used=h_used,
                cand_ret=cand_ret,
                gov_ret=gov_ret,
                autogen_preview_ret=ap_ret,
                eq_ret=eq_ret,
                gov_minus_cand_ret=gov_minus_cand,
                gov_minus_eq_ret=gov_minus_eq,
                cand_minus_eq_ret=cand_minus_eq,
                autogen_preview_minus_cand_ret=ap_minus_cand,
                autogen_preview_minus_eq_ret=ap_minus_eq,
                cand_fitness=cand_fitness,
                gov_fitness=gov_fitness,
                autogen_preview_fitness=ap_fitness,
                eq_fitness=eq_fitness,
                gov_minus_cand_fitness=gov_minus_cand_fitness,
                gov_minus_eq_fitness=gov_minus_eq_fitness,
                cand_minus_eq_fitness=cand_minus_eq_fitness,
                autogen_preview_minus_cand_fitness=ap_minus_cand_fitness,
                autogen_preview_minus_eq_fitness=ap_minus_eq_fitness,
                reason=reason,
            )
        )

    valid = [r for r in rows if r.gov_minus_cand_ret is not None]
    avg_gov_minus_cand = (
        sum(float(r.gov_minus_cand_ret or 0.0) for r in valid) / float(len(valid))
        if valid
        else None
    )

    valid_fit = [r for r in rows if r.gov_minus_cand_fitness is not None]
    avg_gov_minus_cand_fitness = (
        sum(float(r.gov_minus_cand_fitness or 0.0) for r in valid_fit)
        / float(len(valid_fit))
        if valid_fit
        else None
    )

    valid_ap = [r for r in rows if r.autogen_preview_minus_cand_ret is not None]
    avg_ap_minus_cand = (
        sum(float(r.autogen_preview_minus_cand_ret or 0.0) for r in valid_ap) / float(len(valid_ap))
        if valid_ap
        else None
    )

    valid_ap_fit = [r for r in rows if r.autogen_preview_minus_cand_fitness is not None]
    avg_ap_minus_cand_fitness = (
        sum(float(r.autogen_preview_minus_cand_fitness or 0.0) for r in valid_ap_fit)
        / float(len(valid_ap_fit))
        if valid_ap_fit
        else None
    )

    # Profitability gate (facts-only): prevent "promote governed" when the whole
    # candidate pipeline underperforms equal_weight for multiple weeks/horizons.
    hist_dir = Path(str(offline_eval_history_dir))
    history_reports = _iter_offline_eval_history_reports(hist_dir=hist_dir)
    last_rep = dict(report)
    last_rep["_path"] = str(src_path).replace("\\", "/")
    if not any(str(r.get("_path") or "") == str(last_rep.get("_path") or "") for r in history_reports):
        history_reports.append(last_rep)
    gate_horizons = profit_gate_horizons if profit_gate_horizons is not None else [20, 60]
    profitability_gate = _compute_profitability_gate(
        reports=history_reports,
        trader_types=list(trader_types),
        horizons=list(gate_horizons),
        min_weeks=int(profit_gate_min_weeks),
        epsilon_ret=float(profit_gate_epsilon_ret),
        block_key="candidate",
        mean_key="mean_cand_minus_eq_ret",
        reason_prefix="candidate",
    )

    execution_sanity = _compute_execution_sanity(
        results=results,
        trader_types=list(trader_types),
        preferred_horizon=int(preferred_horizon),
        block_key="candidate",
        rejected_ratio_fail=float(execution_sanity_rejected_ratio_fail),
        min_total_orders_for_ratio=int(execution_sanity_min_total_orders_for_ratio),
    )

    # AutoGen preview lane gates (independent from mainline).
    autogen_profitability_gate = _compute_profitability_gate(
        reports=history_reports,
        trader_types=list(trader_types),
        horizons=list(gate_horizons),
        min_weeks=int(profit_gate_min_weeks),
        epsilon_ret=float(profit_gate_epsilon_ret),
        block_key="candidate_autogen_preview",
        mean_key="mean_autogen_preview_minus_eq_ret",
        reason_prefix="autogen_preview",
    )
    autogen_execution_sanity = _compute_execution_sanity(
        results=results,
        trader_types=list(trader_types),
        preferred_horizon=int(preferred_horizon),
        block_key="candidate_autogen_preview",
        rejected_ratio_fail=float(execution_sanity_rejected_ratio_fail),
        min_total_orders_for_ratio=int(execution_sanity_min_total_orders_for_ratio),
    )
    execution_sanity_calibration = _compute_execution_sanity_calibration(
        reports=history_reports,
        trader_types=list(trader_types),
        preferred_horizon=int(preferred_horizon),
        rejected_ratio_fail=float(execution_sanity_rejected_ratio_fail),
        min_total_orders_for_ratio=int(execution_sanity_min_total_orders_for_ratio),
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

    blockers: list[str] = []
    raw_snapshot_coverage_gate = _read_raw_snapshot_coverage_gate(path=Path(str(RAW_SNAPSHOT_COVERAGE_LAST)))
    raw_snapshot_coverage_gate_with_path = {
        "path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
        **dict(raw_snapshot_coverage_gate),
    }
    paper_feedback_gate = _read_paper_trading_feedback_gate(path=Path(str(PAPER_FEEDBACK_LAST)))
    paper_feedback_gate_with_path = {
        "path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
        **dict(paper_feedback_gate),
    }

    # Apply trader evidence completeness override (most conservative): missing evidence means
    # offline metrics are not auditable/replayable.
    if trader_evidence_complete is False:
        blockers.append("missing_trader_evidence")
        recommendation["missing_trader_evidence"] = list(trader_evidence_missing)

    # Apply data coverage override (conservative): if required raw snapshots are missing, pause.
    # Missing audit file should not block (scheduler may not have produced it yet).
    if str(raw_snapshot_coverage_gate.get("status") or "") == "success":
        mrt = raw_snapshot_coverage_gate.get("missing_required_total")
        try:
            if mrt is not None and int(mrt) > 0:
                blockers.append("raw_snapshot_coverage_missing_required")
        except Exception:
            # ignore parse errors: evidence file exists but is malformed; treat as error
            blockers.append("raw_snapshot_coverage_error")
    elif str(raw_snapshot_coverage_gate.get("status") or "") not in {"missing"}:
        # status=error/unknown implies evidence is present but unusable -> pause.
        blockers.append("raw_snapshot_coverage_error")

    # Apply paper self-feedback gate (paper-only; monitoring input for governance):
    # - Missing feedback should not block (scheduler may not have produced it yet).
    # - If feedback exists but is error/invalid OR indicates decision-chain gaps (low plan coverage),
    #   pause to avoid promoting/evolving based on non-replayable evidence.
    p_status = str(paper_feedback_gate.get("status") or "")
    if p_status in {"missing"} and bool(pf_enforce_missing):
        blockers.append("paper_trading_feedback_missing")
    if p_status in {"error"}:
        blockers.append("paper_trading_feedback_error")
    elif p_status == "ok":
        try:
            pdays = int(paper_feedback_gate.get("portfolio_days") or 0)
        except Exception:
            pdays = 0
        if pdays < int(pf_min_days):
            blockers.append("paper_trading_feedback_insufficient_days")

        cov = paper_feedback_gate.get("plan_coverage_ratio")
        try:
            if cov is not None and float(cov) < float(pf_min_cov):
                blockers.append("paper_plan_chain_gap")
        except Exception:
            blockers.append("paper_trading_feedback_invalid_coverage")
    elif p_status not in {"missing", "no_data", ""}:
        blockers.append("paper_trading_feedback_unknown_status")

    # Apply profitability gate override (conservative): if gate FAILs, pause.
    if isinstance(profitability_gate, dict) and profitability_gate.get("status") == "fail":
        blockers.append("profitability_gate_failed")

    # Apply execution sanity override: reject/partial-fill signals indicate tradability/cost issues.
    if isinstance(execution_sanity, dict) and execution_sanity.get("status") == "fail":
        blockers.append("execution_sanity_failed")

    if blockers:
        recommendation["status"] = "pending_review"
        recommendation["decision"] = "propose_pause_and_investigate"
        recommendation["reason"] = blockers[0]
        recommendation["blockers"] = list(blockers)

    recommendation["profitability_gate_status"] = str(
        profitability_gate.get("status") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["execution_sanity_status"] = str(
        execution_sanity.get("status") if isinstance(execution_sanity, dict) else "unknown"
    )

    blockers_ap: list[str] = []
    if trader_evidence_complete is False:
        blockers_ap.append("missing_trader_evidence")
    if str(raw_snapshot_coverage_gate.get("status") or "") == "success":
        mrt = raw_snapshot_coverage_gate.get("missing_required_total")
        try:
            if mrt is not None and int(mrt) > 0:
                blockers_ap.append("raw_snapshot_coverage_missing_required")
        except Exception:
            blockers_ap.append("raw_snapshot_coverage_error")
    elif str(raw_snapshot_coverage_gate.get("status") or "") not in {"missing"}:
        blockers_ap.append("raw_snapshot_coverage_error")
    p_status = str(paper_feedback_gate.get("status") or "")
    if p_status in {"missing"} and bool(pf_enforce_missing):
        blockers_ap.append("paper_trading_feedback_missing")
    if p_status in {"error"}:
        blockers_ap.append("paper_trading_feedback_error")
    elif p_status == "ok":
        try:
            pdays = int(paper_feedback_gate.get("portfolio_days") or 0)
        except Exception:
            pdays = 0
        if pdays < int(pf_min_days):
            blockers_ap.append("paper_trading_feedback_insufficient_days")
        cov = paper_feedback_gate.get("plan_coverage_ratio")
        try:
            if cov is not None and float(cov) < float(pf_min_cov):
                blockers_ap.append("paper_plan_chain_gap")
        except Exception:
            blockers_ap.append("paper_trading_feedback_invalid_coverage")
    elif p_status not in {"missing", "no_data", ""}:
        blockers_ap.append("paper_trading_feedback_unknown_status")
    if isinstance(autogen_profitability_gate, dict) and autogen_profitability_gate.get("status") == "fail":
        blockers_ap.append("autogen_profitability_gate_failed")
    if isinstance(autogen_execution_sanity, dict) and autogen_execution_sanity.get("status") == "fail":
        blockers_ap.append("autogen_execution_sanity_failed")

    # AutoGen preview lane recommendation (shadow consumption; facts-only, no auto switch).
    autogen_preview_recommendation: dict[str, Any] = {
        "status": "insufficient_data",
        "decision": "no_action",
        "reason": "",
        "min_traders_with_autogen_preview": int(min_traders_with_autogen_preview),
        "traders_with_autogen_preview": int(len(valid_ap)),
    }
    if len(valid_ap) < int(min_traders_with_autogen_preview):
        autogen_preview_recommendation["reason"] = "insufficient_autogen_preview_metrics"
    else:
        autogen_preview_recommendation["status"] = "pending_review"
        autogen_preview_recommendation["avg_autogen_preview_minus_cand_ret"] = avg_ap_minus_cand
        autogen_preview_recommendation["profitability_gate_status"] = str(
            autogen_profitability_gate.get("status") if isinstance(autogen_profitability_gate, dict) else "unknown"
        )
        autogen_preview_recommendation["execution_sanity_status"] = str(
            autogen_execution_sanity.get("status") if isinstance(autogen_execution_sanity, dict) else "unknown"
        )

        # Hard gates for promotion (paper-only): require autogen lane profitability gate to PASS.
        if isinstance(autogen_profitability_gate, dict) and autogen_profitability_gate.get("status") != "pass":
            autogen_preview_recommendation["decision"] = "propose_keep_default"
            autogen_preview_recommendation["reason"] = "autogen_profitability_gate_not_pass"
        elif avg_ap_minus_cand is not None and avg_ap_minus_cand > 0:
            autogen_preview_recommendation["decision"] = "propose_promote_autogen_preview"
            autogen_preview_recommendation["reason"] = "autogen_preview_outperforms_default_on_average"
        else:
            autogen_preview_recommendation["decision"] = "propose_keep_default"
            autogen_preview_recommendation["reason"] = "autogen_preview_not_better_than_default_on_average"

    # Apply AutoGen-specific conservative blockers (independent from mainline).
    if blockers_ap:
        autogen_preview_recommendation["status"] = "pending_review"
        autogen_preview_recommendation["decision"] = "propose_pause_and_investigate"
        autogen_preview_recommendation["reason"] = blockers_ap[0]
        autogen_preview_recommendation["blockers"] = list(blockers_ap)

    out: dict[str, Any] = {
        "run_id": f"promotion_evidence_{run_id or 'last'}",
        "generated_at": _utc_now_iso(),
        "inputs": {
            "offline_eval_last_path": str(src_path).replace("\\", "/"),
            "offline_eval_history_dir": str(hist_dir).replace("\\", "/"),
            "offline_eval_run_id": run_id,
            "offline_eval_window_end": window_end,
            "preferred_horizon": int(preferred_horizon),
            "fitness_policy": {
                "policy_version_id": str(fitness_policy.policy_version_id),
                "weights": {
                    "w_total_return": float(fitness_policy.w_total_return),
                    "w_sharpe_ratio": float(fitness_policy.w_sharpe_ratio),
                    "w_max_drawdown_abs": float(fitness_policy.w_max_drawdown_abs),
                    "w_win_rate": float(fitness_policy.w_win_rate),
                    "w_log_profit_factor": float(fitness_policy.w_log_profit_factor),
                    "w_volatility": float(fitness_policy.w_volatility),
                },
                "data_quality_multiplier_enabled": bool(
                    fitness_policy.use_data_quality_multiplier
                ),
                "mode": "monitoring_only",
            },
            "profitability_gate": {
                "min_weeks": int(profit_gate_min_weeks),
                "horizons": list(gate_horizons),
                "epsilon_ret": float(profit_gate_epsilon_ret),
            },
            "autogen_profitability_gate": {
                "min_weeks": int(profit_gate_min_weeks),
                "horizons": list(gate_horizons),
                "epsilon_ret": float(profit_gate_epsilon_ret),
            },
            "execution_sanity": {
                "rejected_ratio_fail": float(execution_sanity_rejected_ratio_fail),
                "min_total_orders_for_ratio": int(execution_sanity_min_total_orders_for_ratio),
            },
            "autogen_execution_sanity": {
                "rejected_ratio_fail": float(execution_sanity_rejected_ratio_fail),
                "min_total_orders_for_ratio": int(execution_sanity_min_total_orders_for_ratio),
            },
            "autogen_preview": {
                "min_traders_with_autogen_preview": int(min_traders_with_autogen_preview),
            },
            "raw_snapshot_coverage_audit": raw_snapshot_coverage_gate_with_path,
            "paper_trading_feedback": {
                **dict(paper_feedback_gate_with_path),
                "enforce_missing_feedback": bool(pf_enforce_missing),
                "min_plan_coverage_ratio": float(pf_min_cov),
                "min_portfolio_days": int(pf_min_days),
                "offline_eval_window_end": str(window_end or ""),
            },
        },
        "profitability_gate": profitability_gate,
        "execution_sanity": execution_sanity,
        "execution_sanity_calibration": execution_sanity_calibration,
        "autogen_profitability_gate": autogen_profitability_gate,
        "autogen_execution_sanity": autogen_execution_sanity,
        "summary": {
            "avg_gov_minus_cand_ret": avg_gov_minus_cand,
            "avg_gov_minus_cand_fitness": avg_gov_minus_cand_fitness,
            "traders_with_governed": int(len(valid)),
            "traders_total": int(len(rows)),
            "avg_autogen_preview_minus_cand_ret": avg_ap_minus_cand,
            "avg_autogen_preview_minus_cand_fitness": avg_ap_minus_cand_fitness,
            "traders_with_autogen_preview": int(len(valid_ap)),
        },
        "rows": [r.__dict__ for r in rows],
        "recommendation": recommendation,
        "autogen_preview_recommendation": autogen_preview_recommendation,
    }

    if trader_evidence_complete is not None:
        out_inputs = out.get("inputs") if isinstance(out.get("inputs"), dict) else None
        if isinstance(out_inputs, dict):
            out_inputs["trader_evidence_complete"] = bool(trader_evidence_complete)
            out_inputs["trader_evidence_missing_traders"] = list(trader_evidence_missing)
            out_inputs["trader_evidence_window_end"] = trader_evidence_window_end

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
