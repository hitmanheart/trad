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
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from share.contracts.trading_signal_contracts import get_buy_quantity_rule
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_trading_plan_offline_evaluation_report,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_CANDIDATE_FILE_SUFFIX = "_candidate_symbols_by_trader.json"
_FROZEN_SELECTOR_SNAPSHOT_SUFFIX = "_stock_selection_by_trader.json"
_CURRENT_FAIR25D_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_CURRENT_FAIR25D_OPPORTUNITY_SEAT_INITIAL_CAPITAL = 50000.0


class OpportunityBoundaryConfig(TypedDict):
    trader_type: str
    signal_window_start: str
    signal_window_end: str
    data_cutoff_date: str
    holding_days: int
    initial_capital: float
    min_signal_days: int


@dataclass(frozen=True)
class _Limits:
    max_orders: int
    max_position: float
    target_gross_exposure: float


@dataclass(frozen=True)
class _OpportunityDay:
    day: str
    base_plan: JsonDict
    limits: _Limits
    selector_net_returns: list[tuple[str, float]]
    rl_reachable_net_returns: list[tuple[str, float]]
    entry_prices: dict[str, float]


@dataclass(frozen=True)
class _SelectorHorizonContract:
    label_version: str
    holding_days: int
    snapshot_count: int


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
) -> Path:
    """Keep the derived boundary beside its immutable fair25d evidence root."""
    report_path = Path(offline_eval_report_path)
    return report_path.parent.parent / "candidate_opportunity_boundary_reports" / f"{report_path.stem}__trader_label_horizon.json"


def _resolve_signal_window_from_execution_window(
    *,
    available_days: object,
    execution_window_start: str,
    execution_window_end: str,
    horizon: int,
) -> tuple[str, str]:
    """Map T+1 execution days back to the plan days that produced them."""
    plan_calendar_days = [str(value).strip() for value in _rows(available_days) if str(value).strip()]
    if plan_calendar_days != sorted(set(plan_calendar_days)):
        raise ValueError("fair25d_available_days_not_strictly_ordered_unique")
    try:
        execution_start_index = plan_calendar_days.index(execution_window_start)
        execution_end_index = plan_calendar_days.index(execution_window_end)
    except ValueError as exc:
        raise ValueError("fair25d_execution_window_not_in_available_days") from exc
    if execution_start_index <= 0 or execution_end_index < execution_start_index:
        raise ValueError("fair25d_execution_window_has_no_plan_preroll")
    execution_days = plan_calendar_days[execution_start_index : execution_end_index + 1]
    signal_days = plan_calendar_days[execution_start_index - 1 : execution_end_index]
    if len(execution_days) != int(horizon) or len(signal_days) != int(horizon):
        raise ValueError(
            "fair25d_plan_execution_window_length_invalid:"
            f"execution={len(execution_days)}:signal={len(signal_days)}:horizon={int(horizon)}"
        )
    return signal_days[0], signal_days[-1]


def _selector_horizon_contracts(
    *,
    snapshot_root: Path,
    window_start: str,
    window_end: str,
) -> dict[str, _SelectorHorizonContract]:
    versions_by_trader: dict[str, set[str]] = {trader: set() for trader in _CURRENT_FAIR25D_TRADERS}
    snapshot_count = 0
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        day = path.name[:10]
        if not (window_start <= day <= window_end):
            continue
        snapshot_count += 1
        payload = _read_json(path)
        by_trader = _dict(payload.get("stock_selection_by_trader"))
        for trader in _CURRENT_FAIR25D_TRADERS:
            row = _dict(by_trader.get(trader))
            diagnostics = _dict(row.get("diagnostics"))
            label_version = str(diagnostics.get("label_version") or "").strip()
            if not label_version:
                raise ValueError(f"selector_label_version_missing:{day}:{trader}")
            versions_by_trader[trader].add(label_version)
    if snapshot_count != 25:
        raise ValueError(f"fair25d_selector_snapshot_count_invalid:{snapshot_count}")

    contracts: dict[str, _SelectorHorizonContract] = {}
    for trader, versions in versions_by_trader.items():
        if len(versions) != 1:
            raise ValueError(f"selector_label_version_not_unique:{trader}")
        label_version = next(iter(versions))
        match = re.search(r"_h([1-9][0-9]*)(?:_|$)", label_version)
        if match is None:
            raise ValueError(f"selector_label_horizon_unparseable:{trader}:{label_version}")
        contracts[trader] = _SelectorHorizonContract(
            label_version=label_version,
            holding_days=int(match.group(1)),
            snapshot_count=snapshot_count,
        )
    return contracts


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


