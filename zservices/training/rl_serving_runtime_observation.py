"""
文件路径：zservices/training/rl_serving_runtime_observation.py
文件名：rl_serving_runtime_observation.py
文件职责：
- 为 trader RL incumbent serving 提供 live seat state -> observation 注入 helper；
- 处理请求日行情准备、席位状态投影、持仓/T+1 复原与 active symbols 选择；
- 不直接加载模型，不直接生成交易信号。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import timedelta
from typing import Protocol

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import (
    D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
    D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION, get_buy_quantity_rule
from strategies.ai_traders.trader_stable_observation import D1_CYQ_FEATURE_NAMES
from zservices.training.rl_training_runtime_market_env import (
    _align_symbol_map_to_market_calendar,
    _build_training_market_calendar_frame,
)
from zservices.training.rl_training_runtime_observation import _DEFAULT_SEAT_SYMBOL_COUNT
from zservices.training.rl_training_runtime_observation_helpers import (
    order_held_symbols_by_open_lots as _order_held_symbols_by_open_lots,
    project_held_first_active_symbols as _project_active_symbols,
)
from zservices.training.rl_training_runtime_schedule import (
    validate_evaluation_risk_config_snapshot,
    validate_training_policy_config_snapshot,
)

READONLY_SERVING_OBSERVATION_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
    IndexError,
)
JsonDict = dict[str, object]

_RESEARCH_ONLY_OVERRIDE_REGISTRY_FILENAME = "trader_rl_serving_registry_override.json"
_BOUND_SERVING_RISK_SNAPSHOT: ContextVar[JsonDict | None] = ContextVar("bound_serving_risk_snapshot", default=None)
_BOUND_SERVING_POLICY_SNAPSHOT: ContextVar[JsonDict | None] = ContextVar("bound_serving_policy_snapshot", default=None)


def capture_initial_policy_config_snapshot() -> tuple[JsonDict, JsonDict]:
    """Capture the same stop-loss policy source used by an unbound environment."""
    from zservices.trading.trading_policy_service import load_policy_config_snapshot

    config, diagnostic = load_policy_config_snapshot()
    canonical = json.dumps(config, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    load_diag = diagnostic.get("load_diag")
    load_diag = dict(load_diag) if isinstance(load_diag, Mapping) else {}
    raw_schema_version = config.get("schema_version")
    try:
        policy_schema_version = (
            int(raw_schema_version)
            if isinstance(raw_schema_version, int | float | str | bytes | bytearray)
            else 1
        )
    except (TypeError, ValueError, OverflowError):
        policy_schema_version = 1
    snapshot: JsonDict = {
        "schema_version": 1, "status": "ready", "config": deepcopy(config),
        "config_sha256": hashlib.sha256(canonical).hexdigest(),
        "source": str(diagnostic.get("source") or "built_in_baseline_defaults"),
        "load_status": str(load_diag.get("status") or "unknown"),
        "load_reason": str(load_diag.get("reason") or ""),
        "policy_version": str(config.get("policy_version") or ""),
        "policy_schema_version": policy_schema_version,
    }
    return validate_training_policy_config_snapshot(snapshot), snapshot


def get_bound_serving_policy_snapshot() -> JsonDict | None:
    return deepcopy(_BOUND_SERVING_POLICY_SNAPSHOT.get())


@contextmanager
def use_bound_serving_policy_snapshot(snapshot: Mapping[str, object] | None) -> Iterator[None]:
    if snapshot is None:
        yield
        return
    config = validate_training_policy_config_snapshot(snapshot)
    binding = {"schema_version": 1, "config_sha256": snapshot["config_sha256"], "config": config}
    existing = _BOUND_SERVING_POLICY_SNAPSHOT.get()
    if existing is not None and existing != binding:
        raise ValueError("policy_raw_policy_snapshot_scope_conflict")
    token = _BOUND_SERVING_POLICY_SNAPSHOT.set(binding)
    try:
        yield
    finally:
        _BOUND_SERVING_POLICY_SNAPSHOT.reset(token)


def capture_initial_risk_config_snapshot() -> tuple[JsonDict, JsonDict]:
    """Capture the same effective RiskManager input used by an unbound environment."""
    from strategies.risk.risk_manager import RiskManager

    manager = RiskManager()
    config = deepcopy(manager.config)
    if not config:
        raise ValueError("training_risk_config_snapshot_empty")
    canonical = json.dumps(config, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return config, {"schema_version": 1, "source": "RiskManager.initial_effective_config",
                    "config_sha256": hashlib.sha256(canonical).hexdigest(), "config": deepcopy(config),
                    "paper_active_override": deepcopy(manager._paper_active_override_diag)}


def get_bound_serving_risk_snapshot() -> JsonDict | None:
    return deepcopy(_BOUND_SERVING_RISK_SNAPSHOT.get())


@contextmanager
def use_bound_serving_risk_snapshot(snapshot: Mapping[str, object] | None) -> Iterator[None]:
    if snapshot is None:
        yield
        return
    config = validate_evaluation_risk_config_snapshot(snapshot)
    binding = {"schema_version": 1, "config_sha256": snapshot["config_sha256"], "config": deepcopy(config)}
    existing = _BOUND_SERVING_RISK_SNAPSHOT.get()
    if existing is not None and existing != binding:
        raise ValueError("policy_raw_risk_snapshot_scope_conflict")
    token = _BOUND_SERVING_RISK_SNAPSHOT.set(binding)
    try:
        yield
    finally:
        _BOUND_SERVING_RISK_SNAPSHOT.reset(token)


class TraderRlServingRuntimeError(RuntimeError):
    """Trader RL incumbent serving runtime error."""


def clone_symbol_to_df_frames(symbol_to_df: Mapping[str, pd.DataFrame] | None) -> dict[str, pd.DataFrame]:
    return {str(sym): value.copy(deep=True) for sym, value in dict(symbol_to_df or {}).items()
            if isinstance(value, pd.DataFrame)}


def attach_serving_stock_behavior_features(
    *, symbol_to_df: Mapping[str, pd.DataFrame], supplied_symbol_to_df: Mapping[str, pd.DataFrame],
    observation_switches: Mapping[str, object], window_size: int,
) -> dict[str, pd.DataFrame]:
    """Use the training source, preserving complete caller-bound facts without live refills."""
    if not observation_switches.get("enable_stock_behavior_features"):
        return dict(symbol_to_df)
    from strategies.ai_traders.trader_stable_observation import D1_STOCK_BEHAVIOR_FEATURE_NAMES
    from zservices.data.stock_behavior_runtime import (
        STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
        STOCK_BEHAVIOR_FEATURE_COLUMNS,
    )
    from zservices.providers.stock_behavior_provider import StockBehaviorProvider

    required = [*STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS, "ready_flag", "missing_reason"]
    consumed = [*D1_STOCK_BEHAVIOR_FEATURE_NAMES, "relative_strength_20d", "volume_ratio_10d"]
    frames: dict[str, pd.DataFrame] = {}
    provider: StockBehaviorProvider | None = None
    for symbol, source in symbol_to_df.items():
        frame = source.copy(deep=True)
        if any(name in frame.columns for name in STOCK_BEHAVIOR_FEATURE_COLUMNS):
            if not set(required).issubset(frame.columns):
                raise TraderRlServingRuntimeError(f"serving_stock_behavior_partial_input:{symbol}")
            supplied = supplied_symbol_to_df[symbol]
            if not frame.tail(max(1, window_size)).index.isin(supplied.index).all():
                raise TraderRlServingRuntimeError(f"serving_stock_behavior_frozen_dates_missing:{symbol}")
        else:
            if provider is None:
                provider = StockBehaviorProvider()
            # The observation builder can have supplied technical fallbacks.  Training uses
            # the complete provider block, so replace these only on our raw-input copy.
            frame = frame.drop(columns=[name for name in required if name in frame.columns])
            try:
                frame = provider.attach_stock_behavior_features_to_stock_df(stock_df=frame, symbol=symbol)
            except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
                raise TraderRlServingRuntimeError(f"serving_stock_behavior_source_unavailable:{symbol}") from exc
        if not set(required).issubset(frame.columns):
            raise TraderRlServingRuntimeError(f"serving_stock_behavior_columns_missing:{symbol}")
        window = frame.tail(max(1, window_size))
        values = window[consumed].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        ready = pd.to_numeric(window["ready_flag"], errors="coerce")
        real_bar = window["rl_real_trading_bar"].astype(bool)
        supplied = supplied_symbol_to_df[symbol]
        if "rl_real_trading_bar" in supplied.columns:
            real_bar = real_bar & supplied["rl_real_trading_bar"].reindex(window.index).fillna(False).astype(bool)
        complete = np.isfinite(values).all(axis=1) & ready.eq(1).to_numpy()
        known_nontrading_missing = ~real_bar.to_numpy() & np.isnan(values).all(axis=1) & ready.isna().to_numpy()
        if window.empty or not (complete | known_nontrading_missing).all():
            raise TraderRlServingRuntimeError(f"serving_stock_behavior_window_unavailable:{symbol}")
        frames[symbol] = frame
    return frames


def bind_serving_sector_calibration(
    *, symbol_to_df: Mapping[str, pd.DataFrame], meta: Mapping[str, object],
    observation_switches: Mapping[str, object],
) -> tuple[dict[str, pd.DataFrame], JsonDict]:
    from strategies.ai_traders.trader_stable_observation import resolve_d1_sector_feature_names
    from zservices.sector.sector_feature_provider import (
        SECTOR_CALIBRATION_FRAME_ATTR,
        encode_sector_heat_level,
        resolve_rl_sector_calibration_binding,
    )

    names = resolve_d1_sector_feature_names(
        enable_sector_weak_moneyflow_features=bool(observation_switches.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(observation_switches.get("enable_sector_raw_facts")),
    )
    if not observation_switches.get("enable_sector_features") or "sector_heat_level_code" not in names:
        return dict(symbol_to_df), {"status": "unused"}
    features = _as_dict(meta.get("sector_features"))
    calibration = _as_dict(features.get("calibration"))
    if "binding_version" not in calibration:
        diagnostics: JsonDict = {"status": "legacy_external_input", "binding_version": "legacy_runtime_snapshot"}
        source: tuple[str, float, float] | None = None
        for frame in symbol_to_df.values():
            raw = frame.attrs.get(SECTOR_CALIBRATION_FRAME_ATTR)
            if "sector_heat_level_code" not in frame or not isinstance(raw, tuple) or len(raw) != 3:
                return dict(symbol_to_df), diagnostics
            version, high, low = raw
            if not isinstance(version, str) or not version:
                return dict(symbol_to_df), diagnostics
            if not isinstance(high, float) or not isinstance(low, float) or not (math.isfinite(high) and math.isfinite(low)):
                return dict(symbol_to_df), diagnostics
            candidate = (version, high, low)
            if source is not None and source != candidate:
                return dict(symbol_to_df), diagnostics
            source = candidate
        if source is not None:
            diagnostics.update(model_version_id=source[0], heat_strength_high=source[1], heat_strength_low=source[2])
        return dict(symbol_to_df), diagnostics
    try:
        binding = resolve_rl_sector_calibration_binding(meta)
    except (TypeError, ValueError) as exc:
        raise TraderRlServingRuntimeError(str(exc)) from exc
    frames = clone_symbol_to_df_frames(symbol_to_df)
    for symbol, frame in frames.items():
        if "sector_heat_strength" not in frame.columns:
            raise TraderRlServingRuntimeError(f"sector_heat_strength_missing:{symbol}")
        strength = pd.to_numeric(frame["sector_heat_strength"], errors="coerce")
        frame["sector_heat_level_code"] = strength.map(lambda value: encode_sector_heat_level(
            float(value), high_thr=binding["heat_strength_high"], low_thr=binding["heat_strength_low"],
        ))
    return frames, {"status": "bound", **binding}


def frame_trade_dates_for_market_env(*, symbol: str, frame: pd.DataFrame) -> pd.DatetimeIndex:
    if "trade_date" in frame.columns:
        raw_dates = frame["trade_date"]
    elif "date" in frame.columns:
        raw_dates = frame["date"]
    elif isinstance(frame.index, pd.DatetimeIndex):
        raw_dates = pd.Series(frame.index, index=frame.index)
    else:
        raise TraderRlServingRuntimeError(f"market_env_symbol_trade_date_missing:{symbol}")
    parsed = pd.to_datetime(raw_dates, errors="coerce")
    if bool(parsed.isna().any()):
        raise TraderRlServingRuntimeError(f"market_env_symbol_trade_date_invalid:{symbol}")
    return pd.DatetimeIndex(parsed).normalize()


def required_market_env_feature_names_for_serving(
    *, meta: Mapping[str, object], observation_switches: Mapping[str, object],
) -> tuple[str, ...]:
    if bool(observation_switches.get("enable_market_env_raw_breadth")):
        base_names = D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
    elif bool(observation_switches.get("enable_market_env_raw_facts")):
        base_names = D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    else:
        base_names = D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    if not bool(observation_switches.get("enable_market_env_probe_features")):
        return tuple(base_names)
    probe_meta = _as_dict(meta.get("market_env_probe_features"))
    raw_names = probe_meta.get("feature_names")
    probe_names = tuple(str(value).strip() for value in (raw_names if isinstance(raw_names, list) else [])
                        if str(value).strip())
    if not probe_names:
        raise TraderRlServingRuntimeError("market_env_probe_feature_names_missing")
    return tuple(dict.fromkeys((*base_names, *probe_names)))


class _LiveStateSeatEnv(Protocol):
    def apply_live_runtime_state(
        self,
        *,
        balance_cash: float,
        positions: dict[str, float],
        avg_costs: dict[str, float],
        purchase_dates: dict[str, list[object]],
        purchase_date_evidence: dict[str, bool] | None,
        current_step: int,
    ) -> None: ...


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        if isinstance(value, (int, float, str)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        pass
    return float(default)


def _build_position_row(
    *,
    symbol: str,
    row: Mapping[str, object] | None,
    last_price: float,
    total_capital_estimate: float,
) -> JsonDict:
    payload = _as_dict(row)
    shares_total = float(max(0.0, _safe_float(payload.get("shares_total"), 0.0)))
    sellable_shares = float(max(0.0, _safe_float(payload.get("sellable_shares"), shares_total)))
    sellable_shares = float(min(shares_total, sellable_shares))
    locked_shares_today = float(
        max(
            0.0,
            _safe_float(payload.get("locked_shares_today"), max(0.0, shares_total - sellable_shares)),
        )
    )
    avg_cost = float(max(0.0, _safe_float(payload.get("avg_cost"), 0.0)))
    market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
    current_position_ratio = float(market_value / total_capital_estimate) if total_capital_estimate > 0.0 else 0.0
    purchase_lots_raw = payload.get("purchase_lots")
    purchase_lots = list(purchase_lots_raw) if isinstance(purchase_lots_raw, list) else []
    return {
        "symbol": str(symbol),
        "shares_total": float(shares_total),
        "sellable_shares": float(sellable_shares),
        "locked_shares_today": float(locked_shares_today),
        "avg_cost": float(avg_cost),
        "last_price": float(max(0.0, float(last_price or 0.0))),
        "market_value": float(market_value),
        "current_position_ratio": float(max(0.0, min(1.0, current_position_ratio))),
        "has_position": bool(shares_total > 0.0),
        "purchase_lots": purchase_lots,
    }


def _build_purchase_lots(
    *,
    as_of_date: str,
    purchase_lots: list[object] | None = None,
    sellable_shares: float,
    locked_shares_today: float,
) -> tuple[list[tuple[pd.Timestamp, float]], bool]:
    normalized_lots: list[tuple[pd.Timestamp, float]] = []
    if isinstance(purchase_lots, list) and purchase_lots:
        for lot in purchase_lots:
            if not isinstance(lot, Mapping):
                continue
            qty = float(max(0.0, _safe_float(lot.get("quantity"), 0.0)))
            if qty <= 0.0:
                continue
            try:
                buy_ts = pd.Timestamp(str(lot.get("buy_date") or ""))
            except (TypeError, ValueError, OverflowError):
                continue
            if pd.isna(buy_ts):
                continue
            normalized_lots.append((buy_ts.normalize(), float(qty)))
        if normalized_lots:
            return normalized_lots, True
    lots: list[tuple[pd.Timestamp, float]] = []
    base_ts = pd.Timestamp(str(as_of_date))
    sellable_qty = float(max(0.0, float(sellable_shares or 0.0)))
    locked_qty = float(max(0.0, float(locked_shares_today or 0.0)))
    if sellable_qty > 0.0:
        lots.append((pd.Timestamp(base_ts - timedelta(days=5)), float(sellable_qty)))
    if locked_qty > 0.0:
        lots.append((pd.Timestamp(base_ts), float(locked_qty)))
    return lots, False


def _extract_named_seat_state(portfolio_context: Mapping[str, object] | None, seat_id: str) -> JsonDict:
    payload = _as_dict(portfolio_context)
    snapshot = _as_dict(payload.get("seat_state_snapshot"))
    seats = _as_dict(snapshot.get("seats"))
    return _as_dict(seats.get(str(seat_id)))


def _apply_research_candidate_budget_filter(
    *,
    ranked_symbols: list[str],
    held_symbols: list[str],
    available_symbols: set[str],
    last_prices: Mapping[str, float],
    approved_buying_power: float,
    deployable_cash: float,
    research_filter: Mapping[str, object] | None,
) -> tuple[list[str], JsonDict]:
    """Filter only explicit research candidates that cannot afford one A-share lot.

    The formal incumbent path passes ``None`` and is byte-for-byte unchanged.  The
    research path must carry an explicit override registry identity and release
    lane; missing budget or price facts fail closed instead of silently retaining
    unaffordable candidates.
    """
    config = _as_dict(research_filter)
    if not config.get("enabled"):
        return list(ranked_symbols), {"status": "disabled", "facts_only": True}
    if (
        str(config.get("training_release_lane") or "").strip().lower() != "research_only"
        or config.get("registry_write_enabled") is not False
        or str(config.get("registry_path_name") or "").strip()
        != _RESEARCH_ONLY_OVERRIDE_REGISTRY_FILENAME
    ):
        return [], {
            "status": "error",
            "reason": "research_candidate_budget_filter_identity_invalid",
            "facts_only": True,
        }
    buying_power = float(max(0.0, min(float(approved_buying_power), float(deployable_cash))))
    if buying_power <= 0.0:
        return [], {
            "status": "error",
            "reason": "research_candidate_budget_missing",
            "approved_buying_power": float(max(0.0, float(approved_buying_power))),
            "deployable_cash": float(max(0.0, float(deployable_cash))),
            "facts_only": True,
        }

    held = {str(symbol) for symbol in held_symbols if str(symbol)}
    kept: list[str] = []
    excluded: list[JsonDict] = []
    for raw_symbol in ranked_symbols:
        symbol = str(raw_symbol)
        if not symbol or symbol not in available_symbols or symbol in held:
            kept.append(symbol)
            continue
        price = float(last_prices.get(symbol, 0.0) or 0.0)
        if not math.isfinite(price) or price <= 0.0:
            excluded.append({"symbol": symbol, "reason": "candidate_price_missing"})
            continue
        one_lot_notional = float(price * get_buy_quantity_rule(symbol).minimum)
        if one_lot_notional > buying_power + 1e-9:
            excluded.append(
                {
                    "symbol": symbol,
                    "reason": "candidate_one_lot_exceeds_budget",
                    "price": float(price),
                    "one_lot_notional": float(one_lot_notional),
                    "budget": float(buying_power),
                }
            )
            continue
        kept.append(symbol)
    return kept, {
        "status": "ready",
        "price_source": "symbol_to_df:last_close",
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "budget_source": "min(approved_buying_power,deployable_cash)",
        "budget": float(buying_power),
        "input_ranked_count": int(len(ranked_symbols)),
        "kept_ranked_count": int(len(kept)),
        "excluded_count": int(len(excluded)),
        "excluded_preview": list(excluded[:20]),
        "facts_only": True,
    }


def build_live_seat_runtime_state(
    *,
    trader_type: str,
    as_of_date: str,
    symbol_to_df: Mapping[str, pd.DataFrame] | None,
    ranked_symbols: list[str] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    portfolio_context: Mapping[str, object] | None,
    seat_symbol_count: int | None,
    research_candidate_budget_filter: Mapping[str, object] | None = None,
) -> JsonDict:
    frames = dict(symbol_to_df or {})
    seat_slots = max(1, int(seat_symbol_count or _DEFAULT_SEAT_SYMBOL_COUNT))
    seat_state = _extract_named_seat_state(portfolio_context, str(trader_type))
    deployable_cash = float(max(0.0, _safe_float(seat_state.get("deployable_cash"), 0.0)))
    reserved_cash = float(max(0.0, _safe_float(seat_state.get("reserved_cash"), 0.0)))
    approved_buying_power = float(max(0.0, _safe_float(seat_state.get("approved_buying_power"), 0.0)))
    committed_capital = float(max(0.0, _safe_float(seat_state.get("committed_capital"), 0.0)))

    available_symbols = {str(sym) for sym in frames.keys() if str(sym)}
    position_rows_raw = {
        str(symbol): _as_dict(row)
        for symbol, row in (owned_symbol_positions or {}).items()
        if str(symbol) and isinstance(row, Mapping)
    }
    last_prices: dict[str, float] = {}
    for sym, df in frames.items():
        try:
            last_prices[str(sym)] = float(pd.to_numeric(df["close"], errors="coerce").dropna().iloc[-1])
        except READONLY_SERVING_OBSERVATION_EXCEPTIONS:
            last_prices[str(sym)] = 0.0

    held_symbols_missing_market_data = sorted(
        str(sym)
        for sym, row in position_rows_raw.items()
        if float(max(0.0, _safe_float(row.get("shares_total"), 0.0))) > 0.0
        and (
            str(sym) not in available_symbols
            or not math.isfinite(float(last_prices.get(str(sym), 0.0)))
            or float(last_prices.get(str(sym), 0.0)) <= 0.0
        )
    )
    if held_symbols_missing_market_data:
        return {
            "status": "error",
            "reason": "held_symbol_market_data_missing",
            "held_symbols_missing_market_data": held_symbols_missing_market_data,
        }

    held_market_value = 0.0
    for sym, row in position_rows_raw.items():
        shares_total = float(max(0.0, _safe_float((row or {}).get("shares_total"), 0.0)))
        held_market_value += float(shares_total * max(0.0, float(last_prices.get(str(sym), 0.0))))
    total_capital_estimate = float(
        max(
            1.0,
            committed_capital + deployable_cash + reserved_cash,
            approved_buying_power + held_market_value,
            held_market_value,
        )
    )
    if "seat_to_account_position_scale" in seat_state:
        feature_snapshot = _as_dict(seat_state.get("feature_snapshot"))
        research_nav = _safe_float(feature_snapshot.get("total_capital_estimate"), math.nan)
        research_cash = _safe_float(seat_state.get("cash"), math.nan)
        research_reserved = _safe_float(seat_state.get("reserved_cash"), math.nan)
        if (
            not all(math.isfinite(value) for value in (
                research_nav, research_cash, research_reserved, held_market_value,
            ))
            or research_nav <= 0.0
            or min(research_cash, research_reserved, held_market_value) < 0.0
            or research_reserved > research_cash
            or not math.isclose(
                research_nav, research_cash + held_market_value,
                rel_tol=1e-9, abs_tol=1e-6,
            )
        ):
            return {"status": "error", "reason": "research_seat_nav_unavailable"}
        total_capital_estimate = research_nav

    normalized_positions: dict[str, JsonDict] = {}
    for sym, row in position_rows_raw.items():
        sym0 = str(sym)
        if sym0 not in available_symbols:
            continue
        normalized_positions[sym0] = _build_position_row(
            symbol=sym0,
            row=row,
            last_price=float(last_prices.get(sym0, 0.0)),
            total_capital_estimate=float(total_capital_estimate),
        )

    normalized_purchase_lot_results = {
        str(sym): _build_purchase_lots(
            as_of_date=str(as_of_date),
            purchase_lots=(
                list(raw_lots)
                if isinstance(raw_lots := row.get("purchase_lots"), list)
                else None
            ),
            sellable_shares=_safe_float(row.get("sellable_shares"), 0.0),
            locked_shares_today=_safe_float(row.get("locked_shares_today"), 0.0),
        )
        for sym, row in normalized_positions.items()
    }
    held_symbols = _order_held_symbols_by_open_lots(
        held_symbols=[
            str(sym)
            for sym, row in normalized_positions.items()
            if bool(row.get("has_position"))
        ],
        purchase_lots_by_symbol={
            str(sym): list(result[0])
            for sym, result in normalized_purchase_lot_results.items()
        },
    )
    ranked_symbols_for_projection, budget_filter_diag = _apply_research_candidate_budget_filter(
        ranked_symbols=[str(sym) for sym in list(ranked_symbols or [])],
        held_symbols=list(held_symbols),
        available_symbols=set(available_symbols),
        last_prices=dict(last_prices),
        approved_buying_power=float(approved_buying_power),
        deployable_cash=float(deployable_cash),
        research_filter=research_candidate_budget_filter,
    )
    if str(budget_filter_diag.get("status") or "") == "error":
        result: JsonDict = {
            "status": "error",
            "reason": str(budget_filter_diag.get("reason") or "research_candidate_budget_filter_failed"),
        }
        if research_candidate_budget_filter is not None:
            result["research_candidate_budget_filter"] = dict(budget_filter_diag)
        return result
    active_symbols, projection_diag = _project_active_symbols(
        ranked_symbols=list(ranked_symbols_for_projection),
        held_symbols=list(held_symbols),
        available_symbols=set(available_symbols),
        seat_symbol_count=int(seat_slots),
    )
    if str(projection_diag.get("status") or "") != "ready":
        result = {
            "status": "error",
            "reason": str(projection_diag.get("reason") or "projection_failed"),
            "projection": dict(projection_diag),
        }
        if research_candidate_budget_filter is not None:
            result["research_candidate_budget_filter"] = dict(budget_filter_diag)
        return result
    if not active_symbols:
        result = {
            "status": "error",
            "reason": "no_active_symbols_for_rl_serving",
            "projection": dict(projection_diag),
        }
        if research_candidate_budget_filter is not None:
            result["research_candidate_budget_filter"] = dict(budget_filter_diag)
        return result

    balance_cash = float(max(0.0, deployable_cash + reserved_cash))
    if "seat_to_account_position_scale" in seat_state:
        balance_cash = float(_safe_float(seat_state.get("cash"), 0.0))
    purchase_lot_results = {
        str(sym): normalized_purchase_lot_results.get(str(sym))
        or _build_purchase_lots(
            as_of_date=str(as_of_date),
            purchase_lots=None,
            sellable_shares=0.0,
            locked_shares_today=0.0,
        )
        for sym in active_symbols
    }
    purchase_dates = {
        str(sym): list(result[0])
        for sym, result in purchase_lot_results.items()
    }
    purchase_date_evidence = {
        str(sym): bool(result[1])
        for sym, result in purchase_lot_results.items()
    }
    result = {
        "status": "ready",
        "seat_state": dict(seat_state or {}),
        "deployable_cash": float(deployable_cash),
        "reserved_cash": float(reserved_cash),
        "approved_buying_power": float(approved_buying_power),
        "committed_capital": float(committed_capital),
        "total_capital_estimate": float(total_capital_estimate),
        "balance_cash": float(balance_cash),
        "active_symbols": list(active_symbols),
        "projection": dict(projection_diag),
        "positions": {
            str(sym): _safe_float((normalized_positions.get(str(sym)) or {}).get("shares_total"), 0.0)
            for sym in active_symbols
        },
        "avg_costs": {
            str(sym): _safe_float((normalized_positions.get(str(sym)) or {}).get("avg_cost"), 0.0)
            for sym in active_symbols
        },
        "purchase_dates": dict(purchase_dates),
        "purchase_date_evidence": dict(purchase_date_evidence),
        "position_rows": {str(sym): dict(normalized_positions.get(str(sym)) or {}) for sym in active_symbols},
    }
    if research_candidate_budget_filter is not None:
        result["research_candidate_budget_filter"] = dict(budget_filter_diag)
    return result


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def prepare_serving_symbol_frames(
    *, symbol_to_df: Mapping[str, pd.DataFrame], as_of_date: str,
) -> dict[str, pd.DataFrame]:
    """Keep causal history and one unambiguous day axis before live valuation."""
    as_of = pd.to_datetime(as_of_date, errors="coerce")
    if pd.isna(as_of) or as_of.tzinfo is not None:
        raise ValueError("serving_as_of_date_invalid")
    as_of = as_of.normalize()
    prepared: dict[str, pd.DataFrame] = {}
    for symbol, raw in symbol_to_df.items():
        if raw.empty:
            continue
        sources = [pd.DatetimeIndex(pd.to_datetime(raw[col].astype(str), errors="coerce"))
                   for col in ("date", "trade_date") if col in raw.columns]
        if isinstance(raw.index, pd.DatetimeIndex):
            sources.append(raw.index)
        if not sources:
            raise ValueError(f"serving_symbol_trade_date_missing:{symbol}")
        for dates in sources:
            if dates.hasnans or dates.tz is not None:
                raise ValueError(f"serving_symbol_trade_date_invalid:{symbol}")
        dates = sources[0].normalize()
        if any(not dates.equals(other.normalize()) for other in sources[1:]):
            raise ValueError(f"serving_symbol_trade_date_conflict:{symbol}")
        if dates.has_duplicates:
            raise ValueError(f"serving_symbol_trade_date_duplicate:{symbol}")
        frame = raw.copy(deep=True)
        frame.index = dates
        frame = frame.loc[frame.index <= as_of].sort_index()
        if frame.empty:
            continue
        frame["date"] = frame.index
        if "trade_date" in frame.columns:
            frame["trade_date"] = frame.index
        prepared[str(symbol)] = frame
    return prepared


def align_serving_symbol_frames(
    *, symbol_to_df: dict[str, pd.DataFrame], as_of_date: str, window_size: int,
    observation_switches: Mapping[str, object] | None = None,
    cyq_features_contract_explicit: bool = False,
) -> dict[str, pd.DataFrame]:
    """Reuse canonical no-backfill calendar semantics without inventing a future bar."""
    as_of = pd.Timestamp(as_of_date).normalize()
    if not symbol_to_df or max(frame.index.max() for frame in symbol_to_df.values()) != as_of:
        raise ValueError("serving_request_date_market_data_unavailable")
    calendar, calendar_diag = _build_training_market_calendar_frame(symbol_map=symbol_to_df)
    if str(calendar_diag.get("status")) != "ready":
        raise ValueError(f"serving_calendar_unavailable:{calendar_diag.get('reason')}")
    aligned, diag = _align_symbol_map_to_market_calendar(
        symbol_map=symbol_to_df, market_env_frame=calendar,
    )
    if str(diag.get("status")) != "aligned":
        raise ValueError("serving_symbol_calendar_alignment_incomplete")
    for symbol, frame in aligned.items():
        if frame.index.max() != as_of:
            raise ValueError(f"serving_request_date_market_data_unavailable:{symbol}")
        if len(frame) < window_size:
            raise ValueError(f"serving_observation_window_insufficient:{symbol}")
        frame["date"] = frame.index
        if "trade_date" in frame.columns:
            frame["trade_date"] = frame.index
    if bool((observation_switches or {}).get("enable_cyq_features")) and bool(
        cyq_features_contract_explicit
    ):
        _validate_serving_cyq_features(aligned, window_size=int(window_size))
    return attach_serving_stock_behavior_features(
        symbol_to_df=aligned, supplied_symbol_to_df=symbol_to_df,
        observation_switches=observation_switches or {}, window_size=window_size,
    )


def _validate_serving_cyq_features(
    symbol_to_df: Mapping[str, pd.DataFrame], *, window_size: int,
) -> None:
    """Reject real-bar CYQ gaps before the observation builder can map them to zero."""
    required = tuple(D1_CYQ_FEATURE_NAMES)
    for symbol, frame in symbol_to_df.items():
        window = frame.tail(max(1, int(window_size)))
        if "close" not in window.columns:
            raise ValueError(f"serving_cyq_close_column_missing:{symbol}")
        real_bar = pd.to_numeric(window["close"], errors="coerce").notna()
        if not bool(real_bar.any()):
            continue
        missing_columns = [name for name in required if name not in window.columns]
        if missing_columns:
            raise ValueError(
                f"serving_cyq_features_missing:{symbol}:" + ",".join(missing_columns)
            )
        values = window.loc[real_bar, list(required)].apply(pd.to_numeric, errors="coerce")
        if bool(values.isna().any(axis=None)) or not bool(np.isfinite(values.to_numpy(dtype=float)).all()):
            raise ValueError(f"serving_cyq_features_invalid:{symbol}")


def apply_live_state_to_seat_env(
    *, env: _LiveStateSeatEnv, live_state: Mapping[str, object], current_step: int = 0,
) -> None:
    apply_runtime_state = getattr(env, "apply_live_runtime_state", None)
    if not callable(apply_runtime_state):
        raise AttributeError("env must provide apply_live_runtime_state")
    apply_runtime_state(
        balance_cash=float(max(0.0, _safe_float(live_state.get("balance_cash"), 0.0))),
        positions={
            str(sym): float(max(0.0, _safe_float(shares, 0.0)))
            for sym, shares in _as_dict(live_state.get("positions")).items()
        },
        avg_costs={
            str(sym): float(max(0.0, _safe_float(avg_cost, 0.0)))
            for sym, avg_cost in _as_dict(live_state.get("avg_costs")).items()
        },
        purchase_dates={
            str(sym): list(lots if isinstance(lots, list) else [])
            for sym, lots in _as_dict(live_state.get("purchase_dates")).items()
        },
        purchase_date_evidence={
            str(sym): bool(has_evidence)
            for sym, has_evidence in _as_dict(
                live_state.get("purchase_date_evidence")
            ).items()
        },
        current_step=int(current_step),
    )
