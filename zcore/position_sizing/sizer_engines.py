"""
文件路径：zcore/position_sizing/sizer_engines.py
文件名：sizer_engines.py
文件职责：定义仓位 sizing 引擎及订单事件适配边界，供交易计划与风控链路复用。
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from typing import Protocol, SupportsFloat, SupportsIndex, cast

import numpy as np
import pandas as pd


class OrderEventLike(Protocol):
    strategy_tag: object
    symbol: object
    order_type: object
    quantity: object
    direction: object
    price: object
    order_id: object
    metadata: object


class SignalEventLike(Protocol):
    strategy_tag: object
    symbol: object
    signal_type: object


class MarketDataLike(Protocol):
    data: pd.DataFrame
    assets: list[str]

    def get_history_for_symbol(
        self,
        symbol: str,
        end_date: pd.Timestamp,
        lookback_days: int,
    ) -> pd.DataFrame | pd.Series | None: ...

    def get_snapshot(self, date: pd.Timestamp) -> Mapping[str, Mapping[str, object]]: ...


class PortfolioLike(Protocol):
    """Position sizing only reads optional decision_value/total_value via getattr."""


def _load_event_class(module_name: str, attr: str) -> type[object] | None:
    try:
        mod = importlib.import_module(module_name)
    except ImportError:
        return None
    obj = getattr(mod, attr, None)
    return obj if isinstance(obj, type) else None


_ORDER_EVENT_CLS: type[object] | None = _load_event_class("zservices.events", "OrderEvent")
_SIGNAL_EVENT_CLS: type[object] | None = _load_event_class("zservices.events", "SignalEvent")


class _FallbackOrderEvent:
    def __init__(
        self,
        strategy_tag: object = None,
        symbol: object = None,
        order_type: object = None,
        quantity: object = None,
        direction: object = None,
        price: object = None,
        order_id: object = None,
        metadata: object = None,
        **kwargs: object,
    ) -> None:
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.order_type = order_type
        self.quantity = quantity
        self.direction = direction
        self.price = price
        self.order_id = order_id
        self.metadata = metadata if metadata is not None else {}
        for k, v in kwargs.items():
            setattr(self, k, v)


class _FallbackSignalEvent:
    def __init__(
        self,
        strategy_tag: object = None,
        symbol: object = None,
        signal_type: object = None,
        **kwargs: object,
    ) -> None:
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.signal_type = signal_type
        for k, v in kwargs.items():
            setattr(self, k, v)


def _new_order_event(**kwargs: object) -> OrderEventLike:
    if _ORDER_EVENT_CLS is not None:
        return cast(OrderEventLike, _ORDER_EVENT_CLS(**kwargs))
    return _FallbackOrderEvent(**kwargs)


def _is_order_event(obj: object) -> bool:
    return _ORDER_EVENT_CLS is not None and isinstance(obj, _ORDER_EVENT_CLS)


def _is_signal_event(obj: object) -> bool:
    return _SIGNAL_EVENT_CLS is not None and isinstance(obj, _SIGNAL_EVENT_CLS)


class AbstractPositionSizer:
    """头寸规模引擎抽象基类.
    约定接口: size_order(portfolio, order_like, market_data) -> OrderEvent
    - order_like 可为 OrderEvent 或 SignalEvent（为兼容测试与旧代码）.
    """

    def size_order(
        self,
        portfolio: PortfolioLike,
        order_like: OrderEventLike | SignalEventLike,
        market_data: MarketDataLike | None,
    ) -> OrderEventLike | None:
        raise NotImplementedError

    # 工具: 将 SignalEvent 统一转为 OrderEvent（市价单, 数量为0, 方向由信号推断）
    @staticmethod
    def _coerce_to_order(order_like: OrderEventLike | SignalEventLike) -> OrderEventLike:
        if _is_order_event(order_like):
            return cast(OrderEventLike, order_like)
        if _is_signal_event(order_like) or isinstance(order_like, _FallbackSignalEvent):
            signal = cast(SignalEventLike, order_like)
            direction = "BUY" if str(signal.signal_type).upper() in {"BUY", "LONG"} else "SELL"
            return _new_order_event(
                strategy_tag=signal.strategy_tag,
                symbol=signal.symbol,
                order_type="MARKET",
                quantity=0,
                direction=direction,
                price=None,
                order_id=None,
                metadata={},
            )
        raise TypeError("order_like 必须是 OrderEvent 或 SignalEvent")

    @staticmethod
    def _clone_with(order: OrderEventLike, **changes) -> OrderEventLike:
        """在不使用 dataclasses.replace 的情况下克隆 OrderEvent, 并应用字段变更.
        由于 OrderEvent 定义了自定义 __init__ 且父类包含 type 字段,
        dataclasses.replace 会传入 type 导致报错.
        这里手动重建, 保证兼容性.
        """
        return _new_order_event(
            strategy_tag=changes.get("strategy_tag", order.strategy_tag),
            symbol=changes.get("symbol", order.symbol),
            order_type=changes.get("order_type", order.order_type),
            quantity=int(changes.get("quantity", order.quantity or 0)),
            direction=changes.get("direction", order.direction),
            price=changes.get("price", order.price),
            order_id=changes.get("order_id", order.order_id),
            metadata=changes.get("metadata", order.metadata),
            timestamp=getattr(order, "timestamp", None),
        )


class FixedPositionSizer(AbstractPositionSizer):
    """固定数量下单."""

    def __init__(self, fixed_quantity: int = 1) -> None:
        if fixed_quantity < 0:
            raise ValueError("fixed_quantity 必须非负")
        self.fixed_quantity = int(fixed_quantity)

    def size_order(
        self,
        portfolio: PortfolioLike,
        order_like: OrderEventLike | SignalEventLike,
        market_data: MarketDataLike | None,
    ) -> OrderEventLike | None:
        order = self._coerce_to_order(order_like)
        if self.fixed_quantity <= 0:
            return self._clone_with(order, quantity=0)
        return self._clone_with(order, quantity=self.fixed_quantity)

    def calculate_target_positions(
        self,
        portfolio: PortfolioLike,
        market_data: MarketDataLike,
        active_symbols: list[str] | None = None,
    ) -> dict[str, float]:
        # This sizer operates on individual orders, not portfolio-level targets.
        # Returning an empty dictionary as a neutral default.
        return {}


class RiskParityPositionSizer(AbstractPositionSizer):
    """简化的风险平价头寸规模器:
    - 使用过去 N 天的价格序列估算各资产波动率;
    - 权重与波动率成反比, 归一化到总和为 1;
        - 目标资金=portfolio.decision_value * weight;
        - 数量=floor(目标资金 / 当前价格).
    """

    def __init__(self, lookback_days: int = 20, price_field: str = "close", round_lot: int = 1) -> None:
        if lookback_days <= 1:
            raise ValueError("lookback_days 必须 > 1")
        self.lookback_days = int(lookback_days)
        self.price_field = price_field
        self.round_lot = max(1, int(round_lot))

    def calculate_target_positions(
        self,
        portfolio: PortfolioLike,
        market_data: MarketDataLike,
        active_symbols: list[str] | None = None,
    ) -> dict[str, float]:
        if market_data is None or market_data.data.empty:
            return {}

        date = market_data.data.index[-1]

        symbols_to_process = active_symbols if active_symbols is not None else market_data.assets
        if not symbols_to_process:
            return {}

        # Calculate weights for ALL assets in market_data
        all_weights_array = self._risk_parity_weights(market_data, date)
        all_assets = market_data.assets

        # Create a dictionary of weights for all assets
        weights_map = dict(zip(all_assets, all_weights_array, strict=False))

        target_positions = {}
        portfolio_value = float(
            getattr(portfolio, "decision_value", getattr(portfolio, "total_value", 0.0))
        )

        for symbol in symbols_to_process:
            weight = weights_map.get(symbol)
            if weight is None or weight <= 0:
                target_positions[symbol] = 0.0
                continue

            price = self._get_price(market_data, symbol, date)
            if price is None or price <= 0:
                target_positions[symbol] = 0.0
                continue

            target_value = portfolio_value * weight
            quantity = np.floor(target_value / price)

            if self.round_lot > 1:
                quantity = np.floor(quantity / self.round_lot) * self.round_lot

            target_positions[symbol] = max(0, float(quantity))

        return target_positions

    # ---------- 内部工具 ----------
    def _calculate_volatility(self, price_series: pd.Series | pd.DataFrame) -> float:
        try:
            if isinstance(price_series, pd.DataFrame):
                if self.price_field in price_series.columns:
                    px = price_series[self.price_field]
                elif "price" in price_series.columns:
                    px = price_series["price"]
                else:
                    px = price_series.iloc[:, 0]
            else:
                px = price_series
            returns = px.pct_change().dropna()
            vol = float(returns.std(ddof=0)) if not returns.empty else np.nan
            if not np.isfinite(vol) or vol < 0:
                return np.nan
            return vol if vol > 0 else np.nan
        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError):
            return np.nan

    def _assets_and_date(
        self,
        market_data: MarketDataLike,
        date: pd.Timestamp | None,
    ) -> tuple[list[str], pd.Timestamp]:
        if date is None:
            if market_data.data.empty:
                raise ValueError("market_data 为空, 无法确定日期")
            date = market_data.data.index[-1]
        return list(market_data.assets), pd.Timestamp(date)

    def _risk_parity_weights(
        self,
        market_data: MarketDataLike,
        date: pd.Timestamp | None = None,
    ) -> np.ndarray:
        """简化权重计算: w_i ∝ 1/vol_i; 若所有 vol 为 nan 或 0, 则均匀分配."""
        assets, dt = self._assets_and_date(market_data, date)
        vols_list: list[float] = []
        for sym in assets:
            hist = market_data.get_history_for_symbol(sym, dt, self.lookback_days)
            vol = self._calculate_volatility(hist) if hist is not None else np.nan
            vols_list.append(vol)
        vols = np.array(vols_list, dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / vols
        inv[~np.isfinite(inv)] = 0.0  # 对 nan/inf 置 0
        s = inv.sum()
        if s <= 0:
            # 均匀分配
            n = len(assets)
            return np.ones(n, dtype=float) / float(n) if n > 0 else np.array([], dtype=float)
        return inv / s

    def _get_price(
        self,
        market_data: MarketDataLike,
        symbol: str,
        date: pd.Timestamp,
    ) -> float | None:
        snap = market_data.get_snapshot(date)
        info = snap.get(symbol)
        if not isinstance(info, Mapping):
            return None
        price = info.get(self.price_field, info.get("price"))
        if price is None:
            return None
        if isinstance(price, str | bytes | bytearray | SupportsFloat | SupportsIndex):
            return float(price)
        raise TypeError("snapshot price must be float-compatible")

    # ---------- 对外接口 ----------
    def size_order(
        self,
        portfolio: PortfolioLike,
        order_like: OrderEventLike | SignalEventLike,
        market_data: MarketDataLike | None,
    ) -> OrderEventLike | None:
        order = self._coerce_to_order(order_like)
        if market_data is None:
            # 无市场数据时无法按风险平价分配, 数量置 0
            return self._clone_with(order, quantity=0)
        # 选择日期: 使用 market_data 最后一个交易日
        if market_data.data.empty:
            return self._clone_with(order, quantity=0)
        date = market_data.data.index[-1]
        # 计算权重
        weights = self._risk_parity_weights(market_data, date)
        if weights.size == 0:
            return self._clone_with(order, quantity=0)
        symbol = str(order.symbol)
        try:
            idx = market_data.assets.index(symbol)
        except ValueError:
            return self._clone_with(order, quantity=0)
        w = float(weights[idx]) if idx < len(weights) else 0.0
        w = max(0.0, min(1.0, w))
        # 计算可买数量
        price = self._get_price(market_data, symbol, date)
        if price is None or price <= 0:
            return self._clone_with(order, quantity=0)
        budget = (
            float(getattr(portfolio, "decision_value", getattr(portfolio, "total_value", 0.0))) * w
        )
        if budget <= 0:
            return self._clone_with(order, quantity=0)
        qty = int(np.floor(budget / price))
        if self.round_lot > 1:
            qty = int(np.floor(qty / self.round_lot) * self.round_lot)
        qty = max(0, qty)
        return self._clone_with(order, quantity=qty)
