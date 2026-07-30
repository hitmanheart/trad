"""
文件路径：zservices/preflight/candidate_opportunity_boundary_service.py
文件名：candidate_opportunity_boundary_service.py
文件职责：
- 在真实历史候选池内构造受仓位、持有期、费用和滑点约束的 hindsight opportunity boundary；
- 复用正式 offline evaluator 对 oracle 与同窗 formal 信号做只读对照；
- 只生成 research 诊断证据，不接入正式订单、资金、仓位、冠军或模型门禁。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_CANDIDATE_FILE_SUFFIX = "_candidate_symbols_by_trader.json"
_FROZEN_SELECTOR_SNAPSHOT_SUFFIX = "_stock_selection_by_trader.json"
_CURRENT_FAIR25D_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_CURRENT_FAIR25D_OPPORTUNITY_HOLDING_DAYS = 5


class OpportunityBoundaryConfig(TypedDict):
    trader_type: str
    signal_window_start: str
    signal_window_end: str
    holding_days: int
    initial_capital: float
    min_signal_days: int


@dataclass(frozen=True)
class _Limits:
    max_orders: int
    max_position: float
    target_gross_exposure: float
    seat_account_scale: float
    seat_account_scale_source: str
    position_limit_alignment_ok: bool = True


def _dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _rows(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _read_json(path: Path) -> JsonDict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"json_object_required:{path.as_posix()}")
    return cast(JsonDict, raw)


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def current_fair25d_opportunity_boundary_bundle_path(
    offline_eval_report_path: Path,
    *,
    holding_days: int = _CURRENT_FAIR25D_OPPORTUNITY_HOLDING_DAYS,
) -> Path:
    """Keep the derived boundary beside its immutable fair25d evidence root."""
    report_path = Path(offline_eval_report_path)
    return (
        report_path.parent.parent
        / "candidate_opportunity_boundary_reports"
        / f"{report_path.stem}__h{int(holding_days)}.json"
    )


def _trading_days(raw_daily_dir: Path) -> list[str]:
    return sorted(path.name[:8] for path in raw_daily_dir.glob("*_stock_daily.csv") if path.name[:8].isdigit())


def _load_open_prices(path: Path) -> dict[str, float]:
    import pandas as pd

    try:
        frame = pd.read_csv(path, usecols=["symbol", "open"])
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    prices: dict[str, float] = {}
    for row in frame.itertuples(index=False):
        symbol = str(getattr(row, "symbol", "") or "").strip()
        price = _float(getattr(row, "open", None), default=0.0)
        if symbol and price > 0.0:
            prices[symbol] = price
    return prices


def _snapshot_seat_to_account_scale(
    plan_payload: Mapping[str, object],
    trader_type: str,
) -> tuple[float, str]:
    """Recover the named-seat account share from the frozen plan input snapshot."""
    plan_inputs = _dict(plan_payload.get("plan_inputs"))
    default_inputs = _dict(plan_inputs.get("default"))
    portfolio_context = _dict(default_inputs.get("portfolio_context"))
    seat_snapshot = _dict(portfolio_context.get("seat_state_snapshot"))
    seats = _dict(seat_snapshot.get("seats"))
    named_feature_snapshot = _dict(_dict(seats.get(trader_type)).get("feature_snapshot"))
    named_capital = _float(named_feature_snapshot.get("total_capital_estimate"), default=0.0)
    seat_capitals = [
        _float(_dict(_dict(seat).get("feature_snapshot")).get("total_capital_estimate"), default=0.0)
        for seat in seats.values()
    ]
    account_capital = sum(capital for capital in seat_capitals if capital > 0.0)
    if named_capital <= 0.0 or account_capital <= 0.0 or len([capital for capital in seat_capitals if capital > 0.0]) < 2:
        return 0.0, "unavailable"
    return (
        min(1.0, named_capital / account_capital),
        "plan_inputs.default.portfolio_context.seat_state_snapshot.seats.feature_snapshot.total_capital_estimate",
    )


def _resolve_limits(plan_payload: Mapping[str, object], trader_type: str = "") -> _Limits:
    diagnostics = _dict(plan_payload.get("diagnostics"))
    generation = _dict(diagnostics.get("generation_limits"))
    derived = _dict(generation.get("derived"))
    raw_inputs = _dict(generation.get("inputs"))
    max_orders = int(_float(derived.get("max_orders_per_trader_effective"), default=0.0))
    max_position = _float(raw_inputs.get("max_position_size"), default=0.0)
    target_gross = _float(derived.get("target_gross_exposure_effective"), default=0.0)
    if max_orders <= 0:
        max_orders = 3
    if max_position <= 0.0:
        max_position = 0.30
    if target_gross <= 0.0:
        target_gross = min(0.90, max_position * float(max_orders))
    seat_scales = [
        _float(_dict(row).get("seat_to_account_position_scale"), default=0.0)
        for row in _rows(plan_payload.get("signals"))
    ]
    valid_seat_scales = [scale for scale in seat_scales if 0.0 < scale <= 1.0]
    if valid_seat_scales:
        seat_account_scale = min(valid_seat_scales)
        seat_account_scale_source = "signals.seat_to_account_position_scale"
    else:
        seat_account_scale, seat_account_scale_source = _snapshot_seat_to_account_scale(
            plan_payload,
            trader_type,
        )
    alignment_ok = seat_account_scale > 0.0
    return _Limits(
        max_orders=max(1, max_orders),
        max_position=max(0.0, min(1.0, max_position * seat_account_scale)),
        target_gross_exposure=max(0.0, min(1.0, target_gross * seat_account_scale)),
        seat_account_scale=seat_account_scale,
        seat_account_scale_source=seat_account_scale_source,
        position_limit_alignment_ok=alignment_ok,
    )


def _round_trip_cost_rate(plan_payload: Mapping[str, object]) -> float:
    metadata = _dict(plan_payload.get("plan_metadata"))
    cost_model = _dict(metadata.get("cost_model"))
    commission = _float(cost_model.get("commission"), default=0.00012)
    slippage = _float(cost_model.get("slippage"), default=0.0002)
    return max(0.0, 2.0 * (commission + slippage))


def _reachable_rl_serving_symbols(plan_payload: Mapping[str, object]) -> list[str]:
    """Return only symbols that the frozen incumbent could observe on that day."""
    diagnostics = _dict(plan_payload.get("diagnostics"))
    trader = _dict(diagnostics.get("trader"))
    serving = _dict(trader.get("rl_serving_summary"))
    projection = _dict(serving.get("projection"))
    if str(serving.get("status") or "") != "ready" or str(projection.get("status") or "") != "ready":
        return []
    slot_count = int(_float(serving.get("seat_symbol_count"), default=0.0))
    if slot_count <= 0:
        return []
    symbols: list[str] = []
    seen: set[str] = set()
    for value in _rows(serving.get("active_symbols")):
        symbol = str(value or "").strip()
        if symbol and symbol not in seen:
            symbols.append(symbol)
            seen.add(symbol)
        if len(symbols) >= slot_count:
            break
    return symbols


def _candidate_source_path(
    *,
    candidate_history_dir: Path,
    candidate_snapshot_root: Path | None,
    day: str,
) -> Path:
    if candidate_snapshot_root is not None:
        return candidate_snapshot_root / f"{day}{_FROZEN_SELECTOR_SNAPSHOT_SUFFIX}"
    return candidate_history_dir / f"{day}{_CANDIDATE_FILE_SUFFIX}"


def _plan_path(plan_root: Path, day: str, trader_type: str) -> Path:
    return plan_root / day / f"trading_plan_{trader_type}.json"


def _base_plan_or_empty(plan_root: Path, day: str, trader_type: str) -> JsonDict:
    path = _plan_path(plan_root, day, trader_type)
    return _read_json(path) if path.exists() else {}


def _blank_plan(*, day: str, trader_type: str, signals: JsonRows, base: Mapping[str, object]) -> JsonDict:
    metadata = _dict(base.get("plan_metadata"))
    metadata["as_of_date"] = day
    metadata["trader_type"] = trader_type
    metadata["plan_type"] = "research_candidate_opportunity_boundary"
    return {
        "plan_metadata": metadata,
        "signals": signals,
        "diagnostics": {
            "candidate_opportunity_boundary": {
                "facts_only": True,
                "oracle_uses_future_return_for_selection": True,
            }
        },
    }


def _positive_signal_symbols(plan_payload: Mapping[str, object]) -> list[str]:
    """Return actual formal selections ordered by their strongest target position."""
    strongest_targets: dict[str, tuple[float, int]] = {}
    for index, row in enumerate(_rows(plan_payload.get("signals"))):
        item = _dict(row)
        symbol = str(item.get("symbol") or "").strip()
        target = _float(item.get("target_position"), default=0.0)
        if not symbol or target <= 0.0:
            continue
        previous = strongest_targets.get(symbol)
        if previous is None or target > previous[0]:
            strongest_targets[symbol] = (target, index)
    return [
        symbol
        for symbol, _target in sorted(
            strongest_targets.items(),
            key=lambda item: (-item[1][0], item[1][1]),
        )
    ]


def _advance_fixed_hold_signals(
    *,
    active: list[tuple[int, str, float]],
    entries: list[str],
    limits: _Limits,
    current_index: int,
    holding_days: int,
    entry_prices: Mapping[str, float] | None = None,
    initial_capital: float = 0.0,
) -> tuple[list[tuple[int, str, float]], JsonRows, list[str]]:
    """Apply identical fixed-hold sizing to oracle and actual formal selections."""
    retained = [row for row in active if row[0] > current_index]
    base_per_symbol = min(
        limits.max_position,
        limits.target_gross_exposure / float(max(1, int(holding_days)) * limits.max_orders),
    )
    active_weight: dict[str, float] = {}
    for _expiry, symbol, weight in retained:
        active_weight[symbol] = active_weight.get(symbol, 0.0) + weight
    gross_weight = sum(active_weight.values())
    chosen = 0
    accepted: list[str] = []
    for symbol in entries:
        if chosen >= limits.max_orders:
            break
        current_weight = active_weight.get(symbol, 0.0)
        entry_weight = base_per_symbol
        if entry_prices is not None and current_weight <= 0.0:
            price = _float(entry_prices.get(symbol), default=0.0)
            if price <= 0.0 or initial_capital <= 0.0:
                continue
            # A-share buys execute in 100-share lots. A fixed-hold opportunity
            # must allocate enough target value for one lot or it is not
            # achievable under the frozen account and position limits.
            entry_weight = max(entry_weight, (price * 100.0 / initial_capital) + 1e-12)
        if current_weight + entry_weight > limits.max_position + 1e-9:
            continue
        if gross_weight + entry_weight > limits.target_gross_exposure + 1e-9:
            continue
        retained.append((current_index + int(holding_days), symbol, entry_weight))
        active_weight[symbol] = current_weight + entry_weight
        gross_weight += entry_weight
        chosen += 1
        accepted.append(symbol)
    aggregate: dict[str, float] = {}
    for _expiry, symbol, weight in retained:
        aggregate[symbol] = aggregate.get(symbol, 0.0) + weight
    signals = [
        {"symbol": symbol, "target_position": float(min(weight, 1.0))}
        for symbol, weight in sorted(aggregate.items())
        if weight > 0.0
    ]
    return retained, signals, accepted


def _metrics(report: Mapping[str, object], trader_type: str, horizon: int) -> JsonDict:
    results = _dict(report.get("results"))
    node = _dict(results.get(f"{trader_type}__{horizon}"))
    candidate = _dict(node.get("candidate"))
    metrics = _dict(candidate.get("metrics"))
    raw_metrics = _dict(candidate.get("raw_metrics_before_effective_25d_gate"))
    # The formal evaluator deliberately masks 25d profitability when the
    # recorded plans do not prove complete RL-serving decisions. Opportunity
    # boundary plans are synthetic fixed-hold research plans, so that gate is
    # not their evaluation criterion. Reuse the evaluator's preserved metrics
    # instead of reimplementing backtest math here.
    metrics_source = metrics
    if raw_metrics and (
        not metrics_source
        or (
            metrics_source.get("success") is False
            and str(metrics_source.get("reason") or "") == "insufficient_effective_25d_evidence"
        )
    ):
        metrics_source = raw_metrics
    metrics_source_name = (
        "candidate.raw_metrics_before_effective_25d_gate"
        if metrics_source is raw_metrics and raw_metrics
        else "candidate.metrics"
        if metrics
        else "missing"
    )
    execution = _dict(candidate.get("execution_diagnostics"))
    trade_count = metrics_source.get("trade_count")
    if trade_count is None:
        trade_count = execution.get("trade_count")
    return {
        "status": str(metrics_source.get("status") or candidate.get("status") or node.get("status") or ""),
        "success": metrics_source.get("success"),
        "reason": metrics_source.get("reason"),
        "total_return": metrics_source.get("total_return"),
        "max_drawdown": metrics_source.get("max_drawdown"),
        "sharpe_ratio": metrics_source.get("sharpe_ratio"),
        "trade_count": trade_count,
        "execution_diagnostics": execution,
        "metrics_source": metrics_source_name,
        "effective_25d_evidence": _dict(candidate.get("metrics")).get("effective_25d_evidence"),
    }


def _evaluation_failure(metrics: Mapping[str, object]) -> str:
    """Return the evaluator failure reason instead of treating empty metrics as evidence."""
    execution = _dict(metrics.get("execution_diagnostics"))
    if metrics.get("success") is False:
        return str(metrics.get("reason") or "offline_evaluation_failed")
    if execution.get("success") is False:
        return str(execution.get("reason") or "offline_evaluation_failed")
    if metrics.get("metrics_source") == "missing":
        return "offline_evaluation_metrics_missing"
    return ""


def generate_candidate_opportunity_boundary_report(
    *,
    plan_root: Path,
    runtime_root: Path,
    unified_root: Path,
    output_root: Path,
    trader_type: str,
    signal_window_start: str,
    signal_window_end: str,
    holding_days: int,
    initial_capital: float = 200000.0,
    min_signal_days: int = 20,
    candidate_snapshot_root: Path | None = None,
) -> JsonDict:
    """Build one research-only, fixed-holding oracle bound against formal signals.

    The oracle may use future returns only to rank stocks already present in each
    day's actual candidate pool. It never changes a formal plan and must not be
    read as a deployable strategy or a promotion decision.
    """
    trader = str(trader_type).strip().lower()
    start = str(signal_window_start).strip()
    end = str(signal_window_end).strip()
    if not trader or not start or not end or start > end:
        raise ValueError("invalid_opportunity_boundary_window")
    if int(holding_days) <= 0:
        raise ValueError("holding_days_must_be_positive")

    raw_daily_dir = Path(unified_root) / "raw" / "stock" / "stock_daily" / "daily"
    candidate_dir = Path(runtime_root) / "candidate_history"
    frozen_snapshot_root = Path(candidate_snapshot_root) if candidate_snapshot_root is not None else None
    trading_days = _trading_days(raw_daily_dir)
    day_to_index = {day: index for index, day in enumerate(trading_days)}
    signal_days = [day for day in trading_days if start <= f"{day[:4]}-{day[4:6]}-{day[6:]}" <= end]
    if not signal_days:
        raise ValueError("signal_window_has_no_trading_days")

    price_cache: dict[str, dict[str, float]] = {}

    def prices(ymd: str) -> dict[str, float]:
        if ymd not in price_cache:
            price_cache[ymd] = _load_open_prices(raw_daily_dir / f"{ymd}_stock_daily.csv")
        return price_cache[ymd]

    eligible: list[
        tuple[
            str,
            JsonDict,
            _Limits,
            float,
            list[tuple[str, float]],
            dict[str, float],
        ]
    ] = []
    missing_candidate_days: list[str] = []
    missing_plan_days: list[str] = []
    no_maturity_days: list[str] = []
    missing_seat_scale_days: list[str] = []
    missing_reachable_candidate_days: list[str] = []
    for ymd in signal_days:
        day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
        candidate_path = _candidate_source_path(
            candidate_history_dir=candidate_dir,
            candidate_snapshot_root=frozen_snapshot_root,
            day=day,
        )
        base = _base_plan_or_empty(Path(plan_root), day, trader)
        if not candidate_path.exists():
            missing_candidate_days.append(day)
            continue
        if not base:
            missing_plan_days.append(day)
            continue
        limits = _resolve_limits(base, trader)
        if not limits.position_limit_alignment_ok:
            missing_seat_scale_days.append(day)
            continue
        index = day_to_index[ymd]
        entry_index = index + 1
        exit_index = index + 1 + int(holding_days)
        if exit_index >= len(trading_days):
            no_maturity_days.append(day)
            continue
        entry_prices = prices(trading_days[entry_index])
        exit_prices = prices(trading_days[exit_index])
        if not entry_prices or not exit_prices:
            no_maturity_days.append(day)
            continue
        reachable_symbols = _reachable_rl_serving_symbols(base)
        if not reachable_symbols:
            missing_reachable_candidate_days.append(day)
            continue
        net_returns: list[tuple[str, float]] = []
        for symbol in reachable_symbols:
            entry = _float(entry_prices.get(symbol), default=0.0)
            exit_price = _float(exit_prices.get(symbol), default=0.0)
            if entry <= 0.0 or exit_price <= 0.0:
                continue
            # The final account result is still produced by the formal evaluator;
            # this cost is used only for same-day hindsight ranking.
            net_returns.append(
                (symbol, float(exit_price / entry - 1.0 - _round_trip_cost_rate(base)))
            )
        eligible.append(
            (
                day,
                base,
                limits,
                _round_trip_cost_rate(base),
                net_returns,
                {symbol: entry_prices[symbol] for symbol, _value in net_returns},
            )
        )

    signal_days_eligible = len(eligible)
    if missing_seat_scale_days:
        status = "insufficient_position_limit_alignment"
    elif missing_reachable_candidate_days:
        status = "insufficient_reachable_candidate_alignment"
    elif signal_days_eligible < int(min_signal_days):
        status = "insufficient_mature_signal_days"
    else:
        status = "ready"
    run_key = f"{trader}_{start.replace('-', '')}_{end.replace('-', '')}_h{int(holding_days)}"
    research_root = Path(output_root) / run_key
    oracle_plan_root = research_root / "oracle_plans"
    formal_selected_fixed_root = research_root / "formal_selected_fixed_hold"
    report: JsonDict = {
        "schema_version": "candidate_opportunity_boundary_v2_6",
        "generated_at": _utc_now_iso(),
        "read_only": True,
        "research_only": True,
        "status": status,
        "config": OpportunityBoundaryConfig(
            trader_type=trader,
            signal_window_start=start,
            signal_window_end=end,
            holding_days=int(holding_days),
            initial_capital=float(initial_capital),
            min_signal_days=int(min_signal_days),
        ),
        "inputs": {
            "candidate_source_kind": "frozen_formal_plan_rl_serving_projection",
            "candidate_source_dir": (
                frozen_snapshot_root.as_posix() if frozen_snapshot_root is not None else candidate_dir.as_posix()
            ),
            "candidate_snapshot_identity_semantics": (
                "frozen_selector_snapshot_present"
                if frozen_snapshot_root is not None
                else "candidate_history_present"
            ),
            "candidate_symbol_semantics": "diagnostics.trader.rl_serving_summary.active_symbols",
            "candidate_scope": "rl_serving_observation_slots_with_executable_one_lot_sizing",
            "plan_root": Path(plan_root).as_posix(),
            "raw_daily_dir": raw_daily_dir.as_posix(),
            "selection_rule": "hindsight_top_return_within_same_day_actual_candidates",
            "execution_rule": "formal_offline_evaluator_t_plus_1_open_cost_model",
            "position_limit_semantics": (
                "per_trader_limits_scaled_by_frozen_plan_signal_or_seat_snapshot_account_share;"
                "new_symbol_target_covers_one_a_share_lot_without_exceeding_single_or_gross_limits"
            ),
            "must_not_read_as": "可交易策略、正式交易计划、正式模型晋级或资金调整依据",
        },
        "coverage": {
            "signal_days_total": len(signal_days),
            "signal_days_eligible": signal_days_eligible,
            "missing_candidate_days": missing_candidate_days,
            "missing_plan_days": missing_plan_days,
            "not_mature_days": no_maturity_days,
            "missing_seat_scale_days": missing_seat_scale_days,
            "missing_reachable_candidate_days": missing_reachable_candidate_days,
        },
    }
    if status != "ready":
        return report

    last_signal_day = eligible[-1][0]
    last_signal_index = day_to_index[last_signal_day.replace("-", "")]
    final_plan_index = last_signal_index + int(holding_days)
    run_days = trading_days[day_to_index[start.replace("-", "")] : final_plan_index + 1]
    base_by_day = {
        day: base
        for day, base, _limits, _cost, _returns, _entry_prices in eligible
    }
    oracle_by_day = {
        day: (limits, returns, entry_prices)
        for day, _base, limits, _cost, returns, entry_prices in eligible
    }
    formal_selected_by_day = {
        day: (limits, _positive_signal_symbols(base), entry_prices)
        for day, base, limits, _cost, _returns, entry_prices in eligible
    }
    seat_scales = [
        limits.seat_account_scale
        for _day, _base, limits, _cost, _returns, _entry_prices in eligible
    ]
    seat_scale_sources = sorted(
        {
            limits.seat_account_scale_source
            for _day, _base, limits, _cost, _returns, _entry_prices in eligible
        }
    )
    active: list[tuple[int, str, float]] = []
    formal_selected_active: list[tuple[int, str, float]] = []
    selected_rows: JsonRows = []
    for index, ymd in enumerate(run_days, start=day_to_index[start.replace("-", "")]):
        day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
        base = base_by_day.get(day) or _base_plan_or_empty(Path(plan_root), day, trader)
        if day in oracle_by_day:
            limits, returns, entry_prices = oracle_by_day[day]
            oracle_entries = [symbol for symbol, net_return in sorted(returns, key=lambda row: row[1], reverse=True) if net_return > 0.0]
            active, oracle_signals, accepted_oracle_symbols = _advance_fixed_hold_signals(
                active=active,
                entries=oracle_entries,
                limits=limits,
                current_index=index,
                holding_days=int(holding_days),
                entry_prices=entry_prices,
                initial_capital=float(initial_capital),
            )
            for symbol in accepted_oracle_symbols:
                net_return = next((value for candidate, value in returns if candidate == symbol), 0.0)
                selected_rows.append(
                    {"signal_day": day, "symbol": symbol, "net_return_at_horizon": net_return}
                )
        else:
            active, oracle_signals, _ = _advance_fixed_hold_signals(
                active=active,
                entries=[],
                limits=_resolve_limits(base, trader),
                current_index=index,
                holding_days=int(holding_days),
            )
        formal_limits, formal_entries, formal_entry_prices = formal_selected_by_day.get(
            day,
            (_resolve_limits(base, trader), [], {}),
        )
        formal_selected_active, formal_selected_signals, _ = _advance_fixed_hold_signals(
            active=formal_selected_active,
            entries=formal_entries,
            limits=formal_limits,
            current_index=index,
            holding_days=int(holding_days),
            entry_prices=formal_entry_prices,
            initial_capital=float(initial_capital),
        )
        oracle_payload = _blank_plan(day=day, trader_type=trader, signals=oracle_signals, base=base)
        formal_selected_payload = _blank_plan(
            day=day,
            trader_type=trader,
            signals=formal_selected_signals,
            base=base,
        )
        _write_json(_plan_path(oracle_plan_root, day, trader), oracle_payload)
        _write_json(_plan_path(formal_selected_fixed_root, day, trader), formal_selected_payload)

    horizon = len(run_days)
    oracle_eval = generate_trading_plan_offline_evaluation_report(
        plan_root=oracle_plan_root.as_posix(),
        window_end=f"{run_days[-1][:4]}-{run_days[-1][4:6]}-{run_days[-1][6:]}",
        trader_types=[trader],
        horizons=[horizon],
        initial_capital=float(initial_capital),
        write=False,
        write_last=False,
        write_history=False,
        cleanup_history=False,
        alignment_mode="research-opportunity-boundary",
    )
    formal_selected_fixed_eval = generate_trading_plan_offline_evaluation_report(
        plan_root=formal_selected_fixed_root.as_posix(),
        window_end=f"{run_days[-1][:4]}-{run_days[-1][4:6]}-{run_days[-1][6:]}",
        trader_types=[trader],
        horizons=[horizon],
        initial_capital=float(initial_capital),
        write=False,
        write_last=False,
        write_history=False,
        cleanup_history=False,
        alignment_mode="research-opportunity-boundary",
    )
    oracle_metrics = _metrics(oracle_eval, trader, horizon)
    formal_selected_fixed_metrics = _metrics(formal_selected_fixed_eval, trader, horizon)
    oracle_failure = _evaluation_failure(oracle_metrics)
    formal_selected_fixed_failure = _evaluation_failure(formal_selected_fixed_metrics)
    oracle_return = _float(oracle_metrics.get("total_return"), default=0.0)
    formal_selected_fixed_return = _float(formal_selected_fixed_metrics.get("total_return"), default=0.0)
    formal_selected_execution = _dict(formal_selected_fixed_metrics.get("execution_diagnostics"))
    formal_selected_cash_utilization = _dict(formal_selected_execution.get("cash_utilization"))
    formal_selected_avg_invested = _float(formal_selected_cash_utilization.get("avg_invested_ratio"), default=0.0)
    formal_selected_trade_count = int(_float(formal_selected_fixed_metrics.get("trade_count"), default=0.0))
    capture_status = "ready"
    capture_confidence = "normal"
    if oracle_failure or formal_selected_fixed_failure:
        capture_status = "evaluation_failed"
    elif formal_selected_trade_count <= 0:
        capture_status = "insufficient_selected_fixed_hold_deployment"
    elif oracle_return <= 0.0:
        capture_status = "nonpositive_oracle_bound"
    elif formal_selected_avg_invested < 0.05:
        # A real but lightly deployed fixed-hold control remains useful as weak evidence.
        capture_confidence = "low_deployment"
    if oracle_failure or formal_selected_fixed_failure:
        report["status"] = "evaluation_failed"
    report["result"] = {
        "oracle": oracle_metrics,
        "formal_selected_fixed_hold": formal_selected_fixed_metrics,
        "capture_status": capture_status,
        "capture_confidence": capture_confidence,
        "capture_rate": (
            formal_selected_fixed_return / oracle_return
            if capture_status == "ready" and oracle_return > 0.0
            else None
        ),
        "capture_rate_semantics": "actual_formal_selected_symbols_fixed_hold_div_oracle",
        "fixed_hold_deployment": {
            "avg_invested_ratio": formal_selected_avg_invested,
            "trade_count": formal_selected_trade_count,
        },
        "downstream_dynamic_attribution": {
            "status": "not_evaluated_by_opportunity_boundary",
            "reason": (
                "正式动态链路必须从同源 fair25d 的连续账户和订单级结果读取；"
                "本地意图影子观察请使用 run_fair25d_local_intent_shadow_attribution.py。"
            ),
        },
        "position_limit_alignment": {
            "status": "ok",
            "seat_account_scale_min": min(seat_scales),
            "seat_account_scale_max": max(seat_scales),
            "seat_account_scale_sources": seat_scale_sources,
            "semantics": (
                "fixed_hold_oracle_and_formal_selected_use_same_per_seat_account_limits;"
                "new_positions_require_executable_one_lot_target"
            ),
        },
        "evaluation_failures": {
            "oracle": oracle_failure or None,
            "formal_selected_fixed_hold": formal_selected_fixed_failure or None,
        },
        "selected_row_count": len(selected_rows),
        "selected_rows_sample": selected_rows[:30],
        "evaluation_window_start": f"{run_days[0][:4]}-{run_days[0][4:6]}-{run_days[0][6:]}",
        "evaluation_window_end": f"{run_days[-1][:4]}-{run_days[-1][4:6]}-{run_days[-1][6:]}",
        "oracle_plan_root": oracle_plan_root.as_posix(),
        "formal_selected_fixed_hold_root": formal_selected_fixed_root.as_posix(),
    }
    _write_json(research_root / "summary.json", report)
    return report


def generate_current_fair25d_opportunity_boundary_bundle(
    *,
    offline_eval_report_path: Path,
    runtime_root: Path = Path("runtime_data"),
    unified_root: Path = Path("trad_data/unified"),
    holding_days: int = _CURRENT_FAIR25D_OPPORTUNITY_HOLDING_DAYS,
) -> JsonDict:
    """Derive four-seat H5 opportunity facts from one validated fair25d report.

    The bundle is colocated with the fingerprinted replay evidence. It is a
    read-only UI/training diagnostic and never becomes a second fair25d resolver.
    """
    report_path = Path(offline_eval_report_path)
    fair25d = _read_json(report_path)
    inputs = _dict(fair25d.get("inputs"))
    config = _dict(fair25d.get("config"))
    results = _dict(fair25d.get("results"))
    if str(inputs.get("alignment_mode") or "") != "formal-current":
        raise ValueError("fair25d_formal_current_alignment_required")
    if int(_float(config.get("initial_capital"), default=0.0)) != 200000:
        raise ValueError("fair25d_200k_initial_capital_required")
    horizons = {int(_float(value, default=0.0)) for value in _rows(config.get("horizons"))}
    if 25 not in horizons:
        raise ValueError("fair25d_horizon_required")

    plan_root = Path(str(inputs.get("plan_root") or ""))
    if not plan_root.exists():
        raise ValueError("fair25d_plan_root_missing")
    request_fingerprint = plan_root.name
    if not request_fingerprint:
        raise ValueError("fair25d_request_fingerprint_missing")

    window_pairs: set[tuple[str, str]] = set()
    snapshot_roots: set[Path] = set()
    trader_evidence = _dict(inputs.get("trader_evidence_window_end"))
    for trader in _CURRENT_FAIR25D_TRADERS:
        result = _dict(results.get(f"{trader}__25"))
        window_pairs.add(
            (
                str(result.get("window_start") or ""),
                str(result.get("window_end") or ""),
            )
        )
        evidence = _dict(trader_evidence.get(trader))
        snapshot_path = Path(str(evidence.get("stock_selection_snapshot_path") or ""))
        if snapshot_path.name:
            snapshot_roots.add(snapshot_path.parent)
    if len(window_pairs) != 1:
        raise ValueError("fair25d_trader_windows_not_aligned")
    window_start, window_end = next(iter(window_pairs))
    if not window_start or not window_end:
        raise ValueError("fair25d_window_missing")
    if len(snapshot_roots) != 1:
        raise ValueError("fair25d_selector_snapshot_root_not_unique")
    selector_snapshot_root = next(iter(snapshot_roots))
    if not selector_snapshot_root.exists():
        raise ValueError("fair25d_selector_snapshot_root_missing")

    bundle_path = current_fair25d_opportunity_boundary_bundle_path(
        report_path,
        holding_days=int(holding_days),
    )
    artifact_root = bundle_path.parent / bundle_path.stem
    by_trader: JsonDict = {}
    all_ready = True
    for trader in _CURRENT_FAIR25D_TRADERS:
        boundary = generate_candidate_opportunity_boundary_report(
            plan_root=plan_root,
            runtime_root=Path(runtime_root),
            unified_root=Path(unified_root),
            output_root=artifact_root,
            trader_type=trader,
            signal_window_start=window_start,
            signal_window_end=window_end,
            holding_days=int(holding_days),
            initial_capital=200000.0,
            min_signal_days=max(1, 25 - int(holding_days)),
            candidate_snapshot_root=selector_snapshot_root,
        )
        result = _dict(boundary.get("result"))
        oracle = _dict(result.get("oracle"))
        fixed_hold = _dict(result.get("formal_selected_fixed_hold"))
        coverage = _dict(boundary.get("coverage"))
        status = str(boundary.get("status") or "missing")
        if status != "ready":
            all_ready = False
        by_trader[trader] = {
            "status": status,
            "holding_days": int(holding_days),
            "mature_signal_days": int(
                _float(coverage.get("signal_days_eligible"), default=0.0)
            ),
            "signal_days_total": int(
                _float(coverage.get("signal_days_total"), default=0.0)
            ),
            "opportunity_boundary_total_return": oracle.get("total_return"),
            "opportunity_boundary_max_drawdown": oracle.get("max_drawdown"),
            "formal_selected_fixed_hold_total_return": fixed_hold.get("total_return"),
            "formal_selected_fixed_hold_max_drawdown": fixed_hold.get("max_drawdown"),
            "formal_selected_fixed_hold_capture_rate": result.get("capture_rate"),
            "summary_path": (
                artifact_root
                / f"{trader}_{window_start.replace('-', '')}_{window_end.replace('-', '')}_h{int(holding_days)}"
                / "summary.json"
            ).as_posix(),
        }

    bundle: JsonDict = {
        "schema_version": "current_fair25d_opportunity_boundary_bundle_v1",
        "generated_at": _utc_now_iso(),
        "read_only": True,
        "research_only": True,
        "status": "ready" if all_ready else "partial",
        "source": {
            "offline_eval_report_path": report_path.as_posix(),
            "request_fingerprint": request_fingerprint,
            "plan_root": plan_root.as_posix(),
            "selector_snapshot_root": selector_snapshot_root.as_posix(),
            "alignment_mode": "formal-current",
            "initial_capital": 200000.0,
            "evaluation_seat_allocation_mode": "equal_seat",
        },
        "window": {
            "window_start": window_start,
            "window_end": window_end,
            "fair25d_horizon": 25,
            "opportunity_holding_days": int(holding_days),
        },
        "semantics": {
            "name": "候选机会边界（事后）",
            "description": (
                "仅在每日真实 RL 可见候选槽位内使用未来 H5 费后收益排序，"
                "用于判断候选池是否存在可捕获机会；不可视为可交易策略或晋级证据。"
            ),
            "formal_selected_fixed_hold_role": (
                "用同一固定 H5 和仓位约束衡量实际正式入选股票是否捕获候选机会，"
                "不替代动态 formal fair25d。"
            ),
        },
        "by_trader": by_trader,
    }
    _write_json(bundle_path, bundle)
    bundle["artifact_path"] = bundle_path.as_posix()
    return bundle


__all__ = [
    "current_fair25d_opportunity_boundary_bundle_path",
    "generate_candidate_opportunity_boundary_report",
    "generate_current_fair25d_opportunity_boundary_bundle",
]
