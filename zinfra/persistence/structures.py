from __future__ import annotations

import queue
from dataclasses import dataclass
from enum import Enum
from typing import Any


# 定义本地异常类，避免对zcore的直接依赖
class InsufficientPositionError(Exception):
    """持仓不足错误"""


# 先此处直接导入会造成循环依赖:
# from zcore.algorithms.position_sizing.sizer_engines import AbstractPositionSizer
# 调整为仅在类型检查时导入, 运行时不引入依赖, 避免循环导入


@dataclass
class Position:
    """小持仓对，仅包含标的与仓位。
    """

    asset_id: str
    quantity: float


class MarketData:
    """提供测算所需最小市场数据接口。
    - data: 行为真实索引(DatetimeIndex), 列为 MultiIndex[(symbol, field)] 或单层命名symbol。
    - price_field: 用于价格测算字段，默认 'close'。
    """



class Portfolio:
    """投资组合: 负责管理资产、持仓、交易、资金和风险。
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
        """初始化投资组合
        Args:
            market_data (MarketData): 市场数据接口。
            event_queue (Queue): 事件队列。
            initial_capital (float): 初始资金。
            commission (float): 交易佣金
            slippage (float): 交易滑点
            strategy_tag (str): 策略标签。
        """
        self.market_data = market_data
        self.event_queue = event_queue
        self.initial_capital = initial_capital
        self.commission = commission
        self.slippage = slippage
        self.strategy_tag = strategy_tag
        self.positions = {}  # 持仓, key symbol, value Position 对象
        self.trades = []  # 交易记录
        self.daily_equity = []  # 每日权益
        self.history = []  # 历史记录
        self.current_positions_value = 0.0  # 当前持仓值
        self.current_cash = initial_capital  # 当前现金
        self.current_total_value = initial_capital  # 当前总价值
    # ---------- 交易与事件处理 ----------
    def process_signal(self, signal_event) -> None:
        """处理交易信号, 交由 position_sizer 计算订单规模载入。
        保持事件/字段契约, 仅最小实现。
        """
        if self.position_sizer is None:
            return

        # 处理卖出逻辑
        symbol = signal_event.symbol
        qty = signal_event.quantity
        price = signal_event.price

        pos = float(self.positions.get(symbol, 0.0))
        if pos + 1e-12 < qty:
            raise InsufficientPositionError(f"持仓不足: {symbol}, 当前持仓: {pos}, 需要: {qty}")

        self.positions[symbol] = pos - qty
        if self.positions[symbol] <= 0:
            self.positions.pop(symbol, None)
        proceeds = float(price) * qty
        self.current_cash += proceeds

        self.total_value = self.current_cash + self.holdings_value

    # ---------- 价格相关 ----------
    def update_market_value(
        self,
        market_data: dict[str, Any],
        price_field: str = "close",
        from_snapshot: bool = True,
    ) -> None:
        """根据实时市场价格更新持仓市值。
        Args:
            market_data: 可为快照 {sym: {field: val}}, 也可价格 {sym: price}
            price_field: 使用的价格字段名(快照适用)
            from_snapshot: 是否来自快照数据
        """
        self.holdings_value = 0.0
        for asset_id, quantity in self.positions.items():
            if asset_id not in market_data:
                continue
            if from_snapshot:
                info = market_data[asset_id]
                price = info.get(price_field) if isinstance(info, dict) else None
                if price is None:
                    continue
                self.holdings_value += price * quantity
            else:
                price = market_data[asset_id]
                self.holdings_value += price * quantity


class OrderSide(Enum):
    """订单方向枚举"""

    BUY = "BUY"
    SELL = "SELL"


@dataclass
class Signal:
    """策略信号(小定义)
    - symbol: 股票的代码
    - target_position: 目标仓位(0.0~1.0 权重或比例)
    - signal_source: 信号来源，可选
    """

    symbol: str
    target_position: float
    signal_source: str | None = None


@dataclass
class OrderRequest:
    """下单请求(小定义)
    - asset_id: 股票的代码
    - side: 方向(BUY/SELL)
    - quantity: 股数(已按小手板取整)
    """

    asset_id: str
    side: OrderSide
    quantity: int
