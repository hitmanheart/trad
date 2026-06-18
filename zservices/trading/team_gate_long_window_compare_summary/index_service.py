"""
文件路径：zservices/trading/team_gate_long_window_compare_summary/index_service.py
文件名：index_service.py
文件职责：
- 作为 Team Gate 长窗 compare summary helper 子域的 canonical 入口；
- 承接 compare usage contract、paper replay summary 与 research summary 组装；
- 不改变 compare 主编排、输出路径或事实字段。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


def compare_usage_contract(*, compare_name: str) -> dict[str, Any]:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def extract_metric(report: dict[str, Any], *path_keys: str, default: float | None = None) -> float | None:
    cur: Any = report
    for key in path_keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    try:
        return float(cur)
    except (TypeError, ValueError):
        return default


def extract_paper_replay_summary(report: dict[str, Any]) -> dict[str, Any]:
    total_return = extract_metric(report, "result", "metrics_basic", "total_return")
    return {
        "status": str(report.get("status") or ""),
        "reason": report.get("reason") if isinstance(report, dict) else None,
        "final_value": extract_metric(report, "result", "metrics_basic", "final_value"),
        "total_return": total_return,
        "net_total_return_after_cost": total_return,
        "sharpe_ratio": extract_metric(report, "result", "metrics_basic", "sharpe_ratio"),
        "max_drawdown": extract_metric(report, "result", "metrics_basic", "max_drawdown"),
        "trade_count": extract_metric(report, "result", "metrics_basic", "trade_count"),
        "turnover": extract_metric(report, "result", "execution_diagnostics", "cost", "turnover"),
        "fees_total": extract_metric(report, "result", "execution_diagnostics", "cost", "fees_total"),
        "slippage_cost_abs": extract_metric(report, "result", "execution_diagnostics", "cost", "slippage_cost_abs"),
        "avg_invested_ratio": extract_metric(
            report,
            "result",
            "execution_diagnostics",
            "cash_utilization",
            "avg_invested_ratio",
        ),
        "avg_sum_target_position": extract_metric(
            report,
            "result",
            "execution_diagnostics",
            "signals_window",
            "avg_sum_target_position",
        ),
    }


def build_results_diff(
    *,
    compare_required: bool,
    apply_summary: dict[str, Any],
    off_summary: dict[str, Any],
) -> dict[str, Any]:
    if not compare_required:
        return {
            "compare_mode": "apply_only",
            "status": "not_requested_for_current_research_profile",
            "final_value_delta": None,
            "total_return_delta": None,
            "net_total_return_after_cost_delta": None,
            "sharpe_ratio_delta": None,
            "max_drawdown_delta": None,
            "trade_count_delta": None,
            "turnover_delta": None,
            "fees_total_delta": None,
            "slippage_cost_abs_delta": None,
            "avg_invested_ratio_delta": None,
            "avg_sum_target_position_delta": None,
        }

    return {
        "compare_mode": "off_apply_compare",
        "final_value_delta": float((apply_summary.get("final_value") or 0.0) - (off_summary.get("final_value") or 0.0)),
        "total_return_delta": float((apply_summary.get("total_return") or 0.0) - (off_summary.get("total_return") or 0.0)),
        "net_total_return_after_cost_delta": float(
            (apply_summary.get("net_total_return_after_cost") or 0.0)
            - (off_summary.get("net_total_return_after_cost") or 0.0)
        ),
        "sharpe_ratio_delta": float((apply_summary.get("sharpe_ratio") or 0.0) - (off_summary.get("sharpe_ratio") or 0.0)),
        "max_drawdown_delta": float((apply_summary.get("max_drawdown") or 0.0) - (off_summary.get("max_drawdown") or 0.0)),
        "trade_count_delta": float((apply_summary.get("trade_count") or 0.0) - (off_summary.get("trade_count") or 0.0)),
        "turnover_delta": float((apply_summary.get("turnover") or 0.0) - (off_summary.get("turnover") or 0.0)),
        "fees_total_delta": float((apply_summary.get("fees_total") or 0.0) - (off_summary.get("fees_total") or 0.0)),
        "slippage_cost_abs_delta": float(
            (apply_summary.get("slippage_cost_abs") or 0.0) - (off_summary.get("slippage_cost_abs") or 0.0)
        ),
        "avg_invested_ratio_delta": float(
            (apply_summary.get("avg_invested_ratio") or 0.0) - (off_summary.get("avg_invested_ratio") or 0.0)
        ),
        "avg_sum_target_position_delta": float(
            (apply_summary.get("avg_sum_target_position") or 0.0)
            - (off_summary.get("avg_sum_target_position") or 0.0)
        ),
    }


def build_full_research_summary(
    *,
    generated_at: str,
    started_at: str,
    window_start: str,
    window_end: str,
    inputs_payload: dict[str, Any],
    artifacts: dict[str, Any],
    execution_profile: dict[str, Any],
    acceptance_focus: dict[str, Any],
    off_summary: dict[str, Any],
    apply_summary: dict[str, Any],
    execution_diagnostics: dict[str, Any],
    progress: dict[str, Any],
    usage_contract: dict[str, Any],
    compare_required: bool,
    order_sensitivity: dict[str, Any],
) -> dict[str, Any]:
    results = {
        "execution_profile": dict(execution_profile),
        "acceptance_focus": dict(acceptance_focus),
        "off": dict(off_summary),
        "apply": dict(apply_summary),
        "execution_diagnostics": dict(execution_diagnostics),
        "diff": build_results_diff(
            compare_required=compare_required,
            apply_summary=apply_summary,
            off_summary=off_summary,
        ),
        "order_sensitivity": dict(order_sensitivity),
    }
    return {
        "status": "ok",
        "generated_at": generated_at,
        "started_at": started_at,
        "window_start": window_start,
        "window_end": window_end,
        "inputs": dict(inputs_payload),
        "artifacts": dict(artifacts),
        "results": results,
        "progress": dict(progress),
        "usage_contract": dict(usage_contract),
        "facts_only": True,
    }


@dataclass(frozen=True)
class UpdateSchedule:
    update_every_trading_days: int
    warmup_trading_days: int


def make_update_indices(*, n_days: int, sched: UpdateSchedule) -> set[int]:
    out: set[int] = set()
    step = max(1, int(sched.update_every_trading_days))
    warm = max(0, int(sched.warmup_trading_days))
    i = warm
    while i < int(n_days):
        out.add(int(i))
        i += step
    return out


__all__ = [
    "UpdateSchedule",
    "build_full_research_summary",
    "build_results_diff",
    "compare_usage_contract",
    "extract_metric",
    "extract_paper_replay_summary",
    "make_update_indices",
    "utc_now_iso",
]
