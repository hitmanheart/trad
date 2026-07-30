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
import re
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.profit_path_diagnostics_result_builders import (
    _build_behavior_quality_watch,
    _build_buy_path_dilution,
    _build_loss_layer_summary,
    _build_seat_capacity_pressure,
    _build_style_authenticity,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)
from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
    resolve_replay_team_plan_path,
)

SCHEMA_VERSION = "profit_path_diagnostics_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_SCENE_LAST_ROOT = DEFAULT_OUTPUT_ROOT / "profit_path_diagnostics_scene_last"
OUT_LAST_RELATIVE_PATH = Path("profit_path_diagnostics_last.json")
OUT_HISTORY_DIR_RELATIVE_PATH = Path("profit_path_diagnostics_history")
_TRADERS = ("stable", "trend", "opportunistic", "explorer")
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
JsonDictByTrader = dict[str, JsonDict]


class _CostMetrics(TypedDict):
    turnover: float | None
    fees_total: float | None
    slippage_cost_abs: float | None
    avg_sum_target_position: float | None


class _OfflineEvalRoleRow(TypedDict, total=False):
    role: str
    window_end: str
    window_start: str
    horizon: int
    total_return: float | None
    fee_after_net_return: float | None
    max_drawdown: float | None
    sharpe_ratio: float | None
    win_rate: float | None
    profit_factor: float | None
    trade_count: int
    avg_invested_ratio: float | None
    turnover: float | None
    fees_total: float | None
    slippage_cost_abs: float | None
    avg_sum_target_position: float | None
    success: bool | None


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cast(JsonDict, raw) if isinstance(raw, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_artifact_scope(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]+", "_", str(value or "unknown")).strip("._") or "unknown"


def _scene_last_path(*, output_root: Path, scene_type: str) -> Path:
    safe_scene = _safe_artifact_scope(scene_type)
    return output_root / "profit_path_diagnostics_scene_last" / f"{safe_scene}.json"


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _safe_dict(value: object) -> JsonDict:
    return cast(JsonDict, dict(value)) if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _f(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _i(value: object, default: int = 0) -> int:
    raw = value if value else default
    if not isinstance(raw, (str, bytes, bytearray, int, float)):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _extract_path(root: Path, path_text: str) -> Path:
    text = str(path_text or "").strip()
    if not text:
        return Path()
    path = Path(text)
    if path.is_absolute():
        return path
    return root / path


def _resolve_readonly_formal_plan_path(plan_dir: Path) -> Path | None:
    return resolve_current_formal_team_plan_path(plan_dir)


def _resolve_replay_plan_path(plan_dir: Path) -> Path | None:
    return resolve_replay_team_plan_path(plan_dir)


def _load_formal_plan_readback(plan_root: Path, window_end: str) -> JsonDict | None:
    if not window_end:
        return None
    plan_dir = plan_root / window_end
    plan_path = _resolve_readonly_formal_plan_path(plan_dir)
    if plan_path is None:
        return None
    return _try_read_json(plan_path)


def _load_replay_plan_readback(plan_root: Path, window_end: str) -> JsonDict | None:
    if not window_end:
        return None
    plan_dir = plan_root / window_end
    plan_path = _resolve_replay_plan_path(plan_dir)
    if plan_path is None:
        return None
    return _try_read_json(plan_path)


def _resolve_formal_plan_readback_path(plan_root: Path, window_end: str) -> Path | None:
    if not window_end:
        return None
    return _resolve_readonly_formal_plan_path(plan_root / window_end)


def _resolve_replay_plan_readback_path(plan_root: Path, window_end: str) -> Path | None:
    if not window_end:
        return None
    return _resolve_replay_plan_path(plan_root / window_end)


def _mean(values: list[float | None]) -> float | None:
    nums = [v for v in values if v is not None]
    if not nums:
        return None
    return round(sum(nums) / float(len(nums)), 6)


def _sum_abs(values: list[float | None]) -> float | None:
    nums = [abs(v) for v in values if v is not None]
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


def _learning_intent_successor_outputs(signal: Mapping[str, object]) -> JsonDict:
    sample = _safe_dict(signal.get("learning_intent_independent_producer_shadow_sample"))
    out = _safe_dict(sample.get("candidate_outputs"))
    for field in (
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ):
        if field not in out and field in signal:
            out[field] = signal.get(field)
    return out


def _resolve_intended_target_for_diagnostics(signal: Mapping[str, object]) -> tuple[float | None, str]:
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


def _resolve_urgency_for_diagnostics(signal: Mapping[str, object]) -> tuple[float | None, str]:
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


def _extract_cost_metrics(candidate: Mapping[str, object]) -> _CostMetrics:
    execution = _safe_dict(candidate.get("execution_diagnostics"))
    cost = _safe_dict(execution.get("cost"))
    signals_window = _safe_dict(execution.get("signals_window"))
    return {
        "turnover": _f(cost.get("turnover")),
        "fees_total": _f(cost.get("fees_total")),
        "slippage_cost_abs": _f(cost.get("slippage_cost_abs")),
        "avg_sum_target_position": _f(signals_window.get("avg_sum_target_position")),
    }


def _extract_fee_after_net_return(metrics: Mapping[str, object], candidate: Mapping[str, object]) -> float | None:
    for key in ("net_total_return_after_cost", "profitability_after_fee", "fee_after_net_return", "total_return"):
        value = _f(metrics.get(key))
        if value is not None:
            return value
    raw = _safe_dict(candidate.get("raw"))
    return _f(raw.get("net_total_return_after_cost"))


def _pick_eval_node(results: Mapping[str, object], role: str, preferred_horizon: int = 20) -> JsonDict:
    matched: list[tuple[int, JsonDict]] = []
    prefix = f"{role}__"
    for key, value in results.items():
        if not isinstance(value, dict) or not str(key).startswith(prefix):
            continue
        suffix = str(key).split("__", 1)[1]
        try:
            horizon = int(suffix)
        except (TypeError, ValueError, OverflowError):
            horizon = preferred_horizon
        matched.append((horizon, _safe_dict(value)))
    if not matched:
        return {}
    matched.sort(key=lambda item: (abs(item[0] - preferred_horizon), item[0]))
    return matched[0][1]


def _extract_offline_eval_role_rows(
    payload: Mapping[str, object] | None,
    preferred_horizon: int = 20,
) -> tuple[list[_OfflineEvalRoleRow], JsonDict]:
    report = payload if isinstance(payload, dict) else {}
    results = _safe_dict(report.get("results"))
    rows: list[_OfflineEvalRoleRow] = []
    equal_weight_metrics: JsonDict = {}
    for role in ("default", *_TRADERS):
        node = _pick_eval_node(results, role, preferred_horizon=preferred_horizon)
        candidate = _safe_dict(node.get("candidate"))
        metrics = _safe_dict(candidate.get("metrics"))
        execution = _safe_dict(candidate.get("execution_diagnostics"))
        cash_utilization = _safe_dict(execution.get("cash_utilization"))
        if role == "default":
            baselines = _safe_dict(node.get("baselines"))
            equal_weight = _safe_dict(baselines.get("equal_weight"))
            equal_weight_metrics = _safe_dict(equal_weight.get("metrics"))
        if not metrics:
            continue
        cost_metrics = _extract_cost_metrics(candidate)
        rows.append(
            {
                "role": role,
                "window_end": str(node.get("window_end") or report.get("window_end") or ""),
                "window_start": str(node.get("window_start") or ""),
                "horizon": _i(node.get("horizon"), preferred_horizon),
                "total_return": _f(metrics.get("total_return")),
                "fee_after_net_return": _extract_fee_after_net_return(metrics, candidate),
                "max_drawdown": _f(metrics.get("max_drawdown")),
                "sharpe_ratio": _f(metrics.get("sharpe_ratio")),
                "win_rate": _f(metrics.get("win_rate")),
                "profit_factor": _f(metrics.get("profit_factor")),
                "trade_count": _i(metrics.get("trade_count")) if metrics else 0,
                "avg_invested_ratio": _f(cash_utilization.get("avg_invested_ratio")),
                "turnover": cost_metrics.get("turnover"),
                "fees_total": cost_metrics.get("fees_total"),
                "slippage_cost_abs": cost_metrics.get("slippage_cost_abs"),
                "avg_sum_target_position": cost_metrics.get("avg_sum_target_position"),
                "success": bool(metrics.get("success")) if "success" in metrics else None,
            }
        )
    return rows, equal_weight_metrics


def _build_team_value_add_for_offline_eval(payload: Mapping[str, object] | None) -> JsonDict:
    rows, equal_weight_metrics = _extract_offline_eval_role_rows(payload)
    default_row: _OfflineEvalRoleRow = next(
        (row for row in rows if row.get("role") == "default"),
        cast(_OfflineEvalRoleRow, {}),
    )
    trader_rows = [row for row in rows if str(row.get("role") or "") in _TRADERS]
    best_single: _OfflineEvalRoleRow = max(
        trader_rows,
        key=lambda item: float(item.get("total_return") or float("-inf")),
        default=cast(_OfflineEvalRoleRow, {}),
    )
    default_return = _f(default_row.get("total_return"))
    best_return = _f(best_single.get("total_return"))
    equal_return = _f(equal_weight_metrics.get("total_return"))
    default_minus_best = round(default_return - best_return, 6) if default_return is not None and best_return is not None else None
    default_minus_equal = round(default_return - equal_return, 6) if default_return is not None and equal_return is not None else None
    status = "ready" if default_row else "missing"
    headline = "缺少 default/team 正式离线评估，暂时无法判断 team 是否真增益。"
    if status == "ready":
        headline = (
            f"team 近窗收益={default_return:.4f}，相对最强单 Trader 差值="
            f"{default_minus_best:+.4f}"
            if default_minus_best is not None
            else "team 已有窗口，但缺少 total_return。"
        )
    aggregate = {
        "team_minus_best_single_total_return": default_minus_best,
        "team_minus_equal_weight_total_return": default_minus_equal,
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
            "delta_vs_default": default_minus_best,
        },
        "equal_weight": {
            "status": "ready" if equal_weight_metrics else "missing",
            "total_return": equal_return,
            "max_drawdown": _f(equal_weight_metrics.get("max_drawdown")),
            "sharpe_ratio": _f(equal_weight_metrics.get("sharpe_ratio")),
            "delta_vs_default": default_minus_equal,
        },
        "equal_weight_committee": {
            "status": "missing_research_comparator",
            "summary": "当前仓库没有稳定正式 equal_weight_committee 对照器；这里只能显式保留缺口。",
        },
        "aggregate": aggregate,
        "role_rows": rows,
    }


def _build_team_value_add_for_team_gate(payload: Mapping[str, object] | None) -> JsonDict:
    report = payload if isinstance(payload, dict) else {}
    results = _safe_dict(report.get("results"))
    apply_node = _safe_dict(results.get("apply"))
    off_node = _safe_dict(results.get("off"))
    diff_node = _safe_dict(results.get("diff"))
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

def _load_trader_plan_payloads(
    *,
    plan_root: Path | None,
    window_end: str,
    default_plan: Mapping[str, object] | None,
) -> JsonDictByTrader:
    payloads: JsonDictByTrader = {}
    if plan_root and window_end:
        for trader in _TRADERS:
            path = plan_root / window_end / f"trading_plan_{trader}.json"
            payload = _try_read_json(path)
            if isinstance(payload, dict):
                payloads[trader] = payload
    default_payload = default_plan if isinstance(default_plan, dict) else {}
    signals = _safe_list(default_payload.get("signals"))
    default_diag_by_trader = _safe_dict(_safe_dict(default_payload.get("diagnostics")).get("per_trader"))
    for trader in _TRADERS:
        if trader in payloads:
            continue
        trader_signals = [
            _safe_dict(item)
            for item in signals
            if isinstance(item, dict) and str(item.get("owner_trader") or item.get("seat_id") or "") == trader
        ]
        trader_diag = _safe_dict(default_diag_by_trader.get(trader))
        if trader_signals or trader_diag:
            payloads[trader] = {}
            if trader_signals:
                payloads[trader]["signals"] = trader_signals
            if trader_diag:
                payloads[trader]["diagnostics"] = dict(trader_diag)
    return payloads


def _normalize_plan_diag_entry(node: Mapping[str, object] | None) -> JsonDict:
    raw = node if isinstance(node, dict) else {}
    if not raw:
        return {}
    diagnostics = _safe_dict(raw.get("diagnostics"))
    if isinstance(diagnostics, dict):
        return dict(raw)
    return {"diagnostics": dict(raw)}


def _merge_plan_diag_by_trader(*sources: Mapping[str, object] | None) -> JsonDictByTrader:
    merged: JsonDictByTrader = {}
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


def _extract_default_diag_from_plan(plan: Mapping[str, object] | None) -> JsonDict:
    payload = plan if isinstance(plan, dict) else {}
    diagnostics = _safe_dict(payload.get("diagnostics"))
    if not diagnostics:
        return {}
    team_budget = _safe_dict(diagnostics.get("team_seat_budget"))
    seats = _safe_dict(team_budget.get("seats"))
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


def _load_style_fit_shadow_report(input_root: Path) -> JsonDict | None:
    return _try_read_json(input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH)


def _load_held_action_score_report(input_root: Path) -> JsonDict | None:
    return _try_read_json(input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH)


def _trade_symbol(trade: Mapping[str, object]) -> str:
    return str(trade.get("symbol") or trade.get("asset_id") or "").strip()


def _trade_date(trade: Mapping[str, object]) -> str:
    raw = str(trade.get("execution_time") or trade.get("timestamp") or trade.get("date") or "").strip()
    return raw[:10]


def _load_paper_execution_facts(input_root: Path, window_end: str) -> dict[str, JsonRows]:
    paper = _try_read_json(input_root / "paper_trading_last.json")
    result = _safe_dict(paper.get("result") if isinstance(paper, dict) else None)
    trades = _safe_list(result.get("trade_history"))
    by_symbol: dict[str, JsonRows] = {}
    if not window_end:
        return by_symbol
    for trade in trades:
        if not isinstance(trade, dict) or _trade_date(trade) != window_end:
            continue
        symbol = _trade_symbol(trade)
        if not symbol:
            continue
        fact: JsonDict = {
            "source": "paper_trading_last.trade_history",
            "execution_time": str(trade.get("execution_time") or trade.get("timestamp") or ""),
            "side": str(trade.get("action") or trade.get("side") or ""),
            "quantity": _f(trade.get("executed_quantity") or trade.get("quantity")),
            "price": _f(trade.get("executed_price") or trade.get("price")),
            "order_id": str(trade.get("order_id") or ""),
        }
        by_symbol.setdefault(symbol, []).append(fact)
    return by_symbol


def _build_held_action_shadow_watch(held_action_score_report: Mapping[str, object] | None) -> JsonDict:
    raw = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    summary = _safe_dict(raw.get("summary"))
    per_trader = _safe_dict(raw.get("per_trader"))
    rows: JsonRows = []
    reduce_exit_count = 0
    add_candidate_count = 0
    keep_count = 0
    pressured_traders: list[str] = []
    for trader in _TRADERS:
        node = _safe_dict(per_trader.get(trader))
        if not node:
            continue
        action_counts = _safe_dict(node.get("action_hint_counts"))
        reduce_count = _i(action_counts.get("reduce"))
        exit_count = _i(action_counts.get("exit"))
        trader_reduce_exit = reduce_count + exit_count
        reduce_exit_count += trader_reduce_exit
        add_candidate_count += _i(action_counts.get("add_candidate"))
        keep_count += _i(action_counts.get("keep"))
        if trader_reduce_exit > 0:
            pressured_traders.append(trader)
        rows.append(
            {
                "trader_type": trader,
                "status": str(node.get("status") or ""),
                "held_action_count": _i(node.get("held_action_count")),
                "score_0_1_mean": _f(node.get("score_0_1_mean")),
                "reduce_count": reduce_count,
                "exit_count": exit_count,
                "keep_count": _i(action_counts.get("keep")),
                "add_candidate_count": _i(action_counts.get("add_candidate")),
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
            "available_trader_count": _i(summary.get("available_trader_count")),
            "held_action_count": _i(summary.get("held_action_count")),
            "reduce_exit_count": int(reduce_exit_count),
            "keep_count": int(keep_count),
            "add_candidate_count": int(add_candidate_count),
            "pressured_traders": list(dict.fromkeys(pressured_traders)),
        },
        "rows": rows,
    }


def _load_scene_inputs(
    *,
    scene_type: str,
    input_root: Path,
    reports_root: Path,
    scene_path: Path | None,
) -> JsonDict:
    if scene_type == "team_gate_long_window_compare":
        summary_path = scene_path or (input_root / "experiments" / "team_gate_apply_18m" / "final_summary.json")
        report = _try_read_json(summary_path)
        inputs = _safe_dict(report.get("inputs") if isinstance(report, dict) else None)
        return {
            "offline_eval": None,
            "promotion": None,
            "plan": None,
            "scene_payload": report,
            "scene_id": summary_path.stem,
            "scene_ref": str(summary_path.as_posix()),
            "window_end": str(inputs.get("end_date") or ""),
        }

    if scene_type == "production_aligned_replay":
        replay_path = scene_path or (input_root / "production_aligned_replay_last.json")
        report = _try_read_json(replay_path)
        selected_window_end = ""
        plan = None
        plan_path = None
        scene_ref = replay_path.as_posix()
        offline_eval = None
        effective_plan_root = ""
        if isinstance(report, dict):
            results = _safe_dict(report.get("results"))
            selected = [str(x) for x in _safe_list(results.get("selected_window_ends")) if str(x).strip()]
            selected_window_end = selected[-1] if selected else ""
            effective_plan_root = str(results.get("effective_plan_root") or "")
            if effective_plan_root and selected_window_end:
                resolved_plan_root = _extract_path(Path.cwd(), effective_plan_root)
                plan = _load_replay_plan_readback(resolved_plan_root, selected_window_end)
                plan_path = _resolve_replay_plan_readback_path(resolved_plan_root, selected_window_end)
            replay = _safe_dict(results.get("offline_eval_replay"))
            items = _safe_list(replay.get("items"))
            history_path_text = ""
            for item in reversed(items):
                if not isinstance(item, dict):
                    continue
                artifacts = _safe_dict(item.get("artifacts"))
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
            "plan_root": _extract_path(Path.cwd(), effective_plan_root) if effective_plan_root else None,
            "plan_path": plan_path,
        }

    resolved_reports_root = reports_root
    if scene_path is None and input_root == DEFAULT_INPUT_ROOT:
        try:
            from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
                resolve_current_research_fair25d_evidence,
            )

            fair25d_source = resolve_current_research_fair25d_evidence(
                as_of_date="9999-12-31",
                trader_types=["stable", "trend", "opportunistic", "explorer"],
                horizon=25,
                primary_reason="profit_path_diagnostics",
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError):
            fair25d_source = {
                "status": "missing",
                "reason": "current_fair25d_resolver_error",
            }
        offline_eval_path = Path(
            str(fair25d_source.get("offline_eval_report_path") or "")
        )
        replay_path = Path(str(fair25d_source.get("replay_last_path") or ""))
        replay_payload = _try_read_json(replay_path)
        replay_results = _safe_dict(_safe_dict(replay_payload).get("results"))
        effective_plan_root = str(replay_results.get("effective_plan_root") or "")
        if effective_plan_root:
            resolved_reports_root = _extract_path(Path.cwd(), effective_plan_root)
    else:
        offline_eval_path = scene_path or (input_root / "trading_plan_offline_eval_last.json")
    offline_eval = _try_read_json(offline_eval_path)
    promotion = _try_read_json(input_root / "promotion_evidence_last.json")
    window_end = str(_safe_dict(offline_eval).get("window_end") or "")
    plan = _load_formal_plan_readback(resolved_reports_root, window_end)
    return {
        "offline_eval": offline_eval,
        "promotion": promotion,
        "plan": plan,
        "scene_payload": offline_eval,
        "scene_id": offline_eval_path.stem,
        "scene_ref": offline_eval_path.as_posix(),
        "window_end": window_end,
        "plan_root": resolved_reports_root,
        "plan_path": _resolve_formal_plan_readback_path(
            resolved_reports_root,
            window_end,
        ),
    }


