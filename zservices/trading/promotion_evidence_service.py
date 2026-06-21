"""
文件路径：zservices/trading/promotion_evidence_service.py
文件名：promotion_evidence_service.py
主要功能/职责：从 TradingPlan 离线评估 SSOT 生成 `晋升/切换建议` 的可回放证据（facts-only），供人工审核(ack)。

设计约束（来自 DESIGN.md）：
- 本模块只读取本地 SSOT（runtime_data/*.json），不触网取数；
- 只输出 `证据与建议`，不改变任何生产交易行为（不做自动切换/不做 enforce）；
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
from zservices.trading.offline_eval_history_source_policy import (
    filter_official_like_offline_eval_reports,
    summarize_offline_eval_history_sources,
)

RUNTIME_DIR = Path("runtime_data")
OFFLINE_EVAL_LAST = RUNTIME_DIR / "trading_plan_offline_eval_last.json"
OFFLINE_EVAL_HIST_DIR = RUNTIME_DIR / "trading_plan_offline_eval_history"
STOCK_SELECTION_QUALITY_LAST = RUNTIME_DIR / "stock_selection_quality_last.json"
STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST = RUNTIME_DIR / "stock_selection_quality_weekly_rollup_last.json"
STOCK_SELECTOR_QUALITY_REPAIR_LAST = RUNTIME_DIR / "stock_selector_quality_repair_last.json"

OUT_LAST = RUNTIME_DIR / "promotion_evidence_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "promotion_evidence_history"
PAPER_EQUIVALENT_RELEASE_EVIDENCE_LAST = RUNTIME_DIR / "paper_equivalent_release_evidence_last.json"
RL_TRAINING_BATCH_LAST = RUNTIME_DIR / "tmp" / "rl_training_batch_last.json"
REQUIRED_OPEN_DAY_GAP_REPAIR_LAST = RUNTIME_DIR / "required_open_day_snapshot_gap_repair_last.json"
_FORMAL_TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")
_TRADER_WINDOW_WEIGHTS: dict[str, dict[str, float]] = {
    "stable": {"5d": 0.05, "10d": 0.15, "20d": 0.40, "60d": 0.40},
    "trend": {"5d": 0.10, "10d": 0.25, "20d": 0.40, "60d": 0.25},
    "opportunistic": {"5d": 0.40, "10d": 0.35, "20d": 0.20, "60d": 0.05},
    "explorer": {"5d": 0.25, "10d": 0.35, "20d": 0.30, "60d": 0.10},
}
_TRADER_CORE_HORIZONS: dict[str, list[str]] = {
    "stable": ["20d", "60d"],
    "trend": ["10d", "20d", "60d"],
    "opportunistic": ["5d", "10d"],
    "explorer": ["10d", "20d"],
}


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
    except (OSError, json.JSONDecodeError):
        return None


def _batch_request_purposes(batch_obj: dict[str, Any] | None) -> set[str]:
    results = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj, dict) and isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: dict[str, Any] | None) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _resolve_preferred_formal_batch_path(batch_last_path: Path) -> Path:
    latest_payload = _try_read_json_dict(batch_last_path)
    runtime_root = batch_last_path.parent.parent
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    candidates: list[tuple[int, float, Path]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            payload = _try_read_json_dict(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(payload), mtime, path))
    if isinstance(latest_payload, dict):
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1]))
            best_priority, _, best_path = candidates[0]
            if best_priority < _formal_batch_priority(latest_payload):
                return best_path
        return batch_last_path
    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        return candidates[0][2]
    return batch_last_path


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
    except (TypeError, ValueError, OverflowError):
        missing_required_total = None

    return {
        "status": status,
        "missing_required_total": missing_required_total,
        "generated_at": obj.get("generated_at"),
    }


def _norm_day_yyyymmdd(value: object) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    s = s.replace("-", "")[:8]
    return s if len(s) == 8 and s.isdigit() else ""


def _read_required_open_day_gap_repair_gate(
    *,
    path: Path,
    offline_eval_window_end: str | None,
) -> dict[str, Any]:
    obj = _try_read_json_dict(path)
    target_day = _norm_day_yyyymmdd(offline_eval_window_end)
    if not isinstance(obj, dict) or not obj:
        return {
            "status": "missing",
            "path": str(path).replace("\\", "/"),
            "offline_eval_window_end": str(offline_eval_window_end or ""),
            "window_end_day": target_day or None,
            "window_end_matches": False,
            "missing_required_end_day_keys": [],
            "current_window_end_missing_required": None,
            "generated_at": None,
        }

    end_day = _norm_day_yyyymmdd(obj.get("end_day") or obj.get("end_date"))
    keys = obj.get("missing_required_end_day_keys")
    keys_out = [str(x) for x in keys if str(x).strip()] if isinstance(keys, list) else []
    matches = bool(target_day and end_day and target_day == end_day)
    return {
        "status": str(obj.get("status") or "unknown"),
        "path": str(path).replace("\\", "/"),
        "offline_eval_window_end": str(offline_eval_window_end or ""),
        "window_end_day": target_day or None,
        "repair_end_day": end_day or None,
        "window_end_matches": bool(matches),
        "missing_required_end_day_keys": list(keys_out),
        "current_window_end_missing_required": bool(matches and keys_out),
        "missing_required_total_before": obj.get("missing_required_total_before"),
        "missing_required_total_after": obj.get("missing_required_total_after"),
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
        "plan_coverage_ratio_recent_60d": summ.get("plan_coverage_ratio_recent_60d"),
        "portfolio_days": summ.get("portfolio_days"),
        "min_portfolio_days_reported": summ.get("min_portfolio_days"),
        "portfolio_days_remaining": summ.get("portfolio_days_remaining"),
        "portfolio_days_ready": summ.get("portfolio_days_ready"),
        "blocker_source": summ.get("blocker_source"),
        "epoch_reset_day": paper.get("epoch_reset_day"),
        "metrics_basic_success": mb.get("success"),
        "paper_last_status": paper.get("paper_status"),
        "paper_last_reasons": paper.get("reasons") if isinstance(paper.get("reasons"), list) else [],
    }
    cov_recent = out.get("plan_coverage_ratio_recent_60d")
    cov_full = out.get("plan_coverage_ratio")
    if cov_recent is not None:
        out["plan_coverage_ratio_used"] = cov_recent
        out["plan_coverage_ratio_source"] = "recent_60d"
    else:
        out["plan_coverage_ratio_used"] = cov_full
        out["plan_coverage_ratio_source"] = "full_history"
    return out


def _read_paper_equivalent_release_evidence_gate(
    *,
    path: Path,
    offline_eval_window_end: str | None,
) -> dict[str, Any]:
    """Optional formal-equivalent sample gate for release decisions.

    Research-only backfills must not clear formal blockers. Only an explicit
    paper-equivalent artifact can replace the formal paper day-count gate.
    """

    obj = _try_read_json_dict(path)
    if not isinstance(obj, dict) or not obj:
        return {"status": "missing", "usable_for_paper_gate": False}

    status = str(obj.get("status") or "").strip().lower()
    summary = obj.get("summary") if isinstance(obj.get("summary"), dict) else {}
    window_end = str(obj.get("window_end") or summary.get("window_end") or "").strip()
    offline_window = str(offline_eval_window_end or "").strip()
    portfolio_days = summary.get("portfolio_days", obj.get("portfolio_days"))
    plan_coverage = summary.get("plan_coverage_ratio", obj.get("plan_coverage_ratio"))
    try:
        portfolio_days_int = int(portfolio_days or 0)
    except (TypeError, ValueError, OverflowError):
        portfolio_days_int = 0
    try:
        plan_coverage_float = float(plan_coverage) if plan_coverage is not None else None
    except (TypeError, ValueError, OverflowError):
        plan_coverage_float = None

    allowed_status = status in {"ready", "ok", "pass", "ready_for_release_gate"}
    window_matches = bool(not offline_window or not window_end or window_end == offline_window)
    formal_latest_not_overwritten = bool(obj.get("formal_latest_not_overwritten"))
    same_formal_logic = bool(obj.get("same_formal_plan_generation_logic", True))
    same_cost_execution = bool(obj.get("same_cost_seat_execution_constraints", True))
    candidate_lane_blame_supported = bool(obj.get("candidate_lane_blame_supported", False))
    facts_only = bool(obj.get("facts_only", True))

    usable = bool(
        allowed_status
        and facts_only
        and window_matches
        and formal_latest_not_overwritten
        and same_formal_logic
        and same_cost_execution
        and not candidate_lane_blame_supported
        and portfolio_days_int > 0
    )
    return {
        "status": str(obj.get("status") or "unknown"),
        "path": str(path).replace("\\", "/"),
        "usable_for_paper_gate": bool(usable),
        "window_end": window_end,
        "offline_eval_window_end": offline_window,
        "window_matches": bool(window_matches),
        "portfolio_days": int(portfolio_days_int),
        "plan_coverage_ratio": plan_coverage_float,
        "formal_latest_not_overwritten": bool(formal_latest_not_overwritten),
        "same_formal_plan_generation_logic": bool(same_formal_logic),
        "same_cost_seat_execution_constraints": bool(same_cost_execution),
        "candidate_lane_blame_supported": bool(candidate_lane_blame_supported),
        "facts_only": bool(facts_only),
        "source": str(obj.get("source") or ""),
    }


def _safe_float(x: object) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_int(x: object) -> int | None:
    try:
        if x is None:
            return None
        return int(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _fmt_pct_short(value: object) -> str:
    try:
        if value is None:
            return "N/A"
        return f"{float(value) * 100.0:.1f}%"
    except (TypeError, ValueError, OverflowError):
        return "N/A"


def _host_path_from_container_path(s: str) -> Path:
    p = str(s or "").strip()
    if p.startswith("/app/"):
        p = p[len("/app/") :]
    return Path(p)


def _load_optional_json_dict(path: str | Path) -> tuple[dict[str, Any] | None, str]:
    raw = str(path or "").strip()
    if not raw:
        return None, ""
    candidate = Path(raw)
    if not candidate.exists():
        host = _host_path_from_container_path(raw)
        if host.exists():
            candidate = host
    obj = _try_read_json_dict(candidate)
    return obj, str(candidate).replace("\\", "/")


def _build_stock_selection_quality_reference(
    *,
    snapshot_path: Path,
    weekly_rollup_path: Path,
    preferred_horizon: int,
    offline_eval_window_end: str | None,
) -> dict[str, Any]:
    snapshot = _try_read_json_dict(snapshot_path)
    weekly_rollup = _try_read_json_dict(weekly_rollup_path)
    preferred_horizon_key = f"{int(preferred_horizon)}d"
    window_end = str(offline_eval_window_end or "").strip()

    if not isinstance(snapshot, dict) and not isinstance(weekly_rollup, dict):
        return {
            "status": "missing",
            "window_end": window_end or None,
            "preferred_horizon": int(preferred_horizon),
            "preferred_horizon_key": preferred_horizon_key,
            "snapshot": {
                "path": str(snapshot_path).replace("\\", "/"),
                "status": "missing",
            },
            "weekly_rollup": {
                "path": str(weekly_rollup_path).replace("\\", "/"),
                "status": "missing",
            },
            "preferred_horizon_by_trader": {},
        }

    overall_status = "ready" if isinstance(snapshot, dict) and isinstance(weekly_rollup, dict) else "partial"
    snapshot_as_of_date = str(snapshot.get("as_of_date") or "") if isinstance(snapshot, dict) else ""
    weekly_as_of_date = str(weekly_rollup.get("as_of_date") or "") if isinstance(weekly_rollup, dict) else ""

    preferred_horizon_by_trader: dict[str, Any] = {}
    by_trader = snapshot.get("by_trader") if isinstance(snapshot, dict) and isinstance(snapshot.get("by_trader"), dict) else {}
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        decile_map = (
            trader_payload.get("decile_spread_by_horizon")
            if isinstance(trader_payload.get("decile_spread_by_horizon"), dict)
            else {}
        )
        topk_map = (
            trader_payload.get("topk_quality_by_horizon")
            if isinstance(trader_payload.get("topk_quality_by_horizon"), dict)
            else {}
        )
        available_horizons = [str(key) for key, value in rank_map.items() if isinstance(value, dict)]
        selected_horizon_key = preferred_horizon_key if isinstance(rank_map.get(preferred_horizon_key), dict) else None
        if selected_horizon_key is None and available_horizons:
            selected_horizon_key = max(
                available_horizons,
                key=lambda key: (
                    int("".join(ch for ch in str(key) if ch.isdigit()) or 0),
                    str(key),
                ),
            )
        rank_payload = rank_map.get(selected_horizon_key) if selected_horizon_key and isinstance(rank_map.get(selected_horizon_key), dict) else None
        if not isinstance(rank_payload, dict):
            continue
        decile_payload = decile_map.get(selected_horizon_key) if selected_horizon_key and isinstance(decile_map.get(selected_horizon_key), dict) else {}
        topk_payload = topk_map.get(selected_horizon_key) if selected_horizon_key and isinstance(topk_map.get(selected_horizon_key), dict) else {}
        preferred_horizon_by_trader[str(trader_type)] = {
            "requested_horizon_key": preferred_horizon_key,
            "selected_horizon_key": str(selected_horizon_key or preferred_horizon_key),
            "rank_ic_mean": float(rank_payload.get("rank_ic_mean") or 0.0),
            "ic_ir": float(rank_payload.get("ic_ir") or 0.0),
            "positive_rate": float(rank_payload.get("positive_rate") or 0.0),
            "coverage": float(rank_payload.get("coverage") or 0.0),
            "sample_days": int(rank_payload.get("sample_days") or 0),
            "decile_spread": float(decile_payload.get("spread") or 0.0),
            "topk_avg_return": float(topk_payload.get("avg_return") or 0.0),
            "topk_q10_return": float(topk_payload.get("q10_return") or 0.0),
            "topk_max_loss": float(topk_payload.get("max_loss") or 0.0),
        }

    return {
        "status": overall_status,
        "window_end": window_end or None,
        "preferred_horizon": int(preferred_horizon),
        "preferred_horizon_key": preferred_horizon_key,
        "snapshot": {
            "path": str(snapshot_path).replace("\\", "/"),
            "status": "ready" if isinstance(snapshot, dict) else "missing",
            "generated_at": str(snapshot.get("generated_at") or "") if isinstance(snapshot, dict) else "",
            "as_of_date": snapshot_as_of_date,
            "execution_mode": str(snapshot.get("execution_mode") or "") if isinstance(snapshot, dict) else "",
            "source": str(snapshot.get("source") or "") if isinstance(snapshot, dict) else "",
            "canonical_horizons_days": list(snapshot.get("canonical_horizons_days") or []) if isinstance(snapshot, dict) else [],
            "window_match": bool(window_end and snapshot_as_of_date == window_end),
        },
        "weekly_rollup": {
            "path": str(weekly_rollup_path).replace("\\", "/"),
            "status": str(weekly_rollup.get("status") or "missing") if isinstance(weekly_rollup, dict) else "missing",
            "generated_at": str(weekly_rollup.get("generated_at") or "") if isinstance(weekly_rollup, dict) else "",
            "as_of_date": weekly_as_of_date,
            "weekly_windows": list(weekly_rollup.get("weekly_windows") or []) if isinstance(weekly_rollup, dict) else [],
            "lane_snapshot_counts": (
                dict((weekly_rollup.get("summary") or {}).get("lane_snapshot_counts") or {})
                if isinstance(weekly_rollup, dict)
                else {}
            ),
            "lane_week_counts": (
                dict((weekly_rollup.get("summary") or {}).get("lane_week_counts") or {})
                if isinstance(weekly_rollup, dict)
                else {}
            ),
            "window_match": bool(window_end and weekly_as_of_date == window_end),
        },
        "preferred_horizon_by_trader": preferred_horizon_by_trader,
    }


def _extract_stock_selection_window_summary(
    *,
    trader_payload: dict[str, Any],
    horizon_key: str,
) -> dict[str, Any]:
    rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
    decile_map = (
        trader_payload.get("decile_spread_by_horizon")
        if isinstance(trader_payload.get("decile_spread_by_horizon"), dict)
        else {}
    )
    topk_map = (
        trader_payload.get("topk_quality_by_horizon")
        if isinstance(trader_payload.get("topk_quality_by_horizon"), dict)
        else {}
    )
    rank_payload = rank_map.get(horizon_key) if isinstance(rank_map.get(horizon_key), dict) else {}
    decile_payload = decile_map.get(horizon_key) if isinstance(decile_map.get(horizon_key), dict) else {}
    topk_payload = topk_map.get(horizon_key) if isinstance(topk_map.get(horizon_key), dict) else {}
    return {
        "topk_avg_return": float(topk_payload.get("avg_return") or 0.0),
        "topk_q10_return": float(topk_payload.get("q10_return") or 0.0),
        "topk_max_loss": float(topk_payload.get("max_loss") or 0.0),
        "rank_ic_mean": float(rank_payload.get("rank_ic_mean") or 0.0),
        "decile_spread": float(decile_payload.get("spread") or 0.0),
        "sample_days": int(rank_payload.get("sample_days") or 0),
    }


def _weighted_metric_from_map(metric_map: dict[str, Any], weights: dict[str, Any] | None) -> float | None:
    weighted_sum = 0.0
    weight_sum = 0.0
    for horizon, weight in dict(weights or {}).items():
        value = _safe_float(metric_map.get(str(horizon)))
        numeric_weight = _safe_float(weight)
        if value is None or numeric_weight is None:
            continue
        weighted_sum += float(value) * float(numeric_weight)
        weight_sum += float(numeric_weight)
    if weight_sum <= 0.0:
        return None
    return float(weighted_sum / weight_sum)


def _build_stock_selection_adopt_priority_reference(
    *,
    stock_selection_quality_reference: dict[str, Any],
    profitability_gate: dict[str, Any] | None,
) -> dict[str, Any]:
    ref = stock_selection_quality_reference if isinstance(stock_selection_quality_reference, dict) else {}
    snapshot = ref.get("snapshot") if isinstance(ref.get("snapshot"), dict) else {}
    snapshot_path = Path(str(snapshot.get("path") or ""))
    snapshot_obj = _try_read_json_dict(snapshot_path)
    by_trader = snapshot_obj.get("by_trader") if isinstance(snapshot_obj, dict) and isinstance(snapshot_obj.get("by_trader"), dict) else {}
    selector_repair = _try_read_json_dict(Path(str(STOCK_SELECTOR_QUALITY_REPAIR_LAST)))
    protocol = (
        selector_repair.get("acceptance_protocol")
        if isinstance(selector_repair, dict) and isinstance(selector_repair.get("acceptance_protocol"), dict)
        else {}
    )
    repair_summary = (
        selector_repair.get("acceptance_summary")
        if isinstance(selector_repair, dict) and isinstance(selector_repair.get("acceptance_summary"), dict)
        else {}
    )
    window_weights_by_trader = (
        protocol.get("window_weights_by_trader")
        if isinstance(protocol.get("window_weights_by_trader"), dict)
        else _TRADER_WINDOW_WEIGHTS
    )
    core_horizons_by_trader = (
        protocol.get("core_horizons_by_trader")
        if isinstance(protocol.get("core_horizons_by_trader"), dict)
        else _TRADER_CORE_HORIZONS
    )

    rows: list[dict[str, Any]] = []
    for trader_type in _FORMAL_TRADER_TYPES:
        trader_payload = by_trader.get(trader_type) if isinstance(by_trader.get(trader_type), dict) else {}
        topk_map = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
        rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        decile_map = trader_payload.get("decile_spread_by_horizon") if isinstance(trader_payload.get("decile_spread_by_horizon"), dict) else {}
        weights_raw = window_weights_by_trader.get(trader_type) if isinstance(window_weights_by_trader, dict) else {}
        weights = {
            str(k): float(v)
            for k, v in dict(weights_raw or _TRADER_WINDOW_WEIGHTS.get(trader_type, {})).items()
            if _safe_float(v) is not None
        }
        top10_by_horizon: dict[str, float] = {}
        rank_ic_by_horizon: dict[str, float] = {}
        decile_spread_by_horizon: dict[str, float] = {}
        sample_days_by_horizon: dict[str, int] = {}
        for horizon in ("5d", "10d", "20d", "60d"):
            topk_payload = topk_map.get(horizon) if isinstance(topk_map.get(horizon), dict) else {}
            rank_payload = rank_map.get(horizon) if isinstance(rank_map.get(horizon), dict) else {}
            decile_payload = decile_map.get(horizon) if isinstance(decile_map.get(horizon), dict) else {}
            top10_avg = _safe_float(topk_payload.get("avg_return"))
            rank_ic_mean = _safe_float(rank_payload.get("rank_ic_mean"))
            decile_spread = _safe_float(decile_payload.get("spread"))
            sample_days = _safe_int(rank_payload.get("sample_days")) or 0
            if top10_avg is not None:
                top10_by_horizon[horizon] = float(top10_avg)
            if rank_ic_mean is not None:
                rank_ic_by_horizon[horizon] = float(rank_ic_mean)
            if decile_spread is not None:
                decile_spread_by_horizon[horizon] = float(decile_spread)
            sample_days_by_horizon[horizon] = int(sample_days)
        weighted_top10 = _weighted_metric_from_map(top10_by_horizon, weights)
        weighted_rank_ic = _weighted_metric_from_map(rank_ic_by_horizon, weights)
        rows.append(
            {
                "trader_type": trader_type,
                "window_weights": dict(weights),
                "core_horizons": list((core_horizons_by_trader or {}).get(trader_type) or _TRADER_CORE_HORIZONS.get(trader_type, [])),
                "weighted_top10_avg_return": weighted_top10,
                "weighted_rank_ic_mean": weighted_rank_ic,
                "top10_avg_return_by_horizon": dict(top10_by_horizon),
                "rank_ic_by_horizon": dict(rank_ic_by_horizon),
                "decile_spread_by_horizon": dict(decile_spread_by_horizon),
                "sample_days_by_horizon": dict(sample_days_by_horizon),
                "status": (
                    "positive_or_flat"
                    if weighted_top10 is not None and weighted_top10 >= 0.0
                    else ("negative" if weighted_top10 is not None else "missing")
                ),
            }
        )

    gate = profitability_gate if isinstance(profitability_gate, dict) else {}
    gate_by_horizon_raw = gate.get("by_horizon") if isinstance(gate.get("by_horizon"), dict) else {}
    gate_mean_key = (
        str((gate.get("config") or {}).get("mean_key") or "").strip()
        if isinstance(gate.get("config"), dict)
        else ""
    ) or "mean_cand_minus_eq_ret"
    gate_by_horizon: dict[str, Any] = {}
    for horizon in (20, 60):
        payload = gate_by_horizon_raw.get(int(horizon)) if isinstance(gate_by_horizon_raw.get(int(horizon)), dict) else {}
        weeks = payload.get("weeks") if isinstance(payload.get("weeks"), list) else []
        valid_weeks = [w for w in weeks if isinstance(w, dict) and w.get(gate_mean_key) is not None]
        latest = valid_weeks[-1] if valid_weeks else {}
        gate_by_horizon[f"{int(horizon)}d"] = {
            "latest_mean_cand_minus_eq_ret": (
                float(latest.get(gate_mean_key))
                if isinstance(latest, dict) and latest.get(gate_mean_key) is not None
                else None
            ),
            "used_weeks": int(len(valid_weeks)),
        }

    scored_rows = [row for row in rows if row.get("weighted_top10_avg_return") is not None]
    scored_rows.sort(key=lambda row: float(row.get("weighted_top10_avg_return") or 0.0), reverse=True)
    best = dict(scored_rows[0]) if scored_rows else {}
    worst = dict(scored_rows[-1]) if scored_rows else {}
    negative_count = sum(1 for row in scored_rows if float(row.get("weighted_top10_avg_return") or 0.0) < 0.0)
    status = (
        "missing"
        if not scored_rows
        else "mixed"
        if 0 < negative_count < len(scored_rows)
        else "negative"
        if negative_count == len(scored_rows)
        else "positive_or_flat"
    )

    return {
        "policy_version": str(protocol.get("version") or "selector_money_first_v2"),
        "summary_line": (
            "正式 adopt 先按 trader 风格权重看 5d/10d/20d/60d 真钱层；"
            "profitability_gate 只作为整体股票池健康提示；rank_ic/decile_spread 继续只做排序辅助解释。"
        ),
        "source": "stock_selection_quality_last + stock_selector_quality_repair_last.acceptance_protocol",
        "repair_acceptance_status": str(repair_summary.get("status") or ""),
        "repair_acceptance_summary_line": str(repair_summary.get("summary_line") or ""),
        "status": status,
        "window_weights_by_trader": dict(window_weights_by_trader or {}),
        "core_horizons_by_trader": dict(core_horizons_by_trader or {}),
        "observation_only_horizons": [1, 3],
        "sorting_diagnostics_only": ["rank_ic_mean", "decile_spread"],
        "profitability_gate_status": str(gate.get("status") or "unknown"),
        "profitability_gate_mean_key": str(gate_mean_key),
        "profitability_gate_by_horizon": gate_by_horizon,
        "by_trader": rows,
        "ranking_by_weighted_top10": [str(row.get("trader_type") or "") for row in scored_rows],
        "best_trader": best,
        "worst_trader": worst,
    }


def _build_registry_write_gate_summary_line(
    *,
    registry_write_gate: dict[str, Any] | None,
    promotion_reason: object,
) -> str | None:
    gate = registry_write_gate if isinstance(registry_write_gate, dict) else {}
    reason = str(gate.get("reason") or promotion_reason or "").strip()
    compare_status = str(gate.get("compare_summary_status") or "").strip()
    allowed = gate.get("allowed")
    if isinstance(allowed, bool):
        if allowed:
            return f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
        if reason == "compare_summary_not_ready":
            return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        if reason == "compare_baseline_as_of_date_missing":
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        if reason == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = str(gate.get("compare_baseline_as_of_date") or "").strip()
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口不是当前交易日"
                f"｜baseline={baseline_as_of_date or 'unknown'}｜current={current_as_of_date or 'unknown'}"
            )
        return f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    if reason == "challenger_compare_summary_not_ready":
        return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return None


def _read_rl_registry_gate_facts(
    *,
    batch_last_path: Path,
    offline_eval_window_end: str | None,
    trader_types: list[str],
) -> dict[str, Any]:
    batch_last_path = _resolve_preferred_formal_batch_path(batch_last_path)
    path_str = str(batch_last_path).replace("\\", "/")
    batch_obj = _try_read_json_dict(batch_last_path)
    if not isinstance(batch_obj, dict) or not batch_obj:
        return {
            "facts_only": True,
            "status": "missing",
            "path": path_str,
            "summary_line": "RL 正式上岗门禁：未找到最近训练批次，暂无法补充门禁证据",
            "batch_id": None,
            "batch_as_of_date": None,
            "offline_eval_window_end": str(offline_eval_window_end or "") or None,
            "by_trader": {},
            "blocked_traders": [],
            "allowed_traders": [],
        }

    batch_as_of_date = str(batch_obj.get("as_of_date") or "").strip() or None
    batch_id = str(batch_obj.get("batch_id") or "").strip() or None
    if offline_eval_window_end and batch_as_of_date and batch_as_of_date != offline_eval_window_end:
        return {
            "facts_only": True,
            "status": "stale",
            "path": path_str,
            "summary_line": (
                f"RL 正式上岗门禁：最近训练批次日期={batch_as_of_date}，"
                f"但当前离线评估窗口={offline_eval_window_end}，本次不采信该批次门禁结论"
            ),
            "batch_id": batch_id,
            "batch_as_of_date": batch_as_of_date,
            "offline_eval_window_end": str(offline_eval_window_end or "") or None,
            "by_trader": {},
            "blocked_traders": [],
            "allowed_traders": [],
        }

    results_by_trader = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    by_trader: dict[str, Any] = {}
    blocked_traders: list[str] = []
    allowed_traders: list[str] = []
    missing_traders: list[str] = []
    summary_parts: list[str] = []

    for trader in trader_types:
        row = results_by_trader.get(trader) if isinstance(results_by_trader.get(trader), dict) else {}
        result_node = row.get("result") if isinstance(row.get("result"), dict) else {}
        manifest_path_raw = str(result_node.get("manifest_path") or "").strip()
        manifest_obj, manifest_path = _load_optional_json_dict(manifest_path_raw)
        meta = manifest_obj.get("metadata") if isinstance(manifest_obj, dict) and isinstance(manifest_obj.get("metadata"), dict) else {}
        gate = meta.get("registry_write_gate") if isinstance(meta.get("registry_write_gate"), dict) else {}
        promotion = meta.get("promotion_decision") if isinstance(meta.get("promotion_decision"), dict) else {}
        summary_line = _build_registry_write_gate_summary_line(
            registry_write_gate=gate,
            promotion_reason=promotion.get("reason") if isinstance(promotion, dict) else None,
        )
        allowed = gate.get("allowed") if isinstance(gate.get("allowed"), bool) else None
        reason = str(gate.get("reason") or promotion.get("reason") or "").strip() or None
        compare_status = str(gate.get("compare_summary_status") or "").strip() or None
        if summary_line is None:
            missing_traders.append(str(trader))
            by_trader[str(trader)] = {
                "status": "missing",
                "manifest_path": manifest_path or manifest_path_raw or None,
                "summary_line": None,
                "allowed": allowed,
                "reason": reason,
                "compare_summary_status": compare_status,
            }
            continue
        by_trader[str(trader)] = {
            "status": "ready",
            "manifest_path": manifest_path or manifest_path_raw or None,
            "summary_line": summary_line,
            "allowed": allowed,
            "reason": reason,
            "compare_summary_status": compare_status,
        }
        summary_parts.append(f"{trader}={summary_line}")
        if allowed is True:
            allowed_traders.append(str(trader))
        elif allowed is False or reason == "challenger_compare_summary_not_ready":
            blocked_traders.append(str(trader))

    status = "ready" if summary_parts else "missing"
    summary_line = "；".join(summary_parts) if summary_parts else "RL 正式上岗门禁：最近训练批次里没有可读门禁摘要"
    return {
        "facts_only": True,
        "status": status,
        "path": path_str,
        "summary_line": summary_line,
        "batch_id": batch_id,
        "batch_as_of_date": batch_as_of_date,
        "offline_eval_window_end": str(offline_eval_window_end or "") or None,
        "by_trader": by_trader,
        "blocked_traders": blocked_traders,
        "allowed_traders": allowed_traders,
        "missing_traders": missing_traders,
    }


def _describe_compare_delta(label: str, value: float | None) -> str:
    try:
        if value is None:
            return f"{label}=N/A"
        delta = float(value)
    except (TypeError, ValueError, OverflowError):
        return f"{label}=N/A"
    if abs(delta) < 1e-12:
        return f"{label}持平0.0%"
    if delta > 0.0:
        return f"{label}多{_fmt_pct_short(delta)}"
    return f"{label}少{_fmt_pct_short(abs(delta))}"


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


def describe_execution_sanity_scope_caption() -> str:
    return "这里只看离线评估窗口内的执行与拒单事实，不等同于某一天的交易计划事实。"



def humanize_rejection_reason_category(category: str) -> str:
    key = str(category or "").strip().lower()
    if key == "cash":
        return "资金不足/现金受限"
    if key == "t_plus_1":
        return "T+1 锁仓不可卖"
    if key == "lot_size":
        return "A 股一手约束"
    if key == "price_limit":
        return "涨跌停价格限制"
    if key == "position":
        return "持仓不足/不可卖"
    if key == "invalid_order":
        return "订单参数无效"
    if key == "unknown":
        return "未知拒单原因"
    if key == "other":
        return "其他拒单原因"
    return str(category or "").strip() or "未知拒单原因"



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
    eq_ret: float | None
    gov_minus_cand_ret: float | None
    gov_minus_eq_ret: float | None
    cand_minus_eq_ret: float | None
    # B-line (monitoring-only): unified fitness score derived from evidence metrics.
    cand_fitness: float | None
    gov_fitness: float | None
    eq_fitness: float | None
    gov_minus_cand_fitness: float | None
    gov_minus_eq_fitness: float | None
    cand_minus_eq_fitness: float | None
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
            # Cash constraint is usually a sizing/capital issue (not necessarily `untradable`).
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



def _trader_held_add_label(trader_type: str) -> str:
    return {
        "explorer": "探索席位",
        "trend": "趋势席位",
        "opportunistic": "机会席位",
    }.get(str(trader_type or "").strip().lower(), str(trader_type or "未知席位").strip() or "未知席位")


def _select_latest_reports_by_window_end(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _sort_key(r: dict[str, Any]) -> tuple[str, str]:
        return (str(r.get("window_end") or ""), str(r.get("_path") or ""))

    def _try_parse_generated_at(r: dict[str, Any]) -> datetime | None:
        try:
            s = str(r.get("generated_at") or "").strip()
            if not s:
                return None
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None

    raw_ordered = sorted([r for r in reports if isinstance(r, dict)], key=_sort_key)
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
        if t_new is None and t_old is None and str(rep.get("_path") or "") > str(prev.get("_path") or ""):
            by_window_end[we] = rep

    return sorted(by_window_end.values(), key=_sort_key)


def _summarize_held_add_compare_windows(
    *,
    reports: list[dict[str, Any]],
    trader_type: str,
    preferred_horizon: int,
) -> dict[str, Any]:
    required_windows = 3
    required_positive_windows = 2
    ordered = _select_latest_reports_by_window_end(reports)
    compare_ready_windows = 0
    positive_delta_windows = 0
    recent_windows: list[dict[str, Any]] = []

    for rep in ordered:
        results = rep.get("results")
        if not isinstance(results, dict):
            continue
        h_used, item = _pick_metrics(results=results, trader_type=str(trader_type or ""), preferred_horizon=int(preferred_horizon))
        if not isinstance(item, dict):
            continue

        cand = _extract_metrics(item, block_key="candidate")
        eq = _extract_eq_metrics(item)
        diag = _extract_execution_diagnostics(item, block_key="candidate")
        cost = diag.get("cost") if isinstance(diag, dict) and isinstance(diag.get("cost"), dict) else {}
        exp = _extract_metrics(item, block_key="candidate_held_add_experiment")
        exp_diag = _extract_execution_diagnostics(item, block_key="candidate_held_add_experiment")
        exp_cost = exp_diag.get("cost") if isinstance(exp_diag, dict) and isinstance(exp_diag.get("cost"), dict) else {}

        current_drawdown = _safe_float(cand.get("max_drawdown")) if isinstance(cand, dict) else None
        current_turnover = _safe_float(cost.get("turnover")) if isinstance(cost, dict) else None
        cand_ret = _safe_float(cand.get("total_return")) if isinstance(cand, dict) and bool(cand.get("success")) else None
        eq_ret = _safe_float(eq.get("total_return")) if isinstance(eq, dict) and bool(eq.get("success")) else None
        exp_ret = _safe_float(exp.get("total_return")) if isinstance(exp, dict) and bool(exp.get("success")) else None
        exp_drawdown = _safe_float(exp.get("max_drawdown")) if isinstance(exp, dict) and bool(exp.get("success")) else None
        exp_turnover = _safe_float(exp_cost.get("turnover")) if isinstance(exp_cost, dict) else None

        compare_ready = all(
            value is not None
            for value in (cand_ret, eq_ret, exp_ret, current_drawdown, current_turnover, exp_drawdown, exp_turnover)
        )
        row: dict[str, Any] = {
            "window_end": str(rep.get("window_end") or "").strip() or None,
            "horizon_used": h_used,
            "compare_ready": bool(compare_ready),
        }
        if compare_ready:
            delta_vs_equal_weight = float(cand_ret - eq_ret)
            delta_vs_current = float(exp_ret - cand_ret)
            max_drawdown_worsen = float(abs(float(exp_drawdown)) - abs(float(current_drawdown)))
            turnover_worsen = float(float(exp_turnover) - float(current_turnover))
            risk_gate_status = "risk_within_limits"
            if float(max_drawdown_worsen) > 0.10 or float(turnover_worsen) > 0.20:
                risk_gate_status = "risk_limit_breached"
            business_compare_status = "better_or_equal" if float(exp_ret) + 1e-12 >= float(cand_ret) else "worse_than_current"
            compare_ready_windows += 1
            if float(delta_vs_equal_weight) > 0.0:
                positive_delta_windows += 1
            row.update(
                {
                    "delta_vs_equal_weight": delta_vs_equal_weight,
                    "delta_vs_current_trader": delta_vs_current,
                    "max_drawdown_worsen": max_drawdown_worsen,
                    "turnover_worsen": turnover_worsen,
                    "risk_gate_status": risk_gate_status,
                    "business_compare_status": business_compare_status,
                }
            )
        recent_windows.append(row)

    status = "ready"
    summary = f"多窗口对照已就绪：完整窗口 {int(compare_ready_windows)}/{int(required_windows)}，跑赢 equal_weight 窗口 {int(positive_delta_windows)}/{int(required_windows)}"
    if int(compare_ready_windows) < int(required_windows):
        status = "insufficient_compare_windows"
        summary = f"多窗口对照仍不足：完整窗口 {int(compare_ready_windows)}/{int(required_windows)}"
    elif int(positive_delta_windows) < int(required_positive_windows):
        status = "insufficient_positive_windows"
        summary = f"多窗口胜出仍不足：跑赢 equal_weight 窗口 {int(positive_delta_windows)}/{int(required_windows)}"

    return {
        "facts_only": True,
        "project_compare_status": str(status),
        "project_compare_ready_windows": int(compare_ready_windows),
        "project_compare_positive_delta_windows": int(positive_delta_windows),
        "project_compare_required_windows": int(required_windows),
        "project_compare_required_positive_windows": int(required_positive_windows),
        "project_compare_summary": str(summary),
        "project_compare_recent_windows": list(recent_windows[-5:]),
    }



def _build_trader_held_add_gate(
    *,
    trader_type: str,
    results: dict[str, Any],
    preferred_horizon: int,
    window_end: str | None,
    weekly_evidence_sources: dict[str, Any],
    recommendation: dict[str, Any],
    execution_sanity: dict[str, Any],
    trader_evidence_window_end: dict[str, Any],
    history_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    trader_key = str(trader_type or "").strip().lower()
    trader_label = _trader_held_add_label(trader_key)
    required_windows = 3
    required_trading_days = 60
    real_weekly = int(weekly_evidence_sources.get("real_weekly_unique_window_ends") or 0)
    unique_windows = int(weekly_evidence_sources.get("unique_window_ends_total") or 0)
    sample_gate_status = "project_level_ready"
    if real_weekly < required_windows:
        sample_gate_status = "insufficient_project_windows"
    elif int(preferred_horizon or 0) < required_trading_days:
        sample_gate_status = "insufficient_project_horizon"

    h_used, item = _pick_metrics(results=results, trader_type=trader_key, preferred_horizon=int(preferred_horizon))
    cand = _extract_metrics(item, block_key="candidate") if isinstance(item, dict) else None
    eq = _extract_eq_metrics(item) if isinstance(item, dict) else None
    diag = _extract_execution_diagnostics(item, block_key="candidate") if isinstance(item, dict) else None
    cost = diag.get("cost") if isinstance(diag, dict) and isinstance(diag.get("cost"), dict) else {}
    exp = _extract_metrics(item, block_key="candidate_held_add_experiment") if isinstance(item, dict) else None
    exp_diag = _extract_execution_diagnostics(item, block_key="candidate_held_add_experiment") if isinstance(item, dict) else None
    exp_cost = exp_diag.get("cost") if isinstance(exp_diag, dict) and isinstance(exp_diag.get("cost"), dict) else {}
    current_drawdown = _safe_float(cand.get("max_drawdown")) if isinstance(cand, dict) else None
    current_turnover = _safe_float(cost.get("turnover")) if isinstance(cost, dict) else None
    cand_ret = _safe_float(cand.get("total_return")) if isinstance(cand, dict) and bool(cand.get("success")) else None
    eq_ret = _safe_float(eq.get("total_return")) if isinstance(eq, dict) and bool(eq.get("success")) else None
    exp_ret = _safe_float(exp.get("total_return")) if isinstance(exp, dict) and bool(exp.get("success")) else None
    exp_drawdown = _safe_float(exp.get("max_drawdown")) if isinstance(exp, dict) and bool(exp.get("success")) else None
    exp_turnover = _safe_float(exp_cost.get("turnover")) if isinstance(exp_cost, dict) else None
    delta = float(cand_ret - eq_ret) if cand_ret is not None and eq_ret is not None else None
    delta_vs_current = float(exp_ret - cand_ret) if exp_ret is not None and cand_ret is not None else None
    max_drawdown_worsen = (
        float(abs(float(exp_drawdown)) - abs(float(current_drawdown)))
        if exp_drawdown is not None and current_drawdown is not None
        else None
    )
    turnover_worsen = (
        float(float(exp_turnover) - float(current_turnover))
        if exp_turnover is not None and current_turnover is not None
        else None
    )
    exec_by_trader = execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    trader_exec_row = exec_by_trader.get(trader_key) if isinstance(exec_by_trader.get(trader_key), dict) else {}
    trader_evidence = trader_evidence_window_end.get(trader_key) if isinstance(trader_evidence_window_end.get(trader_key), dict) else {}
    project_compare = _summarize_held_add_compare_windows(
        reports=history_reports,
        trader_type=trader_key,
        preferred_horizon=int(preferred_horizon),
    )

    risk_gate_status = "baseline_compare_missing"
    business_compare_status = "baseline_compare_missing"
    experiment_metrics_status = "missing"
    if isinstance(item, dict) and isinstance(item.get("candidate_held_add_experiment"), dict) and item.get("candidate_held_add_experiment"):
        experiment_metrics_status = "incomplete"
        if exp_ret is not None and exp_drawdown is not None and exp_turnover is not None and current_drawdown is not None and current_turnover is not None and cand_ret is not None:
            experiment_metrics_status = "ready"
            risk_gate_status = "risk_within_limits"
            if (max_drawdown_worsen is not None and float(max_drawdown_worsen) > 0.10) or (turnover_worsen is not None and float(turnover_worsen) > 0.20):
                risk_gate_status = "risk_limit_breached"
            business_compare_status = "better_or_equal" if float(exp_ret) + 1e-12 >= float(cand_ret) else "worse_than_current"
        else:
            risk_gate_status = "baseline_compare_incomplete"
            business_compare_status = "compare_metrics_missing"

    compare_summary = f"实验对照缺失：{trader_key} 最小收益对照未齐"
    if not isinstance(item, dict) or cand_ret is None or eq_ret is None:
        compare_summary = f"实验对照缺失：{trader_key} 最小收益对照未齐"
    elif not (
        isinstance(item, dict)
        and isinstance(item.get("candidate_held_add_experiment"), dict)
        and item.get("candidate_held_add_experiment")
    ):
        compare_summary = "实验对照缺失：还没有 held_add 基线风险对照"
    elif experiment_metrics_status != "ready":
        compare_summary = "实验对照未齐：缺收益/回撤/换手完整对照"
    else:
        compare_summary = (
            f"实验收益={_fmt_pct_short(exp_ret)} | 当前收益={_fmt_pct_short(cand_ret)} | "
            f"{_describe_compare_delta('回撤', max_drawdown_worsen)} | {_describe_compare_delta('换手', turnover_worsen)}"
        )

    out = {
        "facts_only": True,
        "scope": f"{trader_key}_held_add_c2",
        "preferred_horizon": int(preferred_horizon),
        "window_end": str(window_end or "") or None,
        "required_windows": int(required_windows),
        "required_trading_days": int(required_trading_days),
        "observed_project_real_weekly_windows": int(real_weekly),
        "observed_project_unique_windows": int(unique_windows),
        "sample_gate_status": str(sample_gate_status),
        "risk_gate_status": str(risk_gate_status),
        "business_compare_status": str(business_compare_status),
        "experiment_metrics_status": str(experiment_metrics_status),
        "max_drawdown_worsen_limit": 0.10,
        "turnover_worsen_limit": 0.20,
        "current_window_max_drawdown": current_drawdown,
        "current_window_turnover": current_turnover,
        "candidate_total_return": cand_ret,
        "equal_weight_total_return": eq_ret,
        "delta_vs_equal_weight": delta,
        "experiment_total_return": exp_ret,
        "experiment_max_drawdown": exp_drawdown,
        "experiment_turnover": exp_turnover,
        "delta_vs_current_trader": delta_vs_current,
        "max_drawdown_worsen": max_drawdown_worsen,
        "turnover_worsen": turnover_worsen,
        "compare_summary": compare_summary,
        "horizon_used": h_used,
        "governance_decision": recommendation.get("decision"),
        "governance_reason": recommendation.get("reason"),
        "profitability_gate_status": recommendation.get("profitability_gate_status"),
        "execution_sanity_status": recommendation.get("execution_sanity_status"),
        "execution_by_trader_status": trader_exec_row.get("status"),
        "execution_by_trader_reason": trader_exec_row.get("reason"),
        "required_compare_plan": f"candidate_vs_{trader_key}_held_add_experiment",
        "baseline_plan": f"current_{trader_key}_without_held_add",
        "experiment_plan": f"future_{trader_key}_with_minimal_held_add",
        "trader_plan_status": (trader_evidence.get("plan_summary") or {}).get("status") if isinstance(trader_evidence, dict) else None,
        **dict(project_compare),
    }
    if trader_key == "explorer":
        out["delta_vs_current_explorer"] = delta_vs_current

    gate_decision = "defer"
    gate_headline = f"{trader_label} 当前可继续观察，不建议立即补 held_add"
    gate_claim_boundary = "当前还不能宣称加仓值得进入主链"
    gate_next_focus = "继续补更多完整窗口回放"
    gate_reason = "gate_incomplete"

    if not isinstance(item, dict) or cand_ret is None or eq_ret is None:
        gate_decision = "fail"
        gate_headline = f"{trader_label} 当前不建议补 held_add"
        gate_claim_boundary = f"当前 {trader_key} 连最小窗口收益对照都不完整，不能进入 held_add 实验"
        gate_next_focus = f"先补齐 {trader_key} 的最小离线评估结果，再继续观察"
        gate_reason = f"missing_{trader_key}_eval"
    elif sample_gate_status != "project_level_ready":
        gate_reason = "sample_gate_not_ready"
        gate_claim_boundary = "当前项目级样本仍不足，不能宣称加仓值得进入主链"
        gate_next_focus = f"先补齐更多完整窗口回放，再继续观察 {trader_key}"
    elif (
        str(recommendation.get("decision") or "") == "propose_pause_and_investigate"
        or str(recommendation.get("profitability_gate_status") or "") == "fail"
        or str(recommendation.get("execution_sanity_status") or "") == "fail"
    ):
        gate_reason = "project_governance_blocked"
        gate_claim_boundary = f"当前项目级治理仍有 blocker，不能把 {trader_key} 的局部正向窗口外推成可加仓"
        gate_next_focus = f"先处理治理 blocker，再继续观察 {trader_key} 是否值得进入 held_add 实验"
    elif trader_key == "opportunistic" and str(out.get("project_compare_status") or "") != "ready":
        gate_reason = "project_compare_not_ready"
        gate_claim_boundary = "当前机会席位的多窗口 held_add 对照仍不够稳，不能宣称已可进入最小实验"
        gate_next_focus = "继续累计至少 3 个完整 compare 窗口，并确保至少 2 个窗口跑赢 equal_weight"
    elif str(out.get("risk_gate_status") or "") == "baseline_compare_missing":
        gate_reason = "risk_baseline_missing"
        gate_claim_boundary = "当前缺少 held_add 实验基线风险对照，不能宣称已可进入最小实验"
        gate_next_focus = "先补 held_add 实验前基线风险对照，再决定是否进入最小实验"
    elif str(out.get("risk_gate_status") or "") == "baseline_compare_incomplete":
        gate_reason = "risk_compare_incomplete"
        gate_claim_boundary = "当前 held_add 实验对照指标还不完整，不能宣称已可进入最小实验"
        gate_next_focus = "先补齐 held_add 实验的收益/回撤/换手对照，再决定是否进入最小实验"
    elif str(out.get("risk_gate_status") or "") == "risk_limit_breached":
        gate_decision = "fail"
        gate_headline = f"{trader_label} 当前不建议补 held_add"
        gate_claim_boundary = "当前 held_add 实验相对基线已明显放大回撤或换手，不能进入主链"
        gate_next_focus = "先回看 held_add 触发条件与预算边界，再决定是否继续实验"
        gate_reason = "risk_gate_failed"
    elif str(out.get("business_compare_status") or "") == "worse_than_current":
        gate_decision = "fail"
        gate_headline = f"{trader_label} 当前不建议补 held_add"
        gate_claim_boundary = "当前 held_add 实验相对无 held_add 基线收益更差，不能进入主链"
        gate_next_focus = "先回看 held_add 触发条件，确认为什么加仓后反而更差"
        gate_reason = "business_compare_negative"
    elif delta is not None and float(delta) > 0.0 and str(out.get("risk_gate_status") or "") == "risk_within_limits" and str(out.get("business_compare_status") or "") == "better_or_equal":
        gate_decision = "pass"
        gate_headline = f"{trader_label} 可进入最小 held_add 实验"
        gate_claim_boundary = "当前仅表示可进入最小实验，不表示已证明长期更赚钱"
        gate_next_focus = "补 held_add 最小实现与对应 evidence 测试"
        gate_reason = "ready_for_minimal_experiment"

    out["gate_decision"] = gate_decision
    out["gate_headline"] = gate_headline
    out["gate_claim_boundary"] = gate_claim_boundary
    out["gate_next_focus"] = gate_next_focus
    out["gate_reason"] = gate_reason
    return out



def _build_explorer_held_add_gate(
    *,
    results: dict[str, Any],
    preferred_horizon: int,
    window_end: str | None,
    weekly_evidence_sources: dict[str, Any],
    recommendation: dict[str, Any],
    execution_sanity: dict[str, Any],
    trader_evidence_window_end: dict[str, Any],
    history_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    return _build_trader_held_add_gate(
        trader_type="explorer",
        results=results,
        preferred_horizon=preferred_horizon,
        window_end=window_end,
        weekly_evidence_sources=weekly_evidence_sources,
        recommendation=recommendation,
        execution_sanity=execution_sanity,
        trader_evidence_window_end=trader_evidence_window_end,
        history_reports=history_reports,
    )



def _build_trend_held_add_gate(
    *,
    results: dict[str, Any],
    preferred_horizon: int,
    window_end: str | None,
    weekly_evidence_sources: dict[str, Any],
    recommendation: dict[str, Any],
    execution_sanity: dict[str, Any],
    trader_evidence_window_end: dict[str, Any],
    history_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    return _build_trader_held_add_gate(
        trader_type="trend",
        results=results,
        preferred_horizon=preferred_horizon,
        window_end=window_end,
        weekly_evidence_sources=weekly_evidence_sources,
        recommendation=recommendation,
        execution_sanity=execution_sanity,
        trader_evidence_window_end=trader_evidence_window_end,
        history_reports=history_reports,
    )


def _build_opportunistic_held_add_gate(
    *,
    results: dict[str, Any],
    preferred_horizon: int,
    window_end: str | None,
    weekly_evidence_sources: dict[str, Any],
    recommendation: dict[str, Any],
    execution_sanity: dict[str, Any],
    trader_evidence_window_end: dict[str, Any],
    history_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    return _build_trader_held_add_gate(
        trader_type="opportunistic",
        results=results,
        preferred_horizon=preferred_horizon,
        window_end=window_end,
        weekly_evidence_sources=weekly_evidence_sources,
        recommendation=recommendation,
        execution_sanity=execution_sanity,
        trader_evidence_window_end=trader_evidence_window_end,
        history_reports=history_reports,
    )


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
    except OSError:
        return out
    return out


def _evidence_mode_of_offline_eval_report(rep: dict[str, Any]) -> str:
    """Best-effort evidence mode marker from offline-eval reports.

    Contract:
    - backfill tools may write inputs.evidence_mode="backfill"
    - replay_weekly is treated as governed-safe weekly evidence (like real_weekly, but generated via strict replay tool)
    - missing/unknown is treated as "real_weekly" (default, production-like)
    """
    try:
        inputs = rep.get("inputs") if isinstance(rep.get("inputs"), dict) else {}
        mode = str(inputs.get("evidence_mode") or "").strip().lower()
        return mode or "real_weekly"
    except (AttributeError, TypeError, ValueError):
        return "real_weekly"


def _summarize_weekly_evidence_sources(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize evidence sources by unique window_end (facts-only)."""
    real_weekly: set[str] = set()
    backfill: set[str] = set()
    unknown: set[str] = set()

    for rep in reports or []:
        try:
            we = str(rep.get("window_end") or "").strip()
            if not we:
                continue
            mode = _evidence_mode_of_offline_eval_report(rep)
            if mode == "backfill":
                backfill.add(we)
            elif mode in {"real_weekly", "replay_weekly"}:
                real_weekly.add(we)
            else:
                # Future-proof: treat other modes as "unknown", but do NOT count them as backfill.
                unknown.add(we)
        except (AttributeError, TypeError, ValueError):
            continue

    # Note: sets may overlap if inconsistent mode markers exist across reruns. We keep it simple:
    # real_weekly has priority over backfill for conservative "publish readiness" gating.
    backfill = backfill - real_weekly
    unknown = unknown - real_weekly - backfill

    return {
        "facts_only": True,
        "unique_window_ends_total": int(len({*real_weekly, *backfill, *unknown})),
        "real_weekly_unique_window_ends": int(len(real_weekly)),
        "backfill_unique_window_ends": int(len(backfill)),
        "unknown_mode_unique_window_ends": int(len(unknown)),
        "mode_rule": "inputs.evidence_mode in {'real_weekly','replay_weekly',''} => governed-safe weekly; 'backfill' => backfill",
    }


