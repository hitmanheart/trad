from __future__ import annotations

import importlib
from typing import Any, Protocol

import numpy as np
import pandas as pd

from zinfra.persistence.structures import MarketData, Portfolio


class OrderEventLike(Protocol):
    strategy_tag: Any
    symbol: Any
    order_type: Any
    quantity: Any
    direction: Any
    price: Any
    order_id: Any
    metadata: Any


class SignalEventLike(Protocol):
    strategy_tag: Any
    symbol: Any
    signal_type: Any


def _load_event_class(module_name: str, attr: str) -> type[Any] | None:
    try:
        mod = importlib.import_module(module_name)
    except Exception:
        return None
    obj = getattr(mod, attr, None)
    return obj if isinstance(obj, type) else None


_ORDER_EVENT_CLS: type[Any] | None = (
    _load_event_class("zservices.orchestration.events", "OrderEvent")
    or _load_event_class("zservices.events", "OrderEvent")
)
_SIGNAL_EVENT_CLS: type[Any] | None = (
    _load_event_class("zservices.orchestration.events", "SignalEvent")
    or _load_event_class("zservices.events", "SignalEvent")
)


class _FallbackOrderEvent:
    def __init__(
        self,
        strategy_tag: Any = None,
        symbol: Any = None,
        order_type: Any = None,
        quantity: Any = None,
        direction: Any = None,
        price: Any = None,
        order_id: Any = None,
        metadata: Any = None,
        **kwargs: Any,
    ):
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
        strategy_tag: Any = None,
        symbol: Any = None,
        signal_type: Any = None,
        **kwargs: Any,
    ):
        self.strategy_tag = strategy_tag
        self.symbol = symbol
        self.signal_type = signal_type
        for k, v in kwargs.items():
            setattr(self, k, v)


def _new_order_event(**kwargs: Any) -> OrderEventLike:
    if _ORDER_EVENT_CLS is not None:
        return _ORDER_EVENT_CLS(**kwargs)
    return _FallbackOrderEvent(**kwargs)


def _is_order_event(obj: Any) -> bool:
    return _ORDER_EVENT_CLS is not None and isinstance(obj, _ORDER_EVENT_CLS)


def _is_signal_event(obj: Any) -> bool:
    return _SIGNAL_EVENT_CLS is not None and isinstance(obj, _SIGNAL_EVENT_CLS)


class AbstractPositionSizer:
    """头寸规模抽象基类.

    约定接口: size_order(portfolio, order_like, market_data) -> OrderEvent
    - order_like 可为 OrderEvent 或 SignalEvent 为兼容测试与旧代码
    """

    def size_order(
        self,
        portfolio: Portfolio,
        order_like,
        market_data: MarketData | None,
    ) -> OrderEventLike | None:
        raise NotImplementedError

    # 工具: 将 SignalEvent 统一转为 OrderEvent 市价单 数量0, 方向继承信号类型
    @staticmethod
    def _coerce_to_order(order_like) -> OrderEventLike:
        if _is_order_event(order_like):
            return order_like
        if _is_signal_event(order_like) or isinstance(order_like, _FallbackSignalEvent):
            direction = "BUY" if str(order_like.signal_type).upper() in {"BUY", "LONG"} else "SELL"
            return _new_order_event(
                strategy_tag=order_like.strategy_tag,
                symbol=order_like.symbol,
                order_type="MARKET",
                quantity=0,
                direction=direction,
                price=None,
                order_id=None,
                metadata={},
            )
        raise TypeError("order_like 必须为 OrderEvent 或 SignalEvent")

    @staticmethod
    def _clone_with(order: OrderEventLike, **changes) -> OrderEventLike:
        """不使用 dataclasses.replace 在某些情况下克隆 OrderEvent, 适应字段变更.

        由于 OrderEvent 定义了自定义 __init__ 且父类包含 type 字段
        dataclasses.replace 会传 type 导致报错.
        这里手动重建, 保证兼容
        """
        # 安全获取timestamp，确保类型正确
        timestamp = getattr(order, "timestamp", None)
        # 确保timestamp是datetime类型或None
        if timestamp is not None:
            try:
                if not isinstance(timestamp, pd.Timestamp):
                    timestamp = pd.Timestamp(timestamp)
            except Exception:
                timestamp = None

        return _new_order_event(
            strategy_tag=changes.get("strategy_tag", order.strategy_tag),
            symbol=changes.get("symbol", order.symbol),
            order_type=changes.get("order_type", order.order_type),
            quantity=changes.get("quantity", order.quantity or 0),
            direction=changes.get("direction", order.direction),
            price=changes.get("price", order.price),
            order_id=changes.get("order_id", order.order_id),
            metadata=changes.get("metadata", order.metadata),
            timestamp=timestamp,
        )


