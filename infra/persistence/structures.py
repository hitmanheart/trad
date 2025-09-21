from __future__ import annotations

import queue
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any

import pandas as pd

from core.events import OrderEvent
from core.exceptions import InsufficientFundsError, InsufficientPositionError

# 原先此处直接导入会造成循环依赖:
# from core.position_sizing.sizer_engines import AbstractPositionSizer
# 调整为仅在类型检查时导入, 运行时不引入依赖, 避免循环导入
if TYPE_CHECKING:
    pass


@dataclass
class Position:
    """
    最小持仓对象, 仅包含标的与数量.
    """

    asset_id: str
    quantity: float


class MarketData:
    """
    提供回测所需的最小市场数据接口.
    - data: 行为日期索引(DatetimeIndex), 列为 MultiIndex[(symbol, field)] 或 单层列名 symbol.
    - price_field: 用于估值/回测的价格字段, 默认 'close'.
    """

    def __init__(self, data: pd.DataFrame, price_field: str = "close"):
        if not isinstance(data.index, pd.DatetimeIndex):
            raise ValueError("数据索引必须是 pd.DatetimeIndex 类型. ")
        self.data: pd.DataFrame = data.sort_index()
        self.price_field: str = price_field
        # 资产列表: MultiIndex 取 level 0; 否则取全部列名
        if isinstance(self.data.columns, pd.MultiIndex):
            self.assets = self.data.columns.get_level_values(0).unique().tolist()
        else:
            self.assets = [str(c) for c in self.data.columns.tolist()]

    @property
    def start_date(self) -> datetime:
        return self.data.index.min()

    @property
    def end_date(self) -> datetime:
        return self.data.index.max()

    def get_history_for_symbol(
        self, symbol: str, date: datetime, lookback_days: int
    ) -> pd.DataFrame | None:
        """
        获取指定标的在特定日期前(含当日)的最近 N 天历史数据.
        返回包含各字段列的 DataFrame; 若数据不足返回 None.
        """
        if symbol not in self.assets:
            return None
        # 截取到指定日期(含)
        data_up_to_date = self.data.loc[:date]
        if data_up_to_date.empty:
            return None
        if isinstance(self.data.columns, pd.MultiIndex):
            try:
                symbol_data = data_up_to_date.loc[:, symbol]
            except KeyError:
                return None
        else:
            if symbol not in data_up_to_date.columns:
                return None
            symbol_data = data_up_to_date[[symbol]].rename(columns={symbol: self.price_field})
        if len(symbol_data) < lookback_days:
            return None
        return symbol_data.tail(lookback_days)

    def get_snapshot(self, date: datetime) -> dict[str, dict[str, Any]]:
        """
        获取指定日期的市场快照.
        返回: { symbol: { price_field: value, 'price': value, ... } }
        若该日不存在数据, 返回空字典.
        """
        if date not in self.data.index:
            return {}
        snapshot: dict[str, dict[str, Any]] = {}
        if isinstance(self.data.columns, pd.MultiIndex):
            row = self.data.loc[date]
            for sym in self.assets:
                if sym in row.index.get_level_values(0):
                    fields = row.loc[sym]
                    price_val = float(
                        fields.get(self.price_field, float("nan"))
                        if hasattr(fields, "get")
                        else float("nan")
                    )
                    d = {}
                    for k, v in fields.items():
                        d[k] = float(v) if pd.notna(v) else None
                    d.setdefault("price", price_val)
                    d.setdefault(self.price_field, price_val)
                    snapshot[sym] = d
        else:
            row = self.data.loc[date]
            for col in self.data.columns:
                val = float(row[col]) if pd.notna(row[col]) else None
                snapshot[str(col)] = {self.price_field: val, "price": val}
        return snapshot

    def iter_dates(self) -> Iterator[tuple[datetime, dict[str, dict[str, Any]]]]:
        for dt in self.data.index:
            yield dt, self.get_snapshot(dt)


