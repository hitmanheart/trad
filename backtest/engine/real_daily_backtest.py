"""Real daily backtest engine (T+1 Open execution).

This module provides a deterministic, production-usable backtest loop:
Data (OHLCV) -> Signals (target positions) -> Orders -> Execution -> Portfolio -> Metrics inputs.

Core policy (no ambiguity):
- Signals are generated using data available up to day T close.
- Orders are executed at day T+1 open (prevents lookahead / "偷看未来").
- Long-only by default: negative target_position is treated as 0.0.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import TypedDict, cast

import pandas as pd

from config.path_manager import PathManager
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
from share.contracts.trading_signal_contracts import MarketSnapshot, OrderRequest, OrderSide, Signal
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from zcore.execution.i_portfolio import IPortfolio
from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingVenue
from zcore.signal_to_order import SignalConverter
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.preflight.data_readiness_service import (
    DataReadinessError,
    DataReadinessIssue,
    ensure_market_data_ready_for_range,
    ensure_trading_calendar_ready,
    ensure_universe_ready,
)

REAL_DAILY_BACKTEST_PREPARE_MARKET_DATA_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)
REAL_DAILY_BACKTEST_FACTS_ONLY_EXCEPTIONS = (
    AttributeError,
    KeyError,
    RuntimeError,
    TypeError,
    ValueError,
)
REAL_DAILY_BACKTEST_CSV_READ_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    ValueError,
    TypeError,
    pd.errors.ParserError,
)
_EMPTY_TEXT_TOKENS = {"", "nan", "none", "null", "nat"}


def _callable_attr(obj: object, name: str) -> Callable[..., object] | None:
    attr = getattr(obj, name, None)
    return attr if callable(attr) else None


@dataclass(frozen=True)
class BacktestRunPolicy:
    execution_time: time = time(9, 30)
    valuation_time: time = time(15, 0)


class MarketBarSnapshot(TypedDict):
    open: float
    high: float
    low: float
    close: float
    last_price: float


class PortfolioSnapshot(TypedDict):
    cash: float
    total_value: float
    positions: dict[str, float]
    cost_price_by_symbol: dict[str, float]


class BacktestConfigSnapshot(TypedDict, total=False):
    commission: float
    slippage: float
    signal_converter: dict[str, object]
    policy: dict[str, object]


class BacktestPortfolioHistoryRow(TypedDict):
    date: str
    timestamp: str
    portfolio_value: float
    cash: float
    positions: dict[str, float]


class BacktestCashEventRow(TypedDict, total=False):
    date: str
    type: str
    amount: float
    event_id: object


class BacktestCashEventInput(TypedDict, total=False):
    type: str
    amount: float
    event_id: object


class DelistingValuationPolicyRow(TypedDict):
    delist_date: date
    list_status: str


class BacktestInitialAccountSnapshot(TypedDict, total=False):
    as_of_date: object
    cash: object
    current_portfolio_value: object
    positions: dict[str, object]


class BacktestVenueConfig(TypedDict):
    initial_capital: float
    fee: dict[str, object]
    slippage: dict[str, object]


class BacktestPositionLotInput(TypedDict):
    quantity: float
    cost_price: float
    purchase_date: date


BacktestTradeHistoryRow = dict[str, object]
BacktestOrderHistoryRow = dict[str, object]


class BacktestResultPayload(TypedDict, total=False):
    engine: str
    record_type: str
    is_stub: bool
    config_snapshot: BacktestConfigSnapshot
    symbol: str
    universe: list[str]
    start_date: str
    end_date: str
    initial_capital: float
    daily_returns: list[float]
    portfolio_history: list[BacktestPortfolioHistoryRow]
    trade_history: list[BacktestTradeHistoryRow]
    order_history: list[BacktestOrderHistoryRow]
    cash_events_applied: list[BacktestCashEventRow]
    risk_free_rate: float
    strategy_name: str
    engine_facts: dict[str, object]


class RealDailyBacktestEngine:
    """Daily OHLCV backtest engine with T+1 Open execution."""

    def __init__(
        self,
        *,
        signal_converter: SignalConverter | None = None,
        policy: BacktestRunPolicy | None = None,
    ) -> None:
        self._signal_converter = signal_converter or SignalConverter(
            price_field="close",
            min_trade_value=200.0,
        )
        self._policy = policy or BacktestRunPolicy()

    def run_backtest(
        self,
        request_or_config: EvaluationRequest | EvaluationConfig,
        *,
        strategy_instance: object | None = None,
        market_data: object | None = None,
    ) -> BacktestResultPayload:
        if isinstance(request_or_config, EvaluationRequest):
            config = request_or_config.config
            strategy_instance = strategy_instance or request_or_config.strategy_instance
            market_data = market_data if market_data is not None else request_or_config.market_data
        else:
            config = request_or_config

        # --- Per-run overrides (EvaluationConfig -> engine execution knobs) ---
        #
        # B1/B2 from fix-xuangu-1.md:
        # - Extract hard-coded values to EvaluationConfig via evaluator_specific_config.
        #
        # Contract:
        # - Backward compatible: if no overrides are provided, keep engine defaults.
        # - Facts-only: no implicit "smart guess".
        signal_converter = self._signal_converter
        policy = self._policy
        esc = getattr(config, "evaluator_specific_config", None)
        if isinstance(esc, dict) and esc:
            # SignalConverter overrides
            sc_cfg = esc.get("signal_converter")
            if isinstance(sc_cfg, dict):
                raw_min_trade_value = sc_cfg.get("min_trade_value")
                raw_price_field = sc_cfg.get("price_field")
            else:
                raw_min_trade_value = esc.get("min_trade_value")
                raw_price_field = esc.get("price_field")

            min_trade_value = None
            try:
                if raw_min_trade_value is not None:
                    min_trade_value = float(raw_min_trade_value)
            except (TypeError, ValueError, OverflowError):
                min_trade_value = None

            price_field = None
            if isinstance(raw_price_field, str) and raw_price_field.strip():
                price_field = str(raw_price_field).strip()

            if min_trade_value is not None or price_field is not None:
                signal_converter = SignalConverter(
                    price_field=price_field or str(getattr(signal_converter, "price_field", "") or "close"),
                    min_trade_value=min_trade_value
                    if min_trade_value is not None
                    else float(getattr(signal_converter, "min_trade_value", 200.0) or 200.0),
                )

            # BacktestRunPolicy overrides
            pol_cfg = esc.get("backtest_policy") or esc.get("policy") or {}
            if not isinstance(pol_cfg, dict):
                pol_cfg = {}

            def _parse_time(v: object) -> time | None:
                if v is None:
                    return None
                if isinstance(v, time):
                    return v
                s = str(v).strip()
                if not s:
                    return None
                parts = s.split(":")
                if len(parts) < 2:
                    return None
                try:
                    hh = int(parts[0])
                    mm = int(parts[1])
                    ss = int(parts[2]) if len(parts) >= 3 and str(parts[2]).strip() else 0
                except (TypeError, ValueError):
                    return None
                if hh < 0 or hh > 23 or mm < 0 or mm > 59 or ss < 0 or ss > 59:
                    return None
                return time(hh, mm, ss)

            raw_exec = pol_cfg.get("execution_time", esc.get("execution_time"))
            raw_val = pol_cfg.get("valuation_time", esc.get("valuation_time"))
            exec_t = _parse_time(raw_exec) or getattr(policy, "execution_time", None)
            val_t = _parse_time(raw_val) or getattr(policy, "valuation_time", None)
            if exec_t is not None and val_t is not None:
                policy = BacktestRunPolicy(execution_time=exec_t, valuation_time=val_t)

        # Optional: deterministic cash-flow events applied to the venue portfolio at
        # the start of each trading day (before executing pending orders).
        #
        # Contract:
        # - config.evaluator_specific_config.cash_events_by_date:
        #     {YYYY-MM-DD: [{type: deposit|withdraw, amount: float, event_id?: str}, ...]}
        cash_events_by_date: dict[str, list[BacktestCashEventInput]] = {}
        try:
            raw = esc.get("cash_events_by_date") if isinstance(esc, dict) else None
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if not isinstance(k, str) or not k:
                        continue
                    if isinstance(v, list):
                        rows: list[BacktestCashEventInput] = []
                        for it in v:
                            if isinstance(it, dict):
                                rows.append(cast(BacktestCashEventInput, dict(it)))
                        if rows:
                            cash_events_by_date[k] = rows
        except (TypeError, ValueError, AttributeError):
            cash_events_by_date = {}

        initial_account_snapshot: BacktestInitialAccountSnapshot | None = None
        try:
            raw_snapshot = esc.get("initial_account_snapshot") if isinstance(esc, dict) else None
            if isinstance(raw_snapshot, dict):
                initial_account_snapshot = cast(BacktestInitialAccountSnapshot, dict(raw_snapshot))
        except (TypeError, ValueError, AttributeError):
            initial_account_snapshot = None

        multi_asset_min_bars = 3
        try:
            raw_min_bars = esc.get("market_data_min_bars") if isinstance(esc, dict) else None
            parsed_min_bars = int(raw_min_bars) if raw_min_bars is not None else 3
            if parsed_min_bars >= 2:
                multi_asset_min_bars = int(parsed_min_bars)
        except (TypeError, ValueError, AttributeError):
            multi_asset_min_bars = 3

        universe = self._resolve_universe(config)
        default_symbol = str(getattr(config, "symbol", "") or "").strip()
        if not default_symbol and universe:
            default_symbol = universe[0]
        if not default_symbol:
            raise ValueError("Backtest requires EvaluationConfig.symbol or a non-empty universe")

        # --- Preflight gate: universe/calendar/market data readiness ---
        start_date = str(getattr(config, "start_date", "") or "").strip()
        end_date = str(getattr(config, "end_date", "") or "").strip()
        if len(universe) > 1:
            # 多标的组合回测：必须通过统一交易日历对齐交易日（缺失即失败）
            try:
                data_by_symbol = ensure_market_data_ready_for_range(
                    universe=universe,
                    start_date=start_date,
                    end_date=end_date,
                    require_calendar_alignment=True,
                    min_bars=int(multi_asset_min_bars),
                    context={"engine": "RealDailyBacktestEngine", "universe_size": len(universe)},
                )
            except DataReadinessError:
                raise
        else:
            # 单标的回测：允许使用 request.market_data 直接注入；仍做基本结构校验
            if market_data is not None and isinstance(market_data, pd.DataFrame):
                data = market_data
            else:
                data = self._load_market_data(config)
            df = self._normalise_market_data(data, symbol=default_symbol)
            df = self._apply_date_window(df, config=config)
            if df.empty or len(df) < 2:
                # Fallback: direct local CSV read (still local-only SSOT) to avoid order-dependent
                # UnifiedDataManager behaviors under heavy test load.
                direct = self._try_load_market_data_direct_local_csv(symbol=default_symbol)
                if direct is not None:
                    df2 = self._normalise_market_data(direct, symbol=default_symbol)
                    df2 = self._apply_date_window(df2, config=config)
                    if not df2.empty and len(df2) >= 2:
                        df = df2
                if df.empty or len(df) < 2:
                    raise ValueError("Backtest requires at least 2 bars of market data")
            # 单标的也做交易日历对齐检查：缺交易日数据即显式失败（避免"空洞回测"）。
            start_date = str(getattr(config, "start_date", "") or "").strip()
            end_date = str(getattr(config, "end_date", "") or "").strip()
            if start_date and end_date:
                dates = ensure_trading_calendar_ready(
                    start_date=start_date,
                    end_date=end_date,
                    context={"engine": "RealDailyBacktestEngine", "universe_size": 1},
                )
                normalized_index = pd.DatetimeIndex(pd.to_datetime(df.index, errors="coerce")).normalize()
                available = {d.strftime("%Y-%m-%d") for d in normalized_index}
                missing = [d for d in dates if d not in available]
                if missing:
                    raise DataReadinessError(
                        DataReadinessIssue(
                            code="market_data_missing_trading_days",
                            message="Single-asset market data does not cover all trading days in date range.",
                            details={
                                "symbol": default_symbol,
                                "missing_count": int(len(missing)),
                                "missing_sample": missing[:5],
                                "start_date": start_date,
                                "end_date": end_date,
                            },
                        )
                    )
            data_by_symbol = {default_symbol: df}

        # Ensure determinism in universe ordering for portfolio history.
        universe = ensure_universe_ready(sorted(data_by_symbol.keys()))

        # Apply forward-adjusted prices using adj_factor (前复权).
        data_by_symbol, adjustment_facts = self._apply_adj_factor(data_by_symbol)
        delisting_facts = self._build_delisting_facts(
            universe=universe,
            as_of_yyyymmdd=self._date_text_to_yyyymmdd(end_date) or self._date_text_to_yyyymmdd(start_date),
        )
        delisting_valuation_policy = self._build_delisting_valuation_policy(
            universe=universe,
            as_of_yyyymmdd=self._date_text_to_yyyymmdd(end_date) or self._date_text_to_yyyymmdd(start_date),
        )
        delisting_valuation_events: list[dict[str, object]] = []

        # Perf (best-effort): allow strategies to precompute indicator columns on the full window once,
        # so per-day slices can reuse them (no repeated full-history recompute).
        #
        # Contract:
        # - single-asset only (minimize risk); multi-asset can be added later if needed.
        # - must not change business semantics; if the hook fails, ignore and proceed.
        try:
            prepare_market_data = (
                _callable_attr(strategy_instance, "prepare_market_data")
                if strategy_instance is not None
                else None
            )
            if len(universe) == 1 and prepare_market_data is not None:
                sym0 = universe[0]
                df0 = data_by_symbol.get(sym0)
                if isinstance(df0, pd.DataFrame) and not df0.empty:
                    try:
                        df1 = prepare_market_data(df0)
                        if isinstance(df1, pd.DataFrame) and not df1.empty:
                            data_by_symbol[sym0] = df1
                    except TypeError:
                        # Backward compatibility: some strategies may define prepare_market_data without args.
                        try:
                            df1 = prepare_market_data()
                            if isinstance(df1, pd.DataFrame) and not df1.empty:
                                data_by_symbol[sym0] = df1
                        except REAL_DAILY_BACKTEST_PREPARE_MARKET_DATA_EXCEPTIONS:
                            pass
        except REAL_DAILY_BACKTEST_PREPARE_MARKET_DATA_EXCEPTIONS:
            pass

        trading_dates = self._resolve_trading_dates(
            data_by_symbol=data_by_symbol,
            config=config,
            require_calendar_alignment=(len(universe) > 1),
        )

        venue = PaperTradingVenue(
            name=f"real_daily_backtest:{default_symbol}",
            config=dict(self._build_venue_config(config)),
        )
        if isinstance(initial_account_snapshot, dict) and initial_account_snapshot:
            self._seed_portfolio_from_account_snapshot(
                venue=venue,
                snapshot=initial_account_snapshot,
            )

        portfolio_history: list[BacktestPortfolioHistoryRow] = []
        trade_history: list[BacktestTradeHistoryRow] = []
        order_history: list[BacktestOrderHistoryRow] = []
        cash_events_applied: list[BacktestCashEventRow] = []
        seen_order_ids: set[str] = set()
        daily_returns: list[float] = []

        pending_orders: list[OrderRequest] = []
        prev_value: float | None = None

        for idx, dt in enumerate(trading_dates):
            # --- 1) Execute pending orders at today's open (T+1 open from previous signal) ---
            exec_dt = datetime.combine(dt.date(), policy.execution_time)
            venue.set_time(exec_dt)

            # Apply cash events for today's trading date (facts-only, deterministic).
            if cash_events_by_date:
                day_key = dt.date().isoformat()
                rows = cash_events_by_date.get(day_key) or []
                for ev in rows:
                    try:
                        typ = str(ev.get("type") or "").strip().lower()
                        amt = float(ev.get("amount") or 0.0)
                    except (TypeError, ValueError, AttributeError, OverflowError):
                        continue
                    if amt <= 0.0:
                        continue
                    if typ == "deposit":
                        venue.portfolio.cash += float(amt)
                    elif typ == "withdraw":
                        venue.portfolio.cash -= float(amt)
                    else:
                        continue
                    cash_events_applied.append(
                        {
                            "date": day_key,
                            "type": typ,
                            "amount": float(amt),
                            "event_id": ev.get("event_id"),
                        }
                    )

            if idx > 0:
                prev_dt = trading_dates[idx - 1]
                prev_close_map: dict[str, float] = {}
                for sym in universe:
                    prev_bar = self._market_bar_for_date(data_by_symbol[sym], prev_dt)
                    prev_close_map[sym] = self._bar_float(prev_bar, "close")
                venue.set_previous_close_prices(prev_close_map)

            # Inject real price limits and suspension data for today.
            td_yyyymmdd = dt.strftime("%Y%m%d")
            venue.update_price_limits(self._load_stk_limit_snapshot(td_yyyymmdd))
            venue.update_suspended_stocks(self._load_suspend_snapshot(td_yyyymmdd))

            # Execute pending orders (per-asset market data context for High/Low check).
            for req in pending_orders:
                asset_id = str(getattr(req, "asset_id", "") or "").strip()
                if not asset_id:
                    raise ValueError("OrderRequest missing asset_id")
                if asset_id not in data_by_symbol:
                    raise ValueError(f"OrderRequest references asset outside universe: {asset_id}")

                bar = self._market_bar_for_date(data_by_symbol[asset_id], dt)
                venue.update_market_data(
                    {
                        "symbol": asset_id,
                        "open": self._bar_float(bar, "open"),
                        "high": self._bar_float(bar, "high"),
                        "low": self._bar_float(bar, "low"),
                        "close": self._bar_float(bar, "close"),
                        "volume": self._bar_float(bar, "volume", default=0.0),
                    }
                )
                order = self._make_order_from_request(
                    req,
                    symbol=asset_id,
                    open_price=self._bar_float(bar, "open"),
                    ts=exec_dt,
                )
                oid = venue.send_order(order)
                try:
                    if oid not in seen_order_ids:
                        o = venue.orders.get(str(oid))
                        if o is not None:
                            seen_order_ids.add(str(oid))
                            od = o.to_dict()
                            od.setdefault("engine_trading_date", dt.date().isoformat())
                            order_history.append(od)
                except REAL_DAILY_BACKTEST_FACTS_ONLY_EXCEPTIONS:
                    # facts-only best effort: do not affect trading semantics
                    pass

            # Collect any new trades created today.
            if venue.trades:
                new_trades = venue.trades[len(trade_history) :]
                for t in new_trades:
                    td = t.to_dict()
                    td.setdefault("timestamp", td.get("execution_time"))
                    td.setdefault("action", str(getattr(t.order, "side", "") or ""))
                    trade_history.append(td)

            # --- 2) End-of-day valuation at close ---
            close_prices_raw = {sym: self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "close") for sym in universe}
            close_prices, valuation_events = self._apply_delisting_valuation_policy(
                venue=venue,
                close_prices=close_prices_raw,
                valuation_date=dt.date(),
                policy=delisting_valuation_policy,
            )
            delisting_valuation_events.extend(valuation_events)
            value_dt = self._compute_portfolio_value_multi(venue=venue, close_prices=close_prices)
            if prev_value is not None and prev_value > 0.0:
                daily_returns.append((value_dt / prev_value) - 1.0)
            prev_value = value_dt

            portfolio_history.append(
                {
                    "date": dt.date().isoformat(),
                    "timestamp": datetime.combine(dt.date(), policy.valuation_time).isoformat(),
                    "portfolio_value": value_dt,
                    "cash": venue.portfolio.get_cash(),
                    "positions": {sym: venue.portfolio.get_total_position(sym) for sym in universe},
                }
            )

            # --- 3) Generate signals at today's close; prepare pending orders for next open ---
            if idx >= len(trading_dates) - 1:
                pending_orders = []
                continue

            # Portfolio snapshot for strategy adaptation (facts-only; deterministic).
            # This enables portfolio-aware policies (e.g., turnover/cash budgets) without
            # changing default behavior for strategies that do not accept this argument.
            cost_price_by_symbol: dict[str, float] = {}
            try:
                lots_map = getattr(venue.portfolio, "positions", None)
                if isinstance(lots_map, dict):
                    for sym, lots in lots_map.items():
                        if not sym or not isinstance(lots, list):
                            continue
                        qty_sum = 0.0
                        cost_sum = 0.0
                        for lot in lots:
                            try:
                                qty = float(getattr(lot, "quantity", 0.0) or 0.0)
                                cp = float(getattr(lot, "cost_price", 0.0) or 0.0)
                            except (TypeError, ValueError, AttributeError, OverflowError):
                                continue
                            if qty <= 0.0 or cp <= 0.0:
                                continue
                            qty_sum += qty
                            cost_sum += qty * cp
                        if qty_sum > 0.0:
                            cost_price_by_symbol[str(sym)] = float(cost_sum / qty_sum)
            except REAL_DAILY_BACKTEST_FACTS_ONLY_EXCEPTIONS:
                cost_price_by_symbol = {}

            portfolio_snapshot: PortfolioSnapshot = {
                "cash": float(venue.portfolio.get_cash()),
                "total_value": float(value_dt),
                "positions": {sym: float(venue.portfolio.get_total_position(sym)) for sym in universe},
                "cost_price_by_symbol": dict(cost_price_by_symbol),
            }

            snapshot: dict[str, MarketBarSnapshot] = {
                sym: {
                    "open": self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "open"),
                    "high": self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "high"),
                    "low": self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "low"),
                    "close": self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "close"),
                    "last_price": self._bar_float(self._market_bar_for_date(data_by_symbol[sym], dt), "close"),
                }
                for sym in universe
            }
            # market_data 形态：单标的保持 DataFrame，多标的提供 dict[symbol, DataFrame]
            market_data_slice: pd.DataFrame | dict[str, pd.DataFrame]
            if len(universe) == 1:
                only = universe[0]
                market_data_slice = data_by_symbol[only].loc[:dt]
            else:
                market_data_slice = {sym: data_by_symbol[sym].loc[:dt] for sym in universe}

            target_positions = self._generate_target_positions(
                config=config,
                symbol=default_symbol,
                strategy_instance=strategy_instance,
                as_of=dt,
                market_data=market_data_slice,
                market_snapshot=snapshot,
                portfolio_snapshot=portfolio_snapshot,
            )
            self._ensure_targets_within_universe(target_positions, universe=universe)
            signals = self._to_signals(default_symbol, target_positions)

            latest_market_data: MarketSnapshot = {
                sym: {
                    "close": float(snapshot[sym]["close"]),
                    "last_price": float(snapshot[sym]["close"]),
                    "open": float(snapshot[sym]["open"]),
                }
                for sym in universe
            }
            pending_orders = signal_converter.convert(
                signals,
                portfolio=cast(IPortfolio, venue.portfolio),
                latest_market_data=latest_market_data,
            )

        # Facts-only: surface best-effort perf diagnostics for evidence tools.
        precompute_facts: dict[str, object] | None = None
        try:
            get_precompute_perf_facts = (
                _callable_attr(strategy_instance, "get_precompute_perf_facts")
                if strategy_instance is not None
                else None
            )
            if get_precompute_perf_facts is not None:
                pf = get_precompute_perf_facts()
                precompute_facts = {str(k): v for k, v in pf.items()} if isinstance(pf, Mapping) else None
        except REAL_DAILY_BACKTEST_FACTS_ONLY_EXCEPTIONS:
            precompute_facts = None

        return {
            "engine": "real_daily_backtest",
            "record_type": "real_backtest",
            "is_stub": False,
            "config_snapshot": {
                "commission": float(getattr(config, "commission", 0.0) or 0.0),
                "slippage": float(getattr(config, "slippage", 0.0) or 0.0),
                "signal_converter": {
                    "price_field": str(getattr(signal_converter, "price_field", "") or ""),
                    "min_trade_value": float(
                        getattr(signal_converter, "min_trade_value", 0.0) or 0.0
                    ),
                },
                "policy": {
                    "execution_time": policy.execution_time.isoformat(),
                    "valuation_time": policy.valuation_time.isoformat(),
                },
            },
            "symbol": default_symbol,
            "universe": universe,
            "start_date": str(getattr(config, "start_date", "") or ""),
            "end_date": str(getattr(config, "end_date", "") or ""),
            "initial_capital": float(getattr(config, "initial_capital", 0.0) or 0.0),
            "daily_returns": daily_returns,
            "portfolio_history": portfolio_history,
            "trade_history": trade_history,
            "order_history": order_history,
            "cash_events_applied": cash_events_applied,
            "risk_free_rate": float(getattr(config, "risk_free_rate", 0.0) or 0.0),
            "strategy_name": self._strategy_name(strategy_instance),
            "engine_facts": {
                "precompute": precompute_facts,
                "adjustment": adjustment_facts,
                "delisting": delisting_facts,
                "delisting_valuation": self._build_delisting_valuation_facts(delisting_valuation_events),
            },
        }

    # --- Market data loading / normalisation ---

    def _load_market_data(self, config: EvaluationConfig) -> pd.DataFrame:
        mgr = get_local_unified_data_manager()
        df = mgr.get_stock_data(
            symbol=str(getattr(config, "symbol", "") or ""),
            start_date=str(getattr(config, "start_date", "") or "") or None,
            end_date=str(getattr(config, "end_date", "") or "") or None,
        )
        if df is None:
            raise ValueError("Failed to load market data via UnifiedDataManager")
        return df

    def _try_load_market_data_direct_local_csv(self, *, symbol: str) -> pd.DataFrame | None:
        """Best-effort direct local SSOT read for stock_daily CSV.

        Rationale:
        - Keeps the backtest engine deterministic and local-only.
        - Avoids rare order-dependent behavior when UnifiedDataManager internals are influenced by other tests.
        - This is a fallback only; primary path remains UnifiedDataManager(local_ssot).
        """
        sym = str(symbol or "").strip()
        if not sym:
            return None
        try:
            pm = PathManager()
            raw = pm.get_data_dir("raw")
            fp = raw / "stock" / "stock_daily" / "symbol" / f"{sym}_stock_daily.csv"
            if not fp.exists():
                return None
            try:
                df = pd.read_csv(fp, dtype={"trade_date": "string", "symbol": "string"})
            except REAL_DAILY_BACKTEST_CSV_READ_EXCEPTIONS:
                df = pd.read_csv(fp)
            return df if isinstance(df, pd.DataFrame) and not df.empty else None
        except REAL_DAILY_BACKTEST_CSV_READ_EXCEPTIONS:
            return None

    def _normalise_market_data(self, df: pd.DataFrame, *, symbol: str) -> pd.DataFrame:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return pd.DataFrame()

        data = df.copy()

        if "symbol" in data.columns:
            try:
                data = data[data["symbol"].astype(str) == str(symbol)]
            except (TypeError, ValueError, AttributeError):
                # If filtering fails, keep original data and let downstream validation raise.
                pass

        # Determine date column / index.
        if "date" in data.columns:
            data["date"] = pd.to_datetime(data["date"], errors="coerce")
            data = data.dropna(subset=["date"]).set_index("date")
        elif "trade_date" in data.columns:
            data["trade_date"] = pd.to_datetime(data["trade_date"], errors="coerce")
            data = data.dropna(subset=["trade_date"]).set_index("trade_date")
        elif "timestamp" in data.columns:
            data["timestamp"] = pd.to_datetime(data["timestamp"], errors="coerce")
            data = data.dropna(subset=["timestamp"]).set_index("timestamp")
        else:
            if not isinstance(data.index, pd.DatetimeIndex):
                raise ValueError("Market data requires a date column or DatetimeIndex")

        required = {"open", "high", "low", "close"}
        if not required.issubset(set(data.columns)):
            missing = sorted(required - set(data.columns))
            raise ValueError(f"Market data missing required columns: {missing}")

        for col in ["open", "high", "low", "close", "volume"]:
            if col not in data.columns:
                if col == "volume":
                    data["volume"] = 0.0
                    continue
            data[col] = pd.to_numeric(data[col], errors="coerce")

        data = data.dropna(subset=["open", "high", "low", "close"])
        data = data.sort_index()
        try:
            data.index = pd.DatetimeIndex(pd.to_datetime(data.index, errors="coerce")).normalize()
            valid_index = pd.notna(data.index)
            data = data.loc[valid_index]
        except (TypeError, ValueError, AttributeError):
            pass

        return data

    def _apply_date_window(self, df: pd.DataFrame, *, config: EvaluationConfig) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame()

        start_date = str(getattr(config, "start_date", "") or "").strip()
        end_date = str(getattr(config, "end_date", "") or "").strip()

        out = df
        try:
            if start_date:
                start_ts = pd.to_datetime(start_date, errors="coerce")
                if pd.notna(start_ts):
                    out = out[out.index >= start_ts]
            if end_date:
                end_ts = pd.to_datetime(end_date, errors="coerce")
                if pd.notna(end_ts):
                    out = out[out.index <= end_ts]
        except (TypeError, ValueError, AttributeError):
            # Defensive: keep original if windowing fails
            return df

        return out

    # --- Signal generation / adaptation ---

    def _generate_target_positions(
        self,
        *,
        config: EvaluationConfig,
        symbol: str,
        strategy_instance: object | None,
        as_of: pd.Timestamp,
        market_data: pd.DataFrame | dict[str, pd.DataFrame],
        market_snapshot: dict[str, MarketBarSnapshot],
        portfolio_snapshot: PortfolioSnapshot | None = None,
    ) -> dict[str, float]:
        if strategy_instance is None:
            raw_strategy_config = config.strategy_config if isinstance(config.strategy_config, dict) else {}
            target = self._safe_float(raw_strategy_config.get("target_position", 1.0) or 1.0)
            return {symbol: self._clamp_long_only(target)}

        # Preferred interface: BaseStrategy.generate_signals(timestamp, market_snapshot, market_data, portfolio_snapshot)
        # Backward compatible:
        # - generate_signals(timestamp, market_snapshot, market_data)
        # - generate_signals(market_data)
        generate_signals = _callable_attr(strategy_instance, "generate_signals")
        generate_trading_signals = _callable_attr(strategy_instance, "generate_trading_signals")
        if generate_signals is not None:
            try:
                out = generate_signals(
                    as_of.to_pydatetime(), market_snapshot, market_data, portfolio_snapshot
                )
            except TypeError:
                try:
                    out = generate_signals(as_of.to_pydatetime(), market_snapshot, market_data)
                except TypeError:
                    # Fallback: generate_signals(market_data)
                    out = generate_signals(market_data)
        elif generate_trading_signals is not None:
            out = generate_trading_signals(market_data)
        else:
            raise ValueError("strategy_instance does not provide a supported signal method")

        return self._coerce_target_positions(out, symbol=symbol)

    def _coerce_target_positions(self, obj: object, *, symbol: str) -> dict[str, float]:
        # dict[str, float]
        if isinstance(obj, dict):
            # Single-asset style: {"position": 0.1} / {"target_position": 0.1}
            if "target_position" in obj or "position" in obj:
                val = obj.get("target_position", obj.get("position", 0.0))
                try:
                    return {symbol: self._clamp_long_only(self._safe_float(val))}
                except (TypeError, ValueError, OverflowError):
                    return {symbol: 0.0}

            out: dict[str, float] = {}
            for k, v in obj.items():
                # dict[str, dict] with target_position
                if isinstance(v, dict) and "target_position" in v:
                    try:
                        out[str(k)] = float(v.get("target_position", 0.0) or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        out[str(k)] = 0.0
                else:
                    try:
                        out[str(k)] = float(v or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        out[str(k)] = 0.0
            return self._normalise_long_only_weights(out)

        # list[Signal] or list[dict]
        if isinstance(obj, list):
            list_out: dict[str, float] = {}
            for item in obj:
                if isinstance(item, Signal):
                    list_out[item.symbol] = float(item.target_position)
                    continue
                if isinstance(item, dict):
                    sym = item.get("symbol") or item.get("asset_id") or symbol
                    try:
                        list_out[str(sym)] = float(item.get("target_position", 0.0) or 0.0)
                    except (TypeError, ValueError, OverflowError):
                        list_out[str(sym)] = 0.0
            return self._normalise_long_only_weights(list_out)

        raise ValueError("Unsupported signal output type for backtest engine")

    def _normalise_long_only_weights(self, weights: dict[str, float]) -> dict[str, float]:
        cleaned: dict[str, float] = {str(k): self._clamp_long_only(v) for k, v in (weights or {}).items()}
        total = sum(cleaned.values())
        if total <= 0.0:
            return {k: 0.0 for k in cleaned}
        if total <= 1.0 + 1e-9:
            return cleaned
        scale = 1.0 / total
        return {k: v * scale for k, v in cleaned.items()}

    def _to_signals(self, default_symbol: str, target_positions: dict[str, float]) -> list[Signal]:
        return [Signal(symbol=str(sym or default_symbol), target_position=float(w)) for sym, w in target_positions.items()]

    def _clamp_long_only(self, value: float) -> float:
        try:
            v = float(value)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        if v <= 0.0:
            return 0.0
        return min(v, 1.0)

    # --- Execution helpers ---

    def _build_venue_config(self, config: EvaluationConfig) -> BacktestVenueConfig:
        commission = float(getattr(config, "commission", 0.0) or 0.0)
        slippage = float(getattr(config, "slippage", 0.0) or 0.0)
        return {
            "initial_capital": float(getattr(config, "initial_capital", 0.0) or 0.0),
            "fee": {"model": "ConstantFeeModel", "params": {"fee_rate": commission}},
            "slippage": {"model": "ConstantSlippageModel", "params": {"slippage_bps": slippage * 10000.0}},
        }

    def _seed_portfolio_from_account_snapshot(
        self,
        *,
        venue: PaperTradingVenue,
        snapshot: BacktestInitialAccountSnapshot,
    ) -> None:
        cash = self._safe_float(snapshot.get("cash"))
        total_value = self._safe_float(snapshot.get("current_portfolio_value"))
        seed_capital = total_value if total_value > 0.0 else cash
        venue.portfolio.reset(seed_capital)
        venue.portfolio.set_cash(cash)

        as_of_date = self._parse_snapshot_date(snapshot.get("as_of_date"))
        raw_positions = snapshot.get("positions")
        positions = raw_positions if isinstance(raw_positions, dict) else {}
        for symbol, row in positions.items():
            symbol_text = str(symbol or "").strip()
            if not symbol_text:
                continue
            lots = self._extract_position_lots_from_snapshot_row(
                row=row,
                as_of_date=as_of_date,
            )
            if lots:
                for lot in lots:
                    venue.portfolio.add_position_lot(
                        asset_id=symbol_text,
                        quantity=float(lot["quantity"]),
                        cost_price=float(lot["cost_price"]),
                        purchase_date=lot["purchase_date"],
                    )
                continue

            if not isinstance(row, dict):
                qty = self._safe_float(row)
                cost_price = 0.0
            else:
                qty = max(
                    self._safe_float(row.get("shares")),
                    self._safe_float(row.get("shares_total")),
                )
                cost_price = self._safe_float(row.get("cost_price"))
            if qty <= 0.0:
                continue
            venue.portfolio.add_position_lot(
                asset_id=symbol_text,
                quantity=float(qty),
                cost_price=float(cost_price),
                purchase_date=as_of_date,
            )

    def _extract_position_lots_from_snapshot_row(
        self,
        *,
        row: object,
        as_of_date: date,
    ) -> list[BacktestPositionLotInput]:
        if not isinstance(row, dict):
            return []
        raw_seat_holdings = row.get("seat_holdings")
        seat_holdings = raw_seat_holdings if isinstance(raw_seat_holdings, list) else []
        out: list[BacktestPositionLotInput] = []
        for holding in seat_holdings:
            if not isinstance(holding, dict):
                continue
            raw_purchase_lots = holding.get("purchase_lots")
            purchase_lots = raw_purchase_lots if isinstance(raw_purchase_lots, list) else []
            for lot in purchase_lots:
                if not isinstance(lot, dict):
                    continue
                qty = self._safe_float(lot.get("quantity"))
                if qty <= 0.0:
                    continue
                cost_price = self._safe_float(lot.get("cost_price"))
                purchase_date = self._parse_snapshot_date(lot.get("buy_date"), default=as_of_date)
                out.append(
                    {
                        "quantity": float(qty),
                        "cost_price": float(cost_price),
                        "purchase_date": purchase_date,
                    }
                )
        return out

    def _parse_snapshot_date(self, value: object, *, default: date | None = None) -> date:
        text = str(value or "").strip()
        if text:
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                pass
        if default is not None:
            return default
        return date(1970, 1, 1)

    def _safe_float(self, value: object) -> float:
        try:
            if value is None or value == "":
                return 0.0
            return float(cast(str | int | float, value))
        except (TypeError, ValueError, OverflowError):
            return 0.0

    def _bar_float(self, row: pd.Series, key: str, *, default: float | None = None) -> float:
        value = row.get(key, default)
        if isinstance(value, pd.Series):
            value = value.iloc[0] if not value.empty else default
        if value is None:
            if default is None:
                raise ValueError(f"Market data missing scalar field: {key}")
            return float(default)
        return self._safe_float(value)

    def _market_bar_for_date(self, df: pd.DataFrame, dt: pd.Timestamp) -> pd.Series:
        row = df.loc[dt]
        if isinstance(row, pd.DataFrame):
            if row.empty:
                raise ValueError(f"Market data missing bar for date: {dt}")
            return row.iloc[0]
        return row

    def _make_order_from_request(
        self,
        req: OrderRequest,
        *,
        symbol: str,
        open_price: float,
        ts: datetime,
    ) -> PaperTradingOrder:
        side = "buy" if req.side == OrderSide.BUY else "sell"
        asset_id = str(getattr(req, "asset_id", "") or symbol)
        return PaperTradingOrder(
            asset_id=asset_id,
            quantity=float(req.quantity),
            limit_price=float(open_price),
            order_type="limit",
            side=side,
            timestamp=ts,
        )

    def _compute_portfolio_value(self, *, venue: PaperTradingVenue, symbol: str, close_price: float) -> float:
        cash = float(venue.portfolio.get_cash())
        qty = float(venue.portfolio.get_total_position(symbol))
        return cash + qty * float(close_price)

    def _compute_portfolio_value_multi(self, *, venue: PaperTradingVenue, close_prices: dict[str, float]) -> float:
        cash = float(venue.portfolio.get_cash())
        total = cash
        for sym, price in (close_prices or {}).items():
            qty = float(venue.portfolio.get_total_position(sym))
            total += qty * float(price)
        return float(total)

    def _apply_delisting_valuation_policy(
        self,
        *,
        venue: PaperTradingVenue,
        close_prices: dict[str, float],
        valuation_date: date,
        policy: dict[str, DelistingValuationPolicyRow],
    ) -> tuple[dict[str, float], list[dict[str, object]]]:
        """Conservative valuation: explicitly delisted held shares are worth zero after delist_date.

        This is valuation-only. It does not fabricate sell trades or mutate portfolio lots.
        """
        adjusted = dict(close_prices or {})
        events: list[dict[str, object]] = []
        if not policy:
            return adjusted, events

        for sym, row in policy.items():
            delist_date = row["delist_date"]
            if valuation_date < delist_date:
                continue
            qty = float(venue.portfolio.get_total_position(sym))
            if qty <= 0.0:
                continue
            previous_price = float(adjusted.get(sym) or 0.0)
            if previous_price <= 0.0:
                continue
            adjusted[sym] = 0.0
            events.append(
                {
                    "date": valuation_date.isoformat(),
                    "symbol": str(sym),
                    "quantity": float(qty),
                    "previous_close_price": float(previous_price),
                    "valuation_price": 0.0,
                    "impact_value": float(qty * previous_price),
                    "delist_date": delist_date.isoformat(),
                    "list_status": str(row.get("list_status") or ""),
                    "method": "explicit_delist_date_zero_valuation",
                    "facts_only": True,
                }
            )
        return adjusted, events

    @staticmethod
    def _build_delisting_valuation_facts(events: list[dict[str, object]]) -> dict[str, object]:
        affected_symbols = sorted({str(row.get("symbol") or "") for row in events if str(row.get("symbol") or "").strip()})
        impact_total = 0.0
        for row in events:
            try:
                raw_impact = row.get("impact_value")
                if isinstance(raw_impact, (str, bytes, bytearray, int, float)):
                    impact_total += float(raw_impact)
            except (TypeError, ValueError, OverflowError):
                continue
        return {
            "status": "applied" if events else "none",
            "method": "explicit_delist_date_zero_valuation",
            "event_count": int(len(events)),
            "affected_count": int(len(affected_symbols)),
            "affected_symbols_sample": affected_symbols[:10],
            "impact_value_total": float(impact_total),
            "events_sample": events[:10],
            "facts_only": True,
        }

    def _resolve_universe(self, config: EvaluationConfig) -> list[str]:
        for src in (
            getattr(config, "strategy_config", None),
            getattr(config, "evaluator_specific_config", None),
            getattr(config, "metadata", None),
        ):
            if isinstance(src, dict):
                u = src.get("universe") or src.get("universe_symbols")
                if isinstance(u, (list, tuple)) and u:
                    return ensure_universe_ready(u)
        sym = str(getattr(config, "symbol", "") or "").strip()
        if sym:
            return [sym]
        return []

    def _resolve_trading_dates(
        self,
        *,
        data_by_symbol: dict[str, pd.DataFrame],
        config: EvaluationConfig,
        require_calendar_alignment: bool,
    ) -> list[pd.Timestamp]:
        if not data_by_symbol:
            return []

        if not require_calendar_alignment:
            # 单标的：以该标的实际数据为准（允许不依赖交易日历）
            sym = sorted(data_by_symbol.keys())[0]
            df = data_by_symbol[sym]
            return [pd.Timestamp(x) for x in df.index.to_list()]

        # 多标的：强制使用统一交易日历对齐，并要求每个标的覆盖每个交易日（缺失即失败）
        start_date = str(getattr(config, "start_date", "") or "").strip()
        end_date = str(getattr(config, "end_date", "") or "").strip()
        dates = ensure_trading_calendar_ready(
            start_date=start_date,
            end_date=end_date,
            context={"engine": "RealDailyBacktestEngine", "stage": "resolve_trading_dates"},
        )
        return [pd.to_datetime(d, errors="raise") for d in dates]

    def _ensure_targets_within_universe(self, target_positions: dict[str, float], *, universe: list[str]) -> None:
        allowed = set(str(s) for s in (universe or []))
        extra = sorted([str(k) for k in (target_positions or {}).keys() if str(k) not in allowed])
        if extra:
            raise DataReadinessError(
                DataReadinessIssue(
                    code="signal_universe_mismatch",
                    message="Strategy produced target positions outside the declared universe.",
                    details={"extra_symbols": extra, "universe_size": len(universe)},
                )
            )

    def _strategy_name(self, strategy_instance: object | None) -> str:
        if strategy_instance is None:
            return "BuyAndHoldLongOnly"
        name = getattr(strategy_instance, "name", None)
        if isinstance(name, str) and name:
            return name
        return str(strategy_instance.__class__.__name__)

    @staticmethod
    def _load_stk_limit_snapshot(trade_date_yyyymmdd: str) -> dict[str, dict[str, float]]:
        # SSOT loader lives in share/utils; keep this wrapper to preserve import surface.
        return load_stk_limit_snapshot(trade_date_yyyymmdd)

    @staticmethod
    def _load_suspend_snapshot(trade_date_yyyymmdd: str) -> set[str]:
        # SSOT loader lives in share/utils; keep this wrapper to preserve import surface.
        return load_suspend_snapshot(trade_date_yyyymmdd)

    @staticmethod
    def _load_adj_factor_for_symbol(symbol: str) -> pd.DataFrame | None:
        """Load adj_factor history for a symbol from dual-storage symbol file."""
        p = Path("trad_data/unified/raw/stock/adj_factor/symbol") / f"{symbol}_adj_factor.csv"
        if not p.exists():
            return None
        try:
            df = pd.read_csv(p)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError):
            return None
        if df is None or df.empty:
            return None
        if "adj_factor" not in df.columns:
            return None
        date_col = "date" if "date" in df.columns else "trade_date"
        if date_col not in df.columns:
            return None
        # Tushare snapshots persist YYYYMMDD as integers.  Pandas otherwise treats
        # them as nanoseconds since the Unix epoch, silently flattening adjustments.
        raw_dates = df[date_col].astype("string").str.strip()
        compact_dates = raw_dates.str.replace(r"\\.0+$", "", regex=True)
        is_compact_ymd = compact_dates.str.fullmatch(r"\\d{8}", na=False)
        parsed_dates = pd.to_datetime(raw_dates, errors="coerce")
        parsed_dates.loc[is_compact_ymd] = pd.to_datetime(
            compact_dates.loc[is_compact_ymd], format="%Y%m%d", errors="coerce"
        )
        df[date_col] = parsed_dates
        df = df.dropna(subset=[date_col]).set_index(date_col).sort_index()
        return df

    def _apply_adj_factor(
        self, data_by_symbol: dict[str, pd.DataFrame]
    ) -> tuple[dict[str, pd.DataFrame], dict[str, object]]:
        """Apply forward-adjustment (前复权) to OHLC prices using adj_factor.

        Formula: adj_price = price * (adj_factor / latest_adj_factor)
        Graceful: if adj_factor data is unavailable for a symbol, keep raw prices.
        """
        result: dict[str, pd.DataFrame] = {}
        applied_symbols: list[str] = []
        missing_symbols: list[str] = []
        invalid_symbols: list[str] = []
        for sym, df in data_by_symbol.items():
            adj_df = self._load_adj_factor_for_symbol(sym)
            if adj_df is None or adj_df.empty or "adj_factor" not in adj_df.columns:
                result[sym] = df
                missing_symbols.append(str(sym))
                continue

            try:
                latest_factor = float(adj_df["adj_factor"].iloc[-1])
            except (TypeError, ValueError, OverflowError):
                result[sym] = df
                invalid_symbols.append(str(sym))
                continue
            if latest_factor <= 0:
                result[sym] = df
                invalid_symbols.append(str(sym))
                continue

            adjusted = df.copy()
            # Align adj_factor to market data dates via reindex (forward-fill).
            adj_series = adj_df["adj_factor"].reindex(adjusted.index, method="ffill")
            ratio = adj_series / latest_factor

            for col in ("open", "high", "low", "close"):
                if col in adjusted.columns:
                    adjusted[col] = (adjusted[col] * ratio).round(4)

            result[sym] = adjusted
            applied_symbols.append(str(sym))
        facts: dict[str, object] = {
            "status": "ok" if not missing_symbols and not invalid_symbols else "partial",
            "method": "adj_factor_forward_adjustment",
            "applied_count": int(len(applied_symbols)),
            "missing_count": int(len(missing_symbols)),
            "invalid_count": int(len(invalid_symbols)),
            "applied_symbols_sample": applied_symbols[:10],
            "missing_symbols_sample": missing_symbols[:10],
            "invalid_symbols_sample": invalid_symbols[:10],
        }
        return result, facts

    @staticmethod
    def _date_text_to_yyyymmdd(value: object) -> str:
        raw = str(value or "").strip()
        if len(raw) == 8 and raw.isdigit():
            return raw
        try:
            dt = pd.to_datetime(raw, errors="coerce")
        except (TypeError, ValueError, OverflowError):
            return ""
        if pd.isna(dt):
            return ""
        return pd.Timestamp(dt).strftime("%Y%m%d")

    @staticmethod
    def _parse_stock_basic_snapshot_yyyymmdd(path: Path) -> str:
        name = path.name
        if not name.startswith("stock_basic_") or not name.endswith(".csv"):
            return ""
        ymd = name[len("stock_basic_") : -len(".csv")][:8]
        return ymd if len(ymd) == 8 and ymd.isdigit() else ""

    @classmethod
    def _load_stock_lifecycle_snapshot(
        cls,
        *,
        as_of_yyyymmdd: str,
    ) -> tuple[pd.DataFrame, dict[str, object]]:
        basic_dir = PathManager().get_data_dir("raw") / "stock" / "basic"
        diag: dict[str, object] = {
            "status": "missing",
            "dir": str(basic_dir).replace("\\", "/"),
            "path": "",
            "as_of_yyyymmdd": str(as_of_yyyymmdd or ""),
        }
        if not as_of_yyyymmdd or not basic_dir.exists():
            return pd.DataFrame(), diag

        candidates: list[tuple[str, Path]] = []
        for path in basic_dir.glob("stock_basic_*.csv"):
            ymd = cls._parse_stock_basic_snapshot_yyyymmdd(path)
            if ymd and ymd <= as_of_yyyymmdd:
                candidates.append((ymd, path))
        if not candidates:
            return pd.DataFrame(), diag

        snapshot_yyyymmdd, path = sorted(candidates, key=lambda x: x[0])[-1]
        try:
            df = pd.read_csv(path)
        except REAL_DAILY_BACKTEST_CSV_READ_EXCEPTIONS:
            return pd.DataFrame(), diag

        if df is None or df.empty:
            return pd.DataFrame(), diag

        diag.update(
            {
                "status": "ok",
                "path": str(path).replace("\\", "/"),
                "snapshot_yyyymmdd": str(snapshot_yyyymmdd),
            }
        )
        return df, diag

    @classmethod
    def _build_delisting_facts(
        cls,
        *,
        universe: list[str],
        as_of_yyyymmdd: str,
    ) -> dict[str, object]:
        df, source = cls._load_stock_lifecycle_snapshot(as_of_yyyymmdd=as_of_yyyymmdd)
        facts: dict[str, object] = {
            "status": "missing",
            "source": dict(source),
            "affected_count": 0,
            "affected_symbols_sample": [],
            "unknown_count": int(len(universe)),
            "unknown_symbols_sample": list(universe)[:10],
        }
        if df.empty:
            return facts

        symbol_col = "ts_code" if "ts_code" in df.columns else "symbol" if "symbol" in df.columns else ""
        if not symbol_col:
            facts["status"] = "missing_symbol_column"
            return facts

        rows: dict[str, dict[str, object]] = {}
        for raw_row in df.to_dict(orient="records"):
            row = {str(k): v for k, v in raw_row.items()}
            sym = str(row.get(symbol_col) or "").strip()
            if sym:
                rows[sym] = row

        affected: list[str] = []
        unknown: list[str] = []
        for sym in universe:
            lifecycle_row = rows.get(str(sym))
            if lifecycle_row is None:
                unknown.append(str(sym))
                continue

            list_status = str(lifecycle_row.get("list_status") or "").strip().upper()
            delist_raw = lifecycle_row.get("delist_date")
            delist_text = str(delist_raw or "").strip().lower()
            has_delist_date = delist_raw is not None and delist_text not in _EMPTY_TEXT_TOKENS
            inactive = bool(list_status and list_status not in {"L"} and list_status.lower() not in _EMPTY_TEXT_TOKENS)
            if inactive or has_delist_date:
                affected.append(str(sym))

        facts.update(
            {
                "status": "ok",
                "affected_count": int(len(affected)),
                "affected_symbols_sample": affected[:10],
                "unknown_count": int(len(unknown)),
                "unknown_symbols_sample": unknown[:10],
            }
        )
        return facts

    @classmethod
    def _build_delisting_valuation_policy(
        cls,
        *,
        universe: list[str],
        as_of_yyyymmdd: str,
    ) -> dict[str, DelistingValuationPolicyRow]:
        df, _source = cls._load_stock_lifecycle_snapshot(as_of_yyyymmdd=as_of_yyyymmdd)
        if df.empty:
            return {}

        symbol_col = "ts_code" if "ts_code" in df.columns else "symbol" if "symbol" in df.columns else ""
        if not symbol_col:
            return {}

        allowed = {str(sym) for sym in universe}
        out: dict[str, DelistingValuationPolicyRow] = {}
        for raw_row in df.to_dict(orient="records"):
            row = {str(k): v for k, v in raw_row.items()}
            sym = str(row.get(symbol_col) or "").strip()
            if sym not in allowed:
                continue
            delist_raw = row.get("delist_date")
            delist_text = str(delist_raw or "").strip().lower()
            if delist_raw is None or delist_text in _EMPTY_TEXT_TOKENS:
                continue
            ymd = cls._date_text_to_yyyymmdd(delist_raw)
            if not ymd:
                continue
            try:
                delist_date = date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:8]))
            except ValueError:
                continue
            out[sym] = {
                "delist_date": delist_date,
                "list_status": str(row.get("list_status") or "").strip().upper(),
            }
        return out


__all__ = ["RealDailyBacktestEngine", "BacktestRunPolicy"]