class FixedPositionSizer(AbstractPositionSizer):
    """固定数量下单."""

    def __init__(self, fixed_quantity: int = 1):
        if fixed_quantity < 0:
            raise ValueError("fixed_quantity 必须非负")
        self.fixed_quantity = int(fixed_quantity)

    def size_order(
        self,
        portfolio: Portfolio,
        order_like,
        market_data: MarketData | None,
    ) -> OrderEventLike | None:
        order = self._coerce_to_order(order_like)
        if self.fixed_quantity <= 0:
            return self._clone_with(order, quantity=0)
        return self._clone_with(order, quantity=self.fixed_quantity)

    def calculate_target_positions(
        self,
        portfolio: Portfolio,
        market_data: MarketData,
        active_symbols: list[str] | None = None,
    ) -> dict[str, float]:
        # This sizer operates on individual orders, not portfolio-level targets.
        # Returning an empty dictionary as a neutral default.
        return {}


class RiskParityPositionSizer(AbstractPositionSizer):
    """简单的风险平价头寸规模策略

    - 使用过去 N 天的价格序列估算波动率
    - 权重与波动率成反比 归一到总和1
        - 目标资金=portfolio.decision_value * weight
        - 数量=floor( 目标资金 / 当前价格).
    """

    def __init__(self, lookback_days: int = 20, price_field: str = "close", round_lot: int = 1):
        if lookback_days <= 1:
            raise ValueError("lookback_days 必须 > 1")
        self.lookback_days = int(lookback_days)
        self.price_field = price_field
        self.round_lot = max(1, int(round_lot))

    def calculate_target_positions(
        self,
        portfolio: Portfolio,
        market_data: MarketData,
        active_symbols: list[str] | None = None,
    ) -> dict[str, float]:
        # 安全访问market_data的属性
        if market_data is None:
            return {}

        # 安全获取data属性
        market_data_data = getattr(market_data, "data", None)
        if market_data_data is None or market_data_data.empty:
            return {}

        date = market_data_data.index[-1]

        # 安全获取assets属性
        market_data_assets = getattr(market_data, "assets", None)
        if market_data_assets is None:
            market_data_assets = []

        symbols_to_process = active_symbols if active_symbols is not None else market_data_assets
        if not symbols_to_process:
            return {}

        # Calculate weights for ALL assets in market_data
        all_weights_array = self._risk_parity_weights(market_data, date)
        all_assets = market_data_assets

        # Create a dictionary of weights for all assets
        weights_map = dict(zip(all_assets, all_weights_array, strict=False))
        target_positions = {}
        portfolio_value = float(
            getattr(portfolio, "decision_value", getattr(portfolio, "total_value", 0.0)),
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
        except Exception:
            return np.nan

    def _assets_and_date(
        self,
        market_data: MarketData,
        date: pd.Timestamp | None,
    ) -> tuple[list[str], pd.Timestamp]:
        # 安全访问market_data的属性
        market_data_data = getattr(market_data, "data", None)
        if date is None:
            if market_data_data is None or market_data_data.empty:
                raise ValueError("market_data 为空, 无法确定日期")
            date = market_data_data.index[-1]

        # 安全获取assets属性
        market_data_assets = getattr(market_data, "assets", None)
        if market_data_assets is None:
            market_data_assets = []

        return list(market_data_assets), pd.Timestamp(date)

    def _risk_parity_weights(
        self,
        market_data: MarketData,
        date: pd.Timestamp | None = None,
    ) -> np.ndarray:
        """简单权重 w_i ~ 1/vol_i; 对于 vol 为nan 的项, 均分权重."""
        assets, dt = self._assets_and_date(market_data, date)

        # 安全获取assets属性
        market_data_assets = getattr(market_data, "assets", None)
        if market_data_assets is None:
            market_data_assets = assets

        vols_list: list[float] = []
        for sym in market_data_assets:
            hist = market_data.get_history_for_symbol(sym, dt, self.lookback_days)
            vol = self._calculate_volatility(hist) if hist is not None else np.nan
            vols_list.append(vol)

        vols = np.array(vols_list, dtype=float)
        # 确保vols是numpy数组且不为空
        if len(vols) == 0:
            return np.array([])

        with np.errstate(divide="ignore", invalid="ignore"):
            # 确保vols是数值类型数组
            vols = np.asarray(vols, dtype=float)
            # 处理可能的无穷大或NaN值
            valid_vols = np.isfinite(vols)
            inv_vols = np.zeros_like(vols)
            inv_vols[valid_vols] = np.where(vols[valid_vols] > 0, 1.0 / vols[valid_vols], 0.0)

        if np.all(inv_vols == 0):
            # All volatilities are zero or invalid, assign equal weights
            return np.full(len(assets), 1.0 / len(assets)) if len(assets) > 0 else np.array([])
        return inv_vols / inv_vols.sum() if inv_vols.sum() > 0 else np.array([])

    def _get_price(
        self,
        market_data: MarketData,
        symbol: str,
        date: pd.Timestamp,
    ) -> float | None:
        """获取指定日期的资产价格."""
        try:
            hist = market_data.get_history_for_symbol(symbol, date, 1)
            if hist is None or hist.empty:
                return None
            value_any: Any
            if isinstance(hist, pd.DataFrame):
                if self.price_field in hist.columns:
                    value_any = hist[self.price_field].iloc[-1]
                    return float(value_any)
                if "price" in hist.columns:
                    value_any = hist["price"].iloc[-1]
                    return float(value_any)
                value_any = hist.iloc[-1, 0]
                return float(value_any)
            value_any = hist.iloc[-1]
            return float(value_any)
        except Exception:
            return None

    def size_order(
        self,
        portfolio: Portfolio,
        order_like,
        market_data: MarketData | None,
    ) -> OrderEventLike | None:
        """为单个订单计算头寸规模."""
        if market_data is None:
            return None
        order = self._coerce_to_order(order_like)
        symbol = order.symbol
        # 获取当前价格
        # 安全访问market_data的data属性
        market_data_data = getattr(market_data, "data", None)
        if market_data_data is None or market_data_data.empty:
            return self._clone_with(order, quantity=0)

        date = market_data_data.index[-1]
        price = self._get_price(market_data, symbol, date)
        if price is None or price <= 0:
            return self._clone_with(order, quantity=0)
        # 计算目标权重
        weights = self._risk_parity_weights(market_data, date)

        # 安全获取assets属性
        market_data_assets = getattr(market_data, "assets", None)
        if market_data_assets is None:
            market_data_assets = []

        assets = list(market_data_assets)
        if symbol not in assets:
            return self._clone_with(order, quantity=0)
        symbol_index = assets.index(symbol)
        weight = weights[symbol_index] if symbol_index < len(weights) else 0.0
        if weight <= 0:
            return self._clone_with(order, quantity=0)
        # 计算目标资金和数量
        portfolio_value = float(
            getattr(portfolio, "decision_value", getattr(portfolio, "total_value", 0.0)),
        )
        target_value = portfolio_value * weight
        quantity = np.floor(target_value / price)
        if self.round_lot > 1:
            quantity = np.floor(quantity / self.round_lot) * self.round_lot
        return self._clone_with(order, quantity=max(0, int(quantity)))