class Portfolio:
    """
    投资组合类, 负责管理资产、持仓、交易、资金和风险.
    """

    def __init__(
        self,
        market_data: MarketData,
        event_queue: queue.Queue,
        initial_capital: float,
        commission: float,
        slippage: float,
        strategy_tag: str,
    ):
        """
        初始化投资组合.

        Args:
            market_data (MarketData): 市场数据接口.
            event_queue (Queue): 事件队列.
            initial_capital (float): 初始资金.
            commission (float): 交易佣金率.
            slippage (float): 交易滑点率.
            strategy_tag (str): 策略标签.
        """
        self.market_data = market_data
        self.event_queue = event_queue
        self.initial_capital = initial_capital
        self.commission = commission
        self.slippage = slippage
        self.strategy_tag = strategy_tag

        self.positions = {}  # 持仓, key 为 symbol, value 为 Position 对象
        self.trades = []  # 交易记录
        self.daily_equity = []  # 每日权益
        self.history = []  # 历史记录
        self.current_positions_value = 0.0  # 当前持仓市值
        self.current_cash = initial_capital  # 当前现金
        self.current_total_value = initial_capital  # 当前总价值

    # ---------- 交易与事件 ----------
    def process_signal(self, signal_event) -> None:
        """
        处理交易信号, 交由 position_sizer 计算订单规模并入队.
        保持事件/字段契约, 仅最小实现.
        """
        if self.position_sizer is None:
            return
        direction = "BUY" if str(signal_event.signal_type).upper() in {"BUY", "LONG"} else "SELL"
        initial_order = OrderEvent(
            strategy_tag=signal_event.strategy_tag,
            symbol=signal_event.symbol,
            order_type="MARKET",
            quantity=0,
            direction=direction,
            price=None,
            order_id=None,
            metadata={},
        )
        sized_order = self.position_sizer.size_order(self, initial_order, self.market_data)
        if sized_order and sized_order.quantity and sized_order.quantity > 0:
            self.event_queue.put(sized_order)

    def execute_market_order(self, order: OrderEvent, price: float) -> None:
        """
        以市价执行订单(最小实现).
        - BUY: 需要现金充足;
        - SELL: 需要持仓充足;
        成功后更新现金与持仓, 不处理滑点与费用(最小实现).
        """
        if price is None or price <= 0:
            raise ValueError("无效的成交价格. ")
        qty = int(order.quantity or 0)
        if qty <= 0:
            return
        symbol = order.symbol
        side = str(order.direction).upper()
        if side == "BUY":
            cost = float(price) * qty
            if self.current_cash + 1e-12 < cost:
                raise InsufficientFundsError(
                    f"资金不足: 需要 {cost:.2f}, 可用 {self.current_cash:.2f}"
                )
            self.current_cash -= cost
            self.positions[symbol] = self.positions.get(symbol, 0.0) + qty
        elif side == "SELL":
            pos = float(self.positions.get(symbol, 0.0))
            if pos + 1e-12 < qty:
                raise InsufficientPositionError(f"持仓不足: {symbol} 现有 {pos}, 试图卖出 {qty}")
            self.positions[symbol] = pos - qty
            if self.positions[symbol] <= 0:
                self.positions.pop(symbol, None)
            proceeds = float(price) * qty
            self.current_cash += proceeds
        else:
            return
        self.total_value = self.current_cash + self.holdings_value

    # ---------- 估值 ----------
    def update_market_value(
        self, market_data: dict[str, Any], price_field: str = "close", from_snapshot: bool = True
    ) -> None:
        """
        根据最新的市场价格更新持仓市值.
        - market_data: 可为快照 {sym: {field: val}}, 或价格字典 {sym: price}.
        - price_field: 使用的价格字段名(快照时有效).
        - from_snapshot: True 表示传入的是快照格式.
        """
        self.holdings_value = 0.0
        for asset_id, quantity in self.positions.items():
            if asset_id not in market_data:
                continue
            if from_snapshot:
                info = market_data[asset_id]
                price = info.get(price_field) if isinstance(info, dict) else None
                if price is None:
                    price = info.get("price") if isinstance(info, dict) else None
            else:
                price = market_data.get(asset_id)
            if price is None or price <= 0:
                continue
            self.holdings_value += float(quantity) * float(price)
        self.total_value = self.current_cash + self.holdings_value

    def update_decision_value(
        self, market_data: dict[str, Any], price_field: str = "close", from_snapshot: bool = True
    ) -> None:
        """
        根据市场价格更新用于交易决策的基准价值. 最小实现与市值一致.
        """
        self.update_market_value(market_data, price_field=price_field, from_snapshot=from_snapshot)
        self.decision_value = self.total_value

    # ---------- 其他占位 ----------
    def process_next_market_data(self, symbol: str, date: datetime) -> None:
        """占位方法, 保持契约."""
        return

    def record_daily_state(self, date: datetime) -> None:
        """记录当天的投资组合状态."""
        record = {
            "date": date,
            "total_value": self.total_value,
            "cash": self.current_cash,
            "holdings_value": self.holdings_value,
            "positions": dict(self.positions),
        }
        self.history.append(record)

    def get_history(self) -> pd.DataFrame:
        """以DataFrame格式返回投资组合的历史记录."""
        if not self.history:
            return pd.DataFrame(
                columns=["total_value", "cash", "holdings_value", "positions"]
            )  # 空框架
        return pd.DataFrame(self.history).set_index("date")


# ========== 交易最小契约(为 SignalConverter 与测试提供) ==========
class OrderSide(Enum):
    """买卖方向枚举."""

    BUY = "BUY"
    SELL = "SELL"


@dataclass
class Signal:
    """
    策略信号(最小定义)
    - symbol: 标的代码
    - target_position: 目标仓位(0.0~1.0 的权重或占比)
    - signal_source: 信号来标识(可选)
    """

    symbol: str
    target_position: float
    signal_source: str | None = None


@dataclass
class OrderRequest:
    """
    下单请求(最小定义)
    - asset_id: 标的代码
    - side: 方向(BUY/SELL)
    - quantity: 股数(已按最小手数取整)
    """

    asset_id: str
    side: OrderSide
    quantity: int
