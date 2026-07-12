"""
文件路径：zinfra/persistence/structures.py
文件名：structures.py
文件职责：定义持久化层复用的数据结构、轻量协议与交易信号共享结构适配。
"""

from __future__ import annotations

import queue
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

import pandas as pd

# 统一异常：Share 层提供零依赖异常类型（避免同名重复定义漂移；不引入 zcore 依赖）
from share.contracts.trading_signal_contracts import MarketSnapshot, MarketSnapshotValue
from share.exceptions import InsufficientPositionError

# 先此处直接导入会造成循环依赖:
# from zcore.position_sizing.sizer_engines import AbstractPositionSizer
# 调整为仅在类型检查时导入, 运行时不引入依赖, 避免循环导入


@dataclass
class Position:
    """小持仓对，仅包含标的与仓位。"""

    asset_id: str
    quantity: float


class SignalEventLike(Protocol):
    symbol: str
    quantity: float
    price: float


def _number_or_none(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _market_snapshot_value(value: object) -> MarketSnapshotValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


class MarketData:
    """提供测算所需最小市场数据接口。
    - data: 行为真实索引(DatetimeIndex), 列为 MultiIndex[(symbol, field)] 或单层命名symbol。
    - price_field: 用于价格测算字段，默认 'close'。
    """

    def __init__(self, data: pd.DataFrame, price_field: str = "close") -> None:
        self.data: pd.DataFrame = data
        self.price_field = price_field
        self.assets: list[str] = self._infer_assets(data)
        self.start_date = pd.Timestamp(data.index.min()) if not data.empty else None
        self.end_date = pd.Timestamp(data.index.max()) if not data.empty else None

    @staticmethod
    def _infer_assets(data: pd.DataFrame) -> list[str]:
        if data.empty:
            return []
        if isinstance(data.columns, pd.MultiIndex):
            return list(data.columns.get_level_values(0).unique())
        return [str(c) for c in data.columns]

    def get_history_for_symbol(
        self,
        symbol: str,
        end_date: pd.Timestamp,
        lookback_days: int,
    ) -> pd.DataFrame | pd.Series | None:
        if self.data.empty:
            return None

        end_dt = pd.Timestamp(end_date)
        window = self.data.loc[:end_dt].tail(int(lookback_days))
        if window.empty:
            return None

        if isinstance(window.columns, pd.MultiIndex):
            try:
                return window.xs(symbol, axis=1, level=0, drop_level=True)
            except (KeyError, TypeError, ValueError):
                return None

        if symbol in window.columns:
            return window[symbol]
        return None

    def get_snapshot(self, date: pd.Timestamp) -> MarketSnapshot:
        if self.data.empty:
            return {}

        dt = pd.Timestamp(date)
        if dt not in self.data.index:
            subset = self.data.loc[:dt]
            if subset.empty:
                return {}
            dt = subset.index[-1]

        row = self.data.loc[dt]
        if isinstance(self.data.columns, pd.MultiIndex):
            snapshot: MarketSnapshot = {}
            for symbol in self.assets:
                try:
                    fields = row[symbol]
                except (KeyError, TypeError, ValueError):
                    continue
                if isinstance(fields, pd.Series):
                    snapshot[symbol] = {
                        str(key): _market_snapshot_value(fields[key]) for key in fields.index
                    }
            return snapshot

        return {
            str(symbol): {self.price_field: _market_snapshot_value(row[symbol])}
            for symbol in self.assets
            if symbol in row.index
        }


class Portfolio:
    """投资组合: 负责管理资产、持仓、交易、资金和风险。"""

    def __init__(
        self,
        market_data: MarketData,
        event_queue: queue.Queue,
        initial_capital: float,
        commission: float,
        slippage: float,
        strategy_tag: str,
    ) -> None:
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
        self.positions: dict[str, float] = {}  # 持仓, key symbol, value Position 对象
        self.trades: list[object] = []  # 交易记录
        self.daily_equity: list[object] = []  # 每日权益
        self.history: list[object] = []  # 历史记录
        self.current_positions_value = 0.0  # 当前持仓值
        self.current_cash = initial_capital  # 当前现金
        self.current_total_value = initial_capital  # 当前总价值
        self.position_sizer: object | None = None
        self.holdings_value = 0.0
        self.total_value = initial_capital

    # ---------- 交易与事件处理 ----------
    def process_signal(self, signal_event: SignalEventLike) -> None:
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
        market_data: Mapping[str, object],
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
                price = info.get(price_field) if isinstance(info, Mapping) else None
                if price is None:
                    continue
                numeric_price = _number_or_none(price)
                if numeric_price is None:
                    continue
                self.holdings_value += numeric_price * quantity
            else:
                numeric_price = _number_or_none(market_data[asset_id])
                if numeric_price is None:
                    continue
                self.holdings_value += numeric_price * quantity


__all__ = [
    "MarketData",
    "Portfolio",
    "Position",
    "SignalEventLike",
]
