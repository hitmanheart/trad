"""
文件路径：zservices/trading/team_gate_long_window_compare_summary/index_service.py
文件名：index_service.py
文件职责：
- 作为 Team Gate 长窗 compare summary helper 子域的 canonical 入口；
- 承接 compare usage contract、paper replay summary 与 research summary 组装；
- 不改变 compare 主编排、输出路径或事实字段。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

from share.utils.utc_time import utc_now
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

JsonDict = dict[str, object]
JsonList = list[object]
JsonRows = list[JsonDict]


def compare_usage_contract(*, compare_name: str) -> JsonDict:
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
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def extract_metric(report: JsonDict, *path_keys: str, default: float | None = None) -> float | None:
    cur: object = report
    for key in path_keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    coerced = _coerce_float(cur)
    return coerced if coerced is not None else default


def extract_paper_replay_summary(report: JsonDict) -> JsonDict:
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


def _load_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _coerce_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str | bytes | bytearray):
            return float(value)
        if isinstance(value, SupportsFloat):
            return float(value.__float__())
        if isinstance(value, SupportsIndex):
            return float(value.__index__())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _iter_compare_team_plan_paths(root: Path) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    out: list[Path] = []
    for day_dir in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name):
        resolved = resolve_current_formal_team_plan_path(day_dir)
        if resolved is not None:
            out.append(resolved)
    return out


def _compare_team_plan_map(root: Path) -> dict[str, Path]:
    return {path.parent.name: path for path in _iter_compare_team_plan_paths(root)}


def extract_plan_trade_lists(payload: JsonDict) -> tuple[JsonList, JsonList, str | None]:
    trading_plan = _dict_or_empty(payload.get("trading_plan"))
    raw_signals = payload.get("signals")
    if raw_signals is None:
        raw_signals = trading_plan.get("signals")
    raw_orders = trading_plan.get("orders")
    if raw_orders is None:
        raw_orders = payload.get("orders")
    if raw_orders is None:
        raw_orders = payload.get("order_recommendations")
    reason = trading_plan.get("reason") if trading_plan else payload.get("reason")
    signals = list(raw_signals) if isinstance(raw_signals, list) else []
    orders = list(raw_orders) if isinstance(raw_orders, list) else []
    return signals, orders, str(reason) if reason is not None else None


def orders_signature(orders: JsonList) -> JsonRows:
    out: JsonRows = []
    for item in orders:
        if not isinstance(item, dict):
            continue
        try:
            quantity = int(float(item.get("quantity") or 0))
        except (TypeError, ValueError):
            quantity = 0
        try:
            price = round(float(item.get("price") or 0.0), 6)
        except (TypeError, ValueError):
            price = 0.0
        out.append(
            {
                "symbol": str(item.get("symbol") or ""),
                "action": str(item.get("action") or item.get("side") or item.get("action_type") or ""),
                "quantity": int(quantity),
                "price": float(price),
            }
        )
    return out


def signals_by_symbol(signals: JsonList) -> dict[str, JsonDict]:
    out: dict[str, JsonDict] = {}
    for item in signals:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        if symbol:
            out[symbol] = _dict_or_empty(item)
    return out


def _max_abs_signal_delta(
    off_signals: dict[str, JsonDict],
    apply_signals: dict[str, JsonDict],
    field: str,
) -> float:
    max_delta = 0.0
    for symbol in set(off_signals) & set(apply_signals):
        off_v = _coerce_float(off_signals[symbol].get(field))
        apply_v = _coerce_float(apply_signals[symbol].get(field))
        if off_v is None or apply_v is None:
            continue
        max_delta = max(max_delta, abs(float(apply_v) - float(off_v)))
    return float(max_delta)


def summarize_team_gate_order_sensitivity(*, plan_root_off: Path, plan_root_apply: Path) -> JsonDict:
    off_paths = _compare_team_plan_map(Path(plan_root_off))
    apply_paths = _compare_team_plan_map(Path(plan_root_apply))
    common_days = sorted(set(off_paths) & set(apply_paths))
    compared_days = 0
    invalid_days = 0
    identical_order_days = 0
    changed_order_days = 0
    total_order_count_delta = 0
    max_team_score_delta = 0.0
    max_target_position_delta = 0.0
    max_local_intent_delta = 0.0
    max_weight_delta = 0.0
    sample_changed_days: JsonRows = []

    for day in common_days:
        off_payload = _load_json(off_paths[day])
        apply_payload = _load_json(apply_paths[day])
        if not isinstance(off_payload, dict) or not isinstance(apply_payload, dict):
            invalid_days += 1
            continue
        compared_days += 1
        off_signals_raw, off_orders_raw, _ = extract_plan_trade_lists(off_payload)
        apply_signals_raw, apply_orders_raw, _ = extract_plan_trade_lists(apply_payload)
        off_orders = orders_signature(off_orders_raw)
        apply_orders = orders_signature(apply_orders_raw)
        same_orders = off_orders == apply_orders
        if same_orders:
            identical_order_days += 1
        else:
            changed_order_days += 1
            if len(sample_changed_days) < 5:
                sample_changed_days.append(
                    {
                        "day": str(day),
                        "off_orders": off_orders[:8],
                        "apply_orders": apply_orders[:8],
                    }
                )
        total_order_count_delta += int(len(apply_orders) - len(off_orders))

        off_signals = signals_by_symbol(off_signals_raw)
        apply_signals = signals_by_symbol(apply_signals_raw)
        max_team_score_delta = max(
            max_team_score_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "team_score"),
        )
        max_target_position_delta = max(
            max_target_position_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "target_position"),
        )
        max_local_intent_delta = max(
            max_local_intent_delta,
            _max_abs_signal_delta(off_signals, apply_signals, "local_intended_target_position_before_position_sizing"),
        )

        off_diagnostics = _dict_or_empty(off_payload.get("diagnostics"))
        apply_diagnostics = _dict_or_empty(apply_payload.get("diagnostics"))
        off_team_gate = _dict_or_empty(off_diagnostics.get("team_gate"))
        apply_team_gate = _dict_or_empty(apply_diagnostics.get("team_gate"))
        off_weights = _dict_or_empty(off_team_gate.get("weights_by_trader"))
        apply_weights = _dict_or_empty(apply_team_gate.get("weights_by_trader"))
        for trader in set(off_weights) | set(apply_weights):
            off_w = _coerce_float(off_weights.get(trader)) or 0.0
            apply_w = _coerce_float(apply_weights.get(trader)) or 0.0
            max_weight_delta = max(max_weight_delta, abs(float(apply_w) - float(off_w)))

    if compared_days <= 0:
        status = "no_comparable_default_plans"
        conclusion = "no_readout"
    elif max_weight_delta > 1e-12 and max_team_score_delta > 1e-12 and changed_order_days <= 0:
        status = "weights_changed_but_orders_identical"
        conclusion = "not_trade_sensitive"
    elif changed_order_days > 0:
        status = "orders_changed"
        conclusion = "trade_sensitive"
    else:
        status = "no_observed_weight_or_order_delta"
        conclusion = "not_observed"

    return {
        "status": status,
        "conclusion": conclusion,
        "plan_root_off": str(Path(plan_root_off)).replace("\\", "/"),
        "plan_root_apply": str(Path(plan_root_apply)).replace("\\", "/"),
        "compared_days": int(compared_days),
        "invalid_days": int(invalid_days),
        "identical_order_days": int(identical_order_days),
        "changed_order_days": int(changed_order_days),
        "orders_identical_all_compared_days": bool(compared_days > 0 and identical_order_days == compared_days),
        "total_order_count_delta": int(total_order_count_delta),
        "max_weight_delta": float(max_weight_delta),
        "max_team_score_delta": float(max_team_score_delta),
        "max_target_position_delta": float(max_target_position_delta),
        "max_local_intent_delta": float(max_local_intent_delta),
        "sample_changed_days": list(sample_changed_days),
        "business_readout": {
            "headline": (
                "Team Gate 权重已改变但订单未改变"
                if status == "weights_changed_but_orders_identical"
                else "Team Gate 权重变化已传导到订单"
                if status == "orders_changed"
                else "Team Gate 订单敏感性证据不足"
            ),
            "note": (
                "这说明本轮收益无差异主要是交易执行层没有吃到权重差异，不宜继续用同一设置长跑证明 apply 价值。"
                if status == "weights_changed_but_orders_identical"
                else "可以继续看收益、回撤、换手和费用是否更好。"
                if status == "orders_changed"
                else "需要先确认默认计划和 policy 是否真实产生差异。"
            ),
        },
        "facts_only": True,
    }


def _compare_side_for_metric(delta: object, *, better_when: str) -> str:
    coerced = _coerce_float(delta)
    if coerced is None:
        return "unknown"
    dv = float(coerced)
    if abs(dv) <= 1e-12:
        return "tie"
    if str(better_when) == "lower":
        return "apply" if dv < 0.0 else "off"
    return "apply" if dv > 0.0 else "off"


def _delta_direction(delta: object) -> str:
    coerced = _coerce_float(delta)
    if coerced is None:
        return "unknown"
    dv = float(coerced)
    if abs(dv) <= 1e-12:
        return "flat"
    return "higher" if dv > 0.0 else "lower"


def build_full_research_compare_readout(*, results: JsonDict, compare_required: bool) -> JsonDict:
    diff = _dict_or_empty(results.get("diff"))
    order_sensitivity = _dict_or_empty(results.get("order_sensitivity"))
    if not compare_required:
        return {
            "summary_headline": "当前研究档位只跑 fair25d 当前链路，MarketEnv policy apply/off 对照已退役",
            "decision": "observe_fair25d_current_only",
            "next_focus": "先看动作表达、订单传导和收益/回撤/换手三件套是否完整。",
            "summary_note": "当前结果更适合看能力复核，不适合作为 MarketEnv policy 开关晋级证据。",
            "compare_scorecard": {
                "mode": "fair25d_current_only",
                "status": "not_requested_for_current_research_profile",
            },
        }

    return_side = _compare_side_for_metric(diff.get("net_total_return_after_cost_delta"), better_when="higher")
    sharpe_side = _compare_side_for_metric(diff.get("sharpe_ratio_delta"), better_when="higher")
    drawdown_side = _compare_side_for_metric(diff.get("max_drawdown_delta"), better_when="higher")
    turnover_side = _compare_side_for_metric(diff.get("turnover_delta"), better_when="lower")
    fees_side = _compare_side_for_metric(diff.get("fees_total_delta"), better_when="lower")
    slippage_side = _compare_side_for_metric(diff.get("slippage_cost_abs_delta"), better_when="lower")
    invested_direction = _delta_direction(diff.get("avg_invested_ratio_delta"))
    target_direction = _delta_direction(diff.get("avg_sum_target_position_delta"))

    core_apply_wins = sum(side == "apply" for side in (return_side, sharpe_side, drawdown_side))
    core_off_wins = sum(side == "off" for side in (return_side, sharpe_side, drawdown_side))
    cost_apply_wins = sum(side == "apply" for side in (turnover_side, fees_side, slippage_side))
    cost_off_wins = sum(side == "off" for side in (turnover_side, fees_side, slippage_side))

    no_trade_sensitivity = str(order_sensitivity.get("conclusion") or "") == "not_trade_sensitive"

    if no_trade_sensitivity:
        decision = "no_trade_sensitive_effect"
        summary_headline = "Team Gate apply 权重变了，但未传导到订单"
        next_focus = "先修权重到目标仓位/订单的传导，或调整研究样本与仓位门槛；修好前不建议继续同设置长窗复跑。"
    elif return_side == "apply" and core_off_wins == 0 and core_apply_wins >= 2 and cost_apply_wins >= 2:
        decision = "prefer_apply"
        summary_headline = "apply 在费后收益、稳健性和成本控制上整体更优"
        next_focus = "若更多窗口仍保持同向，可进入正式启用讨论。"
    elif return_side == "apply" and core_apply_wins >= 2:
        if cost_off_wins >= 2:
            decision = "apply_positive_but_costlier"
            summary_headline = "apply 收益更高，但成本压力也更大"
            next_focus = "优先复核换手、费用和滑点来源，避免把高交易频率误当成真钱优势。"
        else:
            decision = "apply_positive_mixed"
            summary_headline = "apply 收益侧偏强，但风险/成本证据仍偏混合"
            next_focus = "继续补更多窗口和仓位变化证据，确认不是阶段性波动。"
    elif return_side == "off" and core_off_wins >= 2:
        decision = "keep_off"
        summary_headline = "off 当前在赚钱质量上更稳，贸然启用 apply 可能拖累真实收益"
        next_focus = "先排查团队融合权重、换手抬升和滑点来源，再讨论是否重试 apply。"
    elif all(
        side == "tie"
        for side in (return_side, sharpe_side, drawdown_side, turnover_side, fees_side, slippage_side)
    ):
        decision = "no_observed_effect"
        summary_headline = "apply/off 无差异，Team Gate apply 未产生可观测效果"
        next_focus = "优先确认 policy 是否有可用环境权重样本；若 policy 为空，本轮不能证明 apply 价值。"
    else:
        decision = "manual_review"
        summary_headline = "apply/off 对照结果分裂，不能只看单一收益字段下结论"
        next_focus = "优先结合多窗口分布、成本和仓位变化做人审复核。"

    compare_scorecard: JsonDict = {
        "mode": "off_apply_compare",
        "economic_quality": {
            "net_total_return_after_cost": {
                "preferred_side": return_side,
                "better_when": "higher",
                "delta": diff.get("net_total_return_after_cost_delta"),
            },
            "sharpe_ratio": {
                "preferred_side": sharpe_side,
                "better_when": "higher",
                "delta": diff.get("sharpe_ratio_delta"),
            },
            "max_drawdown": {
                "preferred_side": drawdown_side,
                "better_when": "higher",
                "delta": diff.get("max_drawdown_delta"),
            },
        },
        "trading_cost": {
            "turnover": {
                "preferred_side": turnover_side,
                "better_when": "lower",
                "delta": diff.get("turnover_delta"),
            },
            "fees_total": {
                "preferred_side": fees_side,
                "better_when": "lower",
                "delta": diff.get("fees_total_delta"),
            },
            "slippage_cost_abs": {
                "preferred_side": slippage_side,
                "better_when": "lower",
                "delta": diff.get("slippage_cost_abs_delta"),
            },
        },
        "exposure_context": {
            "avg_invested_ratio": {
                "direction": invested_direction,
                "delta": diff.get("avg_invested_ratio_delta"),
                "note": "真实平均仓位变化，只作上下文，不单独判输赢。",
            },
            "avg_sum_target_position": {
                "direction": target_direction,
                "delta": diff.get("avg_sum_target_position_delta"),
                "note": "计划平均总仓位变化，只作上下文，不单独判输赢。",
            },
        },
        "order_sensitivity": dict(order_sensitivity) if order_sensitivity else {
            "status": "not_available",
            "facts_only": True,
        },
    }
    summary_note = (
        f"真实平均仓位 {invested_direction}，计划平均总仓位 {target_direction}；"
        "仓位变化只用于解释收益来源，不单独当成晋级理由。"
    )
    return {
        "summary_headline": summary_headline,
        "decision": decision,
        "next_focus": next_focus,
        "summary_note": summary_note,
        "compare_scorecard": compare_scorecard,
    }


def _metric_value(summary: JsonDict, key: str) -> float:
    return _coerce_float(summary.get(key)) or 0.0


def build_results_diff(
    *,
    compare_required: bool,
    apply_summary: JsonDict,
    off_summary: JsonDict,
) -> JsonDict:
    if not compare_required:
        return {
            "compare_mode": "fair25d_current_only",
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
        "final_value_delta": float(_metric_value(apply_summary, "final_value") - _metric_value(off_summary, "final_value")),
        "total_return_delta": float(_metric_value(apply_summary, "total_return") - _metric_value(off_summary, "total_return")),
        "net_total_return_after_cost_delta": float(
            _metric_value(apply_summary, "net_total_return_after_cost")
            - _metric_value(off_summary, "net_total_return_after_cost")
        ),
        "sharpe_ratio_delta": float(_metric_value(apply_summary, "sharpe_ratio") - _metric_value(off_summary, "sharpe_ratio")),
        "max_drawdown_delta": float(_metric_value(apply_summary, "max_drawdown") - _metric_value(off_summary, "max_drawdown")),
        "trade_count_delta": float(_metric_value(apply_summary, "trade_count") - _metric_value(off_summary, "trade_count")),
        "turnover_delta": float(_metric_value(apply_summary, "turnover") - _metric_value(off_summary, "turnover")),
        "fees_total_delta": float(_metric_value(apply_summary, "fees_total") - _metric_value(off_summary, "fees_total")),
        "slippage_cost_abs_delta": float(
            _metric_value(apply_summary, "slippage_cost_abs") - _metric_value(off_summary, "slippage_cost_abs")
        ),
        "avg_invested_ratio_delta": float(
            _metric_value(apply_summary, "avg_invested_ratio") - _metric_value(off_summary, "avg_invested_ratio")
        ),
        "avg_sum_target_position_delta": float(
            _metric_value(apply_summary, "avg_sum_target_position")
            - _metric_value(off_summary, "avg_sum_target_position")
        ),
    }


def build_full_research_summary(
    *,
    generated_at: str,
    started_at: str,
    window_start: str,
    window_end: str,
    inputs_payload: JsonDict,
    artifacts: JsonDict,
    execution_profile: JsonDict,
    acceptance_focus: JsonDict,
    off_summary: JsonDict,
    apply_summary: JsonDict,
    execution_diagnostics: JsonDict,
    progress: JsonDict,
    usage_contract: JsonDict,
    compare_required: bool,
    order_sensitivity: JsonDict,
) -> JsonDict:
    results: JsonDict = {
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
    "build_full_research_compare_readout",
    "build_full_research_summary",
    "build_results_diff",
    "compare_usage_contract",
    "extract_metric",
    "extract_paper_replay_summary",
    "extract_plan_trade_lists",
    "make_update_indices",
    "orders_signature",
    "signals_by_symbol",
    "summarize_team_gate_order_sensitivity",
    "utc_now_iso",
]