def generate_profit_path_diagnostics(
    *,
    scene_type: str = "official_offline_eval_latest",
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_root: Path = DEFAULT_REPORTS_ROOT,
    scene_path: Path | None = None,
    artifact_scope: str | None = None,
    write: bool = True,
    write_global_last: bool = True,
) -> JsonDict:
    scene = _load_scene_inputs(
        scene_type=scene_type,
        input_root=input_root,
        reports_root=reports_root,
        scene_path=scene_path,
    )
    offline_eval_raw = scene.get("offline_eval")
    promotion_raw = scene.get("promotion")
    plan_raw = scene.get("plan")
    plan_path_raw = scene.get("plan_path")
    offline_eval = _safe_dict(offline_eval_raw) if isinstance(offline_eval_raw, dict) else None
    promotion = _safe_dict(promotion_raw) if isinstance(promotion_raw, dict) else None
    plan = _safe_dict(plan_raw) if isinstance(plan_raw, dict) else None
    plan_path = plan_path_raw if isinstance(plan_path_raw, Path) else None
    plan_payload = plan if isinstance(plan, dict) else {}
    scene_payload_raw = scene.get("scene_payload")
    scene_payload = _safe_dict(scene_payload_raw) if isinstance(scene_payload_raw, dict) else None

    missing_inputs: list[str] = []
    if scene_type == "official_offline_eval_latest" and not offline_eval:
        missing_inputs.append("trading_plan_offline_eval")
    if scene_type in {"official_offline_eval_latest", "production_aligned_replay"} and not promotion:
        missing_inputs.append("promotion_evidence")

    offline_eval_inputs = _safe_dict(_safe_dict(offline_eval).get("inputs"))
    offline_eval_plan_diag_by_trader = _safe_dict(
        _safe_dict(offline_eval_inputs.get("plan_diagnostics_window_end")).get("by_trader")
    )
    plan_payload_diag_by_trader = _safe_dict(_safe_dict(plan_payload.get("diagnostics")).get("per_trader"))
    plan_diag_by_trader = _merge_plan_diag_by_trader(
        offline_eval_plan_diag_by_trader,
        plan_payload_diag_by_trader,
    )
    trader_evidence = _safe_dict(_safe_dict(offline_eval_inputs.get("trader_evidence_window_end")).get("default"))
    seat_snapshot_by_trader = _safe_dict(trader_evidence.get("seat_state_snapshot_summary_by_trader"))
    if not seat_snapshot_by_trader:
        seat_snapshot_by_trader = _safe_dict(
            _safe_dict(plan_payload.get("trader_evidence")).get("seat_state_snapshot_summary_by_trader")
        )
    default_diag = _safe_dict(_safe_dict(plan_diag_by_trader.get("default")).get("diagnostics"))
    if not default_diag:
        default_diag = _extract_default_diag_from_plan(plan_payload)
    window_end = str(scene.get("window_end") or _safe_dict(offline_eval).get("window_end") or "")
    plan_root_raw = scene.get("plan_root")
    plan_root = plan_root_raw if isinstance(plan_root_raw, Path) else None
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
        traders=_TRADERS,
        style_fit_shadow_report=style_fit_shadow_report,
        resolve_intended_target_for_diagnostics=_resolve_intended_target_for_diagnostics,
        resolve_urgency_for_diagnostics=_resolve_urgency_for_diagnostics,
        count_strings=_count_strings,
        f=_f,
        mean=_mean,
    )
    seat_capacity_pressure = _build_seat_capacity_pressure(
        seat_snapshot_by_trader=seat_snapshot_by_trader,
        default_diagnostics=default_diag,
        trader_plan_payloads=trader_plan_payloads,
        traders=_TRADERS,
        resolve_intended_target_for_diagnostics=_resolve_intended_target_for_diagnostics,
        f=_f,
        sum_abs=_sum_abs,
    )
    buy_path_dilution = _build_buy_path_dilution(
        plan,
        execution_facts_by_symbol=execution_facts_by_symbol,
        resolve_intended_target_for_diagnostics=_resolve_intended_target_for_diagnostics,
        is_number=_is_number,
        f=_f,
        sum_abs=_sum_abs,
    )
    behavior_quality_watch = _build_behavior_quality_watch(promotion)
    held_action_shadow_watch = _build_held_action_shadow_watch(held_action_score_report)
    loss_layer_summary = _build_loss_layer_summary(
        team_value_add=team_value_add,
        buy_path_dilution=buy_path_dilution,
        seat_capacity_pressure=seat_capacity_pressure,
        behavior_quality_watch=behavior_quality_watch,
        held_action_shadow_watch=held_action_shadow_watch,
        is_number=_is_number,
        f=_f,
    )

    as_of_date = str(_safe_dict(promotion).get("as_of_date") or _safe_dict(offline_eval).get("as_of_date") or window_end or "")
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
        "aggregate": _safe_dict(loss_layer_summary.get("aggregate")),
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
            "style_fit_shadow_report": (input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH).as_posix()
            if isinstance(style_fit_shadow_report, dict)
            else None,
            "held_action_score_report": (input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH).as_posix()
            if isinstance(held_action_score_report, dict)
            else None,
            "paper_trading_last": (input_root / "paper_trading_last.json").as_posix()
            if execution_facts_by_symbol
            else None,
            "formal_team_plan": plan_path.as_posix() if isinstance(plan_path, Path) else None,
        },
    }

    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        artifact_key = _safe_artifact_scope(artifact_scope or scene_type)
        out_scene_last = _scene_last_path(output_root=output_root, scene_type=artifact_key)
        hist_dir = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        scene_tag = str(artifact_key)
        date_tag = window_end or as_of_date or datetime.now(tz=timezone.utc).date().isoformat()
        out_hist = hist_dir / f"{date_tag}_profit_path_diagnostics__{scene_tag}.json"
        if bool(write_global_last):
            _safe_write_json(out_last, payload)
        _safe_write_json(out_scene_last, payload)
        _safe_write_json(out_hist, payload)
        history_files = sorted(
            hist_dir.glob(f"*_profit_path_diagnostics__{scene_tag}.json"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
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
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "generate_profit_path_diagnostics",
]