def _compute_profitability_gate(
    *,
    reports: list[dict[str, Any]],
    trader_types: list[str],
    horizons: list[int],
    min_weeks: int,
    epsilon_ret: float,
    materiality_ret: float = 0.002,
    block_key: str = "candidate",
    mean_key: str = "mean_cand_minus_eq_ret",
    reason_prefix: str = "candidate",
) -> dict[str, Any]:
    """Compute a soft profitability health signal using offline-eval history.

    Advisory rule:
    - For each required horizon, use the most recent N reports ("weeks") and
      average(cand_total_return - equal_weight_total_return) across trader_types.
    - A horizon is marked weak only when the tail mean is materially below zero
      and weak weeks are frequent enough; one noisy negative week is not a
      release blocker.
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
        except (TypeError, ValueError):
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
            by_trader_diffs: dict[str, float] = {}
            candidate_trade_count_total = 0
            candidate_avg_invested_values: list[float] = []
            candidate_exposure_fields_seen = False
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
                diff = float(cand_ret - eq_ret)
                diffs.append(diff)
                by_trader_diffs[str(tt)] = diff
                trade_count = _safe_int(cand_m.get("trade_count"))
                avg_invested_ratio = _safe_float(cand_m.get("avg_invested_ratio"))
                if trade_count is not None:
                    candidate_exposure_fields_seen = True
                    candidate_trade_count_total += max(0, int(trade_count))
                if avg_invested_ratio is not None:
                    candidate_exposure_fields_seen = True
                    candidate_avg_invested_values.append(max(0.0, float(avg_invested_ratio)))

            mean_diff = (sum(diffs) / float(len(diffs))) if diffs else None
            weeks.append(
                {
                    "window_end": window_end,
                    mean_key: mean_diff,
                    "traders_used": int(len(diffs)),
                    "traders_missing": missing_traders,
                    "by_trader_cand_minus_eq_ret": dict(by_trader_diffs),
                    "candidate_exposure_fields_seen": bool(candidate_exposure_fields_seen),
                    "candidate_trade_count_total": int(candidate_trade_count_total),
                    "candidate_avg_invested_ratio_mean": (
                        sum(candidate_avg_invested_values) / float(len(candidate_avg_invested_values))
                        if candidate_avg_invested_values
                        else None
                    ),
                }
            )
        by_horizon[int(h)] = {"weeks": weeks}

    missing_horizons: list[int] = []
    failed_horizons: list[int] = []
    tail_exposure_by_horizon: dict[int, dict[str, Any]] = {}
    for h, payload in by_horizon.items():
        weeks = payload.get("weeks")
        if not isinstance(weeks, list) or not weeks:
            missing_horizons.append(int(h))
            continue
        valid = [w for w in weeks if isinstance(w, dict) and w.get(mean_key) is not None]
        tail_for_diagnostics = valid[-int(min_weeks) :] if len(valid) >= int(min_weeks) else list(valid)
        trader_tail_values: dict[str, list[float]] = {}
        trader_negative_weeks: dict[str, int] = {}
        for row in tail_for_diagnostics:
            trader_map = (
                row.get("by_trader_cand_minus_eq_ret")
                if isinstance(row.get("by_trader_cand_minus_eq_ret"), dict)
                else {}
            )
            for trader_type, raw_value in trader_map.items():
                value = _safe_float(raw_value)
                if value is None:
                    continue
                trader_tail_values.setdefault(str(trader_type), []).append(float(value))
                if float(value) < -float(epsilon_ret):
                    trader_negative_weeks[str(trader_type)] = int(trader_negative_weeks.get(str(trader_type), 0)) + 1
        weakest_traders: list[dict[str, Any]] = []
        for trader_type, values in trader_tail_values.items():
            if not values:
                continue
            weakest_traders.append(
                {
                    "trader_type": str(trader_type),
                    "weeks_used": int(len(values)),
                    "negative_weeks": int(trader_negative_weeks.get(str(trader_type), 0)),
                    "mean_cand_minus_eq_ret": float(sum(values) / float(len(values))),
                }
            )
        weakest_traders.sort(
            key=lambda item: (
                float(item.get("mean_cand_minus_eq_ret") or 0.0),
                -int(item.get("negative_weeks") or 0),
                str(item.get("trader_type") or ""),
            )
        )
        payload["tail_diagnostics"] = {
            "min_weeks_required": int(min_weeks),
            "tail_window_ends": [
                str(row.get("window_end") or "")
                for row in tail_for_diagnostics
                if isinstance(row, dict) and str(row.get("window_end") or "").strip()
            ],
            "tail_mean_cand_minus_eq_ret": (
                float(
                    sum(float(row.get(mean_key) or 0.0) for row in tail_for_diagnostics)
                    / float(len(tail_for_diagnostics))
                )
                if tail_for_diagnostics
                else None
            ),
            "weakest_traders": weakest_traders,
        }
        if len(valid) < int(min_weeks):
            missing_horizons.append(int(h))
            continue
        tail = valid[-int(min_weeks) :]
        exposure_fields_seen = any(bool(w.get("candidate_exposure_fields_seen")) for w in tail if isinstance(w, dict))
        trade_count_total = 0
        avg_invested_values: list[float] = []
        for w in tail:
            if not isinstance(w, dict):
                continue
            try:
                trade_count_total += max(0, int(w.get("candidate_trade_count_total") or 0))
            except (TypeError, ValueError, OverflowError):
                pass
            avg_invested_ratio = _safe_float(w.get("candidate_avg_invested_ratio_mean"))
            if avg_invested_ratio is not None:
                avg_invested_values.append(max(0.0, float(avg_invested_ratio)))
        max_avg_invested_ratio = max(avg_invested_values) if avg_invested_values else None
        exposure_sufficient_for_attribution = bool(
            (not exposure_fields_seen)
            or trade_count_total > 0
            or (max_avg_invested_ratio is not None and float(max_avg_invested_ratio) > 0.0)
        )
        tail_exposure_by_horizon[int(h)] = {
            "weeks_used": int(len(tail)),
            "exposure_fields_seen": bool(exposure_fields_seen),
            "candidate_trade_count_total": int(trade_count_total),
            "candidate_max_avg_invested_ratio": max_avg_invested_ratio,
            "exposure_sufficient_for_attribution": bool(exposure_sufficient_for_attribution),
        }
        payload["tail_exposure_summary"] = dict(tail_exposure_by_horizon[int(h)])
        negative_weeks = sum(
            1
            for w in tail
            if isinstance(w, dict)
            and _safe_float(w.get(mean_key)) is not None
            and float(_safe_float(w.get(mean_key)) or 0.0) < -float(epsilon_ret)
        )
        weak_week_threshold = max(1, int((int(min_weeks) + 1) // 2))
        tail_mean = _safe_float((payload.get("tail_diagnostics") or {}).get("tail_mean_cand_minus_eq_ret"))
        payload["tail_diagnostics"]["negative_week_count"] = int(negative_weeks)
        payload["tail_diagnostics"]["weak_week_threshold"] = int(weak_week_threshold)
        payload["tail_diagnostics"]["materiality_ret"] = float(materiality_ret)
        if (
            tail_mean is not None
            and float(tail_mean) < -float(max(float(epsilon_ret), float(materiality_ret)))
            and int(negative_weeks) >= int(weak_week_threshold)
        ):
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

    insufficient_exposure_horizons = [
        int(h)
        for h in failed_horizons
        if isinstance(tail_exposure_by_horizon.get(int(h)), dict)
        and bool(tail_exposure_by_horizon[int(h)].get("exposure_fields_seen"))
        and not bool(tail_exposure_by_horizon[int(h)].get("exposure_sufficient_for_attribution"))
    ]
    advisory_level = "info"
    release_mode_guidance = "no_profitability_advisory"
    if status == "fail":
        if failed_horizons and set(failed_horizons).issubset(set(insufficient_exposure_horizons)):
            attribution_status = "insufficient_exposure"
            advisory_level = "watch"
            release_mode_guidance = "observe_or_shadow_until_exposure_is_attributable"
            decision_reason = "profitability_underperformance_without_deployed_exposure"
        else:
            attribution_status = "attributable_to_candidate_vs_baseline"
            failed_tail_means: list[float] = []
            for h in failed_horizons:
                payload = by_horizon.get(int(h)) if isinstance(by_horizon.get(int(h)), dict) else {}
                diag = payload.get("tail_diagnostics") if isinstance(payload.get("tail_diagnostics"), dict) else {}
                value = _safe_float(diag.get("tail_mean_cand_minus_eq_ret"))
                if value is not None:
                    failed_tail_means.append(float(value))
            worst_tail_mean = min(failed_tail_means) if failed_tail_means else 0.0
            advisory_level = "critical" if worst_tail_mean <= -0.02 else "warn"
            release_mode_guidance = (
                "manual_review_or_canary_only"
                if advisory_level == "critical"
                else "small_step_or_canary_with_risk_review"
            )
            decision_reason = "profitability_underperformance_advisory"
        decision_level = "advisory"
    elif status == "pass":
        decision_level = "pass"
        attribution_status = "not_applicable"
        decision_reason = "ok"
    else:
        decision_level = "no_block"
        attribution_status = "insufficient_data"
        decision_reason = str(reason)

    return {
        "facts_only": True,
        "status": status,
        "reason": reason,
        "decision_level": decision_level,
        "attribution_status": attribution_status,
        "decision_reason": decision_reason,
        "advisory_level": advisory_level,
        "release_mode_guidance": release_mode_guidance,
        "blocks_formal_capital_action": False,
        "blocks_readonly_diagnostics": False,
        "insufficient_exposure_horizons": insufficient_exposure_horizons,
        "config": {
            "block_key": str(block_key),
            "mean_key": str(mean_key),
            "reason_prefix": str(reason_prefix),
            "min_weeks": int(min_weeks),
            "horizons": horizons_i,
            "epsilon_ret": float(epsilon_ret),
            "materiality_ret": float(materiality_ret),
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
    profit_gate_min_weeks: int = 4,
    profit_gate_horizons: list[int] | None = None,
    profit_gate_epsilon_ret: float = 0.0,
    execution_sanity_rejected_ratio_fail: float = 0.2,
    execution_sanity_min_total_orders_for_ratio: int = 10,
    paper_feedback_min_plan_coverage_ratio: float | None = None,
    paper_feedback_min_portfolio_days: int | None = None,
    paper_feedback_enforce_missing: bool | None = None,
    rl_training_batch_last_path: str | Path = RL_TRAINING_BATCH_LAST,
    write: bool = True,
) -> dict[str, Any]:
    """生成 `是否考虑把 governed artifacts 纳入下一阶段 enforce 评估` 的证据快照。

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
    plan_input_consistency_window_end = (
        dict(report_inputs.get("plan_input_consistency_window_end") or {})
        if isinstance(report_inputs, dict) and isinstance(report_inputs.get("plan_input_consistency_window_end"), dict)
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
                    eq_ret=None,
                    gov_minus_cand_ret=None,
                    gov_minus_eq_ret=None,
                    cand_minus_eq_ret=None,
                    cand_fitness=None,
                    gov_fitness=None,
                    eq_fitness=None,
                    gov_minus_cand_fitness=None,
                    gov_minus_eq_fitness=None,
                    cand_minus_eq_fitness=None,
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

        cand_fit_res = compute_trading_fitness(m_cand, policy=fitness_policy)
        gov_fit_res = compute_trading_fitness(m_gov, policy=fitness_policy)
        eq_fit_res = compute_trading_fitness(m_eq, policy=fitness_policy)
        cand_fitness = cand_fit_res.score if cand_fit_res.status == "ok" else None
        gov_fitness = gov_fit_res.score if gov_fit_res.status == "ok" else None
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

        gov_minus_cand_fitness = None
        gov_minus_eq_fitness = None
        cand_minus_eq_fitness = None
        if cand_fitness is not None and gov_fitness is not None:
            gov_minus_cand_fitness = float(gov_fitness - cand_fitness)
        if eq_fitness is not None and gov_fitness is not None:
            gov_minus_eq_fitness = float(gov_fitness - eq_fitness)
        if eq_fitness is not None and cand_fitness is not None:
            cand_minus_eq_fitness = float(cand_fitness - eq_fitness)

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
                cand_fitness=cand_fitness,
                gov_fitness=gov_fitness,
                eq_fitness=eq_fitness,
                gov_minus_cand_fitness=gov_minus_cand_fitness,
                gov_minus_eq_fitness=gov_minus_eq_fitness,
                cand_minus_eq_fitness=cand_minus_eq_fitness,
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

    # Profitability gate (facts-only): prevent "promote governed" when the whole
    # candidate pipeline underperforms equal_weight for multiple weeks/horizons.
    hist_dir = Path(str(offline_eval_history_dir))
    history_reports = _iter_offline_eval_history_reports(hist_dir=hist_dir)
    last_rep = dict(report)
    last_rep["_path"] = str(src_path).replace("\\", "/")
    if not any(str(r.get("_path") or "") == str(last_rep.get("_path") or "") for r in history_reports):
        history_reports.append(last_rep)
    history_source_summary_all = summarize_offline_eval_history_sources(history_reports)
    formal_history_reports = filter_official_like_offline_eval_reports(history_reports)
    history_source_summary_formal = summarize_offline_eval_history_sources(formal_history_reports)
    gate_horizons = profit_gate_horizons if profit_gate_horizons is not None else [20, 60]
    evidence_sources = _summarize_weekly_evidence_sources(formal_history_reports)
    publish_min_weeks = int(profit_gate_min_weeks)
    publish_ready_real_weekly = bool(
        int(evidence_sources.get("real_weekly_unique_window_ends") or 0) >= publish_min_weeks
    )
    profitability_gate = _compute_profitability_gate(
        reports=formal_history_reports,
        trader_types=list(trader_types),
        horizons=list(gate_horizons),
        min_weeks=int(profit_gate_min_weeks),
        epsilon_ret=float(profit_gate_epsilon_ret),
        block_key="candidate",
        mean_key="mean_cand_minus_eq_ret",
        reason_prefix="candidate",
    )
    if isinstance(profitability_gate, dict):
        gate_inputs = profitability_gate.get("inputs") if isinstance(profitability_gate.get("inputs"), dict) else {}
        gate_inputs["source_policy"] = {
            "official_like_only": True,
            "all_reports": dict(history_source_summary_all),
            "formal_reports_used": dict(history_source_summary_formal),
        }
        profitability_gate["inputs"] = gate_inputs

    execution_sanity = _compute_execution_sanity(
        results=results,
        trader_types=list(trader_types),
        preferred_horizon=int(preferred_horizon),
        block_key="candidate",
        rejected_ratio_fail=float(execution_sanity_rejected_ratio_fail),
        min_total_orders_for_ratio=int(execution_sanity_min_total_orders_for_ratio),
    )

    execution_sanity_calibration = _compute_execution_sanity_calibration(
        reports=formal_history_reports,
        trader_types=list(trader_types),
        preferred_horizon=int(preferred_horizon),
        rejected_ratio_fail=float(execution_sanity_rejected_ratio_fail),
        min_total_orders_for_ratio=int(execution_sanity_min_total_orders_for_ratio),
    )
    rl_registry_gate = _read_rl_registry_gate_facts(
        batch_last_path=Path(str(rl_training_batch_last_path)),
        offline_eval_window_end=window_end,
        trader_types=list(trader_types),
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
        # 只给 `建议复核方向`，不做强业务规则；是否进入 enforce 必须走发布级决策。
        if avg_gov_minus_cand is not None and avg_gov_minus_cand > 0:
            recommendation["decision"] = "propose_enforce_governed"
            recommendation["reason"] = "governed_outperforms_default_on_average"
        else:
            recommendation["decision"] = "propose_keep_default"
            recommendation["reason"] = "governed_not_better_than_default_on_average"
        recommendation["avg_gov_minus_cand_ret"] = avg_gov_minus_cand
        # Publish-level readiness (production): backfill evidence can accelerate calibration/paper,
        # but must not be treated as sufficient for production publish decisions.
        recommendation["publish_ready_real_weekly"] = bool(publish_ready_real_weekly)
        recommendation["publish_min_weeks"] = int(publish_min_weeks)
        recommendation["real_weekly_unique_window_ends"] = int(evidence_sources.get("real_weekly_unique_window_ends") or 0)
        recommendation["backfill_unique_window_ends"] = int(evidence_sources.get("backfill_unique_window_ends") or 0)
        if recommendation.get("decision") == "propose_enforce_governed" and not publish_ready_real_weekly:
            recommendation["decision"] = "propose_keep_default"
            recommendation["reason"] = "insufficient_real_weekly_weeks_for_publish"

    blockers: list[str] = []
    capital_action_blockers: list[str] = []
    warnings: list[str] = []
    raw_snapshot_coverage_gate = _read_raw_snapshot_coverage_gate(path=Path(str(RAW_SNAPSHOT_COVERAGE_LAST)))
    required_open_day_gap_repair_gate = _read_required_open_day_gap_repair_gate(
        path=Path(str(REQUIRED_OPEN_DAY_GAP_REPAIR_LAST)),
        offline_eval_window_end=window_end,
    )
    raw_snapshot_coverage_gate_with_path = {
        "path": str(RAW_SNAPSHOT_COVERAGE_LAST).replace("\\", "/"),
        **dict(raw_snapshot_coverage_gate),
        "required_open_day_gap_repair": dict(required_open_day_gap_repair_gate),
    }
    paper_feedback_gate = _read_paper_trading_feedback_gate(path=Path(str(PAPER_FEEDBACK_LAST)))
    paper_equivalent_gate = _read_paper_equivalent_release_evidence_gate(
        path=Path(str(PAPER_EQUIVALENT_RELEASE_EVIDENCE_LAST)),
        offline_eval_window_end=window_end,
    )
    paper_feedback_gate_with_path = {
        "path": str(PAPER_FEEDBACK_LAST).replace("\\", "/"),
        **dict(paper_feedback_gate),
    }
    paper_equivalent_gate_with_path = {
        "path": str(PAPER_EQUIVALENT_RELEASE_EVIDENCE_LAST).replace("\\", "/"),
        **dict(paper_equivalent_gate),
    }
    paper_equivalent_usable = bool(paper_equivalent_gate.get("usable_for_paper_gate"))
    paper_equivalent_days = 0
    try:
        paper_equivalent_days = int(paper_equivalent_gate.get("portfolio_days") or 0)
    except (TypeError, ValueError, OverflowError):
        paper_equivalent_days = 0
    paper_equivalent_coverage = paper_equivalent_gate.get("plan_coverage_ratio")
    paper_equivalent_days_ready = bool(paper_equivalent_usable and paper_equivalent_days >= int(pf_min_days))
    paper_equivalent_coverage_ready = False
    try:
        paper_equivalent_coverage_ready = bool(
            paper_equivalent_usable
            and paper_equivalent_coverage is not None
            and float(paper_equivalent_coverage) >= float(pf_min_cov)
        )
    except (TypeError, ValueError, OverflowError):
        paper_equivalent_coverage_ready = False
    try:
        paper_feedback_days_for_readout = int(paper_feedback_gate.get("portfolio_days") or 0)
    except (TypeError, ValueError, OverflowError):
        paper_feedback_days_for_readout = 0

    # Apply trader evidence completeness override (most conservative): missing evidence means
    # offline metrics are not auditable/replayable.
    if trader_evidence_complete is False:
        blockers.append("missing_trader_evidence")
        recommendation["missing_trader_evidence"] = list(trader_evidence_missing)

    if bool(plan_input_consistency_window_end.get("stale_plan_inputs")):
        blockers.append("stale_plan_inputs_detected")
        recommendation["stale_plan_input_traders"] = list(plan_input_consistency_window_end.get("stale_traders") or [])

    # Apply data coverage override (conservative): if required raw snapshots are missing, pause.
    # Missing audit file should not block (scheduler may not have produced it yet).
    raw_gate_status = str(raw_snapshot_coverage_gate.get("status") or "")
    tail_gap_matches = bool(required_open_day_gap_repair_gate.get("window_end_matches"))
    tail_gap_has_missing = bool(required_open_day_gap_repair_gate.get("current_window_end_missing_required"))
    if tail_gap_matches:
        if tail_gap_has_missing:
            blockers.append("raw_snapshot_coverage_missing_required")
            recommendation["raw_snapshot_missing_end_day_keys"] = list(
                required_open_day_gap_repair_gate.get("missing_required_end_day_keys") or []
            )
    elif raw_gate_status == "success":
        mrt = raw_snapshot_coverage_gate.get("missing_required_total")
        try:
            if mrt is not None and int(mrt) > 0:
                blockers.append("raw_snapshot_coverage_missing_required")
        except (TypeError, ValueError, OverflowError):
            # ignore parse errors: evidence file exists but is malformed; treat as error
            blockers.append("raw_snapshot_coverage_error")
    elif raw_gate_status not in {"missing"}:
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
        except (TypeError, ValueError, OverflowError):
            pdays = 0
        if pdays < int(pf_min_days) and not paper_equivalent_days_ready:
            blockers.append("paper_trading_feedback_insufficient_days")
        elif pdays < int(pf_min_days) and paper_equivalent_days_ready:
            recommendation["paper_trading_feedback_insufficient_days_cleared_by"] = (
                "paper_equivalent_release_evidence"
            )

        cov = paper_feedback_gate.get("plan_coverage_ratio_used")
        try:
            if cov is not None and float(cov) < float(pf_min_cov) and not paper_equivalent_coverage_ready:
                blockers.append("paper_plan_chain_gap")
            elif cov is not None and float(cov) < float(pf_min_cov) and paper_equivalent_coverage_ready:
                recommendation["paper_plan_chain_gap_cleared_by"] = "paper_equivalent_release_evidence"
        except (TypeError, ValueError, OverflowError):
            blockers.append("paper_trading_feedback_invalid_coverage")
    elif p_status not in {"missing", "no_data", ""}:
        blockers.append("paper_trading_feedback_unknown_status")

    # Profitability gate is a soft advisory: it can guide release mode and
    # manual review, but must not be the sole hard blocker for capital actions.
    if isinstance(profitability_gate, dict) and profitability_gate.get("status") == "fail":
        advisory_level = str(profitability_gate.get("advisory_level") or "warn")
        warnings.append(f"profitability_gate_advisory:{advisory_level}")

    # Apply execution sanity override: reject/partial-fill signals indicate tradability/cost issues.
    if isinstance(execution_sanity, dict) and execution_sanity.get("status") == "fail":
        blockers.append("execution_sanity_failed")

    if blockers:
        recommendation["status"] = "pending_review"
        recommendation["decision"] = "propose_pause_and_investigate"
        recommendation["reason"] = blockers[0]
        recommendation["blockers"] = list(blockers)
    if capital_action_blockers:
        recommendation["capital_action_blockers"] = list(capital_action_blockers)
    if warnings:
        recommendation["warnings"] = list(warnings)

    recommendation["profitability_gate_status"] = str(
        profitability_gate.get("status") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["profitability_gate_decision_level"] = str(
        profitability_gate.get("decision_level") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["profitability_gate_attribution_status"] = str(
        profitability_gate.get("attribution_status") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["profitability_gate_advisory_level"] = str(
        profitability_gate.get("advisory_level") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["profitability_gate_release_mode_guidance"] = str(
        profitability_gate.get("release_mode_guidance") if isinstance(profitability_gate, dict) else "unknown"
    )
    recommendation["formal_capital_action_allowed"] = bool(not blockers and not capital_action_blockers)
    recommendation["readonly_diagnostics_allowed"] = True
    recommendation["execution_sanity_status"] = str(
        execution_sanity.get("status") if isinstance(execution_sanity, dict) else "unknown"
    )
    recommendation["rl_registry_gate_status"] = str(
        rl_registry_gate.get("status") if isinstance(rl_registry_gate, dict) else "unknown"
    )
    recommendation["rl_registry_gate_summary"] = str(
        rl_registry_gate.get("summary_line") if isinstance(rl_registry_gate, dict) else ""
    )
    recommendation["rl_registry_gate_blocked_traders"] = list(
        rl_registry_gate.get("blocked_traders") if isinstance(rl_registry_gate.get("blocked_traders"), list) else []
    )
    stock_selection_quality_reference = _build_stock_selection_quality_reference(
        snapshot_path=Path(str(STOCK_SELECTION_QUALITY_LAST)),
        weekly_rollup_path=Path(str(STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST)),
        preferred_horizon=int(preferred_horizon),
        offline_eval_window_end=window_end,
    )
    stock_selection_adopt_priority = _build_stock_selection_adopt_priority_reference(
        stock_selection_quality_reference=stock_selection_quality_reference,
        profitability_gate=profitability_gate,
    )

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
                "materiality_ret": 0.002,
                "decision_mode": "soft_advisory",
            },
            "weekly_evidence_sources": dict(evidence_sources),
            "offline_eval_history_source_policy": {
                "official_like_only_for_formal_gate": True,
                "all_reports": dict(history_source_summary_all),
                "formal_reports_used": dict(history_source_summary_formal),
            },
            "publish_gate": {
                "min_real_weekly_weeks": int(publish_min_weeks),
                "ready_real_weekly": bool(publish_ready_real_weekly),
                "note": "生产发布级决策口径：min_weeks 只认可 real_weekly（非 backfill）的周度样本；backfill 仅用于加速排障与阈值校准。",
            },
            "execution_sanity": {
                "rejected_ratio_fail": float(execution_sanity_rejected_ratio_fail),
                "min_total_orders_for_ratio": int(execution_sanity_min_total_orders_for_ratio),
            },
            "raw_snapshot_coverage_audit": raw_snapshot_coverage_gate_with_path,
            "paper_trading_feedback": {
                **dict(paper_feedback_gate_with_path),
                "enforce_missing_feedback": bool(pf_enforce_missing),
                "min_plan_coverage_ratio": float(pf_min_cov),
                "min_portfolio_days": int(pf_min_days),
                "offline_eval_window_end": str(window_end or ""),
                "equivalent_release_evidence": dict(paper_equivalent_gate_with_path),
                "insufficient_days_cleared_by_equivalent_evidence": bool(
                    paper_equivalent_days_ready
                    and str(paper_feedback_gate.get("status") or "") == "ok"
                    and paper_feedback_days_for_readout < int(pf_min_days)
                ),
            },
            "rl_training_batch_last_path": str(Path(str(rl_training_batch_last_path))).replace("\\", "/"),
            "plan_input_consistency_window_end": dict(plan_input_consistency_window_end),
            "stock_selection_quality_reference": {
                "status": str(stock_selection_quality_reference.get("status") or "missing"),
                "snapshot_path": str(
                    (stock_selection_quality_reference.get("snapshot") or {}).get("path") or ""
                ),
                "weekly_rollup_path": str(
                    (stock_selection_quality_reference.get("weekly_rollup") or {}).get("path") or ""
                ),
                "selector_repair_path": str(STOCK_SELECTOR_QUALITY_REPAIR_LAST).replace("\\", "/"),
                "preferred_horizon": int(preferred_horizon),
            },
        },
        "profitability_gate": profitability_gate,
        "execution_sanity": execution_sanity,
        "execution_sanity_calibration": execution_sanity_calibration,
        "rl_registry_gate": rl_registry_gate,
        "stock_selection_quality_reference": stock_selection_quality_reference,
        "stock_selection_adopt_priority": stock_selection_adopt_priority,
        "summary": {
            "avg_gov_minus_cand_ret": avg_gov_minus_cand,
            "avg_gov_minus_cand_fitness": avg_gov_minus_cand_fitness,
            "traders_with_governed": int(len(valid)),
            "traders_total": int(len(rows)),
        },
        "rows": [r.__dict__ for r in rows],
        "explorer_held_add_gate": _build_explorer_held_add_gate(
            results=results,
            preferred_horizon=int(preferred_horizon),
            window_end=window_end,
            weekly_evidence_sources=evidence_sources,
            recommendation=recommendation,
            execution_sanity=execution_sanity,
            trader_evidence_window_end=trader_evidence_window_end,
            history_reports=formal_history_reports,
        ),
        "trend_held_add_gate": _build_trend_held_add_gate(
            results=results,
            preferred_horizon=int(preferred_horizon),
            window_end=window_end,
            weekly_evidence_sources=evidence_sources,
            recommendation=recommendation,
            execution_sanity=execution_sanity,
            trader_evidence_window_end=trader_evidence_window_end,
            history_reports=formal_history_reports,
        ),
        "opportunistic_held_add_gate": _build_opportunistic_held_add_gate(
            results=results,
            preferred_horizon=int(preferred_horizon),
            window_end=window_end,
            weekly_evidence_sources=evidence_sources,
            recommendation=recommendation,
            execution_sanity=execution_sanity,
            trader_evidence_window_end=trader_evidence_window_end,
            history_reports=formal_history_reports,
        ),
        "recommendation": recommendation,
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