def _load_adj_factors(path: Path) -> dict[str, float]:
    import pandas as pd

    try:
        frame = pd.read_csv(path, usecols=["symbol", "adj_factor"])
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    factors: dict[str, float] = {}
    for row in frame.itertuples(index=False):
        symbol = str(getattr(row, "symbol", "") or "").strip()
        factor = _float(getattr(row, "adj_factor", None), default=0.0)
        if symbol and factor > 0.0:
            factors[symbol] = factor
    return factors


def _resolve_limits(plan_payload: Mapping[str, object]) -> _Limits:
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
    return _Limits(
        max_orders=max(1, max_orders),
        max_position=max(0.0, min(1.0, max_position)),
        target_gross_exposure=max(0.0, min(1.0, target_gross)),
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


def _selector_candidate_symbols(path: Path, trader_type: str) -> list[str]:
    """Read the trader's actual ranked selector output from the frozen daily snapshot."""
    payload = _read_json(path)
    by_trader = _dict(payload.get("stock_selection_by_trader"))
    trader_row = _dict(by_trader.get(trader_type))
    raw_symbols = _rows(trader_row.get("selected_symbols"))
    if not raw_symbols:
        legacy_by_trader = _dict(payload.get("candidate_scores_by_trader"))
        raw_symbols = _rows(legacy_by_trader.get(trader_type))
    symbols: list[str] = []
    seen: set[str] = set()
    for value in raw_symbols:
        symbol = str(_dict(value).get("symbol") if isinstance(value, Mapping) else value or "").strip()
        if symbol and symbol not in seen:
            symbols.append(symbol)
            seen.add(symbol)
    return symbols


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


def _rl_positive_target_symbols(plan_payload: Mapping[str, object]) -> list[str]:
    """Return RL-serving positive targets ordered by their strongest target position."""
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


def _hindsight_net_returns(
    *,
    symbols: list[str],
    entry_prices: Mapping[str, float],
    exit_prices: Mapping[str, float],
    entry_adj_factors: Mapping[str, float],
    exit_adj_factors: Mapping[str, float],
    round_trip_cost_rate: float,
) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for symbol in symbols:
        entry = _float(entry_prices.get(symbol), default=0.0)
        exit_price = _float(exit_prices.get(symbol), default=0.0)
        entry_factor = _float(entry_adj_factors.get(symbol), default=0.0)
        exit_factor = _float(exit_adj_factors.get(symbol), default=0.0)
        if entry <= 0.0 or exit_price <= 0.0 or entry_factor <= 0.0 or exit_factor <= 0.0:
            continue
        out.append(
            (
                symbol,
                float((exit_price * exit_factor) / (entry * entry_factor) - 1.0 - float(round_trip_cost_rate)),
            )
        )
    return out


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
            # Use the same minimum submission as the offline execution consumer.
            # An unreachable minimum must not consume exposure or an order slot.
            minimum_shares = get_buy_quantity_rule(symbol).minimum
            entry_weight = max(entry_weight, (price * minimum_shares / initial_capital) + 1e-12)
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
    signals = [{"symbol": symbol, "target_position": float(min(weight, 1.0))} for symbol, weight in sorted(aggregate.items()) if weight > 0.0]
    return retained, signals, accepted


def _advance_oracle_for_day(
    *,
    day: str,
    current_index: int,
    active: list[tuple[int, str, float]],
    rows_by_day: Mapping[
        str,
        tuple[_Limits, list[tuple[str, float]], dict[str, float]],
    ],
    fallback_limits: _Limits,
    holding_days: int,
    initial_capital: float,
    selected_rows: JsonRows,
) -> tuple[list[tuple[int, str, float]], JsonRows]:
    if day not in rows_by_day:
        next_active, signals, _accepted = _advance_fixed_hold_signals(
            active=active,
            entries=[],
            limits=fallback_limits,
            current_index=current_index,
            holding_days=int(holding_days),
        )
        return next_active, signals
    limits, returns, entry_prices = rows_by_day[day]
    entries = [
        symbol
        for symbol, net_return in sorted(
            returns,
            key=lambda row: row[1],
            reverse=True,
        )
        if net_return > 0.0
    ]
    next_active, signals, accepted_symbols = _advance_fixed_hold_signals(
        active=active,
        entries=entries,
        limits=limits,
        current_index=current_index,
        holding_days=int(holding_days),
        entry_prices=entry_prices,
        initial_capital=float(initial_capital),
    )
    for symbol in accepted_symbols:
        net_return = next(
            (value for candidate, value in returns if candidate == symbol),
            0.0,
        )
        selected_rows.append(
            {
                "signal_day": day,
                "symbol": symbol,
                "net_return_at_horizon": net_return,
            }
        )
    return next_active, signals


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
    if raw_metrics and (not metrics_source or (metrics_source.get("success") is False and str(metrics_source.get("reason") or "") == "insufficient_effective_25d_evidence")):
        metrics_source = raw_metrics
    metrics_source_name = "candidate.raw_metrics_before_effective_25d_gate" if metrics_source is raw_metrics and raw_metrics else "candidate.metrics" if metrics else "missing"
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


def _average_invested_ratio(metrics: Mapping[str, object]) -> object:
    execution = _dict(metrics.get("execution_diagnostics"))
    cash_utilization = _dict(execution.get("cash_utilization"))
    return cash_utilization.get("avg_invested_ratio")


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
    data_cutoff_date: str,
    holding_days: int,
    initial_capital: float = _CURRENT_FAIR25D_OPPORTUNITY_SEAT_INITIAL_CAPITAL,
    min_signal_days: int = 20,
    candidate_snapshot_root: Path | None = None,
) -> JsonDict:
    """Build one research-only, seat-normalized fixed-holding opportunity bound.

    The oracle may use future returns only to rank stocks already present in each
    day's actual candidate pool. It never changes a formal plan and must not be
    read as a deployable strategy or a promotion decision.
    """
    trader = str(trader_type).strip().lower()
    start = str(signal_window_start).strip()
    end = str(signal_window_end).strip()
    cutoff = str(data_cutoff_date).strip()
    if not trader or not start or not end or start > end:
        raise ValueError("invalid_opportunity_boundary_window")
    try:
        normalized_cutoff = datetime.strptime(cutoff, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise ValueError("invalid_opportunity_boundary_data_cutoff_date") from exc
    if cutoff != normalized_cutoff or cutoff < end:
        raise ValueError("invalid_opportunity_boundary_data_cutoff_date")
    if int(holding_days) <= 0:
        raise ValueError("holding_days_must_be_positive")

    raw_daily_dir = Path(unified_root) / "raw" / "stock" / "stock_daily" / "daily"
    adj_factor_dir = Path(unified_root) / "raw" / "stock" / "adj_factor" / "daily"
    candidate_dir = Path(runtime_root) / "candidate_history"
    frozen_snapshot_root = Path(candidate_snapshot_root) if candidate_snapshot_root is not None else None
    cutoff_yyyymmdd = cutoff.replace("-", "")
    trading_days = [day for day in _trading_days(raw_daily_dir) if day <= cutoff_yyyymmdd]
    day_to_index = {day: index for index, day in enumerate(trading_days)}
    signal_days = [day for day in trading_days if start <= f"{day[:4]}-{day[4:6]}-{day[6:]}" <= end]
    if not signal_days:
        raise ValueError("signal_window_has_no_trading_days")

    price_cache: dict[str, dict[str, float]] = {}
    factor_cache: dict[str, dict[str, float]] = {}

    def prices(ymd: str) -> dict[str, float]:
        if ymd not in price_cache:
            price_cache[ymd] = _load_open_prices(raw_daily_dir / f"{ymd}_stock_daily.csv")
        return price_cache[ymd]

    def factors(ymd: str) -> dict[str, float]:
        if ymd not in factor_cache:
            factor_cache[ymd] = _load_adj_factors(adj_factor_dir / f"{ymd}_adj_factor.csv")
        return factor_cache[ymd]

    eligible: list[_OpportunityDay] = []
    missing_candidate_days: list[str] = []
    missing_plan_days: list[str] = []
    no_maturity_days: list[str] = []
    missing_adjustment_days: list[str] = []
    missing_adjustment_symbols_by_day: JsonDict = {}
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
        limits = _resolve_limits(base)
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
        entry_factors = factors(trading_days[entry_index])
        exit_factors = factors(trading_days[exit_index])
        if not entry_factors or not exit_factors:
            missing_adjustment_days.append(day)
            continue
        selector_symbols = _selector_candidate_symbols(candidate_path, trader)
        if not selector_symbols:
            missing_candidate_days.append(day)
            continue
        reachable_symbols = _reachable_rl_serving_symbols(base)
        if not reachable_symbols:
            missing_reachable_candidate_days.append(day)
            continue

        relevant_symbols = set(selector_symbols) | set(reachable_symbols) | set(_rl_positive_target_symbols(base))
        missing_factor_symbols = sorted(symbol for symbol in relevant_symbols if _float(entry_factors.get(symbol), default=0.0) <= 0.0 or _float(exit_factors.get(symbol), default=0.0) <= 0.0)
        if missing_factor_symbols:
            missing_adjustment_days.append(day)
            missing_adjustment_symbols_by_day[day] = missing_factor_symbols[:20]
            continue
        round_trip_cost_rate = _round_trip_cost_rate(base)
        eligible.append(
            _OpportunityDay(
                day=day,
                base_plan=base,
                limits=limits,
                selector_net_returns=_hindsight_net_returns(
                    symbols=selector_symbols,
                    entry_prices=entry_prices,
                    exit_prices=exit_prices,
                    entry_adj_factors=entry_factors,
                    exit_adj_factors=exit_factors,
                    round_trip_cost_rate=round_trip_cost_rate,
                ),
                rl_reachable_net_returns=_hindsight_net_returns(
                    symbols=reachable_symbols,
                    entry_prices=entry_prices,
                    exit_prices=exit_prices,
                    entry_adj_factors=entry_factors,
                    exit_adj_factors=exit_factors,
                    round_trip_cost_rate=round_trip_cost_rate,
                ),
                entry_prices={symbol: float(entry_prices[symbol]) for symbol in relevant_symbols if _float(entry_prices.get(symbol), default=0.0) > 0.0},
            )
        )

    signal_days_eligible = len(eligible)
    if missing_adjustment_days:
        status = "insufficient_adjustment_alignment"
    elif missing_reachable_candidate_days:
        status = "insufficient_reachable_candidate_alignment"
    elif signal_days_eligible < int(min_signal_days):
        status = "insufficient_mature_signal_days"
    else:
        status = "ready"
    run_key = f"{trader}_{start.replace('-', '')}_{end.replace('-', '')}_h{int(holding_days)}"
    research_root = Path(output_root) / run_key
    selector_oracle_plan_root = research_root / "selector_oracle_plans"
    rl_reachable_oracle_plan_root = research_root / "rl_reachable_oracle_plans"
    rl_selected_fixed_root = research_root / "rl_selected_fixed_hold"
    report: JsonDict = {
        "schema_version": "candidate_opportunity_boundary_v3_1",
        "generated_at": _utc_now_iso(),
        "read_only": True,
        "research_only": True,
        "status": status,
        "config": OpportunityBoundaryConfig(
            trader_type=trader,
            signal_window_start=start,
            signal_window_end=end,
            data_cutoff_date=cutoff,
            holding_days=int(holding_days),
            initial_capital=float(initial_capital),
            min_signal_days=int(min_signal_days),
        ),
        "inputs": {
            "candidate_source_kind": "frozen_selector_and_formal_rl_serving_projection",
            "candidate_source_dir": (frozen_snapshot_root.as_posix() if frozen_snapshot_root is not None else candidate_dir.as_posix()),
            "candidate_snapshot_identity_semantics": ("frozen_selector_snapshot_present" if frozen_snapshot_root is not None else "candidate_history_present"),
            "selector_candidate_symbol_semantics": ("stock_selection_by_trader.<trader>.selected_symbols"),
            "rl_reachable_symbol_semantics": ("diagnostics.trader.rl_serving_summary.active_symbols"),
            "candidate_scope": ("selector_ranked_output_and_rl_serving_observation_slots;both_use_identical_executable_one_lot_sizing"),
            "plan_root": Path(plan_root).as_posix(),
            "raw_daily_dir": raw_daily_dir.as_posix(),
            "adj_factor_dir": adj_factor_dir.as_posix(),
            "selection_rule": "hindsight_top_return_within_same_day_actual_candidates",
            "execution_rule": ("formal_offline_evaluator_t_plus_1_open_cost_model;forward_adjusted_open_for_hindsight_return;raw_open_for_one_lot_executability"),
            "position_limit_semantics": (
                "independent_standard_seat_account_uses_unscaled_per_trader_single_and_gross_limits;"
                "frozen_equal_seat_scale_only_proves_source_identity;"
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
            "missing_adjustment_days": missing_adjustment_days,
            "missing_adjustment_symbols_by_day": missing_adjustment_symbols_by_day,
            "missing_reachable_candidate_days": missing_reachable_candidate_days,
        },
    }
    if status != "ready":
        return report

    last_signal_day = eligible[-1].day
    last_signal_index = day_to_index[last_signal_day.replace("-", "")]
    final_plan_index = last_signal_index + int(holding_days)
    run_days = trading_days[day_to_index[start.replace("-", "")] : final_plan_index + 1]
    base_by_day = {row.day: row.base_plan for row in eligible}
    selector_oracle_by_day = {row.day: (row.limits, row.selector_net_returns, row.entry_prices) for row in eligible}
    rl_reachable_oracle_by_day = {row.day: (row.limits, row.rl_reachable_net_returns, row.entry_prices) for row in eligible}
    rl_selected_by_day = {
        row.day: (
            row.limits,
            _rl_positive_target_symbols(row.base_plan),
            row.entry_prices,
        )
        for row in eligible
    }
    selector_active: list[tuple[int, str, float]] = []
    rl_reachable_active: list[tuple[int, str, float]] = []
    rl_selected_active: list[tuple[int, str, float]] = []
    selector_selected_rows: JsonRows = []
    rl_reachable_selected_rows: JsonRows = []
    for index, ymd in enumerate(run_days, start=day_to_index[start.replace("-", "")]):
        day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
        base = base_by_day.get(day) or _base_plan_or_empty(Path(plan_root), day, trader)
        fallback_limits = _resolve_limits(base)
        selector_active, selector_oracle_signals = _advance_oracle_for_day(
            day=day,
            current_index=index,
            active=selector_active,
            rows_by_day=selector_oracle_by_day,
            fallback_limits=fallback_limits,
            holding_days=int(holding_days),
            initial_capital=float(initial_capital),
            selected_rows=selector_selected_rows,
        )
        rl_reachable_active, rl_reachable_oracle_signals = _advance_oracle_for_day(
            day=day,
            current_index=index,
            active=rl_reachable_active,
            rows_by_day=rl_reachable_oracle_by_day,
            fallback_limits=fallback_limits,
            holding_days=int(holding_days),
            initial_capital=float(initial_capital),
            selected_rows=rl_reachable_selected_rows,
        )
        rl_selected_limits, rl_selected_entries, rl_selected_entry_prices = rl_selected_by_day.get(
            day,
            (fallback_limits, [], {}),
        )
        rl_selected_active, rl_selected_signals, _ = _advance_fixed_hold_signals(
            active=rl_selected_active,
            entries=rl_selected_entries,
            limits=rl_selected_limits,
            current_index=index,
            holding_days=int(holding_days),
            entry_prices=rl_selected_entry_prices,
            initial_capital=float(initial_capital),
        )
        selector_oracle_payload = _blank_plan(
            day=day,
            trader_type=trader,
            signals=selector_oracle_signals,
            base=base,
        )
        rl_reachable_oracle_payload = _blank_plan(
            day=day,
            trader_type=trader,
            signals=rl_reachable_oracle_signals,
            base=base,
        )
        rl_selected_payload = _blank_plan(
            day=day,
            trader_type=trader,
            signals=rl_selected_signals,
            base=base,
        )
        _write_json(
            _plan_path(selector_oracle_plan_root, day, trader),
            selector_oracle_payload,
        )
        _write_json(
            _plan_path(rl_reachable_oracle_plan_root, day, trader),
            rl_reachable_oracle_payload,
        )
        _write_json(_plan_path(rl_selected_fixed_root, day, trader), rl_selected_payload)

    horizon = len(run_days)
    selector_oracle_eval = generate_trading_plan_offline_evaluation_report(
        plan_root=selector_oracle_plan_root.as_posix(),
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
    rl_reachable_oracle_eval = generate_trading_plan_offline_evaluation_report(
        plan_root=rl_reachable_oracle_plan_root.as_posix(),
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
    rl_selected_fixed_eval = generate_trading_plan_offline_evaluation_report(
        plan_root=rl_selected_fixed_root.as_posix(),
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
    selector_oracle_metrics = _metrics(selector_oracle_eval, trader, horizon)
    rl_reachable_oracle_metrics = _metrics(rl_reachable_oracle_eval, trader, horizon)
    rl_selected_fixed_metrics = _metrics(rl_selected_fixed_eval, trader, horizon)
    selector_oracle_failure = _evaluation_failure(selector_oracle_metrics)
    rl_reachable_oracle_failure = _evaluation_failure(rl_reachable_oracle_metrics)
    rl_selected_fixed_failure = _evaluation_failure(rl_selected_fixed_metrics)
    selector_oracle_return = _float(selector_oracle_metrics.get("total_return"), default=0.0)
    rl_reachable_oracle_return = _float(
        rl_reachable_oracle_metrics.get("total_return"),
        default=0.0,
    )
    rl_selected_fixed_return = _float(
        rl_selected_fixed_metrics.get("total_return"),
        default=0.0,
    )
    rl_selected_execution = _dict(rl_selected_fixed_metrics.get("execution_diagnostics"))
    rl_selected_cash_utilization = _dict(rl_selected_execution.get("cash_utilization"))
    rl_selected_avg_invested = _float(
        rl_selected_cash_utilization.get("avg_invested_ratio"),
        default=0.0,
    )
    rl_selected_trade_count = int(_float(rl_selected_fixed_metrics.get("trade_count"), default=0.0))
    projection_capture_status = "ready"
    rl_selection_capture_status = "ready"
    capture_confidence = "normal"
    if selector_oracle_failure or rl_reachable_oracle_failure:
        projection_capture_status = "evaluation_failed"
    elif selector_oracle_return <= 0.0:
        projection_capture_status = "nonpositive_selector_opportunity_bound"
    if rl_reachable_oracle_failure or rl_selected_fixed_failure:
        rl_selection_capture_status = "evaluation_failed"
    elif rl_selected_trade_count <= 0:
        rl_selection_capture_status = "insufficient_selected_fixed_hold_deployment"
    elif rl_reachable_oracle_return <= 0.0:
        rl_selection_capture_status = "nonpositive_rl_reachable_opportunity_bound"
    elif rl_selected_avg_invested < 0.05:
        # A real but lightly deployed fixed-hold control remains useful as weak evidence.
        capture_confidence = "low_deployment"
    if selector_oracle_failure or rl_reachable_oracle_failure or rl_selected_fixed_failure:
        report["status"] = "evaluation_failed"
    report["result"] = {
        "selector_opportunity_boundary": selector_oracle_metrics,
        "rl_reachable_opportunity_boundary": rl_reachable_oracle_metrics,
        "rl_selected_fixed_hold": rl_selected_fixed_metrics,
        "projection_capture_status": projection_capture_status,
        "rl_selection_capture_status": rl_selection_capture_status,
        "capture_confidence": capture_confidence,
        "projection_capture_rate": (rl_reachable_oracle_return / selector_oracle_return if projection_capture_status == "ready" and selector_oracle_return > 0.0 else None),
        "rl_selection_capture_rate": (rl_selected_fixed_return / rl_reachable_oracle_return if rl_selection_capture_status == "ready" and rl_reachable_oracle_return > 0.0 else None),
        "total_capture_rate": (
            rl_selected_fixed_return / selector_oracle_return if projection_capture_status == "ready" and rl_selection_capture_status == "ready" and selector_oracle_return > 0.0 else None
        ),
        "capture_rate_semantics": {
            "projection_capture_rate": ("rl_reachable_boundary_div_selector_boundary;hindsight_opportunity_coverage_only_not_projection_quality"),
            "rl_selection_capture_rate": ("rl_serving_positive_target_symbols_fixed_hold_div_rl_reachable_boundary"),
            "total_capture_rate": ("rl_serving_positive_target_symbols_fixed_hold_div_selector_boundary"),
        },
        "fixed_hold_deployment": {
            "avg_invested_ratio": rl_selected_avg_invested,
            "trade_count": rl_selected_trade_count,
        },
        "downstream_dynamic_attribution": {
            "status": "not_evaluated_by_opportunity_boundary",
            "reason": ("正式动态链路必须从同源 fair25d 的连续账户和订单级结果读取；本地意图影子观察请使用 run_fair25d_local_intent_shadow_attribution.py。"),
        },
        "evaluation_failures": {
            "selector_opportunity_boundary": selector_oracle_failure or None,
            "rl_reachable_opportunity_boundary": rl_reachable_oracle_failure or None,
            "rl_selected_fixed_hold": rl_selected_fixed_failure or None,
        },
        "selector_selected_row_count": len(selector_selected_rows),
        "selector_selected_rows_sample": selector_selected_rows[:30],
        "rl_reachable_selected_row_count": len(rl_reachable_selected_rows),
        "rl_reachable_selected_rows_sample": rl_reachable_selected_rows[:30],
        "evaluation_window_start": f"{run_days[0][:4]}-{run_days[0][4:6]}-{run_days[0][6:]}",
        "evaluation_window_end": f"{run_days[-1][:4]}-{run_days[-1][4:6]}-{run_days[-1][6:]}",
        "selector_oracle_plan_root": selector_oracle_plan_root.as_posix(),
        "rl_reachable_oracle_plan_root": rl_reachable_oracle_plan_root.as_posix(),
        "rl_selected_fixed_hold_root": rl_selected_fixed_root.as_posix(),
    }
    _write_json(research_root / "summary.json", report)
    return report


def generate_current_fair25d_opportunity_boundary_bundle(
    *,
    offline_eval_report_path: Path,
    offline_eval_payload: Mapping[str, object] | None = None,
    runtime_root: Path = Path("runtime_data"),
    unified_root: Path = Path("trad_data/unified"),
) -> JsonDict:
    """Derive style-horizon opportunity facts from one validated fair25d report.

    The bundle is colocated with the fingerprinted replay evidence. It is a
    read-only UI/training diagnostic and never becomes a second fair25d resolver.
    """
    report_path = Path(offline_eval_report_path)
    fair25d = (
        {str(key): value for key, value in offline_eval_payload.items()}
        if isinstance(offline_eval_payload, Mapping)
        else _read_json(report_path)
    )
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
    execution_window_start, execution_window_end = next(iter(window_pairs))
    if not execution_window_start or not execution_window_end:
        raise ValueError("fair25d_window_missing")
    signal_window_start, signal_window_end = _resolve_signal_window_from_execution_window(
        available_days=inputs.get("available_days"),
        execution_window_start=execution_window_start,
        execution_window_end=execution_window_end,
        horizon=25,
    )
    if len(snapshot_roots) != 1:
        raise ValueError("fair25d_selector_snapshot_root_not_unique")
    selector_snapshot_root = next(iter(snapshot_roots))
    if not selector_snapshot_root.exists():
        raise ValueError("fair25d_selector_snapshot_root_missing")
    horizon_contracts = _selector_horizon_contracts(
        snapshot_root=selector_snapshot_root,
        window_start=signal_window_start,
        window_end=signal_window_end,
    )

    bundle_path = current_fair25d_opportunity_boundary_bundle_path(report_path)
    artifact_root = bundle_path.parent / bundle_path.stem
    by_trader: JsonDict = {}
    all_ready = True
    for trader in _CURRENT_FAIR25D_TRADERS:
        horizon_contract = horizon_contracts[trader]
        holding_days = horizon_contract.holding_days
        required_mature_signal_days = max(1, 25 - int(holding_days))
        boundary = generate_candidate_opportunity_boundary_report(
            plan_root=plan_root,
            runtime_root=Path(runtime_root),
            unified_root=Path(unified_root),
            output_root=artifact_root,
            trader_type=trader,
            signal_window_start=signal_window_start,
            signal_window_end=signal_window_end,
            data_cutoff_date=execution_window_end,
            holding_days=int(holding_days),
            initial_capital=_CURRENT_FAIR25D_OPPORTUNITY_SEAT_INITIAL_CAPITAL,
            min_signal_days=required_mature_signal_days,
            candidate_snapshot_root=selector_snapshot_root,
        )
        result = _dict(boundary.get("result"))
        selector_boundary = _dict(result.get("selector_opportunity_boundary"))
        rl_reachable_boundary = _dict(result.get("rl_reachable_opportunity_boundary"))
        fixed_hold = _dict(result.get("rl_selected_fixed_hold"))
        coverage = _dict(boundary.get("coverage"))
        status = str(boundary.get("status") or "missing")
        if status != "ready":
            all_ready = False
        by_trader[trader] = {
            "status": status,
            "holding_days": int(holding_days),
            "selector_label_version": horizon_contract.label_version,
            "mature_signal_days": int(_float(coverage.get("signal_days_eligible"), default=0.0)),
            "required_mature_signal_days": required_mature_signal_days,
            "signal_days_total": int(_float(coverage.get("signal_days_total"), default=0.0)),
            "selector_opportunity_boundary_total_return": selector_boundary.get("total_return"),
            "selector_opportunity_boundary_max_drawdown": selector_boundary.get("max_drawdown"),
            "selector_opportunity_boundary_average_invested_ratio": (_average_invested_ratio(selector_boundary)),
            "rl_reachable_opportunity_boundary_total_return": rl_reachable_boundary.get("total_return"),
            "rl_reachable_opportunity_boundary_max_drawdown": rl_reachable_boundary.get("max_drawdown"),
            "rl_reachable_opportunity_boundary_average_invested_ratio": (_average_invested_ratio(rl_reachable_boundary)),
            "rl_selected_fixed_hold_total_return": fixed_hold.get("total_return"),
            "rl_selected_fixed_hold_max_drawdown": fixed_hold.get("max_drawdown"),
            "projection_capture_rate": result.get("projection_capture_rate"),
            "rl_selection_capture_rate": result.get("rl_selection_capture_rate"),
            "total_capture_rate": result.get("total_capture_rate"),
            "summary_path": (artifact_root / f"{trader}_{signal_window_start.replace('-', '')}_{signal_window_end.replace('-', '')}_h{int(holding_days)}" / "summary.json").as_posix(),
        }

    bundle: JsonDict = {
        "schema_version": "current_fair25d_opportunity_boundary_bundle_v8",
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
            "source_fair25d_initial_capital": 200000.0,
            "source_evaluation_seat_allocation_mode": "equal_seat",
            "opportunity_standard_seat_initial_capital": (_CURRENT_FAIR25D_OPPORTUNITY_SEAT_INITIAL_CAPITAL),
            "window_mapping_semantics": "execution_day_maps_to_previous_available_plan_day",
            "selector_label_version_by_trader": {trader: contract.label_version for trader, contract in horizon_contracts.items()},
            "selector_snapshot_count": next(iter(horizon_contracts.values())).snapshot_count,
        },
        "window": {
            "signal_window_start": signal_window_start,
            "signal_window_end": signal_window_end,
            "execution_window_start": execution_window_start,
            "execution_window_end": execution_window_end,
            "fair25d_horizon": 25,
            "opportunity_holding_days_by_trader": {trader: contract.holding_days for trader, contract in horizon_contracts.items()},
        },
        "semantics": {
            "name": "选股机会与 RL 可达机会边界（事后）",
            "selector_opportunity_description": (
                "仅在每日该 trader 真实 selector 排名输出内使用其冻结 label 对应持有期的费后收益排序，回答候选集合是否曾包含可赚钱机会；不证明当时 selector 分数能够识别赢家。"
            ),
            "rl_reachable_opportunity_description": ("仅在同日 RL 实际 observation slots 内使用同一 trader 风格期、仓位和执行约束，回答 selector 机会有多少真正进入模型可行动范围。"),
            "rl_selected_fixed_hold_role": ("用同一 trader 风格期和仓位约束衡量正式 RL serving 的正目标股票是否捕获 RL 可达机会；只评价选股，不等同 RAW 或 formal 动态策略。"),
            "capital_role": ("每个 trader 使用独立5万元标准席位账户，保留正式单票、总敞口、最多下单数、一手、费用和滑点约束；20万元 equal-seat fair25d 只提供同源冻结身份，不读取生产动态仲裁权重。"),
            "must_not_read_as": ("可交易策略、RL可学习收益目标、投影质量、扩槽依据、正式模型晋级或资金调整依据"),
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
