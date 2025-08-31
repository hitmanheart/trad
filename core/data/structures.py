import logging
import queue
import uuid

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Iterator, Optional, Tuple

import pandas as pd

from core.events import OrderEvent
from core.exceptions import InsufficientFundsError, InsufficientPositionError
from core.position_sizing.sizer_engines import AbstractPositionSizer

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """
    代表一个持仓。
    """

    asset_id: str
    quantity: float


class MarketData:
    """
    封装和提供回测所需的市场数据。
    """

    def __init__(self, data: pd.DataFrame, price_field: str = "close"):
        if not isinstance(data.index, pd.DatetimeIndex):
            raise ValueError("数据索引必须是 pd.DatetimeIndex 类型。")
        self.data = data
        self.price_field = price_field

        # 根据列索引类型初始化assets列表
        if isinstance(data.columns, pd.MultiIndex):
            self.assets = data.columns.get_level_values(0).unique().tolist()
        else:
            # 对于单层索引，将每个列名作为一个资产
            self.assets = data.columns.tolist()

    @property
    def start_date(self) -> datetime:
        return self.data.index.min()

    @property
    def end_date(self) -> datetime:
        return self.data.index.max()

    def get_history_for_symbol(self, symbol: str, date: datetime, lookback_days: int) -> Optional[pd.DataFrame]:
        """
        获取指定标的在特定日期前回溯一段时间的历史数据。

        Args:
            symbol: 标的ID.
            date: 结束日期（包含）.
            lookback_days: 回溯天数.

        Returns:
            一个包含历史数据的DataFrame，如果数据不足则返回None.
        """
        if symbol not in self.assets:
            return None

        # 获取到指定日期的所有数据
        data_up_to_date = self.data.loc[:date]

        # 根据列索引类型筛选特定标的
        if isinstance(self.data.columns, pd.MultiIndex):
            symbol_data = data_up_to_date.xs(symbol, level=0, axis=1)
        else:
            # 对于单层索引，直接选择列
            if symbol in data_up_to_date.columns:
                symbol_data = data_up_to_date[[symbol]]
            else:
                return None

        # 如果数据点少于回溯天数，则认为历史数据不足
        if len(symbol_data) < lookback_days:
            return None

        # 返回最近N天的数据
        return symbol_data.tail(lookback_days)

    def get_snapshot(self, date: datetime) -> Dict[str, Dict[str, Any]]:
        """
        获取指定日期的市场快照。

        Args:
            date: 日期。

        Returns:
            一个包含市场快照的字典。
        """
        if date not in self.data.index:
            return {}

        if isinstance(self.data.columns, pd.MultiIndex):
            snapshot = self.data.loc[date].unstack(level=0).T.to_dict("index")
        else:
            daily_data = self.data.loc[date]
            snapshot = {}
            for col in daily_data.index:
                asset_id = str(col)
                snapshot[asset_id] = {"close": daily_data[col], "price": daily_data[col]}
        return snapshot

    def iter_dates(self) -> Iterator[Tuple[datetime, Dict[str, Dict[str, Any]]]]:
        """
        按日期迭代市场数据，生成每个时间点的市场快照。
        """
        for date in self.data.index:
            yield date, self.get_snapshot(date)


