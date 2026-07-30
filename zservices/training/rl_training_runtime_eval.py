"""
文件路径：zservices/training/rl_training_runtime_eval.py
文件名：rl_training_runtime_eval.py
文件职责：
- 承接 `rl_training_runtime.py` 中 `_eval_once` 的纯 eval payload 汇总 helper；
- 承接 eval action usage、trade diagnostics、fee diagnostics 与 result payload 的纯组装/累计逻辑；
- 不构造 env、不运行 episode、不调用 model.predict、不改变 eval seed / symbol map / action 选择；
- 不改变 promotion / registry gate 读取的指标字段名；
- 新增逻辑必须保持 facts-only / diagnostics-only，禁止接管 Env、reward、registry、manifest/latest/history 写入。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol, TypedDict, cast

import numpy as np

from share.contracts.cost_assumptions_contract import (
    build_a_share_rate_only_fee_assumptions,
    build_a_share_reward_fee_assumptions,
    build_env_cost_proxy_snapshot,
    estimate_a_share_trade_fee_rate_only,
    estimate_a_share_trade_fee_reward,
)
from share.utils.utc_time import utc_now

_ROLLING_20D_WINDOW_TRADING_DAYS = 20
_ROLLING_20D_RECENT_HORIZON_TRADING_DAYS = 40
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, str | bytes | int | float):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_default(value: object, default: int = 0) -> int:
    if not isinstance(value, str | bytes | int):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return list(value)
    return []


class _SupportsCalculateFee(Protocol):
    def calculate_fee(self, trade: object) -> float: ...

    def to_dict(self) -> Mapping[str, object]: ...


class _OrderFactory(Protocol):
    def __call__(
        self,
        *,
        asset_id: str,
        quantity: float,
        limit_price: float,
        order_type: str,
        side: str,
        timestamp: object,
    ) -> object: ...


class _TradeFactory(Protocol):
    def __call__(
        self,
        *,
        order: object,
        executed_quantity: float,
        executed_price: float,
        execution_time: object,
    ) -> object: ...


class _UtcNowDatetime(Protocol):
    @staticmethod
    def utcnow() -> object: ...


class _DatetimeModule(Protocol):
    datetime: type[_UtcNowDatetime]


class _SupportsClose(Protocol):
    def close(self) -> None: ...


class _EvalStepDiagnosticsContext(TypedDict):
    action_space_family: str
    bucket_action_space_family_id: str
    continuous_action_space_family_id: str
    seat_target_position_buckets: list[float]
    continuous_action_edge_epsilon: float
    fee_model_rate_only: _SupportsCalculateFee | None
    fee_model_with_min: _SupportsCalculateFee | None
    order_cls: _OrderFactory | None
    trade_cls: _TradeFactory | None
    dt_module: _DatetimeModule | None


class _EvalDiagnosticsContexts(TypedDict):
    metrics_list: JsonRows
    eval_action_max_id: int
    action_counts: dict[object, int]
    bucket_action_state: JsonDict
    continuous_action_state: JsonDict
    trade_diag: JsonDict
    fee_diag: JsonDict
    reward_step_state: JsonDict
    fee_model_rate_only: _SupportsCalculateFee | None
    fee_model_with_min: _SupportsCalculateFee | None
    order_cls: _OrderFactory | None
    trade_cls: _TradeFactory | None
    dt_module: _DatetimeModule | None
    action_diag_context: JsonDict
    result_action_diag_context: JsonDict
    step_info_diagnostics_context: _EvalStepDiagnosticsContext
    episodes_with_non_hold: int
    symbols_touched: set[str]
    symbols_traded: set[str]
    episodes_with_executed_trade: int


def _mean_eval_metric(metrics_list: Sequence[Mapping[str, object]], key: str) -> float | None:
    vals: list[float] = []
    for m in metrics_list:
        value = _float_or_none(m.get(key))
        if value is None:
            continue
        vals.append(value)
    return float(np.mean(vals)) if vals else None


def _quantile_eval_metric(metrics_list: Sequence[Mapping[str, object]], key: str, q: float) -> float | None:
    vals: list[float] = []
    for m in metrics_list:
        value = _float_or_none(m.get(key))
        if value is None:
            continue
        vals.append(value)
    if not vals:
        return None
    try:
        return float(np.quantile(np.asarray(vals, dtype=float), float(q)))
    except (TypeError, ValueError, OverflowError):
        return None


def _build_rolling_20d_profitability_after_fee_payload(
    *,
    metrics_list: Sequence[Mapping[str, object]],
    recent_horizon_window_days: int = _ROLLING_20D_RECENT_HORIZON_TRADING_DAYS,
) -> JsonDict:
    rolling_window_days = _ROLLING_20D_WINDOW_TRADING_DAYS
    recent_horizon_window_days = max(
        int(rolling_window_days),
        int(recent_horizon_window_days or _ROLLING_20D_RECENT_HORIZON_TRADING_DAYS),
    )
    net_returns: list[float] = []
    for m in metrics_list:
        daily_path = m.get("daily_profitability_after_fee_path")
        if isinstance(daily_path, list):
            path_vals: list[float] = []
            for raw in daily_path:
                try:
                    value0 = float(raw)
                except (TypeError, ValueError, OverflowError):
                    continue
                if value0 <= -1.0:
                    continue
                path_vals.append(value0)
            if len(path_vals) >= rolling_window_days:
                if len(path_vals) > recent_horizon_window_days:
                    path_vals = path_vals[-recent_horizon_window_days:]
                for idx in range(rolling_window_days - 1, len(path_vals)):
                    end_v = float(path_vals[idx])
                    start_v = float(path_vals[idx - (rolling_window_days - 1)])
                    gross = (1.0 + end_v) / max(1e-12, (1.0 + start_v))
                    net_returns.append(float(gross - 1.0))
                continue
        raw_payload = m.get("profitability_after_fee_estimate")
        payload = dict(raw_payload) if isinstance(raw_payload, Mapping) else {}
        value = payload.get("realistic_with_min_commission")
        estimate_value = _float_or_none(value)
        if estimate_value is None:
            continue
        if estimate_value <= -1.0:
            continue
        net_returns.append(estimate_value)
    if not net_returns:
        return {
            "window_days": int(rolling_window_days),
            "recent_horizon_window_days": int(recent_horizon_window_days),
            "sample_count": 0,
            "p25": None,
            "p50": None,
            "p75": None,
            "source": "episode_metrics.daily_profitability_after_fee_path",
            "status": "missing",
        }
    values = np.asarray(net_returns, dtype=float)
    return {
        "window_days": int(rolling_window_days),
        "recent_horizon_window_days": int(recent_horizon_window_days),
        "sample_count": int(values.size),
        "p25": float(np.quantile(values, 0.25)),
        "p50": float(np.quantile(values, 0.50)),
        "p75": float(np.quantile(values, 0.75)),
        "source": "episode_metrics.daily_profitability_after_fee_path",
        "status": "ready",
    }


def _normalize_rolling_20d_profitability_after_fee_summary(
    *,
    summary: Mapping[str, object],
    recent_horizon_window_days: int = _ROLLING_20D_RECENT_HORIZON_TRADING_DAYS,
) -> JsonDict:
    out = dict(summary or {})
    raw_rolling_20d_payload = out.get("rolling_20d_profitability_after_fee")
    rolling_20d_payload = (
        dict(raw_rolling_20d_payload) if isinstance(raw_rolling_20d_payload, Mapping) else {}
    )
    target_recent_horizon_window_days = max(
        int(_ROLLING_20D_WINDOW_TRADING_DAYS),
        int(recent_horizon_window_days or _ROLLING_20D_RECENT_HORIZON_TRADING_DAYS),
    )
    needs_refresh = not rolling_20d_payload or int(
        rolling_20d_payload.get("recent_horizon_window_days") or 0
    ) != target_recent_horizon_window_days
    if needs_refresh:
        episode_metrics = out.get("episode_metrics")
        if isinstance(episode_metrics, list):
            rebuilt_payload = _build_rolling_20d_profitability_after_fee_payload(
                metrics_list=[dict(item) for item in episode_metrics if isinstance(item, Mapping)],
                recent_horizon_window_days=target_recent_horizon_window_days,
            )
            rolling_20d_payload = dict(rebuilt_payload or {})
    if rolling_20d_payload:
        out["rolling_20d_profitability_after_fee"] = dict(rolling_20d_payload)
        rolling_20d_p50 = rolling_20d_payload.get("p50")
        if isinstance(rolling_20d_p50, (int, float)):
            out["rolling_20d_profitability_after_fee_p50"] = float(rolling_20d_p50)
        out["rolling_20d_profitability_after_fee_source"] = str(
            rolling_20d_payload.get("source") or ""
        )
    return out


def _build_position_holding_days_payload(
    *,
    metrics_list: Sequence[Mapping[str, object]],
) -> JsonDict:
    values: list[float] = []
    for m in metrics_list:
        for key in (
            "avg_holding_period",
            "avg_hold_days",
            "position_holding_days_mean",
        ):
            raw = m.get(key)
            value = _float_or_none(raw)
            if value is None:
                continue
            if value >= 0.0:
                values.append(value)
                break
    if not values:
        return {
            "sample_count": 0,
            "mean": None,
            "p25": None,
            "p50": None,
            "p75": None,
            "p95": None,
            "source": "episode_metrics.avg_holding_period",
            "status": "missing",
        }
    arr = np.asarray(values, dtype=float)
    return {
        "sample_count": int(arr.size),
        "mean": float(np.mean(arr)),
        "p25": float(np.quantile(arr, 0.25)),
        "p50": float(np.quantile(arr, 0.50)),
        "p75": float(np.quantile(arr, 0.75)),
        "p95": float(np.quantile(arr, 0.95)),
        "source": "episode_metrics.avg_holding_period",
        "status": "ready",
    }


def _estimate_executed_trade_fees_rate_only(trades: Sequence[Mapping[str, object]] | None) -> float:
    assumptions = build_a_share_rate_only_fee_assumptions()
    fee_total = 0.0
    for trade in list(trades or []):
        if not bool(trade.get("executed")):
            continue
        trade_value = _float_or_none(trade.get("value")) or 0.0
        fee_total += float(
            estimate_a_share_trade_fee_rate_only(
                symbol=str(trade.get("symbol") or ""),
                side=str(trade.get("action") or ""),
                trade_value=float(trade_value),
                assumptions=assumptions,
            )
        )
    return float(round(fee_total, 4))


def _estimate_executed_trade_fees_reward(trades: Sequence[Mapping[str, object]] | None) -> float:
    assumptions = build_a_share_reward_fee_assumptions()
    fee_total = 0.0
    for trade in list(trades or []):
        if not bool(trade.get("executed")):
            continue
        trade_value = _float_or_none(trade.get("value")) or 0.0
        fee_total += float(
            estimate_a_share_trade_fee_reward(
                symbol=str(trade.get("symbol") or ""),
                side=str(trade.get("action") or ""),
                trade_value=float(trade_value),
                assumptions=assumptions,
            )
        )
    return float(round(fee_total, 4))


def _build_eval_fee_diagnostics_context(
    *,
    reward_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    env_cost_proxy_notes: str,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[
    JsonDict,
    _SupportsCalculateFee | None,
    _SupportsCalculateFee | None,
    _OrderFactory | None,
    _TradeFactory | None,
    _DatetimeModule | None,
]:
    fee_assumptions_rate_only = build_a_share_rate_only_fee_assumptions()
    fee_assumptions_reward = build_a_share_reward_fee_assumptions()
    assumptions: JsonDict = {
        "commission": float(fee_assumptions_reward["commission"]),
        "stamp_duty_rate": float(fee_assumptions_rate_only["stamp_duty_rate"]),
        "transfer_fee_rate": float(fee_assumptions_rate_only["transfer_fee_rate"]),
        "min_commission_rate_only": float(fee_assumptions_rate_only["min_commission"]),
        "min_commission_default": float(fee_assumptions_reward["min_commission"]),
        "reward_fee_model": str(fee_assumptions_reward["model_name"]),
        "notes": "facts-only estimate; RL env reward uses broker-like min commission; slippage still disabled",
    }
    fee_model_payload: JsonDict = {
        "model_name": "RealisticFeeModel",
        "notes": "estimated from executed trades in env.step(info['trade'])",
    }
    fee_diag: JsonDict = {
        "env_cost_proxy": {
            **build_env_cost_proxy_snapshot(
                reward_mode_effective=str(reward_mode_effective),
                turnover_penalty_coef=float(turnover_penalty_coef),
                invalid_action_penalty=float(invalid_action_penalty),
                slippage_model="none",
                notes=str(env_cost_proxy_notes),
            )
        },
        "slippage_model_enabled": False,
        "fee_model": fee_model_payload,
        "assumptions": assumptions,
        "executed": {
            "count_buy": 0,
            "count_sell": 0,
            "count_total": 0,
            "notional_buy": 0.0,
            "notional_sell": 0.0,
            "notional_total": 0.0,
        },
        "estimated_fees_abs": {
            "rate_only_min0": 0.0,
            "realistic_with_min_commission": 0.0,
        },
        "status": "initializing",
        "errors": [],
    }
    fee_model_rate_only: _SupportsCalculateFee | None = None
    fee_model_with_min: _SupportsCalculateFee | None = None
    order_cls: _OrderFactory | None = None
    trade_cls: _TradeFactory | None = None
    dt_module: _DatetimeModule | None = None
    try:
        import datetime as imported_dt_module

        from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingTrade
        from zcore.execution.realistic_fee_model import RealisticFeeModel

        dt_module = cast(_DatetimeModule, imported_dt_module)
        commission = _float_or_none(assumptions.get("commission")) or 0.0
        min_commission_rate_only = _float_or_none(assumptions.get("min_commission_rate_only")) or 0.0
        min_commission_default = _float_or_none(assumptions.get("min_commission_default")) or 0.0
        stamp_duty_rate = _float_or_none(assumptions.get("stamp_duty_rate")) or 0.0
        transfer_fee_rate = _float_or_none(assumptions.get("transfer_fee_rate")) or 0.0
        fee_model_rate_only = cast(
            _SupportsCalculateFee,
            RealisticFeeModel(
                config={
                    "commission": commission,
                    "min_commission": min_commission_rate_only,
                    "stamp_duty_rate": stamp_duty_rate,
                    "transfer_fee_rate": transfer_fee_rate,
                }
            ),
        )
        fee_model_with_min = cast(
            _SupportsCalculateFee,
            RealisticFeeModel(
                config={
                    "commission": commission,
                    "min_commission": min_commission_default,
                    "stamp_duty_rate": stamp_duty_rate,
                    "transfer_fee_rate": transfer_fee_rate,
                }
            ),
        )
        fee_model_payload["rate_only_min0"] = fee_model_rate_only.to_dict()
        fee_model_payload["realistic_with_min_commission"] = fee_model_with_min.to_dict()
        order_cls = cast(_OrderFactory, PaperTradingOrder)
        trade_cls = cast(_TradeFactory, PaperTradingTrade)
        fee_diag["_impl"] = {
            "order_cls": f"{PaperTradingOrder.__module__}.{PaperTradingOrder.__name__}",
            "trade_cls": f"{PaperTradingTrade.__module__}.{PaperTradingTrade.__name__}",
            "execution_time_source": "utc_now",
        }
        fee_diag["status"] = "ready"
    except diagnostic_exceptions as exc:
        fee_model_rate_only = None
        fee_model_with_min = None
        order_cls = None
        trade_cls = None
        dt_module = None
        fee_diag["status"] = "degraded"
        fee_diag["errors"] = [str(exc)]
    return fee_diag, fee_model_rate_only, fee_model_with_min, order_cls, trade_cls, dt_module


def _build_eval_action_diagnostics_context(
    *,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    bucket_action_space_family_id: str,
    continuous_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    build_action_space_identity_fn: Callable[..., Mapping[str, object]],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict]:
    action_diag_context: JsonDict = {
        "env_family": str(env_family),
        "action_space_family": str(action_space_family),
        "seat_env_family_id": str(seat_env_family_id),
        "bucket_action_space_family_id": str(bucket_action_space_family_id),
        "continuous_action_space_family_id": str(continuous_action_space_family_id),
        "seat_target_position_buckets": list(seat_target_position_buckets),
        "build_action_space_identity_fn": build_action_space_identity_fn,
        "diagnostic_exceptions": diagnostic_exceptions,
    }
    result_action_diag_context: JsonDict = {
        key: value
        for key, value in action_diag_context.items()
        if key != "diagnostic_exceptions"
    }
    return action_diag_context, result_action_diag_context


def _record_executed_trade_fee_diagnostics(
    *,
    fee_diag: JsonDict,
    side: str,
    symbol: str,
    shares: float,
    price: float,
    value: float,
    fee_model_rate_only: _SupportsCalculateFee | None,
    fee_model_with_min: _SupportsCalculateFee | None,
    order_cls: _OrderFactory | None,
    trade_cls: _TradeFactory | None,
    dt_module: _DatetimeModule | None,
) -> None:
    if float(shares) <= 0.0 or float(price) <= 0.0 or float(value) <= 0.0:
        return
    raw_ex = fee_diag.get("executed")
    ex = raw_ex if isinstance(raw_ex, dict) else {}
    if ex:
        if str(side) == "buy":
            ex["count_buy"] = int(ex.get("count_buy", 0) or 0) + 1
            ex["notional_buy"] = float(ex.get("notional_buy", 0.0) or 0.0) + float(value)
        else:
            ex["count_sell"] = int(ex.get("count_sell", 0) or 0) + 1
            ex["notional_sell"] = float(ex.get("notional_sell", 0.0) or 0.0) + float(value)
        ex["count_total"] = int(ex.get("count_total", 0) or 0) + 1
        ex["notional_total"] = float(ex.get("notional_total", 0.0) or 0.0) + float(value)

    if (
        fee_model_rate_only is None
        or fee_model_with_min is None
        or order_cls is None
        or trade_cls is None
        or dt_module is None
        or not str(symbol).strip()
    ):
        return
    order = order_cls(
        asset_id=str(symbol),
        quantity=float(shares),
        limit_price=float(price),
        order_type="market",
        side=str(side),
        timestamp=utc_now(),
    )
    trade = trade_cls(
        order=order,
        executed_quantity=float(shares),
        executed_price=float(price),
        execution_time=utc_now(),
    )
    fees0 = float(fee_model_rate_only.calculate_fee(trade))
    fees1 = float(fee_model_with_min.calculate_fee(trade))
    raw_fee_abs = fee_diag.get("estimated_fees_abs")
    fee_abs = raw_fee_abs if isinstance(raw_fee_abs, dict) else {}
    if fee_abs:
        fee_abs["rate_only_min0"] = float(fee_abs.get("rate_only_min0", 0.0) or 0.0) + fees0
        fee_abs["realistic_with_min_commission"] = float(fee_abs.get("realistic_with_min_commission", 0.0) or 0.0) + fees1


def _record_eval_trade_diagnostics(
    *,
    trade: Mapping[str, object],
    fallback_symbol: str,
    trade_diag: JsonDict,
    fee_diag: JsonDict,
    fee_model_rate_only: _SupportsCalculateFee | None,
    fee_model_with_min: _SupportsCalculateFee | None,
    order_cls: _OrderFactory | None,
    trade_cls: _TradeFactory | None,
    dt_module: _DatetimeModule | None,
) -> tuple[bool, str | None]:
    side = trade.get("action")
    if side not in ("buy", "sell"):
        return False, None
    node = trade_diag.get(str(side))
    if not isinstance(node, dict):
        return False, None
    node["attempts"] = int(node.get("attempts", 0) or 0) + 1
    executed = bool(trade.get("executed", False))
    symbol = str(trade.get("symbol") or fallback_symbol or "").strip()
    if executed:
        node["executed"] = int(node.get("executed", 0) or 0) + 1
        try:
            qty = _float_or_none(trade.get("shares")) or 0.0
            px = _float_or_none(trade.get("price")) or 0.0
            value = _float_or_none(trade.get("value"))
            if value is None:
                value = float(qty * px)
            _record_executed_trade_fee_diagnostics(
                fee_diag=fee_diag,
                side=str(side),
                symbol=str(symbol),
                shares=float(qty),
                price=float(px),
                value=float(value),
                fee_model_rate_only=fee_model_rate_only,
                fee_model_with_min=fee_model_with_min,
                order_cls=order_cls,
                trade_cls=trade_cls,
                dt_module=dt_module,
            )
        except (TypeError, ValueError, OverflowError):
            pass
        return True, symbol if symbol else None
    node["blocked"] = int(node.get("blocked", 0) or 0) + 1
    block_reasons = node.get("block_reasons")
    if isinstance(block_reasons, dict):
        reason = str(trade.get("reason") or "unknown")
        block_reasons[reason] = int(block_reasons.get(reason, 0) or 0) + 1
    return False, None


def _record_eval_action_count_diagnostics(
    *,
    action_counts: dict[object, int],
    slot_action_kinds: object,
    action_ids: list[int],
) -> bool:
    if isinstance(slot_action_kinds, list) and slot_action_kinds:
        for kind in slot_action_kinds:
            kind0 = str(kind or "").strip().lower()
            if kind0 == "buy":
                action_counts[1] = int(action_counts.get(1, 0) or 0) + 1
            elif kind0 == "sell":
                action_counts[2] = int(action_counts.get(2, 0) or 0) + 1
            else:
                action_counts[0] = int(action_counts.get(0, 0) or 0) + 1
        return any(str(kind or "").strip().lower() != "hold" for kind in slot_action_kinds)

    ep_non_hold = False
    for action_id in action_ids:
        if action_id in (0, 1, 2):
            action_counts[action_id] = int(action_counts.get(action_id, 0) or 0) + 1
        else:
            action_counts["other"] = int(action_counts.get("other", 0) or 0) + 1
        if int(action_id) != 0:
            ep_non_hold = True
    return bool(ep_non_hold)


def _extract_eval_info_symbols_and_trades(info: Mapping[str, object]) -> tuple[list[str], JsonRows]:
    symbols: list[str] = []
    raw_symbols = info.get("symbols")
    if isinstance(raw_symbols, (list, tuple)):
        symbols = [str(symbol).strip() for symbol in raw_symbols if str(symbol).strip()]

    trade_items: JsonRows = []
    single_trade = info.get("trade")
    if isinstance(single_trade, dict):
        trade_items.append(dict(single_trade))
    trade_list = info.get("trades")
    if isinstance(trade_list, list):
        trade_items.extend([dict(item) for item in trade_list if isinstance(item, dict)])
    return list(symbols), list(trade_items)


def _extract_eval_info_trades_and_update_symbols(
    *,
    info: Mapping[str, object],
    symbols_touched: set[str],
) -> JsonRows:
    info_symbols, trade_items = _extract_eval_info_symbols_and_trades(info)
    for symbol in info_symbols:
        symbols_touched.add(str(symbol))
    return list(trade_items)


def _record_eval_episode_completion(
    *,
    metrics_list: JsonRows,
    info: Mapping[str, object],
    symbol: str,
    episode_non_hold: bool,
    episode_executed_trade: bool,
) -> tuple[int, int]:
    metrics = info.get("episode_metrics") if isinstance(info, dict) else None
    if isinstance(metrics, dict):
        metric_payload = dict(metrics)
        if str(symbol).strip():
            metric_payload.setdefault("symbol", str(symbol).strip())
        metrics_list.append(metric_payload)
    return int(bool(episode_non_hold)), int(bool(episode_executed_trade))


def _record_eval_bucket_action_usage(
    *,
    bucket_state: JsonDict,
    action_space_family: str,
    bucket_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    slot_bucket_ids: object,
    slot_target_position_ratios: object,
) -> None:
    if str(action_space_family) != str(bucket_action_space_family_id):
        return
    if not isinstance(slot_bucket_ids, list) or not slot_bucket_ids:
        return
    counts = bucket_state.setdefault("counts", {})
    if not isinstance(counts, dict):
        return
    ratios = slot_target_position_ratios if isinstance(slot_target_position_ratios, list) else []
    bucket_n = int(max(1, len(seat_target_position_buckets)))
    for idx, raw_bucket_id in enumerate(slot_bucket_ids):
        try:
            bucket_id = int(raw_bucket_id)
        except (TypeError, ValueError, OverflowError):
            continue
        bucket_id = int(max(0, min(bucket_id, bucket_n - 1)))
        key = f"bucket_{bucket_id}"
        counts[key] = int(counts.get(key, 0) or 0) + 1
        bucket_state["total"] = _int_or_default(bucket_state.get("total")) + 1
        bucket_state["target_bucket_id_sum"] = (
            (_float_or_none(bucket_state.get("target_bucket_id_sum")) or 0.0) + float(bucket_id)
        )
        try:
            ratio = float(ratios[idx]) if idx < len(ratios) else 0.0
        except (TypeError, ValueError, OverflowError):
            ratio = 0.0
        bucket_state["target_position_ratio_sum"] = float(
            _float_or_none(bucket_state.get("target_position_ratio_sum")) or 0.0
        ) + float(max(0.0, ratio))


def _record_eval_continuous_action_usage(
    *,
    continuous_state: JsonDict,
    action_space_family: str,
    continuous_action_space_family_id: str,
    continuous_action_edge_epsilon: float,
    slot_target_position_ratio_raws: object,
    slot_target_position_ratios: object,
    slot_current_position_ratios: object,
) -> None:
    if str(action_space_family) != str(continuous_action_space_family_id):
        return
    raws = slot_target_position_ratio_raws if isinstance(slot_target_position_ratio_raws, list) else []
    ratios = slot_target_position_ratios if isinstance(slot_target_position_ratios, list) else []
    currents = slot_current_position_ratios if isinstance(slot_current_position_ratios, list) else []
    slot_n = max(len(raws), len(ratios), len(currents))
    for idx in range(int(slot_n)):
        try:
            ratio_raw = float(raws[idx]) if idx < len(raws) else 0.0
        except (TypeError, ValueError, OverflowError):
            ratio_raw = 0.0
        try:
            target_ratio = float(ratios[idx]) if idx < len(ratios) else 0.0
        except (TypeError, ValueError, OverflowError):
            target_ratio = 0.0
        try:
            current_ratio = float(currents[idx]) if idx < len(currents) else 0.0
        except (TypeError, ValueError, OverflowError):
            current_ratio = 0.0
        continuous_state["count"] = _int_or_default(continuous_state.get("count")) + 1
        continuous_state["target_position_ratio_sum"] = float(
            _float_or_none(continuous_state.get("target_position_ratio_sum")) or 0.0
        ) + float(max(0.0, target_ratio))
        continuous_state["target_position_delta_abs_sum"] = float(
            _float_or_none(continuous_state.get("target_position_delta_abs_sum")) or 0.0
        ) + float(abs(target_ratio - current_ratio))
        if ratio_raw <= float(continuous_action_edge_epsilon):
            continuous_state["boundary_hit_count"] = _int_or_default(continuous_state.get("boundary_hit_count")) + 1
            continuous_state["lower_boundary_hit_count"] = (
                _int_or_default(continuous_state.get("lower_boundary_hit_count")) + 1
            )
        elif ratio_raw >= float(1.0 - float(continuous_action_edge_epsilon)):
            continuous_state["boundary_hit_count"] = _int_or_default(continuous_state.get("boundary_hit_count")) + 1
            continuous_state["upper_boundary_hit_count"] = (
                _int_or_default(continuous_state.get("upper_boundary_hit_count")) + 1
            )


def _record_eval_step_info_diagnostics(
    *,
    info: Mapping[str, object],
    action_ids: list[int],
    fallback_symbol: str,
    symbols_touched: set[str],
    action_counts: dict[object, int],
    bucket_action_state: JsonDict,
    continuous_action_state: JsonDict,
    trade_diag: JsonDict,
    fee_diag: JsonDict,
    reward_step_state: JsonDict,
    reward_value: float,
    action_space_family: str,
    bucket_action_space_family_id: str,
    continuous_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    continuous_action_edge_epsilon: float,
    fee_model_rate_only: _SupportsCalculateFee | None,
    fee_model_with_min: _SupportsCalculateFee | None,
    order_cls: _OrderFactory | None,
    trade_cls: _TradeFactory | None,
    dt_module: _DatetimeModule | None,
) -> tuple[bool, bool, list[str]]:
    _record_eval_reward_step_decomposition(
        reward_step_state=reward_step_state,
        info=info,
        reward_value=float(reward_value),
    )
    step_non_hold = bool(
        _record_eval_action_count_diagnostics(
            action_counts=action_counts,
            slot_action_kinds=info.get("slot_action_kinds"),
            action_ids=list(action_ids),
        )
    )
    _record_eval_bucket_action_usage(
        bucket_state=bucket_action_state,
        action_space_family=str(action_space_family),
        bucket_action_space_family_id=str(bucket_action_space_family_id),
        seat_target_position_buckets=list(seat_target_position_buckets),
        slot_bucket_ids=info.get("slot_target_bucket_ids"),
        slot_target_position_ratios=info.get("slot_target_position_ratios"),
    )
    _record_eval_continuous_action_usage(
        continuous_state=continuous_action_state,
        action_space_family=str(action_space_family),
        continuous_action_space_family_id=str(continuous_action_space_family_id),
        continuous_action_edge_epsilon=float(continuous_action_edge_epsilon),
        slot_target_position_ratio_raws=info.get("slot_target_position_ratio_raws"),
        slot_target_position_ratios=info.get("slot_target_position_ratios"),
        slot_current_position_ratios=info.get("slot_current_position_ratios"),
    )
    step_executed_trade = False
    traded_symbols: list[str] = []
    trade_items = _extract_eval_info_trades_and_update_symbols(
        info=info,
        symbols_touched=symbols_touched,
    )
    for trade in trade_items:
        executed_trade, sym_trade = _record_eval_trade_diagnostics(
            trade=trade,
            fallback_symbol=str(fallback_symbol),
            trade_diag=trade_diag,
            fee_diag=fee_diag,
            fee_model_rate_only=fee_model_rate_only,
            fee_model_with_min=fee_model_with_min,
            order_cls=order_cls,
            trade_cls=trade_cls,
            dt_module=dt_module,
        )
        if executed_trade:
            step_executed_trade = True
            if sym_trade:
                traded_symbols.append(str(sym_trade))
    return bool(step_non_hold), bool(step_executed_trade), list(traded_symbols)


def _build_eval_reward_step_state() -> JsonDict:
    component_names = (
        "market_return_reward",
        "fee_reward_penalty",
        "turnover_reward_penalty",
        "invalid_action_reward_penalty",
        "risk_pressure_reward_adjustment",
        "reward_candidate_reward_adjustment",
        "holding_count_penalty",
        "total_reward",
    )
    return {
        "step_count": 0,
        "components": {
            name: {"sum": 0.0, "observed_count": 0}
            for name in component_names
        },
        "reward_candidate_components": {},
        "reward_candidate_events": {
            "active_symbol_observation_count": 0,
            "early_peak_decay_trigger_count": 0,
            "early_peak_decay_trigger_current_pnl_observed_count": 0,
            "early_peak_decay_trigger_current_pnl_sum": 0.0,
            "early_peak_decay_trigger_current_pnl_min": None,
            "early_peak_decay_trigger_current_pnl_max": None,
            "early_peak_decay_trigger_current_pnl_positive_count": 0,
            "early_peak_decay_trigger_current_pnl_flat_count": 0,
            "early_peak_decay_trigger_current_pnl_negative_count": 0,
            "early_peak_decay_trigger_action_kind_counts": {},
        },
    }


def _record_eval_reward_step_decomposition(
    *,
    reward_step_state: JsonDict,
    info: Mapping[str, object],
    reward_value: float,
) -> None:
    reward_step_state["step_count"] = _int_or_default(reward_step_state.get("step_count")) + 1
    raw_components = reward_step_state.get("components")
    components = raw_components if isinstance(raw_components, dict) else {}
    values: dict[str, object] = {
        "market_return_reward": info.get("market_return_reward"),
        "fee_reward_penalty": info.get("fee_reward_penalty"),
        "turnover_reward_penalty": info.get("turnover_reward_penalty"),
        "invalid_action_reward_penalty": info.get("invalid_action_reward_penalty"),
        "risk_pressure_reward_adjustment": info.get("risk_pressure_reward_adjustment"),
        "reward_candidate_reward_adjustment": info.get("reward_candidate_reward_adjustment"),
        "holding_count_penalty": info.get("holding_count_penalty"),
        "total_reward": float(reward_value),
    }
    for name, value in values.items():
        component = components.get(name)
        if not isinstance(component, dict):
            continue
        numeric_value = _float_or_none(value)
        if numeric_value is None:
            continue
        component["sum"] = float(_float_or_none(component.get("sum")) or 0.0) + float(numeric_value)
        component["observed_count"] = _int_or_default(component.get("observed_count")) + 1
    raw_shaping = info.get("reward_candidate_shaping")
    shaping = raw_shaping if isinstance(raw_shaping, Mapping) else {}
    raw_candidate_components = shaping.get("components")
    candidate_components = raw_candidate_components if isinstance(raw_candidate_components, Mapping) else {}
    raw_candidate_state = reward_step_state.get("reward_candidate_components")
    candidate_state = raw_candidate_state if isinstance(raw_candidate_state, dict) else {}
    for name, value in candidate_components.items():
        numeric_value = _float_or_none(value)
        if numeric_value is None:
            continue
        component = candidate_state.get(str(name))
        if not isinstance(component, dict):
            component = {"sum": 0.0, "observed_count": 0}
            candidate_state[str(name)] = component
        component["sum"] = float(_float_or_none(component.get("sum")) or 0.0) + float(numeric_value)
        component["observed_count"] = _int_or_default(component.get("observed_count")) + 1
    raw_event_state = reward_step_state.get("reward_candidate_events")
    event_state = raw_event_state if isinstance(raw_event_state, dict) else {}
    raw_per_symbol = shaping.get("per_symbol")
    per_symbol = raw_per_symbol if isinstance(raw_per_symbol, list) else []
    for raw_row in per_symbol:
        if not isinstance(raw_row, Mapping):
            continue
        event_state["active_symbol_observation_count"] = (
            _int_or_default(event_state.get("active_symbol_observation_count")) + 1
        )
        penalty = _float_or_none(raw_row.get("early_peak_decay_penalty"))
        if penalty is None or float(penalty) <= 0.0:
            continue
        event_state["early_peak_decay_trigger_count"] = (
            _int_or_default(event_state.get("early_peak_decay_trigger_count")) + 1
        )
        action_kind = str(raw_row.get("slot_action_kind") or "unknown")
        raw_action_counts = event_state.get("early_peak_decay_trigger_action_kind_counts")
        action_counts = raw_action_counts if isinstance(raw_action_counts, dict) else {}
        action_counts[action_kind] = _int_or_default(action_counts.get(action_kind)) + 1
        event_state["early_peak_decay_trigger_action_kind_counts"] = action_counts
        pnl_ratio = _float_or_none(raw_row.get("current_pnl_ratio"))
        if pnl_ratio is None:
            continue
        pnl_value = float(pnl_ratio)
        observed_count = (
            _int_or_default(
                event_state.get("early_peak_decay_trigger_current_pnl_observed_count")
            )
            + 1
        )
        event_state["early_peak_decay_trigger_current_pnl_observed_count"] = observed_count
        event_state["early_peak_decay_trigger_current_pnl_sum"] = float(
            _float_or_none(event_state.get("early_peak_decay_trigger_current_pnl_sum")) or 0.0
        ) + pnl_value
        current_min = _float_or_none(
            event_state.get("early_peak_decay_trigger_current_pnl_min")
        )
        current_max = _float_or_none(
            event_state.get("early_peak_decay_trigger_current_pnl_max")
        )
        event_state["early_peak_decay_trigger_current_pnl_min"] = (
            pnl_value if current_min is None else min(float(current_min), pnl_value)
        )
        event_state["early_peak_decay_trigger_current_pnl_max"] = (
            pnl_value if current_max is None else max(float(current_max), pnl_value)
        )
        if pnl_value > 1e-12:
            bucket_key = "early_peak_decay_trigger_current_pnl_positive_count"
        elif pnl_value < -1e-12:
            bucket_key = "early_peak_decay_trigger_current_pnl_negative_count"
        else:
            bucket_key = "early_peak_decay_trigger_current_pnl_flat_count"
        event_state[bucket_key] = _int_or_default(event_state.get(bucket_key)) + 1


def _build_eval_reward_step_decomposition(
    reward_step_state: Mapping[str, object],
) -> JsonDict:
    step_count = _int_or_default(reward_step_state.get("step_count"))
    raw_components = reward_step_state.get("components")
    components = raw_components if isinstance(raw_components, Mapping) else {}
    component_sums: JsonDict = {}
    component_means: JsonDict = {}
    missing_components: list[str] = []
    for name, raw_component in components.items():
        component = raw_component if isinstance(raw_component, Mapping) else {}
        observed_count = _int_or_default(component.get("observed_count"))
        component_sums[str(name)] = _float_or_none(component.get("sum"))
        component_means[str(name)] = (
            float(_float_or_none(component.get("sum")) or 0.0) / float(step_count)
            if observed_count == step_count and step_count > 0
            else None
        )
        if observed_count != step_count:
            missing_components.append(str(name))
    raw_candidate_components = reward_step_state.get("reward_candidate_components")
    candidate_components = raw_candidate_components if isinstance(raw_candidate_components, Mapping) else {}
    candidate_component_sums: JsonDict = {}
    candidate_component_means: JsonDict = {}
    for name, raw_component in candidate_components.items():
        component = raw_component if isinstance(raw_component, Mapping) else {}
        observed_count = _int_or_default(component.get("observed_count"))
        candidate_component_sums[str(name)] = _float_or_none(component.get("sum"))
        candidate_component_means[str(name)] = (
            float(_float_or_none(component.get("sum")) or 0.0) / float(step_count)
            if observed_count == step_count and step_count > 0
            else None
        )
        if observed_count != step_count:
            missing_components.append(f"reward_candidate.{str(name)}")
    status = "ready" if step_count > 0 and not missing_components else "partial"
    raw_event_state = reward_step_state.get("reward_candidate_events")
    event_state = raw_event_state if isinstance(raw_event_state, Mapping) else {}
    active_symbol_observation_count = _int_or_default(
        event_state.get("active_symbol_observation_count")
    )
    early_peak_decay_trigger_count = _int_or_default(
        event_state.get("early_peak_decay_trigger_count")
    )
    current_pnl_observed_count = _int_or_default(
        event_state.get("early_peak_decay_trigger_current_pnl_observed_count")
    )
    current_pnl_sum = (
        _float_or_none(event_state.get("early_peak_decay_trigger_current_pnl_sum"))
        or 0.0
    )
    raw_action_counts = event_state.get("early_peak_decay_trigger_action_kind_counts")
    action_kind_counts = (
        {str(key): _int_or_default(value) for key, value in raw_action_counts.items()}
        if isinstance(raw_action_counts, Mapping)
        else {}
    )
    return {
        "facts_only": True,
        "status": status,
        "step_count": int(step_count),
        "component_sums": dict(component_sums),
        "mean_per_step": dict(component_means),
        "reward_candidate_component_sums": dict(candidate_component_sums),
        "reward_candidate_component_mean_per_step": dict(candidate_component_means),
        "reward_candidate_event_diagnostics": {
            "facts_only": True,
            "status": (
                "ready"
                if active_symbol_observation_count > 0
                else "not_available"
            ),
            "active_symbol_observation_count": int(active_symbol_observation_count),
            "early_peak_decay_trigger_count": int(early_peak_decay_trigger_count),
            "early_peak_decay_trigger_rate": (
                float(early_peak_decay_trigger_count)
                / float(active_symbol_observation_count)
                if active_symbol_observation_count > 0
                else None
            ),
            "early_peak_decay_trigger_current_pnl_observed_count": int(
                current_pnl_observed_count
            ),
            "early_peak_decay_trigger_current_pnl_mean": (
                float(current_pnl_sum) / float(current_pnl_observed_count)
                if current_pnl_observed_count > 0
                else None
            ),
            "early_peak_decay_trigger_current_pnl_min": _float_or_none(
                event_state.get("early_peak_decay_trigger_current_pnl_min")
            ),
            "early_peak_decay_trigger_current_pnl_max": _float_or_none(
                event_state.get("early_peak_decay_trigger_current_pnl_max")
            ),
            "early_peak_decay_trigger_current_pnl_positive_count": _int_or_default(
                event_state.get("early_peak_decay_trigger_current_pnl_positive_count")
            ),
            "early_peak_decay_trigger_current_pnl_flat_count": _int_or_default(
                event_state.get("early_peak_decay_trigger_current_pnl_flat_count")
            ),
            "early_peak_decay_trigger_current_pnl_negative_count": _int_or_default(
                event_state.get("early_peak_decay_trigger_current_pnl_negative_count")
            ),
            "early_peak_decay_trigger_action_kind_counts": dict(action_kind_counts),
            "limits": (
                "基于 post-action 仍持有股票的 eval step facts；完整卖出股票不会进入"
                "当步 reward_candidate_shaping.per_symbol。"
            ),
        },
        "missing_components": list(missing_components),
        "limits": "逐步训练环境 reward 汇总，仅用于研究诊断；不等同正式 offline_eval 收益，也不参与晋级。",
    }


def _merge_eval_step_diagnostics_outcome(
    *,
    episode_non_hold: bool,
    episode_executed_trade: bool,
    symbols_traded: set[str],
    step_non_hold: bool,
    step_executed_trade: bool,
    step_traded_symbols: list[str],
) -> tuple[bool, bool]:
    for symbol in list(step_traded_symbols):
        symbols_traded.add(str(symbol))
    return bool(episode_non_hold or step_non_hold), bool(episode_executed_trade or step_executed_trade)


def _build_eval_action_rate_summary(action_counts: Mapping[object, object]) -> JsonDict:
    total_steps = _int_or_default(action_counts.get(0), 0)
    total_steps += _int_or_default(action_counts.get(1), 0)
    total_steps += _int_or_default(action_counts.get(2), 0)
    total_steps += _int_or_default(action_counts.get("other"), 0)
    hold_rate = float(_int_or_default(action_counts.get(0), 0)) / float(max(1, total_steps))
    buy_rate = float(_int_or_default(action_counts.get(1), 0)) / float(max(1, total_steps))
    sell_rate = float(_int_or_default(action_counts.get(2), 0)) / float(max(1, total_steps))
    max_rate = float(max(hold_rate, buy_rate, sell_rate))
    if max_rate == hold_rate:
        collapse_action = "hold"
    elif max_rate == buy_rate:
        collapse_action = "buy"
    else:
        collapse_action = "sell"
    return {
        "total_steps": int(total_steps),
        "hold_rate": float(hold_rate),
        "buy_rate": float(buy_rate),
        "sell_rate": float(sell_rate),
        "collapse_action": str(collapse_action),
    }


def _build_eval_diagnostics_initial_state(
    *,
    seat_target_position_buckets: list[float],
) -> tuple[dict[object, int], JsonDict, JsonDict, JsonDict]:
    action_counts: dict[object, int] = {0: 0, 1: 0, 2: 0, "other": 0}
    bucket_action_counts: dict[str, int] = {
        f"bucket_{idx}": 0
        for idx in range(int(len(seat_target_position_buckets)))
    }
    bucket_action_state: JsonDict = {
        "counts": bucket_action_counts,
        "total": 0,
        "target_bucket_id_sum": 0.0,
        "target_position_ratio_sum": 0.0,
    }
    continuous_action_state: JsonDict = {
        "count": 0,
        "boundary_hit_count": 0,
        "lower_boundary_hit_count": 0,
        "upper_boundary_hit_count": 0,
        "target_position_ratio_sum": 0.0,
        "target_position_delta_abs_sum": 0.0,
    }
    trade_diag: JsonDict = {
        "buy": {"attempts": 0, "executed": 0, "blocked": 0, "block_reasons": {}},
        "sell": {"attempts": 0, "executed": 0, "blocked": 0, "block_reasons": {}},
    }
    return action_counts, bucket_action_state, continuous_action_state, trade_diag


def _build_eval_diagnostics_contexts(
    *,
    seat_target_position_buckets: list[float],
    reward_mode_effective: str,
    turnover_penalty_coef: float,
    invalid_action_penalty: float,
    env_cost_proxy_notes: str,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    bucket_action_space_family_id: str,
    continuous_action_space_family_id: str,
    continuous_action_edge_epsilon: float,
    build_action_space_identity_fn: Callable[..., Mapping[str, object]],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> _EvalDiagnosticsContexts:
    action_counts, bucket_action_state, continuous_action_state, trade_diag = _build_eval_diagnostics_initial_state(
        seat_target_position_buckets=list(seat_target_position_buckets),
    )
    reward_step_state = _build_eval_reward_step_state()
    fee_diag, fee_model_rate_only, fee_model_with_min, order_cls, trade_cls, dt_module = (
        _build_eval_fee_diagnostics_context(
            reward_mode_effective=str(reward_mode_effective),
            turnover_penalty_coef=float(turnover_penalty_coef),
            invalid_action_penalty=float(invalid_action_penalty),
            env_cost_proxy_notes=str(env_cost_proxy_notes),
            diagnostic_exceptions=diagnostic_exceptions,
        )
    )
    action_diag_context, result_action_diag_context = _build_eval_action_diagnostics_context(
        env_family=str(env_family),
        action_space_family=str(action_space_family),
        seat_env_family_id=str(seat_env_family_id),
        bucket_action_space_family_id=str(bucket_action_space_family_id),
        continuous_action_space_family_id=str(continuous_action_space_family_id),
        seat_target_position_buckets=list(seat_target_position_buckets),
        build_action_space_identity_fn=build_action_space_identity_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    return {
        "metrics_list": [],
        "eval_action_max_id": _resolve_eval_action_max_id(
            env_family=str(env_family),
            seat_env_family_id=str(seat_env_family_id),
            seat_target_position_buckets=list(seat_target_position_buckets),
        ),
        "action_counts": action_counts,
        "bucket_action_state": bucket_action_state,
        "continuous_action_state": continuous_action_state,
        "trade_diag": trade_diag,
        "fee_diag": fee_diag,
        "reward_step_state": reward_step_state,
        "fee_model_rate_only": fee_model_rate_only,
        "fee_model_with_min": fee_model_with_min,
        "order_cls": order_cls,
        "trade_cls": trade_cls,
        "dt_module": dt_module,
        "action_diag_context": action_diag_context,
        "result_action_diag_context": result_action_diag_context,
        "step_info_diagnostics_context": {
            "action_space_family": str(action_space_family),
            "bucket_action_space_family_id": str(bucket_action_space_family_id),
            "continuous_action_space_family_id": str(continuous_action_space_family_id),
            "seat_target_position_buckets": list(seat_target_position_buckets),
            "continuous_action_edge_epsilon": float(continuous_action_edge_epsilon),
            "fee_model_rate_only": fee_model_rate_only,
            "fee_model_with_min": fee_model_with_min,
            "order_cls": order_cls,
            "trade_cls": trade_cls,
            "dt_module": dt_module,
        },
        "episodes_with_non_hold": 0,
        "symbols_touched": set(),
        "symbols_traded": set(),
        "episodes_with_executed_trade": 0,
    }


def _extract_eval_reset_symbols(info: object) -> tuple[str, list[str]]:
    symbol = ""
    symbols: list[str] = []
    if not isinstance(info, dict):
        return symbol, symbols
    symbol_raw = info.get("symbol")
    symbol = str(symbol_raw).strip() if symbol_raw is not None else ""
    symbols_raw = info.get("symbols")
    if isinstance(symbols_raw, (list, tuple)):
        for item in symbols_raw:
            value = str(item).strip()
            if value:
                symbols.append(value)
    return symbol, symbols


def _extract_eval_reset_symbol_and_update_touched(
    *,
    info: object,
    symbols_touched: set[str],
) -> str:
    symbol, reset_symbols = _extract_eval_reset_symbols(info)
    for item in reset_symbols:
        symbols_touched.add(str(item))
    if symbol:
        symbols_touched.add(str(symbol))
    return str(symbol)


def _resolve_eval_action_max_id(
    *,
    env_family: str,
    seat_env_family_id: str,
    seat_target_position_buckets: list[float],
) -> int:
    if str(env_family) == str(seat_env_family_id):
        return int(len(seat_target_position_buckets) - 1)
    return 2


def _build_eval_symbol_maps(
    *,
    holdout_map: object,
    holdout_map_effective: object,
    broad_train_map_effective: object,
    fine_map_effective: object,
) -> tuple[JsonDict, JsonDict]:
    long_eval_symbol_map = (
        dict(holdout_map)
        if isinstance(holdout_map, dict) and holdout_map
        else (
            dict(broad_train_map_effective)
            if isinstance(broad_train_map_effective, dict) and broad_train_map_effective
            else (dict(fine_map_effective) if isinstance(fine_map_effective, dict) else {})
        )
    )
    recent_eval_symbol_map = (
        dict(holdout_map_effective)
        if isinstance(holdout_map_effective, dict) and holdout_map_effective
        else (dict(fine_map_effective) if isinstance(fine_map_effective, dict) else {})
    )
    return long_eval_symbol_map, recent_eval_symbol_map


def _build_eval_summary_payload(
    *,
    eval_metrics: Mapping[str, object],
    window_days: int,
    label: str,
) -> JsonDict:
    metrics = dict(eval_metrics or {}) if isinstance(eval_metrics, Mapping) else {}
    profitability_after_fee = metrics.get("profitability_after_fee")
    profitability_after_fee_source = str(metrics.get("profitability_after_fee_source") or "")
    if not isinstance(profitability_after_fee, (int, float)):
        raw_profitability_after_fee_estimate = metrics.get("profitability_after_fee_estimate")
        profitability_after_fee_estimate = (
            dict(raw_profitability_after_fee_estimate)
            if isinstance(raw_profitability_after_fee_estimate, Mapping)
            else {}
        )
        profitability_after_fee_est = profitability_after_fee_estimate.get("realistic_with_min_commission")
        if isinstance(profitability_after_fee_est, (int, float)):
            profitability_after_fee = float(profitability_after_fee_est)
            profitability_after_fee_source = (
                "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
            )
    turnover_cost_ratio = metrics.get("turnover_cost_ratio")
    if not isinstance(turnover_cost_ratio, (int, float)):
        raw_cost_diagnostics = metrics.get("cost_diagnostics")
        cost_diagnostics = dict(raw_cost_diagnostics) if isinstance(raw_cost_diagnostics, Mapping) else {}
        raw_estimated_fees_ratio = cost_diagnostics.get("estimated_fees_ratio_of_notional")
        estimated_fees_ratio = (
            dict(raw_estimated_fees_ratio)
            if isinstance(raw_estimated_fees_ratio, Mapping)
            else {}
        )
        turnover_cost_ratio_est = estimated_fees_ratio.get("realistic_with_min_commission")
        if isinstance(turnover_cost_ratio_est, (int, float)):
            turnover_cost_ratio = float(turnover_cost_ratio_est)
    return {
        "label": str(label),
        "window_days": int(window_days),
        "status": str(metrics.get("status") or "ready"),
        "profitability_mean": metrics.get("profitability_mean"),
        "profitability_after_fee": profitability_after_fee,
        "profitability_after_fee_source": str(profitability_after_fee_source),
        "risk_adjusted_return_mean": metrics.get("risk_adjusted_return_mean"),
        "max_drawdown_mean": metrics.get("max_drawdown_mean"),
        "win_rate_mean": metrics.get("win_rate_mean"),
        "trade_win_rate_mean": metrics.get("trade_win_rate_mean"),
        "turnover_cost_ratio": turnover_cost_ratio,
        "errors": _list_or_empty(metrics.get("errors")),
        "notes": _list_or_empty(metrics.get("notes")),
    }


def _record_eval_runtime_timing_metadata(
    *,
    runtime_timing: JsonDict,
    meta: JsonDict,
    eval_total_sec: float,
    long_eval_total_sec: float,
    recent_eval_total_sec: float,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> None:
    try:
        raw_timing_node = runtime_timing.get("vector_env")
        timing_node = raw_timing_node if isinstance(raw_timing_node, dict) else {}
        timing_node["eval_wall_time_sec"] = float(eval_total_sec)
        timing_node["eval_long_horizon_wall_time_sec"] = float(long_eval_total_sec)
        timing_node["eval_recent_horizon_wall_time_sec"] = float(recent_eval_total_sec)
        runtime_timing["vector_env"] = timing_node
        meta["runtime_timing"] = runtime_timing
    except diagnostic_exceptions:
        pass


def _build_empty_eval_risk_response_diagnostics() -> JsonDict:
    empty_node = {
        "seen_count_total": 0,
        "de_risking_count_total": 0,
        "holding_risk_count_total": 0,
        "adding_risk_count_total": 0,
        "de_risk_rate": None,
        "adding_risk_rate": None,
        "avg_de_risk_ratio": None,
    }
    return {
        "by_signal": {
            "stop_loss": dict(empty_node),
            "take_profit": dict(empty_node),
        }
    }


def _build_empty_eval_result_payload(
    *,
    eval_episodes: int,
    action_diagnostics: Mapping[str, object],
) -> JsonDict:
    return {
        "episodes": int(eval_episodes),
        "collected": 0,
        "risk_response_diagnostics": _build_empty_eval_risk_response_diagnostics(),
        "action_diagnostics": dict(action_diagnostics),
    }


__all__ = [
    "_build_eval_diagnostics_contexts",
    "_build_eval_result_payload_from_context",
    "_build_eval_summary_payload",
    "_build_eval_symbol_maps",
    "_estimate_executed_trade_fees_reward",
    "_extract_eval_reset_symbol_and_update_touched",
    "_merge_eval_step_diagnostics_outcome",
    "_record_eval_episode_completion",
    "_record_eval_runtime_timing_metadata",
    "_record_eval_step_info_diagnostics",
]


def _build_empty_eval_result_payload_from_state(
    *,
    eval_episodes: int,
    action_rate_summary: Mapping[str, object],
    bucket_action_state: Mapping[str, object],
    continuous_action_state: Mapping[str, object],
    action_counts: Mapping[object, object],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    **action_diag_context: object,
) -> JsonDict:
    action_diagnostics = _build_eval_action_diagnostics_from_rate_summary(
        **action_diag_context,
        action_rate_summary=dict(action_rate_summary),
        bucket_action_state=dict(bucket_action_state),
        continuous_action_state=dict(continuous_action_state),
        action_counts=dict(action_counts),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        eval_episodes=int(eval_episodes),
    )
    return _build_empty_eval_result_payload(
        eval_episodes=int(eval_episodes),
        action_diagnostics=dict(action_diagnostics),
    )


def _build_eval_risk_response_diagnostics(metrics_list: Sequence[Mapping[str, object]]) -> JsonDict:
    by_signal: JsonDict = {}
    for signal in ("stop_loss", "take_profit"):
        seen_total = 0
        de_risking_total = 0
        holding_total = 0
        adding_total = 0
        avg_ratio_weighted_sum = 0.0
        avg_ratio_weighted_count = 0
        for m in metrics_list:
            raw_payload = m.get("risk_response_summary")
            payload = dict(raw_payload) if isinstance(raw_payload, Mapping) else {}
            raw_nodes = payload.get("by_signal")
            nodes = dict(raw_nodes) if isinstance(raw_nodes, Mapping) else {}
            raw_row = nodes.get(signal)
            row = dict(raw_row) if isinstance(raw_row, Mapping) else {}
            if not row:
                continue
            seen = _int_or_default(row.get("seen_count"))
            de_risking = _int_or_default(row.get("de_risking_count"))
            holding = _int_or_default(row.get("holding_risk_count"))
            adding = _int_or_default(row.get("adding_risk_count"))
            seen_total += int(seen)
            de_risking_total += int(de_risking)
            holding_total += int(holding)
            adding_total += int(adding)
            avg_ratio0 = _float_or_none(row.get("avg_de_risk_ratio"))
            if avg_ratio0 is not None and seen > 0:
                avg_ratio_weighted_sum += float(avg_ratio0) * float(seen)
                avg_ratio_weighted_count += int(seen)
        by_signal[signal] = {
            "seen_count_total": int(seen_total),
            "de_risking_count_total": int(de_risking_total),
            "holding_risk_count_total": int(holding_total),
            "adding_risk_count_total": int(adding_total),
            "de_risk_rate": (
                float(de_risking_total) / float(seen_total)
                if seen_total > 0
                else None
            ),
            "adding_risk_rate": (
                float(adding_total) / float(seen_total)
                if seen_total > 0
                else None
            ),
            "avg_de_risk_ratio": (
                float(avg_ratio_weighted_sum) / float(avg_ratio_weighted_count)
                if avg_ratio_weighted_count > 0
                else None
            ),
        }
    return {
        "by_signal": dict(by_signal),
    }


def _build_bucket_action_usage_summary(
    *,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    bucket_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    bucket_action_counts: Mapping[str, object],
    bucket_action_total: int,
    bucket_target_bucket_id_sum: float,
    bucket_target_position_ratio_sum: float,
) -> JsonDict | None:
    if str(env_family) != str(seat_env_family_id) or str(action_space_family) != str(bucket_action_space_family_id):
        return None
    counts = {
        f"bucket_{idx}": _int_or_default(bucket_action_counts.get(f"bucket_{idx}"))
        for idx in range(int(len(seat_target_position_buckets)))
    }
    total = int(bucket_action_total or 0)
    if total <= 0:
        total = int(sum(int(v or 0) for v in counts.values()))
    rates = {
        key: (float(value) / float(total) if total > 0 else 0.0)
        for key, value in counts.items()
    }
    last_bucket_key = f"bucket_{max(0, int(len(seat_target_position_buckets)) - 1)}"
    zero_bucket_count = int(counts.get("bucket_0", 0) or 0)
    top_bucket_count = int(counts.get(last_bucket_key, 0) or 0)
    edge_bucket_count = int(zero_bucket_count + (top_bucket_count if last_bucket_key != "bucket_0" else 0))
    edge_bucket_rate = float(edge_bucket_count / total) if total > 0 else None
    distinct_bucket_count = int(sum(1 for value in counts.values() if int(value or 0) > 0))
    saturation_min_total = int(max(8, len(seat_target_position_buckets)))
    return {
        "configured_bucket_count": int(len(seat_target_position_buckets)),
        "configured_target_position_buckets": [float(x) for x in seat_target_position_buckets],
        "bucket_action_counts": dict(counts),
        "bucket_action_rates": dict(rates),
        "bucket_action_total": int(total),
        "zero_bucket_rate": float(rates.get("bucket_0", 0.0) or 0.0) if total > 0 else None,
        "top_bucket_rate": float(rates.get(last_bucket_key, 0.0) or 0.0) if total > 0 else None,
        "edge_bucket_rate": edge_bucket_rate,
        "non_edge_bucket_rate": (
            float(max(0.0, 1.0 - float(edge_bucket_rate or 0.0)))
            if total > 0
            else None
        ),
        "distinct_bucket_count": int(distinct_bucket_count),
        "avg_target_bucket_id": (
            float(bucket_target_bucket_id_sum) / float(total)
            if total > 0
            else None
        ),
        "avg_target_position_ratio": (
            float(bucket_target_position_ratio_sum) / float(total)
            if total > 0
            else None
        ),
        "bucket_saturation_suspected": bool(
            total >= saturation_min_total
            and float(edge_bucket_rate or 0.0) >= 0.85
            and int(distinct_bucket_count) <= 2
        ),
    }


def _build_continuous_action_usage_summary(
    *,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    continuous_action_space_family_id: str,
    continuous_action_count: int,
    continuous_boundary_hit_count: int,
    continuous_lower_boundary_hit_count: int,
    continuous_upper_boundary_hit_count: int,
    continuous_target_position_ratio_sum: float,
    continuous_target_position_delta_abs_sum: float,
) -> JsonDict | None:
    if str(env_family) != str(seat_env_family_id) or str(action_space_family) != str(continuous_action_space_family_id):
        return None
    total = int(continuous_action_count or 0)
    if total <= 0:
        return {
            "action_count": 0,
            "boundary_hit_rate": None,
            "lower_boundary_hit_rate": None,
            "upper_boundary_hit_rate": None,
            "non_boundary_rate": None,
            "avg_target_position_ratio": None,
            "avg_target_position_delta_abs": None,
        }
    return {
        "action_count": int(total),
        "boundary_hit_rate": float(continuous_boundary_hit_count) / float(total),
        "lower_boundary_hit_rate": float(continuous_lower_boundary_hit_count) / float(total),
        "upper_boundary_hit_rate": float(continuous_upper_boundary_hit_count) / float(total),
        "non_boundary_rate": float(
            max(
                0.0,
                1.0
                - (
                    float(continuous_lower_boundary_hit_count + continuous_upper_boundary_hit_count)
                    / float(total)
                ),
            )
        ),
        "avg_target_position_ratio": float(continuous_target_position_ratio_sum) / float(total),
        "avg_target_position_delta_abs": float(continuous_target_position_delta_abs_sum) / float(total),
    }


def _build_eval_action_diagnostics_payload(
    *,
    action_counts: Mapping[object, object],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    eval_episodes: int,
    total_steps: int,
    hold_rate: float,
    buy_rate: float,
    sell_rate: float,
    collapse_action: str,
    bucket_action_usage: Mapping[str, object] | None,
    bucket_diag_state: Mapping[str, object],
    continuous_action_usage: Mapping[str, object] | None,
    continuous_diag_state: Mapping[str, object],
    action_space_summary: Mapping[str, object] | None,
    action_space_diag_state: Mapping[str, object],
) -> JsonDict:
    component_states = {
        "bucket_action_usage": dict(bucket_diag_state),
        "continuous_action_usage": dict(continuous_diag_state),
        "action_space_summary": dict(action_space_diag_state),
    }
    errors: list[str] = []
    notes: list[str] = []
    applicable_statuses: list[str] = []
    for state in component_states.values():
        errors.extend([str(x) for x in _list_or_empty(state.get("errors")) if str(x)])
        notes.extend([str(x) for x in _list_or_empty(state.get("notes")) if str(x)])
        status0 = str(state.get("status") or "")
        if status0 and status0 != "not_applicable":
            applicable_statuses.append(status0)
    overall_status = (
        "degraded"
        if errors or any(status0 != "ready" for status0 in applicable_statuses)
        else "ready"
    )
    action_diagnostics = {
        "status": str(overall_status),
        "errors": list(errors),
        "notes": list(notes),
        "diagnostics_state": {
            "status": str(overall_status),
            "components": dict(component_states),
            "errors": list(errors),
            "notes": list(notes),
        },
        "action_counts": dict(action_counts),
        "action_rates": {"hold": hold_rate, "buy": buy_rate, "sell": sell_rate},
        "trade_execution": dict(trade_diag),
        "symbol_diagnostics": {
            "symbols_touched": sorted(symbols_touched),
            "symbols_traded": sorted(symbols_traded),
            "episodes_with_executed_trade": int(episodes_with_executed_trade),
        },
        "total_steps": int(total_steps),
        "episodes_with_non_hold": int(episodes_with_non_hold),
        "episodes_total": int(eval_episodes),
        "hold_collapse_suspected": bool(hold_rate >= 0.98),
        "action_collapse_suspected": bool(max(hold_rate, buy_rate, sell_rate) >= 0.98),
        "action_collapse_action": str(collapse_action),
    }
    if isinstance(bucket_action_usage, Mapping):
        action_diagnostics["bucket_action_usage"] = dict(bucket_action_usage)
    if isinstance(continuous_action_usage, Mapping):
        action_diagnostics["continuous_action_usage"] = dict(continuous_action_usage)
    if isinstance(action_space_summary, Mapping):
        action_diagnostics["action_space_summary"] = dict(action_space_summary)
    return action_diagnostics


def _safe_build_eval_action_diagnostics_payload(
    *,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    bucket_action_space_family_id: str,
    continuous_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    bucket_action_counts: Mapping[str, object],
    bucket_action_total: int,
    bucket_target_bucket_id_sum: float,
    bucket_target_position_ratio_sum: float,
    continuous_action_count: int,
    continuous_boundary_hit_count: int,
    continuous_lower_boundary_hit_count: int,
    continuous_upper_boundary_hit_count: int,
    continuous_target_position_ratio_sum: float,
    continuous_target_position_delta_abs_sum: float,
    action_counts: Mapping[object, object],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    eval_episodes: int,
    total_steps: int,
    hold_rate: float,
    buy_rate: float,
    sell_rate: float,
    collapse_action: str,
    build_action_space_identity_fn: Callable[..., Mapping[str, object]],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    def _safe_build_bucket_action_usage_summary() -> tuple[JsonDict | None, JsonDict]:
        if str(env_family) != str(seat_env_family_id):
            return None, {
                "status": "not_applicable",
                "errors": [],
                "notes": [f"env_family={env_family}"],
            }
        if str(action_space_family) != str(bucket_action_space_family_id):
            return None, {
                "status": "not_applicable",
                "errors": [],
                "notes": [f"action_space_family={action_space_family}"],
            }
        try:
            payload = _build_bucket_action_usage_summary(
                env_family=str(env_family),
                action_space_family=str(action_space_family),
                seat_env_family_id=str(seat_env_family_id),
                bucket_action_space_family_id=str(bucket_action_space_family_id),
                seat_target_position_buckets=list(seat_target_position_buckets),
                bucket_action_counts=dict(bucket_action_counts),
                bucket_action_total=int(bucket_action_total),
                bucket_target_bucket_id_sum=float(bucket_target_bucket_id_sum),
                bucket_target_position_ratio_sum=float(bucket_target_position_ratio_sum),
            )
        except diagnostic_exceptions as exc:
            return None, {
                "status": "error",
                "errors": [f"bucket_action_usage_summary_build_failed:{exc}"],
                "notes": [],
            }
        if isinstance(payload, dict):
            return payload, {"status": "ready", "errors": [], "notes": []}
        return None, {
            "status": "error",
            "errors": ["bucket_action_usage_summary_missing"],
            "notes": [],
        }

    def _safe_build_continuous_action_usage_summary() -> tuple[JsonDict | None, JsonDict]:
        if str(env_family) != str(seat_env_family_id):
            return None, {
                "status": "not_applicable",
                "errors": [],
                "notes": [f"env_family={env_family}"],
            }
        if str(action_space_family) != str(continuous_action_space_family_id):
            return None, {
                "status": "not_applicable",
                "errors": [],
                "notes": [f"action_space_family={action_space_family}"],
            }
        try:
            payload = _build_continuous_action_usage_summary(
                env_family=str(env_family),
                action_space_family=str(action_space_family),
                seat_env_family_id=str(seat_env_family_id),
                continuous_action_space_family_id=str(continuous_action_space_family_id),
                continuous_action_count=int(continuous_action_count),
                continuous_boundary_hit_count=int(continuous_boundary_hit_count),
                continuous_lower_boundary_hit_count=int(continuous_lower_boundary_hit_count),
                continuous_upper_boundary_hit_count=int(continuous_upper_boundary_hit_count),
                continuous_target_position_ratio_sum=float(continuous_target_position_ratio_sum),
                continuous_target_position_delta_abs_sum=float(continuous_target_position_delta_abs_sum),
            )
        except diagnostic_exceptions as exc:
            return None, {
                "status": "error",
                "errors": [f"continuous_action_usage_summary_build_failed:{exc}"],
                "notes": [],
            }
        if isinstance(payload, dict):
            return payload, {"status": "ready", "errors": [], "notes": []}
        return None, {
            "status": "error",
            "errors": ["continuous_action_usage_summary_missing"],
            "notes": [],
        }

    def _safe_build_action_space_summary(
        *,
        bucket_action_usage: Mapping[str, object] | None,
        continuous_action_usage: Mapping[str, object] | None,
    ) -> tuple[JsonDict | None, JsonDict]:
        try:
            payload = build_action_space_identity_fn(
                env_family=str(env_family),
                action_space_family=str(action_space_family),
                target_position_buckets=list(seat_target_position_buckets),
                bucket_action_usage=bucket_action_usage if isinstance(bucket_action_usage, dict) else {},
                continuous_action_usage=(
                    continuous_action_usage if isinstance(continuous_action_usage, dict) else {}
                ),
            )
        except diagnostic_exceptions as exc:
            return None, {
                "status": "error",
                "errors": [f"action_space_summary_build_failed:{exc}"],
                "notes": [],
            }
        if isinstance(payload, Mapping):
            return dict(payload), {"status": "ready", "errors": [], "notes": []}
        return None, {
            "status": "error",
            "errors": ["action_space_summary_missing"],
            "notes": [],
        }

    bucket_action_usage, bucket_diag_state = _safe_build_bucket_action_usage_summary()
    continuous_action_usage, continuous_diag_state = _safe_build_continuous_action_usage_summary()
    action_space_summary, action_space_diag_state = _safe_build_action_space_summary(
        bucket_action_usage=bucket_action_usage,
        continuous_action_usage=continuous_action_usage,
    )
    return _build_eval_action_diagnostics_payload(
        action_counts=dict(action_counts),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        eval_episodes=int(eval_episodes),
        total_steps=int(total_steps),
        hold_rate=float(hold_rate),
        buy_rate=float(buy_rate),
        sell_rate=float(sell_rate),
        collapse_action=str(collapse_action),
        bucket_action_usage=bucket_action_usage,
        bucket_diag_state=dict(bucket_diag_state),
        continuous_action_usage=continuous_action_usage,
        continuous_diag_state=dict(continuous_diag_state),
        action_space_summary=action_space_summary,
        action_space_diag_state=dict(action_space_diag_state),
    )


def _build_eval_action_diagnostics_from_state(
    *,
    env_family: str,
    action_space_family: str,
    seat_env_family_id: str,
    bucket_action_space_family_id: str,
    continuous_action_space_family_id: str,
    seat_target_position_buckets: list[float],
    bucket_action_state: Mapping[str, object],
    continuous_action_state: Mapping[str, object],
    action_counts: Mapping[object, object],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    eval_episodes: int,
    total_steps: int,
    hold_rate: float,
    buy_rate: float,
    sell_rate: float,
    collapse_action: str,
    build_action_space_identity_fn: Callable[..., Mapping[str, object]],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    raw_bucket_counts = bucket_action_state.get("counts")
    bucket_counts = dict(raw_bucket_counts) if isinstance(raw_bucket_counts, Mapping) else {}
    bucket_action_total = _int_or_default(bucket_action_state.get("total"))
    bucket_target_bucket_id_sum = _float_or_none(bucket_action_state.get("target_bucket_id_sum")) or 0.0
    bucket_target_position_ratio_sum = _float_or_none(bucket_action_state.get("target_position_ratio_sum")) or 0.0
    continuous_action_count = _int_or_default(continuous_action_state.get("count"))
    continuous_boundary_hit_count = _int_or_default(continuous_action_state.get("boundary_hit_count"))
    continuous_lower_boundary_hit_count = _int_or_default(
        continuous_action_state.get("lower_boundary_hit_count")
    )
    continuous_upper_boundary_hit_count = _int_or_default(
        continuous_action_state.get("upper_boundary_hit_count")
    )
    continuous_target_position_ratio_sum = (
        _float_or_none(continuous_action_state.get("target_position_ratio_sum")) or 0.0
    )
    continuous_target_position_delta_abs_sum = (
        _float_or_none(continuous_action_state.get("target_position_delta_abs_sum")) or 0.0
    )
    return _safe_build_eval_action_diagnostics_payload(
        env_family=str(env_family),
        action_space_family=str(action_space_family),
        seat_env_family_id=str(seat_env_family_id),
        bucket_action_space_family_id=str(bucket_action_space_family_id),
        continuous_action_space_family_id=str(continuous_action_space_family_id),
        seat_target_position_buckets=list(seat_target_position_buckets),
        bucket_action_counts=bucket_counts,
        bucket_action_total=bucket_action_total,
        bucket_target_bucket_id_sum=bucket_target_bucket_id_sum,
        bucket_target_position_ratio_sum=bucket_target_position_ratio_sum,
        continuous_action_count=continuous_action_count,
        continuous_boundary_hit_count=continuous_boundary_hit_count,
        continuous_lower_boundary_hit_count=continuous_lower_boundary_hit_count,
        continuous_upper_boundary_hit_count=continuous_upper_boundary_hit_count,
        continuous_target_position_ratio_sum=continuous_target_position_ratio_sum,
        continuous_target_position_delta_abs_sum=continuous_target_position_delta_abs_sum,
        action_counts=dict(action_counts),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        eval_episodes=int(eval_episodes),
        total_steps=int(total_steps),
        hold_rate=float(hold_rate),
        buy_rate=float(buy_rate),
        sell_rate=float(sell_rate),
        collapse_action=str(collapse_action),
        build_action_space_identity_fn=build_action_space_identity_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )


def _build_eval_action_diagnostics_from_rate_summary(
    *,
    action_rate_summary: Mapping[str, object],
    **kwargs: object,
) -> JsonDict:
    raw_seat_target_position_buckets = kwargs["seat_target_position_buckets"]
    seat_target_position_buckets = (
        list(raw_seat_target_position_buckets)
        if isinstance(raw_seat_target_position_buckets, list)
        else []
    )
    raw_bucket_action_state = kwargs["bucket_action_state"]
    bucket_action_state = dict(raw_bucket_action_state) if isinstance(raw_bucket_action_state, Mapping) else {}
    raw_continuous_action_state = kwargs["continuous_action_state"]
    continuous_action_state = (
        dict(raw_continuous_action_state)
        if isinstance(raw_continuous_action_state, Mapping)
        else {}
    )
    raw_action_counts = kwargs["action_counts"]
    action_counts = dict(raw_action_counts) if isinstance(raw_action_counts, Mapping) else {}
    raw_trade_diag = kwargs["trade_diag"]
    trade_diag = dict(raw_trade_diag) if isinstance(raw_trade_diag, Mapping) else {}
    raw_symbols_touched = kwargs["symbols_touched"]
    symbols_touched = set(raw_symbols_touched) if isinstance(raw_symbols_touched, set) else set()
    raw_symbols_traded = kwargs["symbols_traded"]
    symbols_traded = set(raw_symbols_traded) if isinstance(raw_symbols_traded, set) else set()
    raw_build_action_space_identity_fn = kwargs["build_action_space_identity_fn"]
    build_action_space_identity_fn: Callable[..., Mapping[str, object]] = (
        cast(Callable[..., Mapping[str, object]], raw_build_action_space_identity_fn)
        if callable(raw_build_action_space_identity_fn)
        else (lambda **_: {})
    )
    raw_diagnostic_exceptions = kwargs["diagnostic_exceptions"]
    diagnostic_exceptions: tuple[type[BaseException], ...] = (
        raw_diagnostic_exceptions
        if isinstance(raw_diagnostic_exceptions, tuple)
        and all(isinstance(item, type) and issubclass(item, BaseException) for item in raw_diagnostic_exceptions)
        else (Exception,)
    )
    return _build_eval_action_diagnostics_from_state(
        env_family=str(kwargs["env_family"]),
        action_space_family=str(kwargs["action_space_family"]),
        seat_env_family_id=str(kwargs["seat_env_family_id"]),
        bucket_action_space_family_id=str(kwargs["bucket_action_space_family_id"]),
        continuous_action_space_family_id=str(kwargs["continuous_action_space_family_id"]),
        seat_target_position_buckets=seat_target_position_buckets,
        bucket_action_state=bucket_action_state,
        continuous_action_state=continuous_action_state,
        action_counts=action_counts,
        trade_diag=trade_diag,
        symbols_touched=symbols_touched,
        symbols_traded=symbols_traded,
        episodes_with_executed_trade=_int_or_default(kwargs["episodes_with_executed_trade"]),
        episodes_with_non_hold=_int_or_default(kwargs["episodes_with_non_hold"]),
        eval_episodes=_int_or_default(kwargs["eval_episodes"]),
        build_action_space_identity_fn=build_action_space_identity_fn,
        diagnostic_exceptions=diagnostic_exceptions,
        total_steps=_int_or_default(action_rate_summary.get("total_steps")),
        hold_rate=_float_or_none(action_rate_summary.get("hold_rate")) or 0.0,
        buy_rate=_float_or_none(action_rate_summary.get("buy_rate")) or 0.0,
        sell_rate=_float_or_none(action_rate_summary.get("sell_rate")) or 0.0,
        collapse_action=str(action_rate_summary["collapse_action"]),
    )


def _apply_eval_fee_impact_diagnostics(
    *,
    fee_diag: Mapping[str, object],
    eval_episodes: int,
    initial_balance: float,
    profitability_mean: float | None,
) -> tuple[JsonDict, JsonDict]:
    out_fee_diag = dict(fee_diag)
    raw_executed = out_fee_diag.get("executed")
    ex = dict(raw_executed) if isinstance(raw_executed, Mapping) else {}
    raw_fee_abs = out_fee_diag.get("estimated_fees_abs")
    fee_abs = dict(raw_fee_abs) if isinstance(raw_fee_abs, Mapping) else {}
    notional_total = _float_or_none(ex.get("notional_total")) or 0.0
    if notional_total > 0.0:
        out_fee_diag["estimated_fees_ratio_of_notional"] = {
            "rate_only_min0": (_float_or_none(fee_abs.get("rate_only_min0")) or 0.0) / notional_total,
            "realistic_with_min_commission": (
                (_float_or_none(fee_abs.get("realistic_with_min_commission")) or 0.0) / notional_total
            ),
        }

    n_ep = max(1, int(eval_episodes))
    ib = float(initial_balance or 0.0)
    if ib > 0.0:
        avg_fee_min0 = (_float_or_none(fee_abs.get("rate_only_min0")) or 0.0) / float(n_ep)
        avg_fee_min5 = (_float_or_none(fee_abs.get("realistic_with_min_commission")) or 0.0) / float(n_ep)
        out_fee_diag["estimated_fee_impact_on_profitability"] = {
            "notes": "approx: avg_fees_per_episode / initial_balance",
            "rate_only_min0": float(avg_fee_min0) / float(ib),
            "realistic_with_min_commission": float(avg_fee_min5) / float(ib),
        }

    net_prof: JsonDict = {
        "rate_only_min0": None,
        "realistic_with_min_commission": None,
        "notes": "approx: profitability_mean - (avg_fees_per_episode / initial_balance)",
    }
    raw_impact = out_fee_diag.get("estimated_fee_impact_on_profitability")
    imp = dict(raw_impact) if isinstance(raw_impact, Mapping) else {}
    if isinstance(profitability_mean, (int, float)):
        a = imp.get("rate_only_min0")
        b = imp.get("realistic_with_min_commission")
        if isinstance(a, (int, float)):
            net_prof["rate_only_min0"] = float(profitability_mean) - float(a)
        if isinstance(b, (int, float)):
            net_prof["realistic_with_min_commission"] = float(profitability_mean) - float(b)
    return out_fee_diag, net_prof


def _safe_apply_eval_fee_impact_diagnostics(
    *,
    fee_diag: Mapping[str, object],
    eval_episodes: int,
    initial_balance: float,
    profitability_mean: float | None,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict]:
    try:
        return _apply_eval_fee_impact_diagnostics(
            fee_diag=dict(fee_diag),
            eval_episodes=int(eval_episodes),
            initial_balance=float(initial_balance or 0.0),
            profitability_mean=profitability_mean,
        )
    except diagnostic_exceptions as exc:
        out_fee_diag = dict(fee_diag)
        raw_errors = out_fee_diag.get("errors")
        errors = list(raw_errors) if isinstance(raw_errors, list) else []
        errors.append(str(exc))
        out_fee_diag["errors"] = errors
        if str(out_fee_diag.get("status") or "") == "ready":
            out_fee_diag["status"] = "degraded"
        return out_fee_diag, {
            "rate_only_min0": None,
            "realistic_with_min_commission": None,
            "notes": "approx: profitability_mean - (avg_fees_per_episode / initial_balance)",
        }


def _close_eval_env_best_effort(
    *,
    env_eval: _SupportsClose,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> None:
    try:
        env_eval.close()
    except diagnostic_exceptions:
        pass


def _build_eval_result_payload_from_state(
    *,
    env_eval: _SupportsClose,
    eval_episodes: int,
    metrics_list: Sequence[Mapping[str, object]],
    initial_balance: float,
    fee_diag: Mapping[str, object],
    reward_step_state: Mapping[str, object],
    action_rate_summary: Mapping[str, object],
    bucket_action_state: Mapping[str, object],
    continuous_action_state: Mapping[str, object],
    action_counts: dict[object, int],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    **action_diag_context: object,
) -> JsonDict:
    action_diag_context = {
        key: value
        for key, value in dict(action_diag_context).items()
        if key
        not in {
            "action_rate_summary",
            "bucket_action_state",
            "continuous_action_state",
            "action_counts",
            "trade_diag",
            "symbols_touched",
            "symbols_traded",
            "episodes_with_executed_trade",
            "episodes_with_non_hold",
            "eval_episodes",
            "diagnostic_exceptions",
        }
    }
    action_diag_context["diagnostic_exceptions"] = diagnostic_exceptions
    profitability_mean = _mean_eval_metric(metrics_list, "profitability")
    fee_diag_out, profitability_after_fee_estimate = _safe_apply_eval_fee_impact_diagnostics(
        fee_diag=dict(fee_diag),
        eval_episodes=int(eval_episodes),
        initial_balance=float(initial_balance or 0.0),
        profitability_mean=profitability_mean,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    action_diagnostics = _build_eval_action_diagnostics_from_rate_summary(
        **action_diag_context,
        action_rate_summary=dict(action_rate_summary),
        bucket_action_state=dict(bucket_action_state),
        continuous_action_state=dict(continuous_action_state),
        action_counts=dict(action_counts),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        eval_episodes=int(eval_episodes),
    )
    risk_response_diagnostics = _build_eval_risk_response_diagnostics(metrics_list)
    reward_step_decomposition = _build_eval_reward_step_decomposition(reward_step_state)
    _close_eval_env_best_effort(
        env_eval=env_eval,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    return _build_eval_result_payload(
        eval_episodes=int(eval_episodes),
        metrics_list=list(metrics_list),
        profitability_mean=profitability_mean,
        profitability_after_fee_estimate=dict(profitability_after_fee_estimate),
        risk_response_diagnostics=dict(risk_response_diagnostics),
        cost_diagnostics=dict(fee_diag_out),
        action_diagnostics=dict(action_diagnostics),
        reward_step_decomposition=dict(reward_step_decomposition),
    )


def _build_eval_result_payload_from_context(
    *,
    action_diag_context: Mapping[str, object],
    result_action_diag_context: Mapping[str, object],
    env_eval: _SupportsClose,
    eval_episodes: int,
    metrics_list: Sequence[Mapping[str, object]],
    initial_balance: float,
    fee_diag: Mapping[str, object],
    reward_step_state: Mapping[str, object],
    action_counts: dict[object, int],
    bucket_action_state: Mapping[str, object],
    continuous_action_state: Mapping[str, object],
    trade_diag: Mapping[str, object],
    symbols_touched: set[str],
    symbols_traded: set[str],
    episodes_with_executed_trade: int,
    episodes_with_non_hold: int,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    action_rate_summary = _build_eval_action_rate_summary(action_counts)
    if not metrics_list:
        return _build_empty_eval_result_payload_from_state(
            **action_diag_context,
            eval_episodes=int(eval_episodes),
            action_rate_summary=dict(action_rate_summary),
            bucket_action_state=dict(bucket_action_state),
            continuous_action_state=dict(continuous_action_state),
            action_counts=dict(action_counts),
            trade_diag=dict(trade_diag),
            symbols_touched=set(symbols_touched),
            symbols_traded=set(symbols_traded),
            episodes_with_executed_trade=int(episodes_with_executed_trade),
            episodes_with_non_hold=int(episodes_with_non_hold),
        )
    return _build_eval_result_payload_from_state(
        **result_action_diag_context,
        env_eval=env_eval,
        eval_episodes=int(eval_episodes),
        metrics_list=list(metrics_list),
        initial_balance=float(initial_balance or 0.0),
        fee_diag=dict(fee_diag),
        reward_step_state=dict(reward_step_state),
        action_rate_summary=dict(action_rate_summary),
        bucket_action_state=dict(bucket_action_state),
        continuous_action_state=dict(continuous_action_state),
        action_counts=dict(action_counts),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        diagnostic_exceptions=diagnostic_exceptions,
    )


def _build_eval_result_payload(
    *,
    eval_episodes: int,
    metrics_list: Sequence[Mapping[str, object]],
    profitability_mean: float | None,
    profitability_after_fee_estimate: Mapping[str, object],
    risk_response_diagnostics: Mapping[str, object],
    cost_diagnostics: Mapping[str, object],
    action_diagnostics: Mapping[str, object],
    reward_step_decomposition: Mapping[str, object],
) -> JsonDict:
    return {
        "schema_version": 1,
        "episodes": int(eval_episodes),
        "collected": int(len(metrics_list)),
        "profitability_mean": profitability_mean,
        "profitability_after_fee_estimate": dict(profitability_after_fee_estimate),
        "max_drawdown_mean": _mean_eval_metric(metrics_list, "max_drawdown"),
        "risk_adjusted_return_mean": _mean_eval_metric(metrics_list, "risk_adjusted_return"),
        "win_rate_mean": _mean_eval_metric(metrics_list, "win_rate"),
        "positive_day_rate_mean": (
            _mean_eval_metric(metrics_list, "positive_day_rate")
            if _mean_eval_metric(metrics_list, "positive_day_rate") is not None
            else _mean_eval_metric(metrics_list, "win_rate")
        ),
        "trade_win_rate_mean": _mean_eval_metric(metrics_list, "trade_win_rate"),
        "buy_execution_diagnostics": {
            "buy_request_count_mean": _mean_eval_metric(metrics_list, "buy_request_count"),
            "buy_trade_count_mean": _mean_eval_metric(metrics_list, "buy_trade_count"),
            "buy_partial_fill_count_mean": _mean_eval_metric(metrics_list, "buy_partial_fill_count"),
            "buy_zero_fill_count_mean": _mean_eval_metric(metrics_list, "buy_zero_fill_count"),
            "buy_lot_size_adjusted_count_mean": _mean_eval_metric(metrics_list, "buy_lot_size_adjusted_count"),
            "buy_lot_size_blocked_count_mean": _mean_eval_metric(metrics_list, "buy_lot_size_blocked_count"),
            "buy_reallocation_fill_count_mean": _mean_eval_metric(metrics_list, "buy_reallocation_fill_count"),
            "buy_reallocated_value_total_mean": _mean_eval_metric(metrics_list, "buy_reallocated_value_total"),
            "buy_requested_value_total_mean": _mean_eval_metric(metrics_list, "buy_requested_value_total"),
            "buy_executed_value_total_mean": _mean_eval_metric(metrics_list, "buy_executed_value_total"),
            "buy_fill_ratio_total_mean": _mean_eval_metric(metrics_list, "buy_fill_ratio_total"),
        },
        "cash_reserve_diagnostics": {
            "cash_reserve_step_count_mean": _mean_eval_metric(metrics_list, "cash_reserve_step_count"),
            "cash_reserve_pressured_step_count_mean": _mean_eval_metric(metrics_list, "cash_reserve_pressured_step_count"),
            "cash_reserve_ratio_mean": _mean_eval_metric(metrics_list, "cash_reserve_ratio_mean"),
            "reserved_cash_target_mean": _mean_eval_metric(metrics_list, "reserved_cash_target_mean"),
            "deployable_cash_target_hint_mean": _mean_eval_metric(metrics_list, "deployable_cash_target_hint_mean"),
        },
        "sell_execution_diagnostics": {
            "sell_trade_count_mean": _mean_eval_metric(metrics_list, "sell_trade_count"),
            "sell_stop_loss_count_mean": _mean_eval_metric(metrics_list, "sell_stop_loss_count"),
            "sell_take_profit_count_mean": _mean_eval_metric(metrics_list, "sell_take_profit_count"),
            "sell_rebalance_count_mean": _mean_eval_metric(metrics_list, "sell_rebalance_count"),
            "sell_profit_trade_count_mean": _mean_eval_metric(metrics_list, "sell_profit_trade_count"),
            "sell_loss_trade_count_mean": _mean_eval_metric(metrics_list, "sell_loss_trade_count"),
            "sell_flat_trade_count_mean": _mean_eval_metric(metrics_list, "sell_flat_trade_count"),
            "trade_win_rate_mean": _mean_eval_metric(metrics_list, "trade_win_rate"),
            "sell_realized_pnl_ratio_mean": _mean_eval_metric(metrics_list, "sell_realized_pnl_ratio_mean"),
            "sell_stop_loss_realized_pnl_ratio_mean": _mean_eval_metric(metrics_list, "sell_stop_loss_realized_pnl_ratio_mean"),
            "sell_take_profit_realized_pnl_ratio_mean": _mean_eval_metric(metrics_list, "sell_take_profit_realized_pnl_ratio_mean"),
            "sell_rebalance_realized_pnl_ratio_mean": _mean_eval_metric(metrics_list, "sell_rebalance_realized_pnl_ratio_mean"),
        },
        "rolling_20d_profitability_after_fee": _build_rolling_20d_profitability_after_fee_payload(
            metrics_list=metrics_list
        ),
        "position_holding_days": _build_position_holding_days_payload(metrics_list=metrics_list),
        "episode_metrics": list(metrics_list),
        "risk_response_diagnostics": dict(risk_response_diagnostics),
        "cost_diagnostics": dict(cost_diagnostics),
        "action_diagnostics": dict(action_diagnostics),
        "reward_step_decomposition": dict(reward_step_decomposition),
    }
