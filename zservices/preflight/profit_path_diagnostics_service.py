"""
文件路径：zservices/preflight/profit_path_diagnostics_service.py
文件名：profit_path_diagnostics_service.py
文件职责：
- 复用正式 offline_eval / promotion_evidence / trader_plans / replay / team_gate 资产；
- 生成"赚钱链条诊断"只读快照；
- 回答 team 是否真增益、哪一层在吃利润、seat 是否挤占 trader 机会。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "profit_path_diagnostics_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_SCENE_LAST_ROOT = DEFAULT_OUTPUT_ROOT / "profit_path_diagnostics_scene_last"
_TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _scene_last_path(*, output_root: Path, scene_type: str) -> Path:
    safe_scene = str(scene_type or "unknown").replace("/", "_")
    return output_root / "profit_path_diagnostics_scene_last" / f"{safe_scene}.json"


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _f(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_path(root: Path, path_text: str) -> Path:
    text = str(path_text or "").strip()
    if not text:
        return Path()
    path = Path(text)
    if path.is_absolute():
        return path
    return root / path


def _mean(values: list[float | None]) -> float | None:
    nums = [float(v) for v in values if _is_number(v)]
    if not nums:
        return None
    return round(sum(nums) / float(len(nums)), 6)


def _sum_abs(values: list[float | None]) -> float | None:
    nums = [abs(float(v)) for v in values if _is_number(v)]
    if not nums:
        return None
    return round(sum(nums), 6)


def _count_strings(values: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        out[text] = int(out.get(text, 0)) + 1
    return out


def _learning_intent_successor_outputs(signal: dict[str, Any]) -> dict[str, Any]:
    sample = signal.get("learning_intent_independent_producer_shadow_sample")
    outputs = sample.get("candidate_outputs") if isinstance(sample, dict) and isinstance(sample.get("candidate_outputs"), dict) else {}
    out = dict(outputs or {})
    for field in (
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ):
        if field not in out and field in signal:
            out[field] = signal.get(field)
    return out


def _resolve_intended_target_for_diagnostics(signal: dict[str, Any]) -> tuple[float | None, str]:
    outputs = _learning_intent_successor_outputs(signal)
    candidate = _f(outputs.get("local_intended_target_position_before_position_sizing"))
    if candidate is not None:
        source = str(
            signal.get("local_intended_target_position_source")
            or signal.get("learning_intent_behavior_source")
            or "learning_intent_successor_candidate_outputs"
        ).strip()
        return candidate, source
    target = _f(signal.get("target_position"))
    if target is not None:
        return target, "target_position_degraded_read"
    return None, "missing"


def _resolve_urgency_for_diagnostics(signal: dict[str, Any]) -> tuple[float | None, str]:
    outputs = _learning_intent_successor_outputs(signal)
    candidate = _f(outputs.get("local_urgency_before_rebalance_scheduler"))
    if candidate is not None:
        source = str(
            signal.get("local_urgency_source")
            or signal.get("learning_intent_behavior_source")
            or "learning_intent_successor_candidate_outputs"
        ).strip()
        return candidate, source
    return None, "missing"


def _extract_cost_metrics(candidate: dict[str, Any]) -> dict[str, Any]:
    execution = candidate.get("execution_diagnostics") if isinstance(candidate.get("execution_diagnostics"), dict) else {}
    cost = execution.get("cost") if isinstance(execution.get("cost"), dict) else {}
    signals_window = execution.get("signals_window") if isinstance(execution.get("signals_window"), dict) else {}
    return {
        "turnover": _f(cost.get("turnover")),
        "fees_total": _f(cost.get("fees_total")),
        "slippage_cost_abs": _f(cost.get("slippage_cost_abs")),
        "avg_sum_target_position": _f(signals_window.get("avg_sum_target_position")),
    }


def _extract_fee_after_net_return(metrics: dict[str, Any], candidate: dict[str, Any]) -> float | None:
    for key in ("net_total_return_after_cost", "profitability_after_fee", "fee_after_net_return", "total_return"):
        value = _f(metrics.get(key))
        if value is not None:
            return value
    raw = candidate.get("raw") if isinstance(candidate.get("raw"), dict) else {}
    return _f(raw.get("net_total_return_after_cost"))


def _pick_eval_node(results: dict[str, Any], role: str, preferred_horizon: int = 20) -> dict[str, Any]:
    matched: list[tuple[int, dict[str, Any]]] = []
    prefix = f"{role}__"
    for key, value in results.items():
        if not isinstance(value, dict) or not str(key).startswith(prefix):
            continue
        suffix = str(key).split("__", 1)[1]
        try:
            horizon = int(suffix)
        except (TypeError, ValueError, OverflowError):
            horizon = preferred_horizon
        matched.append((horizon, value))
    if not matched:
        return {}
    matched.sort(key=lambda item: (abs(item[0] - preferred_horizon), item[0]))
    return matched[0][1]


def _extract_offline_eval_role_rows(payload: dict[str, Any] | None, preferred_horizon: int = 20) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    report = payload if isinstance(payload, dict) else {}
    results = report.get("results") if isinstance(report.get("results"), dict) else {}
    rows: list[dict[str, Any]] = []
    equal_weight_metrics: dict[str, Any] = {}
    for role in ("default", *_TRADERS):
        node = _pick_eval_node(results, role, preferred_horizon=preferred_horizon)
        candidate = node.get("candidate") if isinstance(node.get("candidate"), dict) else {}
        metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        execution = candidate.get("execution_diagnostics") if isinstance(candidate.get("execution_diagnostics"), dict) else {}
        cash_utilization = execution.get("cash_utilization") if isinstance(execution.get("cash_utilization"), dict) else {}
        if role == "default":
            baselines = node.get("baselines") if isinstance(node.get("baselines"), dict) else {}
            equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
            equal_weight_metrics = equal_weight.get("metrics") if isinstance(equal_weight.get("metrics"), dict) else {}
        if not metrics:
            continue
        cost_metrics = _extract_cost_metrics(candidate)
        rows.append(
            {
                "role": role,
                "window_end": str(node.get("window_end") or report.get("window_end") or ""),
                "window_start": str(node.get("window_start") or ""),
                "horizon": int(node.get("horizon") or preferred_horizon),
                "total_return": _f(metrics.get("total_return")),
                "fee_after_net_return": _extract_fee_after_net_return(metrics, candidate),
                "max_drawdown": _f(metrics.get("max_drawdown")),
                "sharpe_ratio": _f(metrics.get("sharpe_ratio")),
                "win_rate": _f(metrics.get("win_rate")),
                "profit_factor": _f(metrics.get("profit_factor")),
                "trade_count": int(metrics.get("trade_count") or 0) if metrics else 0,
                "avg_invested_ratio": _f(cash_utilization.get("avg_invested_ratio")),
                "turnover": cost_metrics.get("turnover"),
                "fees_total": cost_metrics.get("fees_total"),
                "slippage_cost_abs": cost_metrics.get("slippage_cost_abs"),
                "avg_sum_target_position": cost_metrics.get("avg_sum_target_position"),
                "success": bool(metrics.get("success")) if "success" in metrics else None,
            }
        )
    return rows, equal_weight_metrics


def _build_team_value_add_for_offline_eval(payload: dict[str, Any] | None) -> dict[str, Any]:
    rows, equal_weight_metrics = _extract_offline_eval_role_rows(payload)
    default_row = next((row for row in rows if row.get("role") == "default"), {})
    trader_rows = [row for row in rows if str(row.get("role") or "") in _TRADERS]
    best_single = max(
        trader_rows,
        key=lambda item: float(item.get("total_return") or float("-inf")),
        default={},
    )
    default_return = _f(default_row.get("total_return"))
    best_return = _f(best_single.get("total_return"))
    equal_return = _f(equal_weight_metrics.get("total_return"))
    status = "ready" if default_row else "missing"
    headline = "缺少 default/team 正式离线评估，暂时无法判断 team 是否真增益。"
    if status == "ready":
        headline = (
            f"team 近窗收益={default_return:.4f}，相对最强单 Trader 差值="
            f"{round(float(default_return) - float(best_return), 6):+.4f}"
            if _is_number(default_return)
            and _is_number(best_return)
            else "team 已有窗口，但缺少 total_return。"
        )
    aggregate = {
        "team_minus_best_single_total_return": round(float(default_return) - float(best_return), 6)
        if _is_number(default_return) and _is_number(best_return)
        else None,
        "team_minus_equal_weight_total_return": round(float(default_return) - float(equal_return), 6)
        if _is_number(default_return) and _is_number(equal_return)
        else None,
        "team_turnover": _f(default_row.get("turnover")),
        "best_single_turnover": _f(best_single.get("turnover")),
        "team_fee_after_net_return": _f(default_row.get("fee_after_net_return")),
        "best_single_fee_after_net_return": _f(best_single.get("fee_after_net_return")),
        "team_win_rate": _f(default_row.get("win_rate")),
        "best_single_win_rate": _f(best_single.get("win_rate")),
        "team_profit_factor": _f(default_row.get("profit_factor")),
        "best_single_profit_factor": _f(best_single.get("profit_factor")),
    }
    return {
        "status": status,
        "headline": headline,
        "preferred_horizon_days": int(default_row.get("horizon") or 20),
        "default": default_row,
        "best_single_trader": {
            "status": "ready" if best_single else "missing",
            "role": str(best_single.get("role") or ""),
            "total_return": best_return,
            "max_drawdown": _f(best_single.get("max_drawdown")),
            "sharpe_ratio": _f(best_single.get("sharpe_ratio")),
            "delta_vs_default": round(float(default_return) - float(best_return), 6)
            if _is_number(default_return) and _is_number(best_return)
            else None,
        },
        "equal_weight": {
            "status": "ready" if equal_weight_metrics else "missing",
            "total_return": equal_return,
            "max_drawdown": _f(equal_weight_metrics.get("max_drawdown")),
            "sharpe_ratio": _f(equal_weight_metrics.get("sharpe_ratio")),
            "delta_vs_default": round(float(default_return) - float(equal_return), 6)
            if _is_number(default_return) and _is_number(equal_return)
            else None,
        },
        "equal_weight_committee": {
            "status": "missing_research_comparator",
            "summary": "当前仓库没有稳定正式 equal_weight_committee 对照器；这里只能显式保留缺口。",
        },
        "aggregate": aggregate,
        "role_rows": rows,
    }


def _build_team_value_add_for_team_gate(payload: dict[str, Any] | None) -> dict[str, Any]:
    report = payload if isinstance(payload, dict) else {}
    results = report.get("results") if isinstance(report.get("results"), dict) else {}
    apply_node = results.get("apply") if isinstance(results.get("apply"), dict) else {}
    off_node = results.get("off") if isinstance(results.get("off"), dict) else {}
    diff_node = results.get("diff") if isinstance(results.get("diff"), dict) else {}
    return {
        "status": "ready" if apply_node else "missing",
        "headline": str(results.get("summary_headline") or "缺少 apply/off 对照结果。"),
        "compare_mode": str(diff_node.get("compare_mode") or ""),
        "apply": apply_node,
        "off": off_node,
        "diff": diff_node,
        "aggregate": {
            "team_minus_off_total_return": _f(diff_node.get("total_return_delta")),
            "team_minus_off_sharpe_ratio": _f(diff_node.get("sharpe_ratio_delta")),
            "team_minus_off_turnover": _f(diff_node.get("turnover_delta")),
            "team_fee_after_net_return": _f(apply_node.get("net_total_return_after_cost")),
            "off_fee_after_net_return": _f(off_node.get("net_total_return_after_cost")),
            "team_avg_sum_target_position": _f(apply_node.get("avg_sum_target_position")),
            "off_avg_sum_target_position": _f(off_node.get("avg_sum_target_position")),
        },
        "best_single_trader": {"status": "missing_scene_not_supported"},
        "equal_weight": {"status": "missing_scene_not_supported"},
        "equal_weight_committee": {"status": "missing_research_comparator"},
    }

def _load_trader_plan_payloads(*, plan_root: Path | None, window_end: str, default_plan: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    payloads: dict[str, dict[str, Any]] = {}
    if plan_root and window_end:
        for trader in _TRADERS:
            path = plan_root / window_end / f"trading_plan_{trader}.json"
            payload = _try_read_json(path)
            if isinstance(payload, dict):
                payloads[trader] = payload
    default_payload = default_plan if isinstance(default_plan, dict) else {}
    signals = default_payload.get("signals") if isinstance(default_payload.get("signals"), list) else []
    default_diag_by_trader = (
        ((default_payload.get("diagnostics") or {}).get("per_trader"))
        if isinstance((default_payload.get("diagnostics") or {}).get("per_trader"), dict)
        else {}
    )
    for trader in _TRADERS:
        if trader in payloads:
            continue
        trader_signals = [
            dict(item)
            for item in signals
            if isinstance(item, dict) and str(item.get("owner_trader") or item.get("seat_id") or "") == trader
        ]
        trader_diag = default_diag_by_trader.get(trader) if isinstance(default_diag_by_trader.get(trader), dict) else {}
        if trader_signals or trader_diag:
            payloads[trader] = {}
            if trader_signals:
                payloads[trader]["signals"] = trader_signals
            if trader_diag:
                payloads[trader]["diagnostics"] = dict(trader_diag)
    return payloads


def _normalize_plan_diag_entry(node: dict[str, Any] | None) -> dict[str, Any]:
    raw = node if isinstance(node, dict) else {}
    if not raw:
        return {}
    diagnostics = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else None
    if isinstance(diagnostics, dict):
        return dict(raw)
    return {"diagnostics": dict(raw)}


def _merge_plan_diag_by_trader(*sources: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for source in sources:
        current = source if isinstance(source, dict) else {}
        for trader_key, node in current.items():
            key = str(trader_key or "").strip()
            if not key or key in merged:
                continue
            normalized = _normalize_plan_diag_entry(node if isinstance(node, dict) else {})
            if normalized:
                merged[key] = normalized
    return merged


def _extract_default_diag_from_plan(plan: dict[str, Any] | None) -> dict[str, Any]:
    payload = plan if isinstance(plan, dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    if not diagnostics:
        return {}
    team_budget = diagnostics.get("team_seat_budget") if isinstance(diagnostics.get("team_seat_budget"), dict) else {}
    seats = team_budget.get("seats") if isinstance(team_budget.get("seats"), dict) else {}
    active = 0
    limited = 0
    frozen = 0
    for seat_node in seats.values():
        if not isinstance(seat_node, dict):
            continue
        status = str(seat_node.get("status") or "").strip().lower()
        if status == "active":
            active += 1
        elif status == "limited":
            limited += 1
        elif status == "frozen":
            frozen += 1
    out = dict(diagnostics)
    if seats and not isinstance(out.get("team_seat_budget_summary"), dict):
        out["team_seat_budget_summary"] = {
            "seat_count": int(len(seats)),
            "active_seat_count": int(active),
            "limited_seat_count": int(limited),
            "frozen_seat_count": int(frozen),
        }
    return out


def _load_style_fit_shadow_report(input_root: Path) -> dict[str, Any] | None:
    return _try_read_json(input_root / "tmp" / "style_fit_shadow_report_last.json")


def _load_held_action_score_report(input_root: Path) -> dict[str, Any] | None:
    return _try_read_json(input_root / "tmp" / "held_action_score_report_last.json")


def _trade_symbol(trade: dict[str, Any]) -> str:
    return str(trade.get("symbol") or trade.get("asset_id") or "").strip()


def _trade_date(trade: dict[str, Any]) -> str:
    raw = str(trade.get("execution_time") or trade.get("timestamp") or trade.get("date") or "").strip()
    return raw[:10]


def _load_paper_execution_facts(input_root: Path, window_end: str) -> dict[str, list[dict[str, Any]]]:
    paper = _try_read_json(input_root / "paper_trading_last.json")
    result = paper.get("result") if isinstance(paper, dict) and isinstance(paper.get("result"), dict) else {}
    trades = result.get("trade_history") if isinstance(result.get("trade_history"), list) else []
    by_symbol: dict[str, list[dict[str, Any]]] = {}
    if not window_end:
        return by_symbol
    for trade in trades:
        if not isinstance(trade, dict) or _trade_date(trade) != window_end:
            continue
        symbol = _trade_symbol(trade)
        if not symbol:
            continue
        fact = {
            "source": "paper_trading_last.trade_history",
            "execution_time": str(trade.get("execution_time") or trade.get("timestamp") or ""),
            "side": str(trade.get("action") or trade.get("side") or ""),
            "quantity": _f(trade.get("executed_quantity") or trade.get("quantity")),
            "price": _f(trade.get("executed_price") or trade.get("price")),
            "order_id": str(trade.get("order_id") or ""),
        }
        by_symbol.setdefault(symbol, []).append(fact)
    return by_symbol


def _build_held_action_shadow_watch(held_action_score_report: dict[str, Any] | None) -> dict[str, Any]:
    raw = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    per_trader = raw.get("per_trader") if isinstance(raw.get("per_trader"), dict) else {}
    rows: list[dict[str, Any]] = []
    reduce_exit_count = 0
    add_candidate_count = 0
    keep_count = 0
    pressured_traders: list[str] = []
    for trader in _TRADERS:
        node = per_trader.get(trader) if isinstance(per_trader.get(trader), dict) else {}
        if not node:
            continue
        action_counts = node.get("action_hint_counts") if isinstance(node.get("action_hint_counts"), dict) else {}
        reduce_count = int(action_counts.get("reduce") or 0)
        exit_count = int(action_counts.get("exit") or 0)
        trader_reduce_exit = reduce_count + exit_count
        reduce_exit_count += trader_reduce_exit
        add_candidate_count += int(action_counts.get("add_candidate") or 0)
        keep_count += int(action_counts.get("keep") or 0)
        if trader_reduce_exit > 0:
            pressured_traders.append(trader)
        rows.append(
            {
                "trader_type": trader,
                "status": str(node.get("status") or ""),
                "held_action_count": int(node.get("held_action_count") or 0),
                "score_0_1_mean": _f(node.get("score_0_1_mean")),
                "reduce_count": reduce_count,
                "exit_count": exit_count,
                "keep_count": int(action_counts.get("keep") or 0),
                "add_candidate_count": int(action_counts.get("add_candidate") or 0),
            }
        )
    return {
        "status": "ready" if rows else "missing",
        "headline": (
            f"已汇总 held_action shadow：reduce/exit={reduce_exit_count}，keep={keep_count}，候选加仓={add_candidate_count}。"
            if rows
            else "缺少 held_action_score shadow，暂时无法判断老仓动作压力。"
        ),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "aggregate": {
            "available_trader_count": int(summary.get("available_trader_count") or 0),
            "held_action_count": int(summary.get("held_action_count") or 0),
            "reduce_exit_count": int(reduce_exit_count),
            "keep_count": int(keep_count),
            "add_candidate_count": int(add_candidate_count),
            "pressured_traders": list(dict.fromkeys(pressured_traders)),
        },
        "rows": rows,
    }


def _build_style_authenticity(
    plan_diag_by_trader: dict[str, Any],
    trader_plan_payloads: dict[str, dict[str, Any]],
    style_fit_shadow_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    style_fit_root = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    style_fit_per_trader = (
        style_fit_root.get("per_trader")
        if isinstance(style_fit_root.get("per_trader"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    symbols_by_trader: dict[str, set[str]] = {}
    active_traders: list[str] = []
    for trader in _TRADERS:
        node = plan_diag_by_trader.get(trader) if isinstance(plan_diag_by_trader.get(trader), dict) else {}
        diagnostics = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
        trader_diag = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
        summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
        plan_payload = trader_plan_payloads.get(trader) if isinstance(trader_plan_payloads.get(trader), dict) else {}
        signals = plan_payload.get("signals") if isinstance(plan_payload.get("signals"), list) else []
        if not summary and not signals:
            continue
        if not summary:
            summary = {}
        action_counts = summary.get("action_counts") if isinstance(summary.get("action_counts"), dict) else {}
        mode_counts = summary.get("seat_action_mode_counts") if isinstance(summary.get("seat_action_mode_counts"), dict) else {}
        dominant_mode = max(mode_counts.items(), key=lambda item: int(item[1] or 0))[0] if mode_counts else ""
        target_pairs = [
            _resolve_intended_target_for_diagnostics(item)
            for item in signals
            if isinstance(item, dict)
        ]
        urgency_pairs = [
            _resolve_urgency_for_diagnostics(item)
            for item in signals
            if isinstance(item, dict)
        ]
        target_values = [value for value, _source in target_pairs]
        urgency_values = [value for value, _source in urgency_pairs]
        intent_source_counts = _count_strings([source for value, source in target_pairs if value is not None])
        local_urgency_source_counts = _count_strings([source for value, source in urgency_pairs if value is not None])
        raw_strength_values = [_f(item.get("raw_strength")) for item in signals if isinstance(item, dict)]
        symbols = {
            str(item.get("symbol") or "")
            for item in signals
            if isinstance(item, dict) and str(item.get("symbol") or "").strip()
        }
        symbols_by_trader[trader] = symbols
        active_traders.append(trader)
        total_actions = int(action_counts.get("buy") or 0) + int(action_counts.get("hold") or 0) + int(action_counts.get("sell") or 0)
        style_fit_row = style_fit_per_trader.get(trader) if isinstance(style_fit_per_trader.get(trader), dict) else {}
        rows.append(
            {
                "trader_type": trader,
                "buy_count": int(action_counts.get("buy") or 0),
                "hold_count": int(action_counts.get("hold") or 0),
                "sell_count": int(action_counts.get("sell") or 0),
                "reduce_count": int(mode_counts.get("held_reduce") or 0),
                "seat_blocked_count": int(summary.get("seat_blocked_count") or 0),
                "sell_signal_symbol_count": int(summary.get("sell_signal_symbol_count") or 0),
                "cash_reserve_ratio_avg": _f(summary.get("cash_reserve_ratio_avg")),
                "cash_reserve_ratio_max": _f(summary.get("cash_reserve_ratio_max")),
                "avg_target_position": _mean(target_values),
                "avg_urgency": _mean(urgency_values),
                "trader_intent_source_counts": dict(intent_source_counts),
                "local_urgency_source_counts": dict(local_urgency_source_counts),
                "learning_intent_successor_source_count": int(
                    intent_source_counts.get("learning_intent_successor_candidate_outputs", 0)
                    + intent_source_counts.get("learning_intent_successor_v1", 0)
                    + intent_source_counts.get("learning_intent_independent_producer_shadow_v1", 0)
                ),
                "avg_raw_strength": _mean(raw_strength_values),
                "active_symbol_count": int(len(symbols)),
                "total_action_count": total_actions,
                "dominant_mode": str(dominant_mode),
                "seat_action_mode_counts": dict(mode_counts),
                "style_fit_status": str(style_fit_row.get("status") or ""),
                "style_fit_score_0_1": _f(style_fit_row.get("style_fit_score_0_1")),
                "style_fit_bucket": str(style_fit_row.get("style_fit_bucket") or ""),
                "feature_scope_by_trader_ref": str(style_fit_row.get("feature_scope_by_trader_ref") or ""),
                "role_contract_version": str(style_fit_row.get("role_contract_version") or ""),
            }
        )
    overlap_rows: list[dict[str, Any]] = []
    collapse_pairs = 0
    overlap_values: list[float] = []
    for idx, left in enumerate(active_traders):
        for right in active_traders[idx + 1 :]:
            left_symbols = symbols_by_trader.get(left) or set()
            right_symbols = symbols_by_trader.get(right) or set()
            union = left_symbols | right_symbols
            overlap_ratio = round(len(left_symbols & right_symbols) / float(len(union)), 6) if union else 0.0
            overlap_values.append(overlap_ratio)
            left_row = next((row for row in rows if row.get("trader_type") == left), {})
            right_row = next((row for row in rows if row.get("trader_type") == right), {})
            same_mode = str(left_row.get("dominant_mode") or "") and str(left_row.get("dominant_mode") or "") == str(right_row.get("dominant_mode") or "")
            if overlap_ratio >= 0.5 and same_mode:
                collapse_pairs += 1
            overlap_rows.append(
                {
                    "left_trader": left,
                    "right_trader": right,
                    "overlap_ratio": overlap_ratio,
                    "overlap_symbol_count": int(len(left_symbols & right_symbols)),
                    "same_dominant_mode": bool(same_mode),
                }
            )
    is_collapsed = collapse_pairs >= 2
    fit_trader_count = sum(1 for row in rows if str(row.get("style_fit_bucket") or "") == "fit")
    mismatch_trader_count = sum(1 for row in rows if str(row.get("style_fit_bucket") or "") == "mismatch")
    return {
        "status": "ready" if rows else "missing",
        "headline": (
            f"已汇总 {len(rows)} 个 trader 的动作、仓位与 symbol 分化证据；"
            f"{'当前出现风格塌缩风险' if is_collapsed else '当前未见明显风格塌缩'}。"
            if rows
            else "缺少按 trader 的风格证据，暂时无法判断风格真实性。"
        ),
        "is_collapsed": bool(is_collapsed),
        "overlap_rows": overlap_rows,
        "aggregate": {
            "avg_overlap_ratio": _mean([float(x) for x in overlap_values]) if overlap_values else (0.0 if rows else None),
            "collapse_pair_count": int(collapse_pairs),
            "style_fit_fit_trader_count": int(fit_trader_count),
            "style_fit_mismatch_trader_count": int(mismatch_trader_count),
        },
        "rows": rows,
    }


def _build_seat_capacity_pressure(
    *,
    seat_snapshot_by_trader: dict[str, Any] | None,
    default_diagnostics: dict[str, Any] | None,
    trader_plan_payloads: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    snapshot = seat_snapshot_by_trader if isinstance(seat_snapshot_by_trader, dict) else {}
    diagnostics = default_diagnostics if isinstance(default_diagnostics, dict) else {}
    team_budget = diagnostics.get("team_seat_budget_summary") if isinstance(diagnostics.get("team_seat_budget_summary"), dict) else {}
    rows: list[dict[str, Any]] = []
    for trader in _TRADERS:
        node = snapshot.get(trader) if isinstance(snapshot.get(trader), dict) else {}
        signals = (
            trader_plan_payloads.get(trader, {}).get("signals")
            if isinstance(trader_plan_payloads.get(trader), dict)
            and isinstance(trader_plan_payloads.get(trader, {}).get("signals"), list)
            else []
        )
        trader_diag = (
            trader_plan_payloads.get(trader, {}).get("diagnostics")
            if isinstance(trader_plan_payloads.get(trader), dict)
            and isinstance(trader_plan_payloads.get(trader, {}).get("diagnostics"), dict)
            else {}
        )
        trader_diag_inner = trader_diag.get("trader") if isinstance(trader_diag.get("trader"), dict) else {}
        rl_serving_summary = (
            trader_diag.get("rl_serving_summary")
            if isinstance(trader_diag.get("rl_serving_summary"), dict)
            else (
                trader_diag_inner.get("rl_serving_summary")
                if isinstance(trader_diag_inner.get("rl_serving_summary"), dict)
                else {}
            )
        )
        projection = (
            rl_serving_summary.get("projection")
            if isinstance(rl_serving_summary.get("projection"), dict)
            else {}
        )
        if not node and not trader_diag and not signals:
            continue
        positions = node.get("positions_summary") if isinstance(node.get("positions_summary"), dict) else {}
        projected_symbols: set[str] = set()
        for item in signals:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol") or "").strip()
            if not symbol:
                continue
            intended, _intended_source = _resolve_intended_target_for_diagnostics(item)
            if (_f(item.get("target_position")) or 0.0) > 0.0 or (float(intended) if intended is not None else 0.0) > 0.0:
                projected_symbols.add(symbol)
        held_symbol_count = int(positions.get("symbol_count") or projection.get("held_symbol_count") or 0)
        projected_symbol_count = int(len(projected_symbols) or projection.get("projected_symbol_count") or 0)
        new_candidate_slot_count = max(projected_symbol_count - held_symbol_count, 0)
        pressure_score = new_candidate_slot_count + int(positions.get("locked_symbol_count") or 0)
        dropped_ranked_symbol_count = int(projection.get("dropped_ranked_symbol_count") or 0)
        rows.append(
            {
                "trader_type": trader,
                "status": str(node.get("status") or ("projection_only" if projection else "")),
                "approved_buying_power": _f(node.get("approved_buying_power")),
                "deployable_cash": _f(node.get("deployable_cash")),
                "committed_capital": _f(node.get("committed_capital")),
                "held_symbol_count": held_symbol_count,
                "projected_symbol_count": projected_symbol_count,
                "new_candidate_slot_count": new_candidate_slot_count,
                "new_candidate_slots_available": int(projection.get("new_candidate_slots_available") or 0),
                "symbol_count": held_symbol_count,
                "sellable_symbol_count": int(positions.get("sellable_symbol_count") or 0),
                "locked_symbol_count": int(positions.get("locked_symbol_count") or 0),
                "pressure_score": int(pressure_score),
                "projection_loss_status": str(projection.get("projection_loss_status") or ""),
                "dropped_ranked_symbol_count": int(dropped_ranked_symbol_count),
                "dropped_ranked_symbols_sample": [str(x) for x in (projection.get("dropped_ranked_symbols_sample") or []) if str(x).strip()],
                "dropped_ranked_score_sum": _f(projection.get("dropped_ranked_score_sum")),
                "constraints_applied": [str(x) for x in (node.get("constraints_applied") or []) if str(x).strip()],
            }
        )
    pressure_focus = [
        row
        for row in rows
        if str(row.get("trader_type") or "") in {"opportunistic", "explorer"}
    ]
    return {
        "status": "ready" if rows or team_budget else "missing",
        "headline": "已汇总 seat 容量与约束快照。" if rows or team_budget else "缺少 seat 容量快照。",
        "team_budget_summary": team_budget,
        "aggregate": {
            "total_held_symbol_count": sum(int(row.get("held_symbol_count") or 0) for row in rows),
            "total_projected_symbol_count": sum(int(row.get("projected_symbol_count") or 0) for row in rows),
            "total_new_candidate_slot_count": sum(int(row.get("new_candidate_slot_count") or 0) for row in rows),
            "total_dropped_ranked_symbol_count": sum(int(row.get("dropped_ranked_symbol_count") or 0) for row in rows),
            "total_dropped_ranked_score_sum": _sum_abs([_f(row.get("dropped_ranked_score_sum")) for row in rows]),
            "focus_traders_under_pressure": [
                str(row.get("trader_type") or "")
                for row in pressure_focus
                if int(row.get("pressure_score") or 0) > 0 or float(row.get("deployable_cash") or 0.0) <= 0.0
            ],
            "traders_with_projection_loss": [
                str(row.get("trader_type") or "")
                for row in rows
                if int(row.get("dropped_ranked_symbol_count") or 0) > 0
            ],
        },
        "rows": rows,
    }


def _build_buy_path_dilution(
    plan_payload: dict[str, Any] | None,
    *,
    execution_facts_by_symbol: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    payload = plan_payload if isinstance(plan_payload, dict) else {}
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    rebalance_root = diagnostics.get("rebalance_scheduler") if isinstance(diagnostics.get("rebalance_scheduler"), dict) else {}
    executable = diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {}
    if not rebalance_root and isinstance(executable.get("rebalance_scheduler"), dict):
        rebalance_root = executable.get("rebalance_scheduler")
    per_symbol = rebalance_root.get("per_symbol") if isinstance(rebalance_root.get("per_symbol"), dict) else {}
    rows: list[dict[str, Any]] = []
    for item in signals:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        diag = per_symbol.get(symbol) if isinstance(per_symbol.get(symbol), dict) else {}
        intended, intended_source = _resolve_intended_target_for_diagnostics(item)
        final_target = _f(item.get("final_target_position"))
        if final_target is None:
            final_target = _f(item.get("target_position"))
        desired_delta = _f(item.get("desired_delta_position"))
        if desired_delta is None:
            desired_delta = _f(diag.get("desired_delta_position"))
        scheduled_today = _f(item.get("scheduled_target_today"))
        if scheduled_today is None:
            scheduled_today = _f(diag.get("scheduled_target_today"))
        current_position = _f(item.get("current_position"))
        execution_facts = []
        if isinstance(execution_facts_by_symbol, dict):
            execution_facts = execution_facts_by_symbol.get(symbol) or []
        execution_gap = "execution_fact_found" if execution_facts else "missing_execution_fact"
        rows.append(
            {
                "symbol": symbol,
                "owner_trader": str(item.get("owner_trader") or item.get("seat_id") or ""),
                "seat_action_mode": str(item.get("seat_action_mode") or ""),
                "current_position": current_position,
                "local_intended_target_position_before_position_sizing": intended,
                "local_intended_target_position_source": str(intended_source),
                "legacy_learning_intent_fallback_policy": "local_fields_required_legacy_fields_readonly_compat_only",
                "learning_intent_behavior_source": str(item.get("learning_intent_behavior_source") or ""),
                "final_target_position": final_target,
                "desired_delta_position": desired_delta,
                "scheduled_target_today": scheduled_today,
                "team_dilution": round(float(final_target) - float(intended), 6)
                if _is_number(final_target) and _is_number(intended)
                else None,
                "schedule_dilution": round(float(scheduled_today) - float(final_target), 6)
                if _is_number(scheduled_today) and _is_number(final_target)
                else None,
                "execution_gap": execution_gap,
                "execution_fact_count": int(len(execution_facts)),
                "execution_fact_source": "paper_trading_last.trade_history" if execution_facts else "",
                "execution_fact_sample": execution_facts[:3],
                "target_position_source": str(diag.get("target_position_source") or ""),
                "local_urgency_source": str(diag.get("local_urgency_source") or ""),
            }
        )
    by_trader: dict[str, dict[str, Any]] = {}
    for row in rows:
        trader = str(row.get("owner_trader") or "")
        node = by_trader.setdefault(
            trader,
            {
                "symbol_count": 0,
                "team_or_upstream_gap_abs_sum": 0.0,
                "sizing_gap_abs_sum": 0.0,
                "execution_missing_count": 0,
            },
        )
        node["symbol_count"] += 1
        if _is_number(row.get("team_dilution")):
            node["team_or_upstream_gap_abs_sum"] += abs(float(row.get("team_dilution") or 0.0))
        if _is_number(row.get("schedule_dilution")):
            node["sizing_gap_abs_sum"] += abs(float(row.get("schedule_dilution") or 0.0))
        if str(row.get("execution_gap") or "") == "missing_execution_fact":
            node["execution_missing_count"] += 1
    aggregate = {
        "symbol_count": int(len(rows)),
        "team_or_upstream_gap_abs_sum": _sum_abs([row.get("team_dilution") for row in rows]),
        "sizing_gap_abs_sum": _sum_abs([row.get("schedule_dilution") for row in rows]),
        "execution_missing_count": sum(1 for row in rows if str(row.get("execution_gap") or "") == "missing_execution_fact"),
        "execution_fact_found_count": sum(1 for row in rows if str(row.get("execution_gap") or "") == "execution_fact_found"),
    }
    return {
        "status": "ready" if rows else "missing",
        "headline": f"已汇总 {len(rows)} 条 symbol 的意图→仓位→执行推进链。"
        if rows
        else "缺少 trading_plan_default 信号，暂时无法判断买入路径稀释。",
        "aggregate": aggregate,
        "by_trader": by_trader,
        "rows": rows,
    }


def _build_behavior_quality_watch(promotion_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = promotion_payload if isinstance(promotion_payload, dict) else {}
    recommendation = payload.get("recommendation") if isinstance(payload.get("recommendation"), dict) else {}
    execution = payload.get("execution_sanity") if isinstance(payload.get("execution_sanity"), dict) else {}
    blockers = [str(item) for item in (recommendation.get("blockers") or []) if str(item).strip()]
    return {
        "status": "ready" if recommendation or execution else "missing",
        "headline": str(recommendation.get("reason") or execution.get("status") or "缺少 promotion / execution_sanity 只读提醒。"),
        "recommendation_decision": str(recommendation.get("decision") or ""),
        "recommendation_reason": str(recommendation.get("reason") or ""),
        "blockers": blockers,
        "execution_sanity_status": str(execution.get("status") or ""),
    }


def _build_loss_layer_summary(
    *,
    team_value_add: dict[str, Any],
    buy_path_dilution: dict[str, Any],
    seat_capacity_pressure: dict[str, Any],
    behavior_quality_watch: dict[str, Any],
    held_action_shadow_watch: dict[str, Any],
) -> dict[str, Any]:
    team_aggregate = team_value_add.get("aggregate") if isinstance(team_value_add.get("aggregate"), dict) else {}
    dilution_aggregate = (
        buy_path_dilution.get("aggregate") if isinstance(buy_path_dilution.get("aggregate"), dict) else {}
    )
    seat_aggregate = (
        seat_capacity_pressure.get("aggregate")
        if isinstance(seat_capacity_pressure.get("aggregate"), dict)
        else {}
    )
    team_budget = (
        seat_capacity_pressure.get("team_budget_summary")
        if isinstance(seat_capacity_pressure.get("team_budget_summary"), dict)
        else {}
    )
    blockers = (
        behavior_quality_watch.get("blockers")
        if isinstance(behavior_quality_watch.get("blockers"), list)
        else []
    )
    blocker_list = [str(item) for item in blockers if str(item).strip()]
    held_shadow_aggregate = (
        held_action_shadow_watch.get("aggregate")
        if isinstance(held_action_shadow_watch.get("aggregate"), dict)
        else {}
    )

    upstream_delta = _f(team_aggregate.get("team_minus_equal_weight_total_return"))
    default_team = team_value_add.get("default") if isinstance(team_value_add.get("default"), dict) else {}
    default_trade_count = int(default_team.get("trade_count") or 0)
    default_avg_invested_ratio = _f(default_team.get("avg_invested_ratio"))
    default_has_market_exposure = bool(
        default_trade_count > 0
        or (
            _is_number(default_avg_invested_ratio)
            and float(default_avg_invested_ratio or 0.0) > 0.0
        )
    )
    if upstream_delta is None:
        upstream_selection_loss = {
            "status": "missing_total_return_evidence",
            "loss_signal": "metric_missing",
            "metric_key": "team_minus_equal_weight_total_return",
            "metric_value": None,
            "headline": "当前还缺 team 相对等权的 total_return 差值，暂时不能只靠这份读板断言上游票池是否拖后腿。",
            "evidence": [
                "results.team_value_add.aggregate.team_minus_equal_weight_total_return",
                "results.behavior_quality_watch.blockers",
            ],
            "blockers": blocker_list,
        }
    elif upstream_delta < 0 and not default_has_market_exposure:
        upstream_selection_loss = {
            "status": "insufficient_team_exposure",
            "loss_signal": "team_not_deployed_vs_equal_weight",
            "metric_key": "team_minus_equal_weight_total_return",
            "metric_value": upstream_delta,
            "headline": (
                f"team 相对等权 total_return 差值={upstream_delta:+.6f}，"
                "但 default/team 当前窗口没有实际成交或持仓暴露；这只能说明系统没下场，不能直接归因成选股弱。"
            ),
            "evidence": [
                "results.team_value_add.default.trade_count",
                "results.team_value_add.default.avg_invested_ratio",
                "results.team_value_add.aggregate.team_minus_equal_weight_total_return",
            ],
            "blockers": blocker_list,
            "default_trade_count": int(default_trade_count),
            "default_avg_invested_ratio": default_avg_invested_ratio,
        }
    else:
        upstream_selection_loss = {
            "status": "ready",
            "loss_signal": "selection_weaker_than_equal_weight"
            if upstream_delta < 0
            else "selection_not_weaker_than_equal_weight",
            "metric_key": "team_minus_equal_weight_total_return",
            "metric_value": upstream_delta,
            "headline": (
                f"team 相对等权 total_return 差值={upstream_delta:+.6f}；"
                + ("说明当前票池整体仍在吃利润。" if upstream_delta < 0 else "至少这份窗口里没有显示票池整体弱于等权。")
            ),
            "evidence": [
                "results.team_value_add.aggregate.team_minus_equal_weight_total_return",
                "results.team_value_add.equal_weight",
            ],
            "blockers": blocker_list,
        }

    sizing_gap = _f(dilution_aggregate.get("sizing_gap_abs_sum"))
    upstream_gap = _f(dilution_aggregate.get("team_or_upstream_gap_abs_sum"))
    execution_missing_count = int(dilution_aggregate.get("execution_missing_count") or 0)
    dilution_symbol_count = int(dilution_aggregate.get("symbol_count") or 0)
    all_execution_facts_missing = bool(
        dilution_symbol_count > 0 and execution_missing_count >= dilution_symbol_count
    )
    if sizing_gap is None and upstream_gap is None and execution_missing_count <= 0:
        posterior_sizing_loss = {
            "status": "missing_dilution_evidence",
            "loss_signal": "metric_missing",
            "metric_key": "sizing_gap_abs_sum",
            "metric_value": None,
            "headline": "当前缺少意图→仓位推进链读板，暂时不能判断 posterior / sizing 是否正在稀释 trader 意图。",
            "evidence": [
                "results.buy_path_dilution.aggregate.sizing_gap_abs_sum",
                "results.buy_path_dilution.aggregate.team_or_upstream_gap_abs_sum",
            ],
            "execution_missing_count": execution_missing_count,
        }
    else:
        posterior_sizing_loss = {
            "status": "ready" if execution_missing_count <= 0 else "needs_execution_followup",
            "loss_signal": (
                "sizing_dilution_pending_execution_evidence"
                if all_execution_facts_missing and float(sizing_gap or 0.0) > 0.0
                else (
                    "sizing_dilution_detected"
                    if float(sizing_gap or 0.0) > 0.0
                    else "no_material_sizing_dilution_detected"
                )
            ),
            "metric_key": "sizing_gap_abs_sum",
            "metric_value": sizing_gap,
            "headline": (
                f"已看到 posterior / sizing 绝对稀释和={float(sizing_gap or 0.0):.6f}，"
                f"上游/团队目标改写绝对和={float(upstream_gap or 0.0):.6f}。"
                + (
                    " 但当前所有 symbol 都缺执行事实，只能先当观察项，不能直接当成已证明的赚钱损耗。"
                    if all_execution_facts_missing
                    else (" 但当前仍缺部分执行事实，后续解释要保守。" if execution_missing_count > 0 else "")
                )
            ),
            "evidence": [
                "results.buy_path_dilution.aggregate.sizing_gap_abs_sum",
                "results.buy_path_dilution.aggregate.team_or_upstream_gap_abs_sum",
                "results.buy_path_dilution.aggregate.execution_missing_count",
            ],
            "execution_missing_count": execution_missing_count,
            "symbol_count": dilution_symbol_count,
            "all_execution_facts_missing": bool(all_execution_facts_missing),
        }

    team_gate_metric_key = "team_minus_off_total_return"
    team_gate_delta = _f(team_aggregate.get(team_gate_metric_key))
    if team_gate_delta is None:
        team_gate_metric_key = "team_minus_best_single_total_return"
        team_gate_delta = _f(team_aggregate.get(team_gate_metric_key))
    if team_gate_delta is None:
        team_gate_loss = {
            "status": "missing_total_return_evidence",
            "loss_signal": "metric_missing",
            "metric_key": team_gate_metric_key,
            "metric_value": None,
            "headline": str(team_value_add.get("headline") or "当前缺少 Team Gate 增减益核心差值，暂时不能判断团队调权是否在吃利润。"),
            "evidence": [
                "results.team_value_add.aggregate.team_minus_best_single_total_return",
                "results.team_value_add.aggregate.team_minus_off_total_return",
            ],
        }
    else:
        team_gate_loss = {
            "status": "ready",
            "loss_signal": "team_gate_weaker_than_baseline"
            if team_gate_delta < 0
            else "team_gate_not_weaker_than_baseline",
            "metric_key": team_gate_metric_key,
            "metric_value": team_gate_delta,
            "headline": (
                f"Team Gate / 团队调权差值={team_gate_delta:+.6f}；"
                + ("当前窗口里更像在吃利润。" if team_gate_delta < 0 else "当前窗口里没有显示团队调权更差。")
            ),
            "evidence": [
                f"results.team_value_add.aggregate.{team_gate_metric_key}",
                "results.team_value_add.headline",
            ],
        }

    frozen_seat_count = int(team_budget.get("frozen_seat_count") or 0)
    dropped_ranked_symbol_count = int(seat_aggregate.get("total_dropped_ranked_symbol_count") or 0)
    seat_rows = seat_capacity_pressure.get("rows") if isinstance(seat_capacity_pressure.get("rows"), list) else []
    top_constraints = (
        team_budget.get("top_constraints") if isinstance(team_budget.get("top_constraints"), list) else []
    )
    primary_constraint_reason = (
        str(top_constraints[0].get("reason") or "").strip()
        if top_constraints and isinstance(top_constraints[0], dict)
        else ""
    )
    if not team_budget and not seat_aggregate:
        execution_constraint_loss = {
            "status": "missing_constraint_evidence",
            "loss_signal": "metric_missing",
            "metric_key": "total_dropped_ranked_symbol_count",
            "metric_value": None,
            "headline": "当前缺少 seat / 执行约束快照，暂时不能判断是不是执行层把机会挡掉了。",
            "evidence": [
                "results.seat_capacity_pressure.team_budget_summary",
                "results.seat_capacity_pressure.aggregate.total_dropped_ranked_symbol_count",
            ],
        }
    else:
        held_reduce_exit_count = int(held_shadow_aggregate.get("reduce_exit_count") or 0)
        hard_seat_pressure = bool(
            frozen_seat_count > 0
            or held_reduce_exit_count > 0
            or any(
                isinstance(row, dict)
                and (
                    str(row.get("status") or "") == "frozen"
                    or str(row.get("projection_loss_status") or "") == "held_symbols_exceed_seat_capacity"
                )
                for row in seat_rows
            )
        )
        if hard_seat_pressure:
            constraint_loss_signal = "constraints_active"
        elif dropped_ranked_symbol_count > 0:
            constraint_loss_signal = "candidate_projection_pressure_watch"
        else:
            constraint_loss_signal = "no_material_constraint_detected"
        execution_constraint_loss = {
            "status": "ready" if hard_seat_pressure else "watch",
            "loss_signal": constraint_loss_signal,
            "metric_key": "total_dropped_ranked_symbol_count",
            "metric_value": dropped_ranked_symbol_count,
            "headline": (
                f"seat / 执行约束当前冻结席位={frozen_seat_count}，被挤掉的 ranked symbol={dropped_ranked_symbol_count}"
                + (f"，首要约束={primary_constraint_reason}。" if primary_constraint_reason else "。")
                + (
                    " 目前缺少冻结席位、超容量持仓或 held reduce/exit 压力，所以这更像候选容量观察，不直接当成执行层主损耗。"
                    if constraint_loss_signal == "candidate_projection_pressure_watch"
                    else ""
                )
            ),
            "evidence": [
                "results.seat_capacity_pressure.team_budget_summary",
                "results.seat_capacity_pressure.aggregate.total_dropped_ranked_symbol_count",
                "results.held_action_shadow_watch.aggregate.reduce_exit_count",
            ],
            "focus_traders_under_pressure": [
                str(item)
                for item in (seat_aggregate.get("focus_traders_under_pressure") or [])
                if str(item).strip()
            ],
            "held_reduce_exit_count": held_reduce_exit_count,
            "held_add_candidate_count": int(held_shadow_aggregate.get("add_candidate_count") or 0),
            "held_pressured_traders": [
                str(item)
                for item in (held_shadow_aggregate.get("pressured_traders") or [])
                if str(item).strip()
            ],
            "hard_seat_pressure": bool(hard_seat_pressure),
        }

    aggregate = {
        "upstream_selection_loss": upstream_selection_loss,
        "posterior_sizing_loss": posterior_sizing_loss,
        "team_gate_loss": team_gate_loss,
        "execution_constraint_loss": execution_constraint_loss,
    }
    dominant_loss_layers = [
        layer_name
        for layer_name, node in aggregate.items()
        if isinstance(node, dict)
        and str(node.get("loss_signal") or "")
        in {
            "selection_weaker_than_equal_weight",
            "sizing_dilution_detected",
            "team_gate_weaker_than_baseline",
            "constraints_active",
        }
    ]
    return {
        "status": "ready" if aggregate else "missing",
        "headline": "已把上游票池、posterior/sizing、Team Gate、seat/执行约束四层损耗压成同一张只读总结。",
        "aggregate": aggregate,
        "dominant_loss_layers": dominant_loss_layers,
    }


def _load_scene_inputs(
    *,
    scene_type: str,
    input_root: Path,
    reports_root: Path,
    scene_path: Path | None,
) -> dict[str, Any]:
    if scene_type == "team_gate_long_window_compare":
        summary_path = scene_path or (input_root / "experiments" / "team_gate_apply_18m" / "final_summary.json")
        report = _try_read_json(summary_path)
        return {
            "offline_eval": None,
            "promotion": None,
            "plan": None,
            "scene_payload": report,
            "scene_id": summary_path.stem,
            "scene_ref": str(summary_path.as_posix()),
            "window_end": str((report or {}).get("inputs", {}).get("end_date") or ""),
        }

    if scene_type == "production_aligned_replay":
        replay_path = scene_path or (input_root / "production_aligned_replay_last.json")
        report = _try_read_json(replay_path)
        selected_window_end = ""
        plan = None
        scene_ref = replay_path.as_posix()
        offline_eval = None
        if isinstance(report, dict):
            results = report.get("results") if isinstance(report.get("results"), dict) else {}
            selected = [str(x) for x in (results.get("selected_window_ends") or []) if str(x).strip()]
            selected_window_end = selected[-1] if selected else ""
            effective_plan_root = str(results.get("effective_plan_root") or "")
            if effective_plan_root and selected_window_end:
                plan = _try_read_json(_extract_path(Path.cwd(), effective_plan_root) / selected_window_end / "trading_plan_default.json")
            replay = results.get("offline_eval_replay") if isinstance(results.get("offline_eval_replay"), dict) else {}
            items = replay.get("items") if isinstance(replay.get("items"), list) else []
            history_path_text = ""
            for item in reversed(items):
                if not isinstance(item, dict):
                    continue
                artifacts = item.get("artifacts") if isinstance(item.get("artifacts"), dict) else {}
                history_path_text = str(artifacts.get("history") or "")
                if history_path_text:
                    break
            if history_path_text:
                history_path = _extract_path(Path.cwd(), history_path_text)
                offline_eval = _try_read_json(history_path)
                scene_ref = history_path.as_posix()
        promotion = _try_read_json(input_root / "promotion_evidence_last.json")
        return {
            "offline_eval": offline_eval,
            "promotion": promotion,
            "plan": plan,
            "scene_payload": report,
            "scene_id": replay_path.stem,
            "scene_ref": scene_ref,
            "window_end": selected_window_end,
            "plan_root": _extract_path(Path.cwd(), str((report or {}).get("results", {}).get("effective_plan_root") or "")) if isinstance(report, dict) else None,
        }

    offline_eval_path = scene_path or (input_root / "trading_plan_offline_eval_last.json")
    offline_eval = _try_read_json(offline_eval_path)
    promotion = _try_read_json(input_root / "promotion_evidence_last.json")
    window_end = str((offline_eval or {}).get("window_end") or "")
    plan = _try_read_json(reports_root / window_end / "trading_plan_default.json") if window_end else None
    return {
        "offline_eval": offline_eval,
        "promotion": promotion,
        "plan": plan,
        "scene_payload": offline_eval,
        "scene_id": offline_eval_path.stem,
        "scene_ref": offline_eval_path.as_posix(),
        "window_end": window_end,
        "plan_root": reports_root,
    }


def generate_profit_path_diagnostics(
    *,
    scene_type: str = "official_offline_eval_latest",
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_root: Path = DEFAULT_REPORTS_ROOT,
    scene_path: Path | None = None,
    write: bool = True,
    write_global_last: bool = True,
) -> dict[str, Any]:
    scene = _load_scene_inputs(
        scene_type=scene_type,
        input_root=input_root,
        reports_root=reports_root,
        scene_path=scene_path,
    )
    offline_eval = scene.get("offline_eval") if isinstance(scene.get("offline_eval"), dict) else None
    promotion = scene.get("promotion") if isinstance(scene.get("promotion"), dict) else None
    plan = scene.get("plan") if isinstance(scene.get("plan"), dict) else None
    plan_payload = plan if isinstance(plan, dict) else {}
    scene_payload = scene.get("scene_payload") if isinstance(scene.get("scene_payload"), dict) else None

    missing_inputs: list[str] = []
    if scene_type == "official_offline_eval_latest" and not offline_eval:
        missing_inputs.append("trading_plan_offline_eval")
    if scene_type in {"official_offline_eval_latest", "production_aligned_replay"} and not promotion:
        missing_inputs.append("promotion_evidence")

    offline_eval_plan_diag_by_trader = (
        (((offline_eval or {}).get("inputs") or {}).get("plan_diagnostics_window_end") or {}).get("by_trader")
        if isinstance((((offline_eval or {}).get("inputs") or {}).get("plan_diagnostics_window_end")), dict)
        else {}
    )
    plan_payload_diag_by_trader = (
        ((plan_payload.get("diagnostics") or {}).get("per_trader"))
        if isinstance(((plan_payload.get("diagnostics") or {}).get("per_trader")), dict)
        else {}
    )
    plan_diag_by_trader = _merge_plan_diag_by_trader(
        (offline_eval_plan_diag_by_trader if isinstance(offline_eval_plan_diag_by_trader, dict) else {}),
        (plan_payload_diag_by_trader if isinstance(plan_payload_diag_by_trader, dict) else {}),
    )
    trader_evidence = (
        (((offline_eval or {}).get("inputs") or {}).get("trader_evidence_window_end") or {}).get("default")
        if isinstance((((offline_eval or {}).get("inputs") or {}).get("trader_evidence_window_end")), dict)
        else {}
    )
    if not isinstance(trader_evidence, dict):
        trader_evidence = {}
    seat_snapshot_by_trader = (
        trader_evidence.get("seat_state_snapshot_summary_by_trader")
        if isinstance(trader_evidence.get("seat_state_snapshot_summary_by_trader"), dict)
        else {}
    )
    if not isinstance(seat_snapshot_by_trader, dict) or not seat_snapshot_by_trader:
        seat_snapshot_by_trader = (
            ((plan_payload.get("trader_evidence") or {}).get("seat_state_snapshot_summary_by_trader"))
            if isinstance(((plan_payload.get("trader_evidence") or {}).get("seat_state_snapshot_summary_by_trader")), dict)
            else {}
        )
    default_diag = (
        ((plan_diag_by_trader.get("default") or {}).get("diagnostics"))
        if isinstance((plan_diag_by_trader.get("default") or {}).get("diagnostics"), dict)
        else {}
    )
    if not isinstance(default_diag, dict) or not default_diag:
        default_diag = _extract_default_diag_from_plan(plan_payload)
    window_end = str(scene.get("window_end") or (offline_eval or {}).get("window_end") or "")
    plan_root = scene.get("plan_root") if isinstance(scene.get("plan_root"), Path) else None
    trader_plan_payloads = _load_trader_plan_payloads(
        plan_root=plan_root,
        window_end=window_end,
        default_plan=plan,
    )
    execution_facts_by_symbol = _load_paper_execution_facts(input_root, window_end)
    style_fit_shadow_report = _load_style_fit_shadow_report(input_root)
    held_action_score_report = _load_held_action_score_report(input_root)

    team_value_add = (
        _build_team_value_add_for_team_gate(scene_payload)
        if scene_type == "team_gate_long_window_compare"
        else _build_team_value_add_for_offline_eval(offline_eval)
    )
    style_authenticity = _build_style_authenticity(
        plan_diag_by_trader,
        trader_plan_payloads,
        style_fit_shadow_report=style_fit_shadow_report,
    )
    seat_capacity_pressure = _build_seat_capacity_pressure(
        seat_snapshot_by_trader=seat_snapshot_by_trader,
        default_diagnostics=default_diag,
        trader_plan_payloads=trader_plan_payloads,
    )
    buy_path_dilution = _build_buy_path_dilution(
        plan,
        execution_facts_by_symbol=execution_facts_by_symbol,
    )
    behavior_quality_watch = _build_behavior_quality_watch(promotion)
    held_action_shadow_watch = _build_held_action_shadow_watch(held_action_score_report)
    loss_layer_summary = _build_loss_layer_summary(
        team_value_add=team_value_add,
        buy_path_dilution=buy_path_dilution,
        seat_capacity_pressure=seat_capacity_pressure,
        behavior_quality_watch=behavior_quality_watch,
        held_action_shadow_watch=held_action_shadow_watch,
    )

    as_of_date = str((promotion or {}).get("as_of_date") or (offline_eval or {}).get("as_of_date") or window_end or "")
    status = "ok" if not missing_inputs else "partial_missing_inputs"
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "read_only": True,
        "status": status,
        "scene_type": str(scene_type),
        "scene_id": str(scene.get("scene_id") or ""),
        "as_of_date": as_of_date,
        "window_end": window_end,
        "summary": {
            "headline": str(team_value_add.get("headline") or ""),
            "team_value_add_status": str(team_value_add.get("status") or ""),
            "style_status": str(style_authenticity.get("status") or ""),
            "dilution_status": str(buy_path_dilution.get("status") or ""),
            "seat_capacity_status": str(seat_capacity_pressure.get("status") or ""),
            "loss_layer_status": str(loss_layer_summary.get("status") or ""),
        },
        "aggregate": dict(loss_layer_summary.get("aggregate") or {}),
        "results": {
            "team_value_add": team_value_add,
            "trader_style_authenticity": style_authenticity,
            "buy_path_dilution": buy_path_dilution,
            "seat_capacity_pressure": seat_capacity_pressure,
            "behavior_quality_watch": behavior_quality_watch,
            "held_action_shadow_watch": held_action_shadow_watch,
            "loss_layer_summary": loss_layer_summary,
        },
        "diagnostics": {
            "missing_inputs": missing_inputs,
        },
        "source_refs": {
            "scene_ref": str(scene.get("scene_ref") or ""),
            "promotion_evidence": (input_root / "promotion_evidence_last.json").as_posix() if promotion else None,
            "style_fit_shadow_report": (input_root / "tmp" / "style_fit_shadow_report_last.json").as_posix()
            if isinstance(style_fit_shadow_report, dict)
            else None,
            "held_action_score_report": (input_root / "tmp" / "held_action_score_report_last.json").as_posix()
            if isinstance(held_action_score_report, dict)
            else None,
            "paper_trading_last": (input_root / "paper_trading_last.json").as_posix()
            if execution_facts_by_symbol
            else None,
            "trading_plan_default": (plan_root / window_end / "trading_plan_default.json").as_posix()
            if plan and window_end and isinstance(plan_root, Path)
            else None,
        },
    }

    if write:
        out_last = output_root / "profit_path_diagnostics_last.json"
        out_scene_last = _scene_last_path(output_root=output_root, scene_type=scene_type)
        hist_dir = output_root / "profit_path_diagnostics_history"
        scene_tag = str(scene_type or "unknown").replace("/", "_")
        date_tag = window_end or as_of_date or datetime.now(tz=timezone.utc).date().isoformat()
        out_hist = hist_dir / f"{date_tag}_profit_path_diagnostics__{scene_tag}.json"
        if bool(write_global_last):
            _safe_write_json(out_last, payload)
        _safe_write_json(out_scene_last, payload)
        _safe_write_json(out_hist, payload)
        history_files = sorted(hist_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        for old_path in history_files[5:]:
            try:
                old_path.unlink()
            except OSError:
                pass
        payload["artifacts"] = {
            "last_path": out_last.as_posix() if bool(write_global_last) else None,
            "scene_last_path": out_scene_last.as_posix(),
            "history_path": out_hist.as_posix(),
            "global_last_written": bool(write_global_last),
        }
    return payload


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "generate_profit_path_diagnostics",
]
