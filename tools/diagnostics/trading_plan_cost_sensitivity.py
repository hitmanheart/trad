#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/trading_plan_cost_sensitivity.py
文件名：trading_plan_cost_sensitivity.py
文件职责：只读汇总 canonical 交易计划订单的日线流动性事实，并复用正式 offline_eval 的 no-write 路径输出成本压力敏感性。
"""

from __future__ import annotations

import argparse
import bisect
import contextlib
import csv
import json
import logging
import math
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import TextIO

from zservices.trading.trading_plan_generation_shared import resolve_replay_team_plan_path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
OfflineEvaluator = Callable[..., Mapping[str, object]]

_DEFAULT_SLIPPAGE_BPS = (2.0, 5.0, 10.0)
_SCENARIO_LABELS = {
    2.0: "current_assumption_2bps",
    5.0: "conservative_stress_5bps",
    10.0: "data_insufficient_stress_10bps",
}


def _as_mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _as_rows(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _float_or_none(value: object) -> float | None:
    try:
        result = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _date_or_none(value: object) -> date | None:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _quantile(values: Sequence[float], probability: float) -> float | None:
    ordered = sorted(float(value) for value in values if math.isfinite(float(value)))
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    index = (len(ordered) - 1) * float(probability)
    lower = int(math.floor(index))
    upper = int(math.ceil(index))
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def _distribution(values: Sequence[float]) -> JsonDict:
    valid = [float(value) for value in values if math.isfinite(float(value))]
    if not valid:
        return {"count": 0, "p50": None, "p90": None, "max": None}
    return {
        "count": len(valid),
        "p50": _quantile(valid, 0.5),
        "p90": _quantile(valid, 0.9),
        "max": max(valid),
    }


def _read_open_days(calendar_path: Path) -> list[date]:
    if not calendar_path.exists():
        raise RuntimeError(f"trading calendar missing: {calendar_path}")
    days: list[date] = []
    with calendar_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("is_open") or "").strip() not in {"1", "true", "True"}:
                continue
            parsed = _date_or_none(row.get("cal_date"))
            if parsed is not None:
                days.append(parsed)
    return sorted(set(days))


def _next_open_day(plan_day: date, open_days: Sequence[date]) -> date | None:
    index = bisect.bisect_right(open_days, plan_day)
    return open_days[index] if index < len(open_days) else None


def _load_daily_rows(path: Path) -> dict[str, Mapping[str, object]]:
    if not path.exists():
        return {}
    out: dict[str, Mapping[str, object]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            parsed = _date_or_none(row.get("trade_date"))
            if parsed is not None:
                out[parsed.isoformat()] = row
    return out


def _list_plan_days(plan_root: Path) -> list[date]:
    if not plan_root.exists():
        raise RuntimeError(f"plan root missing: {plan_root}")
    return sorted(
        parsed
        for child in plan_root.iterdir()
        if child.is_dir()
        for parsed in [_date_or_none(child.name)]
        if parsed is not None
    )


def _read_plan_orders(
    plan_root: Path,
    plan_day: date,
    trader_type: str,
) -> list[Mapping[str, object]]:
    day_root = plan_root / plan_day.isoformat()
    if str(trader_type).strip() == "default":
        path = resolve_replay_team_plan_path(day_root) or (day_root / "trading_plan_final.json")
    else:
        path = day_root / f"trading_plan_{str(trader_type).strip()}.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    plan = _as_mapping(_as_mapping(payload).get("trading_plan"))
    return _as_rows(plan.get("orders"))


def _build_order_facts(
    *,
    plan_root: Path,
    calendar_path: Path,
    daily_root: Path,
    trader_types: Sequence[str],
    last_plan_day: date | None,
) -> tuple[JsonRows, JsonDict]:
    open_days = _read_open_days(calendar_path)
    daily_cache: dict[str, dict[str, Mapping[str, object]]] = {}
    rows: JsonRows = []
    plan_days = _list_plan_days(plan_root)
    if last_plan_day is not None:
        plan_days = [day for day in plan_days if day <= last_plan_day]
    orders_total = 0
    orders_with_missing_execution_day = 0

    for plan_day in plan_days:
        execution_day = _next_open_day(plan_day, open_days)
        for trader_type in trader_types:
            for order in _read_plan_orders(plan_root, plan_day, str(trader_type)):
                orders_total += 1
                symbol = str(order.get("symbol") or "").strip()
                quantity = _float_or_none(order.get("quantity"))
                value = _float_or_none(order.get("value"))
                price = _float_or_none(order.get("price"))
                row: JsonDict = {
                    "plan_day": plan_day.isoformat(),
                    "trader_type": str(trader_type),
                    "execution_day": execution_day.isoformat() if execution_day is not None else None,
                    "symbol": symbol,
                    "action": str(order.get("action") or order.get("action_type") or "").strip(),
                    "quantity": quantity,
                    "price": price,
                    "order_value": value,
                }
                if execution_day is None:
                    orders_with_missing_execution_day += 1
                    row["market_data_status"] = "execution_day_unavailable"
                    rows.append(row)
                    continue
                if not symbol:
                    row["market_data_status"] = "symbol_missing"
                    rows.append(row)
                    continue
                if symbol not in daily_cache:
                    daily_cache[symbol] = _load_daily_rows(daily_root / f"{symbol}_stock_daily.csv")
                by_day = daily_cache[symbol]
                market = _as_mapping(by_day.get(execution_day.isoformat()))
                if not market:
                    row["market_data_status"] = "t_plus_1_daily_bar_missing"
                    rows.append(row)
                    continue
                volume_lots = _float_or_none(market.get("volume"))
                amount = _float_or_none(market.get("amount"))
                open_price = _float_or_none(market.get("open"))
                high = _float_or_none(market.get("high"))
                low = _float_or_none(market.get("low"))
                pct_chg = _float_or_none(market.get("pct_chg"))
                participation_rate = None
                if quantity is not None and volume_lots is not None and volume_lots > 0:
                    participation_rate = quantity / (volume_lots * 100.0)
                intraday_range = None
                if open_price is not None and open_price > 0 and high is not None and low is not None:
                    intraday_range = (high - low) / open_price
                row.update(
                    {
                        "market_data_status": "ok" if participation_rate is not None else "daily_liquidity_invalid",
                        "volume_lots": volume_lots,
                        "amount": amount,
                        "participation_rate": participation_rate,
                        "intraday_range": intraday_range,
                        "one_price_day": high is not None and low is not None and high == low,
                        "price_limit_move_proxy": pct_chg is not None and abs(pct_chg) >= 9.8,
                    }
                )
                rows.append(row)

    return rows, {
        "plan_days": len(plan_days),
        "orders_total": orders_total,
        "orders_missing_execution_day": orders_with_missing_execution_day,
        "calendar_path": str(calendar_path).replace("\\", "/"),
        "daily_root": str(daily_root).replace("\\", "/"),
    }


def _quantile_layers(rows: Sequence[Mapping[str, object]], field: str) -> JsonDict:
    values = [value for row in rows if (value := _float_or_none(row.get(field))) is not None]
    q33 = _quantile(values, 1.0 / 3.0)
    q67 = _quantile(values, 2.0 / 3.0)
    if q33 is None or q67 is None:
        return {"status": "insufficient_data", "field": field, "thresholds": {}, "layers": {}}
    layers: dict[str, int] = {"low": 0, "mid": 0, "high": 0}
    for row in rows:
        value = _float_or_none(row.get(field))
        if value is None:
            continue
        if value <= q33:
            layers["low"] += 1
        elif value <= q67:
            layers["mid"] += 1
        else:
            layers["high"] += 1
    denominator = len(rows)
    return {
        "status": "ok",
        "field": field,
        "thresholds": {"q33": q33, "q67": q67},
        "layers": {
            label: {"orders": count, "coverage_of_valid_daily_orders": count / denominator if denominator else 0.0}
            for label, count in layers.items()
        },
    }


def _build_liquidity_summary(rows: Sequence[Mapping[str, object]], inventory: Mapping[str, object]) -> JsonDict:
    market_rows = [row for row in rows if str(row.get("market_data_status") or "") == "ok"]
    total = len(rows)
    participation = [
        float(value) * 10000.0
        for row in market_rows
        if (value := _float_or_none(row.get("participation_rate"))) is not None
    ]
    intraday_ranges = [
        float(value)
        for row in market_rows
        if (value := _float_or_none(row.get("intraday_range"))) is not None
    ]
    amount_rows = [
        row for row in market_rows if _float_or_none(row.get("amount")) is not None
    ]
    tier_counts = {"lt_0_1bp": 0, "0_1bp_to_lt_1bp": 0, "gte_1bp": 0}
    for value in participation:
        if value < 0.1:
            tier_counts["lt_0_1bp"] += 1
        elif value < 1.0:
            tier_counts["0_1bp_to_lt_1bp"] += 1
        else:
            tier_counts["gte_1bp"] += 1
    return {
        "inventory": dict(inventory),
        "coverage": {
            "orders_with_t_plus_1_daily_bar": len(market_rows),
            "orders_with_t_plus_1_daily_bar_ratio": len(market_rows) / total if total else 0.0,
            "orders_without_usable_participation_rate": sum(
                1 for row in rows if _float_or_none(row.get("participation_rate")) is None
            ),
            "one_price_day_count": sum(1 for row in market_rows if row.get("one_price_day") is True),
            "price_limit_move_proxy_count": sum(
                1 for row in market_rows if row.get("price_limit_move_proxy") is True
            ),
            "price_limit_proxy_note": "仅按 abs(pct_chg) >= 9.8% 标记；日线没有板块/证券状态，不能证明真实涨跌停。",
        },
        "participation_rate_bps": _distribution(participation),
        "intraday_range": _distribution(intraday_ranges),
        "participation_rate_fixed_tiers": tier_counts,
        "quantile_layers": {
            "participation_rate": _quantile_layers(market_rows, "participation_rate"),
            "intraday_range": _quantile_layers(market_rows, "intraday_range"),
            "amount": _quantile_layers(amount_rows, "amount"),
        },
    }


def _extract_candidate_metrics(report: Mapping[str, object]) -> JsonDict:
    result_rows: JsonRows = []
    for result_key, result_raw in _as_mapping(report.get("results")).items():
        result = _as_mapping(result_raw)
        candidate = _as_mapping(result.get("candidate"))
        raw_metrics = _as_mapping(candidate.get("raw_metrics_before_effective_25d_gate"))
        metrics = raw_metrics or _as_mapping(candidate.get("metrics"))
        execution = _as_mapping(candidate.get("execution_diagnostics"))
        cost = _as_mapping(execution.get("cost"))
        result_rows.append(
            {
                "result_key": str(result_key),
                "trader_type": str(result.get("trader_type") or ""),
                "horizon": result.get("horizon"),
                "metrics": {
                    key: metrics.get(key)
                    for key in (
                        "success", "reason", "total_return", "max_drawdown", "sharpe_ratio", "volatility", "turnover"
                    )
                    if key in metrics
                },
                "cost": {
                    key: cost.get(key)
                    for key in ("turnover", "fees_total", "slippage_cost_abs")
                    if key in cost
                },
            }
        )
    return {"window_end": report.get("window_end"), "results": result_rows}


def build_cost_sensitivity_report(
    *,
    plan_root: str | Path = "reports/trader_plans",
    calendar_path: str | Path = "trad_data/unified/trading_calendar.csv",
    daily_root: str | Path = "trad_data/unified/raw/stock/stock_daily/symbol",
    window_end: str | None = None,
    trader_types: Sequence[str] = ("default", "stable", "trend", "opportunistic", "explorer"),
    horizons: Sequence[int] = (25,),
    slippage_bps: Sequence[float] = _DEFAULT_SLIPPAGE_BPS,
    evaluator: OfflineEvaluator | None = None,
) -> JsonDict:
    """Return only in-memory facts; callers own stdout or any isolated destination."""
    root = Path(plan_root)
    if window_end is None:
        from zservices.trading.trading_plan_offline_evaluation_service import get_latest_plan_window_end

        window_end = get_latest_plan_window_end(plan_root=root.as_posix())
        if window_end is None:
            raise RuntimeError(f"No trading plan day available under: {root}")
    last_plan_day = _date_or_none(window_end)
    if last_plan_day is None:
        raise ValueError(f"Invalid window_end: {window_end}")
    window_end = last_plan_day.isoformat()
    order_rows, inventory = _build_order_facts(
        plan_root=root,
        calendar_path=Path(calendar_path),
        daily_root=Path(daily_root),
        trader_types=trader_types,
        last_plan_day=last_plan_day,
    )
    if evaluator is None:
        from zservices.trading.trading_plan_offline_evaluation_service import (
            generate_trading_plan_offline_evaluation_report,
        )

        evaluator = generate_trading_plan_offline_evaluation_report

    scenarios: JsonRows = []
    expected_results = {(str(trader), int(horizon)) for trader in trader_types for horizon in horizons}
    all_evaluations_valid = bool(expected_results) and bool(slippage_bps)
    any_evaluation_valid = False
    for bps in slippage_bps:
        value = float(bps)
        report = evaluator(
            plan_root=str(root).replace("\\", "/"),
            window_end=window_end,
            trader_types=[str(item) for item in trader_types],
            horizons=[int(item) for item in horizons],
            slippage=value / 10000.0,
            write=False,
            pandera_enabled=False,
            trajectory_output_dir=None,
        )
        extracted = _extract_candidate_metrics(report)
        result_rows = _as_rows(extracted.get("results"))
        valid_results: set[tuple[str, int]] = set()
        same_window = _date_or_none(extracted.get("window_end")) == last_plan_day
        for row in result_rows:
            metrics = _as_mapping(row.get("metrics"))
            horizon = row.get("horizon")
            if (
                same_window
                and metrics.get("success") is True
                and _float_or_none(metrics.get("total_return")) is not None
                and _float_or_none(metrics.get("max_drawdown")) is not None
                and isinstance(horizon, int)
                and not isinstance(horizon, bool)
            ):
                key = (str(row.get("trader_type") or ""), horizon)
                valid_results.add(key)
        any_evaluation_valid = any_evaluation_valid or bool(valid_results & expected_results)
        all_evaluations_valid = (
            all_evaluations_valid
            and valid_results == expected_results
            and len(result_rows) == len(expected_results)
        )
        scenarios.append(
            {
                "name": _SCENARIO_LABELS.get(value, f"stress_{value:g}bps"),
                "slippage_bps": value,
                "assumption_status": "not_calibrated_stress_scenario",
                "offline_eval": extracted,
            }
        )

    sensitivity_supported = all_evaluations_valid and len(set(slippage_bps)) >= 2
    supported = ["计划订单相对 T+1 日线成交量、成交额与日内振幅的覆盖和分布。"]
    unsupported = [
        "同一批正式账本成交的纯费用影响。",
        "真实成交偏差、盘口深度、冲击成本或任何滑点参数已校准。",
        "计划在执行日开盘前可用，或历史补出计划构成正式 F/A 前瞻证据。",
        "策略 alpha、资金决策或正式滑点模型变更。",
    ]
    sensitivity_claim = "按同一批计划目标信号重新模拟撮合，比较不同恒定滑点假设对回测指标的影响。"
    if sensitivity_supported:
        supported.append(sensitivity_claim)
    else:
        unsupported.append(sensitivity_claim)
    return {
        "status": "ok" if all_evaluations_valid else "partial" if any_evaluation_valid else "unavailable",
        "mode": "facts_only_no_write",
        "inputs": {
            "plan_root": str(root).replace("\\", "/"),
            "window_end": window_end,
            "trader_types": [str(item) for item in trader_types],
            "horizons": [int(item) for item in horizons],
            "slippage_bps": [float(item) for item in slippage_bps],
            "no_write_guards": {
                "offline_eval_write": False,
                "pandera_enabled": False,
                "trajectory_output_dir": None,
            },
        },
        "liquidity_facts": _build_liquidity_summary(order_rows, inventory),
        "cost_scenarios": scenarios,
        "conclusion_boundary": {
            "supported_by_data": supported,
            "not_supported_by_data": unsupported,
        },
    }


def _parse_csv_floats(raw: str) -> list[float]:
    values: list[float] = []
    for item in raw.split(","):
        value = _float_or_none(item)
        if value is not None and value >= 0:
            values.append(value)
    if not values:
        raise argparse.ArgumentTypeError("至少提供一个非负滑点 bps")
    return values


def _bootstrap_cli_services() -> None:
    """Use the existing composition root required by the formal evaluator."""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


@contextlib.contextmanager
def _redirect_existing_stdout_loggers() -> Iterator[None]:
    """Keep this CLI's stdout machine-readable without changing global logger policy."""
    loggers = [logging.getLogger()]
    loggers.extend(
        logger
        for logger in logging.Logger.manager.loggerDict.values()
        if isinstance(logger, logging.Logger)
    )
    redirected: list[tuple[logging.StreamHandler[TextIO], TextIO]] = []
    for logger in loggers:
        for handler in logger.handlers:
            if isinstance(handler, logging.StreamHandler) and handler.stream is sys.stdout:
                redirected.append((handler, handler.stream))
                handler.setStream(sys.stderr)
    try:
        yield
    finally:
        for handler, stream in redirected:
            handler.setStream(stream)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="交易计划成本敏感性与日线流动性 facts-only 诊断")
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--calendar-path", default="trad_data/unified/trading_calendar.csv")
    parser.add_argument("--daily-root", default="trad_data/unified/raw/stock/stock_daily/symbol")
    parser.add_argument("--window-end", default=None, help="评估窗口结束计划日；默认现有计划根最新日")
    parser.add_argument("--trader-types", default="default,stable,trend,opportunistic,explorer")
    parser.add_argument("--horizons", default="25")
    parser.add_argument("--slippage-bps", default="2,5,10")
    args = parser.parse_args(argv)
    try:
        with _redirect_existing_stdout_loggers(), contextlib.redirect_stdout(sys.stderr):
            _bootstrap_cli_services()
            payload = build_cost_sensitivity_report(
                plan_root=args.plan_root,
                calendar_path=args.calendar_path,
                daily_root=args.daily_root,
                window_end=args.window_end,
                trader_types=[item.strip() for item in args.trader_types.split(",") if item.strip()],
                horizons=[int(item.strip()) for item in args.horizons.split(",") if item.strip()],
                slippage_bps=_parse_csv_floats(args.slippage_bps),
            )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
