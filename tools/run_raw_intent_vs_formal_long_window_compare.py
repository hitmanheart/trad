#!/usr/bin/env python3
"""
文件路径：tools/run_raw_intent_vs_formal_long_window_compare.py
文件名：run_raw_intent_vs_formal_long_window_compare.py
文件职责：
- 提供“raw-intent vs formal 长窗只读对比”的正式 CLI 入口；
- 先在隔离研究链重建两轮 historical formal 计划，再从同一批 formal 计划导出 raw-intent 历史计划；
- 复用现有 production_aligned_replay / paper_trading / isolated_account_snapshot 基础设施，输出长期收益与回撤差异。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools.diagnostics.build_raw_trader_plan_adapter_smoke import build_raw_trader_plan_sandbox
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.held_action_replay_sandbox_service import (
    build_isolated_account_snapshots_from_portfolio_history,
)
from zservices.trading.max_position_size_offline_compare_service import (
    _build_research_account_snapshots,
)
from zservices.trading.production_aligned_replay_service import (
    generate_production_aligned_replay_report,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_paper_trading_last_report,
)


def _split_csv(raw: str) -> list[str]:
    return [str(item).strip() for item in str(raw or "").split(",") if str(item).strip()]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _sha1_12(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _to_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _delta(left: Any, right: Any) -> float | None:
    left_value = _to_float(left)
    right_value = _to_float(right)
    if left_value is None or right_value is None:
        return None
    return float(left_value - right_value)


def _extract_metrics(report: dict[str, Any]) -> dict[str, Any]:
    result = _dict_or_empty(report.get("result"))
    metrics_basic = _dict_or_empty(result.get("metrics_basic"))
    execution = _dict_or_empty(result.get("execution_diagnostics"))
    cash_utilization = _dict_or_empty(execution.get("cash_utilization"))
    plan_coverage = _dict_or_empty(execution.get("plan_coverage"))
    return {
        "status": str(report.get("status") or ""),
        "window_end": str(report.get("window_end") or ""),
        "total_return": metrics_basic.get("total_return"),
        "final_value": metrics_basic.get("final_value"),
        "max_drawdown": metrics_basic.get("max_drawdown"),
        "sharpe_ratio": metrics_basic.get("sharpe_ratio"),
        "trade_count": metrics_basic.get("trade_count"),
        "avg_invested_ratio": cash_utilization.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_utilization.get("avg_cash_ratio"),
        "plan_coverage_ratio": plan_coverage.get("plan_coverage_ratio"),
        "plan_window_start": plan_coverage.get("window_start"),
        "plan_window_end": plan_coverage.get("window_end"),
    }


def _build_compare_summary(*, raw_metrics: dict[str, Any], formal_metrics: dict[str, Any]) -> dict[str, Any]:
    total_return_delta = _delta(raw_metrics.get("total_return"), formal_metrics.get("total_return"))
    headline = "收益差异未知"
    if total_return_delta is not None:
        if total_return_delta > 0:
            headline = "RAW 长窗收益高于 formal"
        elif total_return_delta < 0:
            headline = "formal 长窗收益高于 RAW"
        else:
            headline = "RAW 与 formal 长窗收益相同"
    return {
        "headline": headline,
        "total_return_delta_raw_minus_formal": total_return_delta,
        "final_value_delta_raw_minus_formal": _delta(raw_metrics.get("final_value"), formal_metrics.get("final_value")),
        "max_drawdown_delta_raw_minus_formal": _delta(raw_metrics.get("max_drawdown"), formal_metrics.get("max_drawdown")),
        "sharpe_ratio_delta_raw_minus_formal": _delta(raw_metrics.get("sharpe_ratio"), formal_metrics.get("sharpe_ratio")),
        "trade_count_delta_raw_minus_formal": _delta(raw_metrics.get("trade_count"), formal_metrics.get("trade_count")),
        "avg_invested_ratio_delta_raw_minus_formal": _delta(
            raw_metrics.get("avg_invested_ratio"),
            formal_metrics.get("avg_invested_ratio"),
        ),
        "plan_coverage_ratio_delta_raw_minus_formal": _delta(
            raw_metrics.get("plan_coverage_ratio"),
            formal_metrics.get("plan_coverage_ratio"),
        ),
    }


def _collect_snapshot_days(*, snapshot_root: Path, start_date: str, end_date: str) -> list[str]:
    out: list[str] = []
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        day = path.name[:10]
        if len(day) != 10:
            continue
        if day < str(start_date) or day > str(end_date):
            continue
        out.append(day)
    return out


def _resolve_trading_days(*, start_date: str, end_date: str, snapshot_root: Path) -> list[str]:
    try:
        result = get_calendar_service().get_trading_days(start_date=start_date, end_date=end_date)
        trading_days = [str(item).strip() for item in (result.trading_days or []) if str(item).strip()]
        if trading_days:
            return trading_days
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass
    return _collect_snapshot_days(snapshot_root=snapshot_root, start_date=start_date, end_date=end_date)


def _extract_effective_plan_root(report: dict[str, Any]) -> Path:
    path_text = str((_dict_or_empty(report.get("results"))).get("effective_plan_root") or "").strip()
    if not path_text:
        raise RuntimeError("effective_plan_root_missing")
    return Path(path_text)


def _ensure_replay_prepare_ready(*, report: dict[str, Any], stage: str) -> None:
    status = str(report.get("status") or "").strip().lower()
    if status not in {"prepare_only", "ok"}:
        raise RuntimeError(f"{stage}_not_ready:{status or 'unknown'}")


def _extract_portfolio_history(report: dict[str, Any]) -> list[dict[str, Any]]:
    result = _dict_or_empty(report.get("result"))
    return [row for row in _list_or_empty(result.get("portfolio_history")) if isinstance(row, dict)]


def _extract_order_history(report: dict[str, Any]) -> list[dict[str, Any]]:
    result = _dict_or_empty(report.get("result"))
    return [row for row in _list_or_empty(result.get("order_history")) if isinstance(row, dict)]


def _resolve_initial_account_snapshot_path(*, snapshot_root: Path, start_date: str) -> str | None:
    candidate = snapshot_root / f"{str(start_date)}_account_snapshot.json"
    if candidate.exists():
        return candidate.as_posix()
    return None


def _counter_to_sorted_dict(counter: Counter[str]) -> dict[str, int]:
    return {key: int(counter[key]) for key in sorted(counter)}


def _build_streak_summary(
    flagged_days: list[str],
    *,
    ordered_reference_days: list[str] | None = None,
) -> dict[str, Any]:
    flagged: set[str] = {str(day).strip() for day in flagged_days if str(day).strip()}
    if not flagged:
        return {"count": 0, "longest_streak": 0, "longest_streak_start": None, "longest_streak_end": None}
    ordered = (
        [str(day).strip() for day in (ordered_reference_days or []) if str(day).strip()]
        if ordered_reference_days
        else sorted(flagged)
    )
    longest = 0
    current = 0
    longest_start: str | None = None
    longest_end: str | None = None
    current_start: str | None = None
    for day in ordered:
        if day not in flagged:
            current = 0
            current_start = None
            continue
        if current == 0:
            current = 1
            current_start = day
        else:
            current += 1
        if current > longest:
            longest = current
            longest_start = current_start
            longest_end = day
    return {
        "count": int(len(flagged)),
        "longest_streak": int(longest),
        "longest_streak_start": longest_start,
        "longest_streak_end": longest_end,
    }


def _summarize_replay_positions(report: dict[str, Any]) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    ordered_days = [str(row.get("date") or "").strip() for row in portfolio_history if isinstance(row, dict)]
    zero_position_days: list[str] = []
    for row in portfolio_history:
        positions = row.get("positions") if isinstance(row.get("positions"), dict) else {}
        has_position = any(_to_float(qty) and float(_to_float(qty) or 0.0) > 0.0 for qty in positions.values())
        if not has_position:
            zero_position_days.append(str(row.get("date") or ""))
    zero_summary = _build_streak_summary(zero_position_days, ordered_reference_days=ordered_days)
    return {
        "portfolio_day_count": int(len(portfolio_history)),
        "zero_position_days_count": int(zero_summary["count"]),
        "zero_position_longest_streak": int(zero_summary["longest_streak"]),
        "zero_position_longest_streak_start": zero_summary["longest_streak_start"],
        "zero_position_longest_streak_end": zero_summary["longest_streak_end"],
    }


def _extract_position_qty_map(row: dict[str, Any]) -> dict[str, float]:
    positions = row.get("positions") if isinstance(row.get("positions"), dict) else {}
    out: dict[str, float] = {}
    for symbol, qty in positions.items():
        value = _to_float(qty)
        if value is None:
            continue
        if abs(float(value)) <= 1e-9:
            continue
        out[str(symbol)] = float(value)
    return out


def _extract_snapshot_position_qty_map(snapshot: dict[str, Any]) -> dict[str, float]:
    positions = snapshot.get("positions") if isinstance(snapshot.get("positions"), dict) else {}
    out: dict[str, float] = {}
    for symbol, payload in positions.items():
        raw_qty = (payload or {}).get("shares") if isinstance(payload, dict) else payload
        value = _to_float(raw_qty)
        if value is None:
            continue
        if abs(float(value)) <= 1e-9:
            continue
        out[str(symbol)] = float(value)
    return out


def _load_snapshot_payload(*, snapshot_root: Path, day: str) -> dict[str, Any] | None:
    snapshot_path = snapshot_root / f"{day}_account_snapshot.json"
    if not snapshot_path.exists():
        return None
    try:
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _group_order_history_by_day(report: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _extract_order_history(report):
        day = str(row.get("engine_trading_date") or "").strip()
        if not day:
            continue
        out.setdefault(day, []).append(dict(row))
    return out


def _summarize_account_update_monitor(
    *,
    report: dict[str, Any],
    label: str,
) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    if len(portfolio_history) < 2:
        return {
            "label": str(label),
            "portfolio_day_count": int(len(portfolio_history)),
            "days_with_position_change": 0,
            "days_with_cash_change": 0,
            "days_with_value_change": 0,
            "days_with_orders": 0,
            "anomaly_count": 0,
            "anomaly_sample": [],
            "status": "insufficient_history",
        }

    orders_by_day = _group_order_history_by_day(report)
    anomalies: list[dict[str, Any]] = []
    days_with_position_change = 0
    days_with_cash_change = 0
    days_with_value_change = 0
    days_with_orders = 0
    monitored_days = 0

    for idx in range(1, len(portfolio_history)):
        prev_row = portfolio_history[idx - 1]
        row = portfolio_history[idx]
        if not isinstance(prev_row, dict) or not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        monitored_days += 1
        prev_positions = _extract_position_qty_map(prev_row)
        curr_positions = _extract_position_qty_map(row)
        symbols = sorted(set(prev_positions) | set(curr_positions))
        position_changed = any(abs(curr_positions.get(sym, 0.0) - prev_positions.get(sym, 0.0)) > 1e-9 for sym in symbols)
        cash_prev = float(_to_float(prev_row.get("cash")) or 0.0)
        cash_curr = float(_to_float(row.get("cash")) or 0.0)
        value_prev = float(_to_float(prev_row.get("portfolio_value")) or 0.0)
        value_curr = float(_to_float(row.get("portfolio_value")) or 0.0)
        cash_changed = abs(cash_curr - cash_prev) > 1e-9
        value_changed = abs(value_curr - value_prev) > 1e-9
        order_rows = orders_by_day.get(day) or []
        order_count = int(len(order_rows))
        if position_changed:
            days_with_position_change += 1
        if cash_changed:
            days_with_cash_change += 1
        if value_changed:
            days_with_value_change += 1
        if order_count > 0:
            days_with_orders += 1

        issues: list[str] = []
        if order_count > 0 and not (position_changed or cash_changed):
            issues.append("orders_without_position_or_cash_change")
        if order_count == 0 and position_changed:
            issues.append("position_changed_without_orders")
        if cash_curr < -1e-6:
            issues.append("negative_cash")
        if value_curr <= 0.0:
            issues.append("non_positive_portfolio_value")
        if issues:
            anomalies.append(
                {
                    "date": day,
                    "issues": list(issues),
                    "order_count": int(order_count),
                    "cash_prev": float(cash_prev),
                    "cash_curr": float(cash_curr),
                    "value_prev": float(value_prev),
                    "value_curr": float(value_curr),
                    "position_symbols_prev": list(sorted(prev_positions.keys())),
                    "position_symbols_curr": list(sorted(curr_positions.keys())),
                }
            )

    return {
        "label": str(label),
        "status": "ok",
        "portfolio_day_count": int(len(portfolio_history)),
        "monitored_transition_day_count": int(monitored_days),
        "days_with_position_change": int(days_with_position_change),
        "days_with_cash_change": int(days_with_cash_change),
        "days_with_value_change": int(days_with_value_change),
        "days_with_orders": int(days_with_orders),
        "anomaly_count": int(len(anomalies)),
        "anomaly_sample": list(anomalies[:20]),
    }


def _summarize_snapshot_build_monitor(
    *,
    portfolio_history: list[dict[str, Any]],
    snapshot_root: Path,
) -> dict[str, Any]:
    mismatches: list[dict[str, Any]] = []
    checked_days = 0
    missing_snapshot_days: list[str] = []
    for row in portfolio_history:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        checked_days += 1
        snapshot_path = snapshot_root / f"{day}_account_snapshot.json"
        snapshot = _load_snapshot_payload(snapshot_root=snapshot_root, day=day)
        if not isinstance(snapshot, dict):
            missing_snapshot_days.append(day)
            continue
        cash_hist = float(_to_float(row.get("cash")) or 0.0)
        cash_snap = float(_to_float(snapshot.get("cash")) or 0.0)
        value_hist = float(_to_float(row.get("portfolio_value")) or 0.0)
        value_snap = float(_to_float(snapshot.get("current_portfolio_value")) or 0.0)
        pos_hist = _extract_position_qty_map(row)
        pos_snap = _extract_snapshot_position_qty_map(snapshot)
        if abs(cash_hist - cash_snap) > 1e-6 or abs(value_hist - value_snap) > 1e-6 or pos_hist != pos_snap:
            mismatches.append(
                {
                    "date": day,
                    "cash_history": float(cash_hist),
                    "cash_snapshot": float(cash_snap),
                    "value_history": float(value_hist),
                    "value_snapshot": float(value_snap),
                    "positions_history": dict(pos_hist),
                    "positions_snapshot": dict(pos_snap),
                }
            )
    return {
        "checked_days": int(checked_days),
        "missing_snapshot_days_count": int(len(missing_snapshot_days)),
        "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
        "mismatch_count": int(len(mismatches)),
        "mismatch_sample": list(mismatches[:20]),
        "status": "ok" if not mismatches and not missing_snapshot_days else "warning",
    }


def _summarize_replay_vs_snapshot_drift(
    *,
    report: dict[str, Any],
    snapshot_root: Path,
    label: str,
) -> dict[str, Any]:
    portfolio_history = _extract_portfolio_history(report)
    if not portfolio_history:
        return {
            "label": str(label),
            "status": "insufficient_history",
            "checked_days": 0,
            "missing_snapshot_days_count": 0,
            "missing_snapshot_days_sample": [],
            "drift_day_count": 0,
            "drift_issue_counts": {},
            "first_drift_day": None,
            "zero_position_conflict_days_count": 0,
            "zero_position_conflict_longest_streak": 0,
            "zero_position_conflict_longest_streak_start": None,
            "zero_position_conflict_longest_streak_end": None,
            "max_abs_cash_drift": 0.0,
            "max_abs_value_drift": 0.0,
            "drift_sample": [],
        }

    issue_counts: Counter[str] = Counter()
    mismatches: list[dict[str, Any]] = []
    missing_snapshot_days: list[str] = []
    ordered_days: list[str] = []
    zero_position_conflict_days: list[str] = []
    max_abs_cash_drift = 0.0
    max_abs_value_drift = 0.0

    for row in portfolio_history:
        if not isinstance(row, dict):
            continue
        day = str(row.get("date") or "").strip()
        if not day:
            continue
        ordered_days.append(day)
        snapshot = _load_snapshot_payload(snapshot_root=snapshot_root, day=day)
        if not isinstance(snapshot, dict):
            missing_snapshot_days.append(day)
            continue

        replay_cash = float(_to_float(row.get("cash")) or 0.0)
        replay_value = float(_to_float(row.get("portfolio_value")) or 0.0)
        replay_positions = _extract_position_qty_map(row)
        snapshot_cash = float(_to_float(snapshot.get("cash")) or 0.0)
        snapshot_value = float(_to_float(snapshot.get("current_portfolio_value")) or 0.0)
        snapshot_positions = _extract_snapshot_position_qty_map(snapshot)
        cash_drift = float(replay_cash - snapshot_cash)
        value_drift = float(replay_value - snapshot_value)
        max_abs_cash_drift = max(max_abs_cash_drift, abs(cash_drift))
        max_abs_value_drift = max(max_abs_value_drift, abs(value_drift))

        issues: list[str] = []
        if abs(cash_drift) > 1e-6:
            issues.append("cash_drift")
        if abs(value_drift) > 1e-6:
            issues.append("value_drift")
        if replay_positions != snapshot_positions:
            issues.append("positions_drift")
        if not replay_positions and snapshot_positions:
            issues.append("replay_zero_but_snapshot_has_positions")
            zero_position_conflict_days.append(day)
        if replay_positions and not snapshot_positions:
            issues.append("replay_has_positions_but_snapshot_zero")

        if issues:
            for issue in issues:
                issue_counts[issue] += 1
            mismatches.append(
                {
                    "date": day,
                    "issues": list(issues),
                    "cash_replay": float(replay_cash),
                    "cash_snapshot": float(snapshot_cash),
                    "cash_drift": float(cash_drift),
                    "value_replay": float(replay_value),
                    "value_snapshot": float(snapshot_value),
                    "value_drift": float(value_drift),
                    "positions_replay": dict(replay_positions),
                    "positions_snapshot": dict(snapshot_positions),
                }
            )

    zero_conflict_summary = _build_streak_summary(
        zero_position_conflict_days,
        ordered_reference_days=ordered_days,
    )
    first_drift_day = mismatches[0]["date"] if mismatches else None
    return {
        "label": str(label),
        "reference_snapshot_root": snapshot_root.as_posix(),
        "status": "ok" if not mismatches and not missing_snapshot_days else "warning",
        "checked_days": int(len(ordered_days)),
        "missing_snapshot_days_count": int(len(missing_snapshot_days)),
        "missing_snapshot_days_sample": list(missing_snapshot_days[:20]),
        "drift_day_count": int(len(mismatches)),
        "drift_issue_counts": _counter_to_sorted_dict(issue_counts),
        "first_drift_day": first_drift_day,
        "zero_position_conflict_days_count": int(zero_conflict_summary["count"]),
        "zero_position_conflict_longest_streak": int(zero_conflict_summary["longest_streak"]),
        "zero_position_conflict_longest_streak_start": zero_conflict_summary["longest_streak_start"],
        "zero_position_conflict_longest_streak_end": zero_conflict_summary["longest_streak_end"],
        "max_abs_cash_drift": float(max_abs_cash_drift),
        "max_abs_value_drift": float(max_abs_value_drift),
        "drift_sample": list(mismatches[:20]),
    }


def _summarize_formal_generation_blockers(*, plan_root: Path, trading_days: list[str]) -> dict[str, Any]:
    status_counts: Counter[str] = Counter()
    diagnostics_reason_counts: Counter[str] = Counter()
    permission_mode_counts: Counter[str] = Counter()
    risk_hard_limits_status_counts: Counter[str] = Counter()
    top_constraint_reason_counts: Counter[str] = Counter()
    blocked_days: list[str] = []
    no_signals_days: list[str] = []
    days_with_missing_plan: list[str] = []

    for day in trading_days:
        plan_path = plan_root / str(day) / "trading_plan_default.json"
        if not plan_path.exists():
            days_with_missing_plan.append(str(day))
            continue
        try:
            payload = json.loads(plan_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            days_with_missing_plan.append(str(day))
            continue
        trading_plan = payload.get("trading_plan") if isinstance(payload.get("trading_plan"), dict) else {}
        status_text = str(trading_plan.get("status") or "").strip()
        if status_text:
            status_counts[status_text] += 1
        diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
        reason_text = str(diagnostics.get("reason") or "").strip()
        if reason_text:
            diagnostics_reason_counts[reason_text] += 1
        team_budget = (
            diagnostics.get("team_seat_budget")
            if isinstance(diagnostics.get("team_seat_budget"), dict)
            else {}
        )
        evidence_source_summary = (
            team_budget.get("evidence_source_summary")
            if isinstance(team_budget.get("evidence_source_summary"), dict)
            else {}
        )
        risk_hard_limits = (
            evidence_source_summary.get("risk_hard_limits")
            if isinstance(evidence_source_summary.get("risk_hard_limits"), dict)
            else {}
        )
        permission_mode = str(risk_hard_limits.get("permission_mode") or "").strip()
        if permission_mode:
            permission_mode_counts[permission_mode] += 1
        risk_status = str(risk_hard_limits.get("status") or "").strip()
        if risk_status:
            risk_hard_limits_status_counts[risk_status] += 1
        if bool(risk_hard_limits.get("global_risk_blocked")):
            blocked_days.append(str(day))

        change_reason_summary = (
            team_budget.get("change_reason_summary")
            if isinstance(team_budget.get("change_reason_summary"), dict)
            else {}
        )
        top_constraint_reasons = (
            change_reason_summary.get("top_constraint_reasons")
            if isinstance(change_reason_summary.get("top_constraint_reasons"), list)
            else []
        )
        for row in top_constraint_reasons:
            if not isinstance(row, dict):
                continue
            reason = str(row.get("reason") or "").strip()
            seat_count = int(_to_float(row.get("seat_count")) or 0.0)
            if reason:
                top_constraint_reason_counts[reason] += max(1, seat_count)
        if status_text == "no_signals" or reason_text == "no_trader_signals":
            no_signals_days.append(str(day))

    blocked_summary = _build_streak_summary(blocked_days, ordered_reference_days=trading_days)
    no_signals_summary = _build_streak_summary(no_signals_days, ordered_reference_days=trading_days)
    return {
        "trading_plan_status_counts": _counter_to_sorted_dict(status_counts),
        "diagnostics_reason_counts": _counter_to_sorted_dict(diagnostics_reason_counts),
        "permission_mode_counts": _counter_to_sorted_dict(permission_mode_counts),
        "risk_hard_limits_status_counts": _counter_to_sorted_dict(risk_hard_limits_status_counts),
        "top_constraint_reason_counts": _counter_to_sorted_dict(top_constraint_reason_counts),
        "global_risk_blocked_days_count": int(blocked_summary["count"]),
        "global_risk_blocked_longest_streak": int(blocked_summary["longest_streak"]),
        "global_risk_blocked_longest_streak_start": blocked_summary["longest_streak_start"],
        "global_risk_blocked_longest_streak_end": blocked_summary["longest_streak_end"],
        "no_signals_days_count": int(no_signals_summary["count"]),
        "no_signals_longest_streak": int(no_signals_summary["longest_streak"]),
        "no_signals_longest_streak_start": no_signals_summary["longest_streak_start"],
        "no_signals_longest_streak_end": no_signals_summary["longest_streak_end"],
        "days_with_missing_plan_count": int(len(days_with_missing_plan)),
        "days_with_missing_plan_sample": days_with_missing_plan[:10],
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="隔离研究链：raw-intent vs formal 长窗只读对比")
    parser.add_argument("--start-date", required=True, help="研究窗口开始日（YYYY-MM-DD）")
    parser.add_argument("--end-date", required=True, help="研究窗口结束日（YYYY-MM-DD）")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history", help="历史选股快照根目录")
    parser.add_argument("--sandbox-root", default="temp/raw_intent_vs_formal_long_window_compare", help="隔离研究输出根目录")
    parser.add_argument(
        "--trader-types",
        default="default,stable,trend,opportunistic,explorer",
        help="逗号分隔的 trader 列表",
    )
    parser.add_argument("--initial-cash", type=float, default=100000.0, help="研究链初始资金")
    parser.add_argument("--request-source", default="cli:raw_intent_vs_formal_long_window_compare", help="请求来源标签")
    return parser


def main() -> int:
    parser = _build_arg_parser()
    args = parser.parse_args()

    snapshot_root = Path(str(args.snapshot_root))
    if not snapshot_root.exists():
        raise SystemExit(f"snapshot_root_not_found:{snapshot_root.as_posix()}")

    sandbox_root = Path(str(args.sandbox_root))
    trader_types = _split_csv(str(args.trader_types))
    if "default" not in trader_types:
        trader_types = ["default", *trader_types]

    snapshot_days = _collect_snapshot_days(
        snapshot_root=snapshot_root,
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )
    if not snapshot_days:
        raise SystemExit("snapshot_days_empty_in_requested_window")
    trading_days = _resolve_trading_days(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        snapshot_root=snapshot_root,
    )
    if not trading_days:
        raise SystemExit("trading_days_empty_in_requested_window")

    compare_identity = {
        "start_date": str(args.start_date),
        "end_date": str(args.end_date),
        "snapshot_root": snapshot_root.as_posix(),
        "trader_types": list(trader_types),
        "initial_cash": float(args.initial_cash),
    }
    fp_sha12 = _sha1_12(compare_identity)
    trace_id = f"raw_intent_vs_formal_{fp_sha12}"

    research_accounts = _build_research_account_snapshots(
        days=list(snapshot_days),
        initial_cash=float(args.initial_cash),
        fp_sha12=str(fp_sha12),
    )
    research_account_root = str(research_accounts.get("account_snapshot_root") or "").strip()
    if not research_account_root:
        raise RuntimeError("research_account_snapshot_root_missing")

    round1 = generate_production_aligned_replay_report(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        trader_types=list(trader_types),
        replay_mode="rebuild_all_with_current_incumbents",
        window_sampling="latest_only",
        plan_root="reports/trader_plans",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=research_account_root,
        generated_plan_root_base=str(sandbox_root / "round1" / "generated_plans"),
        prepare_only=True,
        write_reports=False,
        write_last=False,
        write_history=False,
        runtime_channel=f"{trace_id}_r1",
        request_source=str(args.request_source),
        trace_id=f"{trace_id}__round1",
        alignment_mode="formal-current",
    )
    _ensure_replay_prepare_ready(report=round1, stage="round1")
    round1_plan_root = _extract_effective_plan_root(round1)

    horizon = int(len(trading_days))
    round1_paper = generate_paper_trading_last_report(
        plan_root=str(round1_plan_root),
        trader_type="default",
        window_end=str(args.end_date),
        horizon=horizon,
        retention_days=9999,
        apply_epoch_reset=False,
        write=False,
    )
    round1_paper_path = sandbox_root / "round1" / "paper_trading_last.json"
    _safe_write_json(round1_paper_path, round1_paper if isinstance(round1_paper, dict) else {"status": "error"})

    round2_snapshot_root = sandbox_root / "round2" / "accounting" / "account_snapshot_history"
    round2_snapshot_root.parent.mkdir(parents=True, exist_ok=True)
    round2_snapshot_build = build_isolated_account_snapshots_from_portfolio_history(
        portfolio_history=_extract_portfolio_history(round1_paper if isinstance(round1_paper, dict) else {}),
        order_history=_extract_order_history(round1_paper if isinstance(round1_paper, dict) else {}),
        snapshot_root=round2_snapshot_root,
        trace_id=trace_id,
        paper_payload_path=round1_paper_path.as_posix(),
        owner_trader="default",
    )

    round2 = generate_production_aligned_replay_report(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        trader_types=list(trader_types),
        replay_mode="rebuild_all_with_current_incumbents",
        window_sampling="latest_only",
        plan_root="reports/trader_plans",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(round2_snapshot_root),
        generated_plan_root_base=str(sandbox_root / "round2" / "generated_plans"),
        prepare_only=True,
        write_reports=False,
        write_last=False,
        write_history=False,
        runtime_channel=f"{trace_id}_r2",
        request_source=str(args.request_source),
        trace_id=f"{trace_id}__round2",
        alignment_mode="formal-current",
    )
    _ensure_replay_prepare_ready(report=round2, stage="round2")
    round2_plan_root = _extract_effective_plan_root(round2)
    initial_account_snapshot_path = _resolve_initial_account_snapshot_path(
        snapshot_root=round2_snapshot_root,
        start_date=str(args.start_date),
    )

    formal_resolved_root = sandbox_root / "compare" / "formal_resolved"
    raw_root = sandbox_root / "compare" / "raw_intent"
    adapter_summary = build_raw_trader_plan_sandbox(
        source_plan_root=str(round2_plan_root),
        sandbox_plan_root=str(raw_root),
        formal_resolved_plan_root=str(formal_resolved_root),
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )

    formal_report = generate_paper_trading_last_report(
        plan_root=str(formal_resolved_root),
        trader_type="default",
        window_end=str(args.end_date),
        horizon=horizon,
        retention_days=9999,
        apply_epoch_reset=False,
        initial_account_snapshot_path=initial_account_snapshot_path,
        write=False,
    )
    raw_report = generate_paper_trading_last_report(
        plan_root=str(raw_root),
        trader_type="default",
        window_end=str(args.end_date),
        horizon=horizon,
        retention_days=9999,
        apply_epoch_reset=False,
        initial_account_snapshot_path=initial_account_snapshot_path,
        write=False,
    )

    formal_metrics = _extract_metrics(formal_report if isinstance(formal_report, dict) else {})
    raw_metrics = _extract_metrics(raw_report if isinstance(raw_report, dict) else {})
    compare = _build_compare_summary(raw_metrics=raw_metrics, formal_metrics=formal_metrics)
    blocker_summary = _summarize_formal_generation_blockers(
        plan_root=round2_plan_root,
        trading_days=list(trading_days),
    )
    formal_replay_positions = _summarize_replay_positions(formal_report if isinstance(formal_report, dict) else {})
    raw_replay_positions = _summarize_replay_positions(raw_report if isinstance(raw_report, dict) else {})
    round1_portfolio_history = _extract_portfolio_history(round1_paper if isinstance(round1_paper, dict) else {})
    snapshot_build_monitor = _summarize_snapshot_build_monitor(
        portfolio_history=round1_portfolio_history,
        snapshot_root=round2_snapshot_root,
    )
    formal_account_monitor = _summarize_account_update_monitor(
        report=formal_report if isinstance(formal_report, dict) else {},
        label="formal",
    )
    raw_account_monitor = _summarize_account_update_monitor(
        report=raw_report if isinstance(raw_report, dict) else {},
        label="raw",
    )
    formal_vs_round2_snapshot_drift = _summarize_replay_vs_snapshot_drift(
        report=formal_report if isinstance(formal_report, dict) else {},
        snapshot_root=round2_snapshot_root,
        label="formal_vs_round2_snapshot",
    )

    out = {
        "status": "ok",
        "generated_at": _utc_now_iso(),
        "trace_id": trace_id,
        "inputs": {
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "snapshot_root": snapshot_root.as_posix(),
            "sandbox_root": sandbox_root.as_posix(),
            "trader_types": list(trader_types),
            "initial_cash": float(args.initial_cash),
            "request_source": str(args.request_source),
        },
        "window": {
            "calendar_trading_day_count": int(len(trading_days)),
            "calendar_first_day": trading_days[0],
            "calendar_last_day": trading_days[-1],
            "snapshot_day_count": int(len(snapshot_days)),
            "snapshot_first_day": snapshot_days[0],
            "snapshot_last_day": snapshot_days[-1],
        },
        "research_account_bootstrap": research_accounts,
        "round1": {
            "replay": round1,
            "plan_root": str(round1_plan_root).replace("\\", "/"),
            "paper_metrics": _extract_metrics(round1_paper if isinstance(round1_paper, dict) else {}),
            "paper_payload_path": round1_paper_path.as_posix(),
        },
        "round2": {
            "snapshot_build": round2_snapshot_build,
            "replay": round2,
            "plan_root": str(round2_plan_root).replace("\\", "/"),
        },
        "compare_plan_roots": {
            "formal_resolved_root": str(formal_resolved_root).replace("\\", "/"),
            "raw_root": str(raw_root).replace("\\", "/"),
            "adapter_summary": adapter_summary,
            "initial_account_snapshot_path": str(initial_account_snapshot_path or ""),
        },
        "formal": {
            "metrics": formal_metrics,
            "report": formal_report if isinstance(formal_report, dict) else {"status": "error"},
        },
        "raw": {
            "metrics": raw_metrics,
            "report": raw_report if isinstance(raw_report, dict) else {"status": "error"},
        },
        "compare": compare,
        "diagnostics": {
            "formal_generation_blockers": blocker_summary,
            "round2_snapshot_build_monitor": snapshot_build_monitor,
            "formal_replay_positions": formal_replay_positions,
            "raw_replay_positions": raw_replay_positions,
            "formal_account_update_monitor": formal_account_monitor,
            "raw_account_update_monitor": raw_account_monitor,
            "formal_vs_round2_snapshot_drift": formal_vs_round2_snapshot_drift,
            "known_limitations": [
                "long_window_compare_still_replays_plan_series_from_a_single_initial_account_seed",
                "when_round2_daily_account_context_and_compare_replay_path_diverge_further_work_is_still_needed",
            ],
        },
        "facts_only": True,
    }
    output_path = sandbox_root / "raw_intent_vs_formal_long_window_compare_last.json"
    _safe_write_json(output_path, out)
    out["artifacts"] = {"last": output_path.as_posix()}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