class Portfolio:
    """
    管理投资组合的状态，包括现金、持仓和历史价值。
    """

    def __init__(
        self,
        initial_capital: float,
        start_date: datetime,
        event_queue: queue.Queue,
        market_data: "MarketData",
        position_sizer: Optional[AbstractPositionSizer] = None,
    ):
        self.initial_capital = initial_capital
        self.start_date = start_date
        self.cash = initial_capital
        self.positions: Dict[str, float] = {}
        self.holdings_value = 0.0
        self.total_value = initial_capital
        self.decision_value = initial_capital  # 新增：用于交易决策的基准价值
        self.history = []
        self.position_sizer = position_sizer
        self.event_queue = event_queue
        self.market_data = market_data

    def process_signal(self, signal_event):
        """
        处理交易信号，计算订单大小并生成订单事件。
        """
        sized_order = self.position_sizer.size_order(self, signal_event, self.market_data)

        if sized_order and sized_order.quantity > 0:
            order_event = OrderEvent(
                asset_id=sized_order.asset_id,
                quantity=sized_order.quantity,
                side=sized_order.side,
                order_type=OrderType.MARKET,
                order_id=sized_order.order_id,
                strategy_tag=signal_event.signal_source,
            )
            self.event_queue.put(order_event)

    def process_next_market_data(self, symbol: str, date: datetime):
        """
        处理下一个交易日的市场数据
        """
        # 这里可以添加具体的实现逻辑
        # 目前是一个简单的占位实现

    def update_market_value(self, market_data: Dict[str, Any], price_field: str = "close", from_snapshot: bool = True):
        """
        根据最新的市场价格更新持仓市值。

        Args:
            market_data: 市场数据，可以是以下两种格式之一：
                1. 市场快照格式 (from_snapshot=True): Dict[str, Dict[str, Any]]
                   例如：{'STOCK_A': {'close': 10.0, 'open': 9.5}, 'STOCK_B': {'close': 20.0}}
                2. 价格字典格式 (from_snapshot=False): Dict[str, float]
                   例如：{'STOCK_A': 10.0, 'STOCK_B': 20.0}
            price_field: 当使用市场快照格式时，用于获取价格的字段名
            from_snapshot: 是否从市场快照格式更新价值
        """
        self.holdings_value = 0.0
        for asset_id, quantity in self.positions.items():
            if asset_id not in market_data:
                continue

            if from_snapshot:
                # 从市场快照格式获取价格
                if price_field in market_data[asset_id]:
                    price = market_data[asset_id][price_field]
                    if price > 0:  # 确保价格有效
                        self.holdings_value += quantity * price
            else:
                # 直接从价格字典获取价格
                price = market_data[asset_id]
                if price > 0:  # 确保价格有效
                    self.holdings_value += quantity * price

        self.total_value = self.cash + self.holdings_value

    def update_decision_value(
        self, market_data: Dict[str, Any], price_field: str = "close", from_snapshot: bool = True
    ):
        """
        根据市场价格更新用于交易决策的基准价值。这个价值将用于计算目标持仓数量。

        Args:
            market_data: 市场数据，格式同 update_market_value
            price_field: 当使用市场快照格式时，用于获取价格的字段名
            from_snapshot: 是否从市场快照格式更新价值
        """
        holdings_value = 0.0
        for asset_id, quantity in self.positions.items():
            if asset_id not in market_data:
                continue

            if from_snapshot:
                if price_field in market_data[asset_id]:
                    price = market_data[asset_id][price_field]
                    if price > 0:
                        holdings_value += quantity * price
            else:
                price = market_data[asset_id]
                if price > 0:
                    holdings_value += quantity * price

        self.decision_value = self.cash + holdings_value

    def execute_market_order(self, order, price: float):
        """
        执行市价单，更新现金和持仓。
        注意：这是一个简化实现，未考虑交易成本和滑点。
        """
        asset_id = order.symbol
        quantity = order.quantity

        if order.direction == "BUY":
            cost = quantity * price
            if self.cash < cost:
                logger.warning(
                    f"Order failed due to insufficient funds. "
                    f"Order ID: {order.order_id}, "
                    f"Required: {cost}, Available: {self.cash}"
                )
                raise InsufficientFundsError(
                    f"Insufficient funds to execute order {order.order_id}. "
                    f"Required: {cost}, Available: {self.cash}"
                )
            self.cash -= cost
            self.positions[asset_id] = self.positions.get(asset_id, 0) + quantity
        elif order.direction == "SELL":
            current_position = self.positions.get(asset_id, 0)
            if current_position < quantity:
                logger.warning(
                    f"Order failed due to insufficient position. "
                    f"Order ID: {order.order_id}, "
                    f"Required: {quantity}, Available: {current_position}"
                )
                raise InsufficientPositionError(
                    f"Insufficient position to execute order {order.order_id}. "
                    f"Required: {quantity}, Available: {current_position}"
                )
            revenue = quantity * price
            self.cash += revenue
            self.positions[asset_id] -= quantity
            if self.positions[asset_id] == 0:
                del self.positions[asset_id]

    def record_daily_state(self, date: datetime):
        """
        记录当天的投资组合状态。
        """
        record = {
            "date": date,
            "total_value": self.total_value,
            "cash": self.cash,
            "holdings_value": self.holdings_value,
            "positions": self.positions.copy(),
        }
        self.history.append(record)

    def get_history(self) -> pd.DataFrame:
        """
        以DataFrame格式返回投资组合的历史记录。
        """
        return pd.DataFrame(self.history).set_index("date")


class OrderSide(Enum):
    """订单方向"""

    BUY = "BUY"  # 买入
    SELL = "SELL"  # 卖出


class OrderType(Enum):
    """订单类型"""

    MARKET = "MARKET"  # 市价单
    LIMIT = "LIMIT"  # 限价单


class OrderStatus(Enum):
    """订单状态"""

    PENDING_SUBMIT = "PENDING_SUBMIT"  # 待提交
    SUBMITTED = "SUBMITTED"  # 已提交
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # 部分成交
    FILLED = "FILLED"  # 完全成交
    CANCELLED = "CANCELLED"  # 已取消
    FAILED = "FAILED"  # 失败


@dataclass
class Signal:
    """
    交易信号，由策略生成，表达对某个标的的目标持仓比例。
    """

    symbol: str
    target_position: float  # 目标持仓比例（占总资产的百分比）
    signal_source: str  # 信号来源（策略名）
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class OrderRequest:
    """
    订单请求，由SignalConverter生成，用于向执行端发起交易。
    """

    asset_id: str
    quantity: int
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None  # 对于市价单，此项可为None
    order_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    tags: Optional[Dict[str, Any]] = None
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class GeneratedStrategy:
    """
    代表由 autogen 模块自动生成的策略实例。
    """

    content: Dict[str, Any]  # 策略的完整代码或其可执行表示
    parameters: Dict[str, Any]  # 策略的超参数
    env_affinity: Dict[str, float]  # 环境亲和度，键为环境标签，值为适应度分数
    strategy_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    language: str = "python"  # 策略实现的语言
    performance_metrics: Optional[Dict[str, float]] = None  # 回测或实盘性能指标
    creation_timestamp: datetime = field(default_factory=datetime.now)
    last_updated_timestamp: datetime = field(default_factory=datetime.now)
    version: int = 1
    author: str = "autogen"
