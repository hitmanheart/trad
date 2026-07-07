"""
文件路径：zservices/preflight/profit_path_diagnostics_result_builders.py
文件名：profit_path_diagnostics_result_builders.py
文件职责：承接 profit_path_diagnostics_service 中稳定的结果构建 helper，降低主文件长度并保持只读诊断语义不变。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TypedDict, cast

JsonObject = dict[str, object]
JsonMapping = Mapping[str, object]
SignalResolver = Callable[[JsonObject], tuple[float | None, str]]
FloatParser = Callable[[object], float | None]
NumberPredicate = Callable[[object], bool]
MeanCalculator = Callable[[list[float | None]], float | None]
SumAbsCalculator = Callable[[list[float | None]], float | None]
StringCounter = Callable[[list[str]], dict[str, int]]
ScalarInput = int | float | str | bytes | bytearray | None


class StyleAuthenticityRow(TypedDict, total=False):
    trader_type: str
    buy_count: int
    hold_count: int
    sell_count: int
    reduce_count: int
    seat_blocked_count: int
    sell_signal_symbol_count: int
    cash_reserve_ratio_avg: float | None
    cash_reserve_ratio_max: float | None
    avg_target_position: float | None
    avg_urgency: float | None
    trader_intent_source_counts: dict[str, int]
    local_urgency_source_counts: dict[str, int]
    learning_intent_successor_source_count: int
    avg_raw_strength: float | None
    active_symbol_count: int
    total_action_count: int
    dominant_mode: str
    seat_action_mode_counts: JsonObject
    style_fit_status: str
    style_fit_score_0_1: float | None
    style_fit_bucket: str
    feature_scope_by_trader_ref: str
    role_contract_version: str


class StyleOverlapRow(TypedDict):
    left_trader: str
    right_trader: str
    overlap_ratio: float
    overlap_symbol_count: int
    same_dominant_mode: bool


class StyleAuthenticityAggregate(TypedDict):
    avg_overlap_ratio: float | None
    collapse_pair_count: int
    style_fit_fit_trader_count: int
    style_fit_mismatch_trader_count: int


class StyleAuthenticityResult(TypedDict):
    status: str
    headline: str
    is_collapsed: bool
    overlap_rows: list[StyleOverlapRow]
    aggregate: StyleAuthenticityAggregate
    rows: list[StyleAuthenticityRow]


class SeatCapacityPressureRow(TypedDict, total=False):
    trader_type: str
    status: str
    approved_buying_power: float | None
    deployable_cash: float | None
    committed_capital: float | None
    held_symbol_count: int
    projected_symbol_count: int
    new_candidate_slot_count: int
    new_candidate_slots_available: int
    symbol_count: int
    sellable_symbol_count: int
    locked_symbol_count: int
    pressure_score: int
    projection_loss_status: str
    dropped_ranked_symbol_count: int
    dropped_ranked_symbols_sample: list[str]
    dropped_ranked_score_sum: float | None
    constraints_applied: list[str]


class SeatCapacityPressureAggregate(TypedDict):
    total_held_symbol_count: int
    total_projected_symbol_count: int
    total_new_candidate_slot_count: int
    total_dropped_ranked_symbol_count: int
    total_dropped_ranked_score_sum: float | None
    focus_traders_under_pressure: list[str]
    traders_with_projection_loss: list[str]


class SeatCapacityPressureResult(TypedDict):
    status: str
    headline: str
    team_budget_summary: JsonObject
    aggregate: SeatCapacityPressureAggregate
    rows: list[SeatCapacityPressureRow]


class BuyPathDilutionRow(TypedDict, total=False):
    symbol: str
    owner_trader: str
    seat_action_mode: str
    current_position: float | None
    local_intended_target_position_before_position_sizing: float | None
    local_intended_target_position_source: str
    legacy_learning_intent_fallback_policy: str
    learning_intent_behavior_source: str
    final_target_position: float | None
    desired_delta_position: float | None
    scheduled_target_today: float | None
    team_dilution: float | None
    schedule_dilution: float | None
    execution_gap: str
    execution_fact_count: int
    execution_fact_source: str
    execution_fact_sample: list[JsonObject]
    target_position_source: str
    local_urgency_source: str


class BuyPathTraderAggregate(TypedDict):
    symbol_count: int
    team_or_upstream_gap_abs_sum: float
    sizing_gap_abs_sum: float
    execution_missing_count: int


class BuyPathDilutionAggregate(TypedDict):
    symbol_count: int
    team_or_upstream_gap_abs_sum: float | None
    sizing_gap_abs_sum: float | None
    execution_missing_count: int
    execution_fact_found_count: int


class BuyPathDilutionResult(TypedDict):
    status: str
    headline: str
    aggregate: BuyPathDilutionAggregate
    by_trader: dict[str, BuyPathTraderAggregate]
    rows: list[BuyPathDilutionRow]


class BehaviorQualityWatchResult(TypedDict):
    status: str
    headline: str
    recommendation_decision: str
    recommendation_reason: str
    blockers: list[str]
    execution_sanity_status: str


class LossLayerNode(TypedDict, total=False):
    status: str
    loss_signal: str
    metric_key: str
    metric_value: float | int | None
    headline: str
    evidence: list[str]
    blockers: list[str]
    default_trade_count: int
    default_avg_invested_ratio: float | None
    execution_missing_count: int
    symbol_count: int
    all_execution_facts_missing: bool
    focus_traders_under_pressure: list[str]
    held_reduce_exit_count: int
    held_add_candidate_count: int
    held_pressured_traders: list[str]
    hard_seat_pressure: bool


class LossLayerAggregate(TypedDict):
    upstream_selection_loss: LossLayerNode
    posterior_sizing_loss: LossLayerNode
    team_gate_loss: LossLayerNode
    execution_constraint_loss: LossLayerNode


class LossLayerSummaryResult(TypedDict):
    status: str
    headline: str
    aggregate: LossLayerAggregate
    dominant_loss_layers: list[str]


def _as_dict(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _int_value(value: object) -> int:
    return int(cast(ScalarInput, value) or 0)


def _float_value(value: object) -> float:
    return float(cast(ScalarInput, value) or 0.0)


def _build_style_authenticity(
    plan_diag_by_trader: JsonMapping,
    trader_plan_payloads: Mapping[str, JsonMapping],
    *,
    traders: tuple[str, ...],
    style_fit_shadow_report: JsonMapping | None,
    resolve_intended_target_for_diagnostics: SignalResolver,
    resolve_urgency_for_diagnostics: SignalResolver,
    count_strings: StringCounter,
    f: FloatParser,
    mean: MeanCalculator,
) -> StyleAuthenticityResult:
    style_fit_root = _as_dict(style_fit_shadow_report)
    style_fit_per_trader = _as_dict(style_fit_root.get("per_trader"))
    rows: list[StyleAuthenticityRow] = []
    symbols_by_trader: dict[str, set[str]] = {}
    active_traders: list[str] = []
    for trader in traders:
        node = _as_dict(plan_diag_by_trader.get(trader))
        diagnostics = _as_dict(node.get("diagnostics"))
        trader_diag = _as_dict(diagnostics.get("trader"))
        summary = _as_dict(trader_diag.get("seat_state_action_summary"))
        plan_payload = _as_dict(trader_plan_payloads.get(trader))
        signals = _as_list(plan_payload.get("signals"))
        if not summary and not signals:
            continue
        action_counts = _as_dict(summary.get("action_counts"))
        mode_counts = _as_dict(summary.get("seat_action_mode_counts"))
        dominant_mode = max(mode_counts.items(), key=lambda item: _int_value(item[1]))[0] if mode_counts else ""
        target_pairs = [
            resolve_intended_target_for_diagnostics(item)
            for item in signals
            if isinstance(item, dict)
        ]
        urgency_pairs = [
            resolve_urgency_for_diagnostics(item)
            for item in signals
            if isinstance(item, dict)
        ]
        target_values = [value for value, _source in target_pairs]
        urgency_values = [value for value, _source in urgency_pairs]
        intent_source_counts = count_strings([source for value, source in target_pairs if value is not None])
        local_urgency_source_counts = count_strings([source for value, source in urgency_pairs if value is not None])
        raw_strength_values = [f(item.get("raw_strength")) for item in signals if isinstance(item, dict)]
        symbols = {
            str(item.get("symbol") or "")
            for item in signals
            if isinstance(item, dict) and str(item.get("symbol") or "").strip()
        }
        symbols_by_trader[trader] = symbols
        active_traders.append(trader)
        total_actions = _int_value(action_counts.get("buy")) + _int_value(action_counts.get("hold")) + _int_value(action_counts.get("sell"))
        style_fit_row = _as_dict(style_fit_per_trader.get(trader))
        rows.append(
            {
                "trader_type": trader,
                "buy_count": _int_value(action_counts.get("buy")),
                "hold_count": _int_value(action_counts.get("hold")),
                "sell_count": _int_value(action_counts.get("sell")),
                "reduce_count": _int_value(mode_counts.get("held_reduce")),
                "seat_blocked_count": _int_value(summary.get("seat_blocked_count")),
                "sell_signal_symbol_count": _int_value(summary.get("sell_signal_symbol_count")),
                "cash_reserve_ratio_avg": f(summary.get("cash_reserve_ratio_avg")),
                "cash_reserve_ratio_max": f(summary.get("cash_reserve_ratio_max")),
                "avg_target_position": mean(target_values),
                "avg_urgency": mean(urgency_values),
                "trader_intent_source_counts": dict(intent_source_counts),
                "local_urgency_source_counts": dict(local_urgency_source_counts),
                "learning_intent_successor_source_count": int(
                    intent_source_counts.get("learning_intent_successor_candidate_outputs", 0)
                    + intent_source_counts.get("learning_intent_successor_v1", 0)
                    + intent_source_counts.get("learning_intent_independent_producer_shadow_v1", 0)
                ),
                "avg_raw_strength": mean(raw_strength_values),
                "active_symbol_count": int(len(symbols)),
                "total_action_count": total_actions,
                "dominant_mode": str(dominant_mode),
                "seat_action_mode_counts": dict(mode_counts),
                "style_fit_status": str(style_fit_row.get("status") or ""),
                "style_fit_score_0_1": f(style_fit_row.get("style_fit_score_0_1")),
                "style_fit_bucket": str(style_fit_row.get("style_fit_bucket") or ""),
                "feature_scope_by_trader_ref": str(style_fit_row.get("feature_scope_by_trader_ref") or ""),
                "role_contract_version": str(style_fit_row.get("role_contract_version") or ""),
            }
        )
    overlap_rows: list[StyleOverlapRow] = []
    collapse_pairs = 0
    overlap_values: list[float] = []
    for idx, left in enumerate(active_traders):
        for right in active_traders[idx + 1 :]:
            left_symbols = symbols_by_trader.get(left) or set()
            right_symbols = symbols_by_trader.get(right) or set()
            union = left_symbols | right_symbols
            overlap_ratio = round(len(left_symbols & right_symbols) / float(len(union)), 6) if union else 0.0
            overlap_values.append(overlap_ratio)
            empty_style_row: StyleAuthenticityRow = {}
            left_row = next((row for row in rows if row.get("trader_type") == left), empty_style_row)
            right_row = next((row for row in rows if row.get("trader_type") == right), empty_style_row)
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
            "avg_overlap_ratio": mean([float(x) for x in overlap_values]) if overlap_values else (0.0 if rows else None),
            "collapse_pair_count": int(collapse_pairs),
            "style_fit_fit_trader_count": int(fit_trader_count),
            "style_fit_mismatch_trader_count": int(mismatch_trader_count),
        },
        "rows": rows,
    }


def _build_seat_capacity_pressure(
    *,
    seat_snapshot_by_trader: JsonMapping | None,
    default_diagnostics: JsonMapping | None,
    trader_plan_payloads: Mapping[str, JsonMapping],
    traders: tuple[str, ...],
    resolve_intended_target_for_diagnostics: SignalResolver,
    f: FloatParser,
    sum_abs: SumAbsCalculator,
) -> SeatCapacityPressureResult:
    snapshot = _as_dict(seat_snapshot_by_trader)
    diagnostics = _as_dict(default_diagnostics)
    team_budget = _as_dict(diagnostics.get("team_seat_budget_summary"))
    rows: list[SeatCapacityPressureRow] = []
    for trader in traders:
        node = _as_dict(snapshot.get(trader))
        plan_payload = _as_dict(trader_plan_payloads.get(trader))
        signals = _as_list(plan_payload.get("signals"))
        trader_diag = _as_dict(plan_payload.get("diagnostics"))
        trader_diag_inner = _as_dict(trader_diag.get("trader"))
        rl_serving_summary = _as_dict(trader_diag.get("rl_serving_summary"))
        if not rl_serving_summary:
            rl_serving_summary = _as_dict(trader_diag_inner.get("rl_serving_summary"))
        projection = _as_dict(rl_serving_summary.get("projection"))
        if not node and not trader_diag and not signals:
            continue
        positions = _as_dict(node.get("positions_summary"))
        projected_symbols: set[str] = set()
        for item in signals:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol") or "").strip()
            if not symbol:
                continue
            intended, _intended_source = resolve_intended_target_for_diagnostics(item)
            if (f(item.get("target_position")) or 0.0) > 0.0 or (float(intended) if intended is not None else 0.0) > 0.0:
                projected_symbols.add(symbol)
        held_symbol_count = _int_value(positions.get("symbol_count") or projection.get("held_symbol_count"))
        projected_symbol_count = int(len(projected_symbols) or _int_value(projection.get("projected_symbol_count")))
        new_candidate_slot_count = max(projected_symbol_count - held_symbol_count, 0)
        pressure_score = new_candidate_slot_count + _int_value(positions.get("locked_symbol_count"))
        dropped_ranked_symbol_count = _int_value(projection.get("dropped_ranked_symbol_count"))
        rows.append(
            {
                "trader_type": trader,
                "status": str(node.get("status") or ("projection_only" if projection else "")),
                "approved_buying_power": f(node.get("approved_buying_power")),
                "deployable_cash": f(node.get("deployable_cash")),
                "committed_capital": f(node.get("committed_capital")),
                "held_symbol_count": held_symbol_count,
                "projected_symbol_count": projected_symbol_count,
                "new_candidate_slot_count": new_candidate_slot_count,
                "new_candidate_slots_available": _int_value(projection.get("new_candidate_slots_available")),
                "symbol_count": held_symbol_count,
                "sellable_symbol_count": _int_value(positions.get("sellable_symbol_count")),
                "locked_symbol_count": _int_value(positions.get("locked_symbol_count")),
                "pressure_score": int(pressure_score),
                "projection_loss_status": str(projection.get("projection_loss_status") or ""),
                "dropped_ranked_symbol_count": int(dropped_ranked_symbol_count),
                "dropped_ranked_symbols_sample": [
                    str(x)
                    for x in _as_list(projection.get("dropped_ranked_symbols_sample"))
                    if str(x).strip()
                ],
                "dropped_ranked_score_sum": f(projection.get("dropped_ranked_score_sum")),
                "constraints_applied": [
                    str(x)
                    for x in _as_list(node.get("constraints_applied"))
                    if str(x).strip()
                ],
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
            "total_held_symbol_count": sum(_int_value(row.get("held_symbol_count")) for row in rows),
            "total_projected_symbol_count": sum(_int_value(row.get("projected_symbol_count")) for row in rows),
            "total_new_candidate_slot_count": sum(_int_value(row.get("new_candidate_slot_count")) for row in rows),
            "total_dropped_ranked_symbol_count": sum(_int_value(row.get("dropped_ranked_symbol_count")) for row in rows),
            "total_dropped_ranked_score_sum": sum_abs([f(row.get("dropped_ranked_score_sum")) for row in rows]),
            "focus_traders_under_pressure": [
                str(row.get("trader_type") or "")
                for row in pressure_focus
                if _int_value(row.get("pressure_score")) > 0 or float(row.get("deployable_cash") or 0.0) <= 0.0
            ],
            "traders_with_projection_loss": [
                str(row.get("trader_type") or "")
                for row in rows
                if _int_value(row.get("dropped_ranked_symbol_count")) > 0
            ],
        },
        "rows": rows,
    }


def _build_buy_path_dilution(
    plan_payload: JsonMapping | None,
    *,
    execution_facts_by_symbol: Mapping[str, list[JsonObject]] | None,
    resolve_intended_target_for_diagnostics: SignalResolver,
    is_number: NumberPredicate,
    f: FloatParser,
    sum_abs: SumAbsCalculator,
) -> BuyPathDilutionResult:
    payload = _as_dict(plan_payload)
    signals = _as_list(payload.get("signals"))
    diagnostics = _as_dict(payload.get("diagnostics"))
    rebalance_root = _as_dict(diagnostics.get("rebalance_scheduler"))
    executable = _as_dict(diagnostics.get("executable_orders"))
    if not rebalance_root:
        rebalance_root = _as_dict(executable.get("rebalance_scheduler"))
    per_symbol = _as_dict(rebalance_root.get("per_symbol"))
    rows: list[BuyPathDilutionRow] = []
    for item in signals:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        diag = _as_dict(per_symbol.get(symbol))
        intended, intended_source = resolve_intended_target_for_diagnostics(item)
        final_target = f(item.get("final_target_position"))
        if final_target is None:
            final_target = f(item.get("target_position"))
        desired_delta = f(item.get("desired_delta_position"))
        if desired_delta is None:
            desired_delta = f(diag.get("desired_delta_position"))
        scheduled_today = f(item.get("scheduled_target_today"))
        if scheduled_today is None:
            scheduled_today = f(diag.get("scheduled_target_today"))
        current_position = f(item.get("current_position"))
        execution_facts: list[JsonObject] = []
        if execution_facts_by_symbol is not None:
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
                "team_dilution": round(_float_value(final_target) - _float_value(intended), 6)
                if is_number(final_target) and is_number(intended)
                else None,
                "schedule_dilution": round(_float_value(scheduled_today) - _float_value(final_target), 6)
                if is_number(scheduled_today) and is_number(final_target)
                else None,
                "execution_gap": execution_gap,
                "execution_fact_count": int(len(execution_facts)),
                "execution_fact_source": "paper_trading_last.trade_history" if execution_facts else "",
                "execution_fact_sample": execution_facts[:3],
                "target_position_source": str(diag.get("target_position_source") or ""),
                "local_urgency_source": str(diag.get("local_urgency_source") or ""),
            }
        )
    by_trader: dict[str, BuyPathTraderAggregate] = {}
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
        if is_number(row.get("team_dilution")):
            node["team_or_upstream_gap_abs_sum"] += abs(float(row.get("team_dilution") or 0.0))
        if is_number(row.get("schedule_dilution")):
            node["sizing_gap_abs_sum"] += abs(float(row.get("schedule_dilution") or 0.0))
        if str(row.get("execution_gap") or "") == "missing_execution_fact":
            node["execution_missing_count"] += 1
    aggregate: BuyPathDilutionAggregate = {
        "symbol_count": int(len(rows)),
        "team_or_upstream_gap_abs_sum": sum_abs([row.get("team_dilution") for row in rows]),
        "sizing_gap_abs_sum": sum_abs([row.get("schedule_dilution") for row in rows]),
        "execution_missing_count": sum(1 for row in rows if str(row.get("execution_gap") or "") == "missing_execution_fact"),
        "execution_fact_found_count": sum(1 for row in rows if str(row.get("execution_gap") or "") == "execution_fact_found"),
    }
    return {
        "status": "ready" if rows else "missing",
        "headline": f"已汇总 {len(rows)} 条 symbol 的意图→仓位→执行推进链。"
        if rows
        else "缺少正式团队计划信号，暂时无法判断买入路径稀释。",
        "aggregate": aggregate,
        "by_trader": by_trader,
        "rows": rows,
    }


def _build_behavior_quality_watch(promotion_payload: JsonMapping | None) -> BehaviorQualityWatchResult:
    payload = _as_dict(promotion_payload)
    recommendation = _as_dict(payload.get("recommendation"))
    execution = _as_dict(payload.get("execution_sanity"))
    blockers = [
        str(item)
        for item in _as_list(recommendation.get("blockers"))
        if str(item).strip()
    ]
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
    team_value_add: JsonMapping,
    buy_path_dilution: JsonMapping,
    seat_capacity_pressure: JsonMapping,
    behavior_quality_watch: JsonMapping,
    held_action_shadow_watch: JsonMapping,
    is_number: NumberPredicate,
    f: FloatParser,
) -> LossLayerSummaryResult:
    team_aggregate = _as_dict(team_value_add.get("aggregate"))
    dilution_aggregate = _as_dict(buy_path_dilution.get("aggregate"))
    seat_aggregate = _as_dict(seat_capacity_pressure.get("aggregate"))
    team_budget = _as_dict(seat_capacity_pressure.get("team_budget_summary"))
    blockers = _as_list(behavior_quality_watch.get("blockers"))
    blocker_list = [str(item) for item in blockers if str(item).strip()]
    held_shadow_aggregate = _as_dict(held_action_shadow_watch.get("aggregate"))

    upstream_delta = f(team_aggregate.get("team_minus_equal_weight_total_return"))
    default_team = _as_dict(team_value_add.get("default"))
    default_trade_count = _int_value(default_team.get("trade_count"))
    default_avg_invested_ratio = f(default_team.get("avg_invested_ratio"))
    default_has_market_exposure = bool(
        default_trade_count > 0
        or (
            is_number(default_avg_invested_ratio)
            and float(default_avg_invested_ratio or 0.0) > 0.0
        )
    )
    upstream_selection_loss: LossLayerNode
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

    sizing_gap = f(dilution_aggregate.get("sizing_gap_abs_sum"))
    upstream_gap = f(dilution_aggregate.get("team_or_upstream_gap_abs_sum"))
    execution_missing_count = _int_value(dilution_aggregate.get("execution_missing_count"))
    dilution_symbol_count = _int_value(dilution_aggregate.get("symbol_count"))
    all_execution_facts_missing = bool(
        dilution_symbol_count > 0 and execution_missing_count >= dilution_symbol_count
    )
    posterior_sizing_loss: LossLayerNode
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
    team_gate_delta = f(team_aggregate.get(team_gate_metric_key))
    if team_gate_delta is None:
        team_gate_metric_key = "team_minus_best_single_total_return"
        team_gate_delta = f(team_aggregate.get(team_gate_metric_key))
    team_gate_loss: LossLayerNode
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

    frozen_seat_count = _int_value(team_budget.get("frozen_seat_count"))
    dropped_ranked_symbol_count = _int_value(seat_aggregate.get("total_dropped_ranked_symbol_count"))
    seat_rows = _as_list(seat_capacity_pressure.get("rows"))
    top_constraints = _as_list(team_budget.get("top_constraints"))
    primary_constraint_reason = (
        str(top_constraints[0].get("reason") or "").strip()
        if top_constraints and isinstance(top_constraints[0], dict)
        else ""
    )
    execution_constraint_loss: LossLayerNode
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
        held_reduce_exit_count = _int_value(held_shadow_aggregate.get("reduce_exit_count"))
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
                for item in _as_list(seat_aggregate.get("focus_traders_under_pressure"))
                if str(item).strip()
            ],
            "held_reduce_exit_count": held_reduce_exit_count,
            "held_add_candidate_count": _int_value(held_shadow_aggregate.get("add_candidate_count")),
            "held_pressured_traders": [
                str(item)
                for item in _as_list(held_shadow_aggregate.get("pressured_traders"))
                if str(item).strip()
            ],
            "hard_seat_pressure": bool(hard_seat_pressure),
        }

    aggregate: LossLayerAggregate = {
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
