import logging
import uuid

from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Optional

import pandas as pd

from ..performance_analyzer import PerformanceAnalyzer
from .i_execution import IExecution
from .i_fee_model import IFeeModel
from .i_order import IOrder, OrderStatus
from .i_portfolio import IPortfolio
from .i_slippage_model import ISlippageModel
from .i_trade import ITrade
from .realistic_fee_model import RealisticFeeModel
from .realistic_slippage_model import VolumeBasedSlippageModel

logger = logging.getLogger(__name__)


class PaperTradingOrder(IOrder):
    """模拟订单实现"""

    def __init__(
        self,
        asset_id: str,
        quantity: float,
        limit_price: float,
        order_type: str,
        side: str,
        timestamp: datetime,
        order_id: Optional[str] = None,
        tags: Optional[Dict[str, Any]] = None,
    ):
        self.asset_id = asset_id
        self.quantity = quantity
        self.limit_price = limit_price
        if isinstance(order_type, Enum):
            self.order_type = order_type.value.lower()
        else:
            self.order_type = str(order_type).lower()

        if isinstance(side, Enum):
            self.side = side.value.lower()
        else:
            self.side = str(side).lower()
        self.timestamp = timestamp
        self.order_id = order_id or str(uuid.uuid4())
        self.tags = tags or {}
        self.status: OrderStatus = OrderStatus.PENDING
        self.fee: float = 0.0
        self.executed_price: float = 0.0
        self.executed_quantity: float = 0.0

    def fill(self, executed_price: float, executed_quantity: float, fee: float):
        """标记订单为已成交或部分成交"""
        if executed_quantity > self.quantity - self.executed_quantity:
            raise ValueError("Executed quantity cannot be greater than remaining quantity.")

        self.executed_price = (self.executed_price * self.executed_quantity + executed_price * executed_quantity) / (
            self.executed_quantity + executed_quantity
        )
        self.executed_quantity += executed_quantity
        self.fee += fee

        if abs(self.executed_quantity - self.quantity) < 1e-6:
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIALLY_FILLED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order_id": self.order_id,
            "asset_id": self.asset_id,
            "quantity": self.quantity,
            "limit_price": self.limit_price,
            "order_type": self.order_type,
            "side": self.side,
            "timestamp": self.timestamp.isoformat(),
            "status": self.status,
            "tags": self.tags,
            "fee": self.fee,
            "executed_price": self.executed_price,
        }

    def validate(self) -> bool:
        if not self.asset_id or self.quantity <= 0:
            return False
        if self.order_type == "limit" and (self.limit_price is None or self.limit_price <= 0):
            return False
        if self.order_type not in ["market", "limit"]:
            return False
        return self.side in ["buy", "sell"]


class PaperTradingTrade(ITrade):
    """模拟成交实现"""

    def __init__(
        self,
        order: IOrder,
        executed_quantity: float,
        executed_price: float,
        execution_time: datetime,
        trade_id: Optional[str] = None,
        fees: Optional[float] = None,
        slippage: Optional[float] = None,
        pnl: Optional[float] = None,  # 新增：盈亏字段
        tags: Optional[Dict[str, Any]] = None,
    ):
        self.order = order
        self.executed_quantity = executed_quantity
        self.executed_price = executed_price
        self.execution_time = execution_time
        self.trade_id = trade_id or str(uuid.uuid4())
        self.fees = fees or 0.0
        self.slippage = slippage or 0.0
        self.pnl = pnl  # 新增
        self.tags = tags or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trade_id": self.trade_id,
            "order_id": self.order.order_id,
            "asset_id": self.order.asset_id,
            "executed_quantity": self.executed_quantity,
            "executed_price": self.executed_price,
            "execution_time": self.execution_time.isoformat(),
            "fees": self.fees,
            "slippage": self.slippage,
            "pnl": self.pnl,  # 新增
            "tags": self.tags,
        }

    def get_fill_ratio(self) -> float:
        return self.executed_quantity / self.order.quantity


class PositionLot:
    """持仓批次，用于支持T+1规则"""

    def __init__(self, quantity: float, purchase_date: date, cost_price: float):
        self.quantity = quantity
        self.purchase_date = purchase_date
        self.cost_price = cost_price


class PaperTradingPortfolio(IPortfolio):
    """模拟持仓实现，支持T+1和资金冻结"""

    def __init__(self, initial_capital: float = 0.0, account_tag: Optional[str] = None):
        self.initial_capital = initial_capital
        self.account_tag = account_tag  # 新增：账户标签
        self.trade_history: List[ITrade] = []
        self.daily_history: List[Dict[str, Any]] = []  # 新增：用于存储每日快照
        self.reset(initial_capital)

    def reset(self, initial_capital: Optional[float] = None):
        """重置投资组合状态以进行新的回测"""
        initial_capital = initial_capital if initial_capital is not None else self.initial_capital

        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.frozen_cash = 0.0
        self.positions: Dict[str, List[PositionLot]] = {}
        self.frozen_positions: Dict[str, float] = {}
        self.trade_history = []
        self.daily_history = []
        self.holdings_value = 0.0
        self.total_value = initial_capital
        logger.info(f"Portfolio for account '{self.account_tag}' has been reset with initial capital: {self.cash}")

    def update_market_value(self, market_data: Dict[str, Any], price_field: str = "close", from_snapshot: bool = True):
        """
        根据最新的市场价格更新持仓市值。
        """
        self.holdings_value = 0.0
        all_positions = self.get_all_positions()
        for asset_id, quantity in all_positions.items():
            if asset_id not in market_data:
                continue

            price = 0
            if from_snapshot:
                if price_field in market_data.get(asset_id, {}):
                    price = market_data[asset_id][price_field]
            else:
                price = market_data.get(asset_id, 0)

            if price > 0:
                self.holdings_value += quantity * price

        self.total_value = self.cash + self.holdings_value

    def record_daily_snapshot(self, snapshot_date: date):
        """记录每日的投资组合快照"""
        self.daily_history.append(
            {
                "timestamp": pd.to_datetime(snapshot_date),
                "total_value": self.total_value,
                "cash": self.cash,
                "holdings_value": self.holdings_value,
            }
        )

    def get_available_cash(self) -> float:
        """获取可用现金"""
        return self.cash - self.frozen_cash

    def freeze_cash(self, amount: float):
        if self.get_available_cash() < amount:
            raise ValueError("Insufficient available cash to freeze.")
        self.frozen_cash += amount

    def unfreeze_cash(self, amount: float):
        self.frozen_cash -= amount

    def get_total_available_position(self, asset_id: str, current_date: date) -> float:
        """获取可卖出的总持仓数量 (T+1)"""
        if asset_id not in self.positions:
            return 0.0

        available_quantity = 0.0
        for lot in self.positions[asset_id]:
            if lot.purchase_date < current_date:
                available_quantity += lot.quantity
        return available_quantity

    def freeze_position(self, asset_id: str, quantity: float, current_date: date):
        if self.get_available_position(asset_id, current_date) < quantity:
            raise ValueError("Insufficient available position to freeze.")
        self.frozen_positions[asset_id] = self.frozen_positions.get(asset_id, 0.0) + quantity

    def get_available_position(self, asset_id: str, current_date: date) -> float:
        """获取指定资产的可用持仓（T+1 限制）"""
        total_position = self.get_position(asset_id)
        frozen_position = self.get_frozen_position(asset_id)
        non_tradable_today = sum(
            lot.quantity for lot in self.positions.get(asset_id, []) if lot.purchase_date >= current_date
        )
        return total_position - frozen_position - non_tradable_today

    def get_frozen_position(self, asset_id: str) -> float:
        """获取指定资产的冻结持仓数量"""
        return self.frozen_positions.get(asset_id, 0.0)

    def unfreeze_position(self, asset_id: str, quantity: float):
        self.frozen_positions[asset_id] = self.frozen_positions.get(asset_id, 0.0) - quantity
        if self.frozen_positions.get(asset_id, 0.0) <= 1e-6:
            del self.frozen_positions[asset_id]

    def update_on_fill(self, trade: ITrade):
        """在订单成交时更新投资组合状态"""
        order = trade.order
        fill_quantity = trade.executed_quantity
        execution_time = trade.execution_time

        logger.info(
            f"[update_on_fill] Portfolio state BEFORE update: cash={self.cash}, positions={self.get_all_positions()}"
        )
        logger.info(
            f"[update_on_fill] Received fill for order {order.order_id}: {order.side} {fill_quantity} of {order.asset_id} @ {trade.executed_price}"
        )

        asset_id = order.asset_id
        trade_date = execution_time.date()

        # 本次成交的价值和费用
        trade_value = fill_quantity * trade.executed_price
        trade_fee = trade.fees

        if order.side == "buy":
            # 1. 更新现金 (减去买入成本和费用)
            cash_change = -trade_value - trade_fee
            self.cash += cash_change
            logger.info(
                f"[update_on_fill] Buy transaction: trade_value={trade_value}, fee={trade_fee}, cash_change={cash_change}"
            )

            # 2. 解冻现金 (买入订单创建时冻结的金额)
            frozen_amount_total = order.tags.get("frozen_cash", 0)
            fill_ratio = fill_quantity / order.quantity if order.quantity > 0 else 0
            unfreeze_amount = frozen_amount_total * fill_ratio
            logger.info(
                f"[update_on_fill] Buy Order {order.order_id}: unfreezing cash {unfreeze_amount} (ratio: {fill_ratio})"
            )
            self.unfreeze_cash(unfreeze_amount)

            # 3. 增加持仓
            if asset_id not in self.positions:
                self.positions[asset_id] = []
            new_lot = PositionLot(
                quantity=fill_quantity,
                purchase_date=trade_date,
                cost_price=trade.executed_price,
            )
            self.positions[asset_id].append(new_lot)

        else:  # sell
            # 1. 计算卖出部分持仓的成本
            cost_of_sold_position = self.remove_position_by_fifo(asset_id, fill_quantity)

            # 2. 计算盈亏 (PnL)
            pnl = (trade_value - trade_fee) - cost_of_sold_position
            trade.pnl = pnl  # 将pnl存入trade对象

            # 3. 更新现金 (增加卖出收入，减去费用)
            cash_change = trade_value - trade_fee
            self.cash += cash_change
            logger.info(
                f"[update_on_fill] Sell transaction: trade_value={trade_value}, fee={trade_fee}, cash_change={cash_change}, pnl={pnl}"
            )

            # 4. 解冻持仓
            self.unfreeze_position(asset_id, fill_quantity)

        # 5. 记录交易
        self.trade_history.append(trade)
        logger.info(
            f"[update_on_fill] Portfolio state AFTER update: cash={self.cash}, positions={self.get_all_positions()}"
        )

    def remove_position_by_fifo(self, asset_id: str, quantity: float) -> float:
        """按FIFO原则移除持仓，用于卖出成交，并返回移除部分的加权平均成本"""
        if asset_id not in self.positions or not self.positions[asset_id]:
            raise ValueError(f"Attempted to sell {asset_id} without holding any valid lots.")

        remaining_sell_quantity = quantity
        total_cost_of_sold_lots = 0.0

        # 按FIFO从最早的批次开始消耗
        lots_to_modify = sorted(self.positions[asset_id], key=lambda x: x.purchase_date)

        for lot in lots_to_modify:
            if remaining_sell_quantity <= 1e-6:
                break

            sell_from_this_lot = min(remaining_sell_quantity, lot.quantity)

            # 累加卖出部分的成本
            total_cost_of_sold_lots += sell_from_this_lot * lot.cost_price

            lot.quantity -= sell_from_this_lot
            remaining_sell_quantity -= sell_from_this_lot

        if remaining_sell_quantity > 1e-6:
            raise ValueError(
                f"Could not fulfill sell order for {asset_id}, remaining quantity: {remaining_sell_quantity}. This indicates a logic error in validation."
            )

        # 清理数量为0的批次
        self.positions[asset_id] = [lot for lot in self.positions[asset_id] if lot.quantity > 1e-6]
        if not self.positions[asset_id]:
            del self.positions[asset_id]

        return total_cost_of_sold_lots / quantity if quantity > 0 else 0.0

    def get_position(self, asset_id: str) -> float:
        if asset_id not in self.positions:
            return 0.0
        return sum(lot.quantity for lot in self.positions[asset_id])

    def get_all_positions(self) -> Dict[str, float]:
        return {
            asset_id: self.get_position(asset_id) for asset_id in self.positions if self.get_position(asset_id) > 1e-6
        }

    def get_daily_portfolio_history(self):
        if not self.daily_history:
            return pd.DataFrame(columns=["timestamp", "total_value", "cash", "holdings_value"])

        df = pd.DataFrame(self.daily_history)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df = df.set_index("timestamp")
        return df

    def add_position_lot(self, asset_id: str, quantity: float, cost_price: float, purchase_date: date):
        """直接添加一个持仓批次，主要用于测试目的"""
        if asset_id not in self.positions:
            self.positions[asset_id] = []
        new_lot = PositionLot(
            quantity=quantity,
            purchase_date=purchase_date,
            cost_price=cost_price,
        )
        self.positions[asset_id].append(new_lot)

    def create_performance_report(self) -> Dict[str, Any]:
        """生成详细的绩效报告"""
        daily_history_df = self.get_daily_portfolio_history()

        # PerformanceAnalyzer需要一个带有'timestamp'列的DataFrame
        if daily_history_df.index.name != "timestamp":
            daily_history_df = daily_history_df.reset_index()

        trade_history_list = [trade.to_dict() for trade in self.trade_history]

        analyzer = PerformanceAnalyzer(
            daily_history=daily_history_df, trade_history=trade_history_list, initial_capital=self.initial_capital
        )

        performance_metrics = analyzer.run_analysis()

        # 添加其他可能需要的信息
        performance_metrics.update(
            {
                "total_value": self.total_value,
                "cash": self.cash,
                "holdings_value": self.holdings_value,
            }
        )

        return performance_metrics

    def get_cash(self) -> float:
        return self.cash

    def set_cash(self, amount: float):
        """直接设置现金，主要用于测试目的"""
        self.cash = amount

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cash": self.cash,
            "positions": self.get_all_positions(),
            "trade_history_count": len(self.trade_history),
        }


class ConstantSlippageModel(ISlippageModel):
    """常数滑点模型"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        self.slippage_bps = config.get("slippage_bps", 5.0)

    def calculate_slippage(self, order: IOrder, market_data: Dict[str, Any]) -> float:
        price = None
        if order.order_type == "limit":
            price = order.limit_price
        elif market_data and order.asset_id in market_data:
            asset_data = market_data[order.asset_id]
            price = asset_data.get("close") or asset_data.get("price")

        if price is None:
            # Fallback if price is not available (e.g., market order without market data)
            return 0.0

        return price * (self.slippage_bps / 10000.0)

    def to_dict(self) -> Dict[str, Any]:
        return {"slippage_bps": self.slippage_bps}


class ConstantFeeModel(IFeeModel):
    """常数费用模型"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        self.fee_rate = config.get("fee_rate", 0.00015)
        self.min_fee = config.get("min_fee", 0.0)

    def calculate_fee(self, trade: ITrade) -> float:
        calculated_fee = trade.executed_price * trade.executed_quantity * self.fee_rate
        return max(calculated_fee, self.min_fee)

    def to_dict(self) -> Dict[str, Any]:
        return {"fee_rate": self.fee_rate, "min_fee": self.min_fee}


class PaperTradingVenue(IExecution):
    """
    一个基于事件驱动的模拟交易场所，实现了 IExecution 接口。
    它处理订单的发送、取消，并模拟A股市场的交易规则。
    支持通过 account_tag 管理多个独立的投资组合实例。
    """

    _instances: Dict[str, "PaperTradingVenue"] = {}

    @staticmethod
    def get_instance(
        account_tag: str, config: Optional[Dict[str, Any]] = None, _match_on_send: bool = False
    ) -> "PaperTradingVenue":
        """
        获取或创建与指定账户关联的PaperTradingVenue单例。
        如果实例已存在，直接返回。
        如果不存在，使用提供的config创建新实例。
        """
        if account_tag not in PaperTradingVenue._instances:
            logger.info(f"Creating new PaperTradingVenue instance for account: {account_tag}")

            # 如果没有提供配置，则尝试从ConfigManager加载
            if config is None:
                try:
                    from config.config_manager import ConfigManager

                    cm_config = ConfigManager.get_config("backtest")
                    config = cm_config.get("execution", {})
                    # 确保 initial_capital 在配置中
                    if "initial_capital" not in config:
                        config["initial_capital"] = cm_config.get("initial_capital", 1_000_000.0)
                except Exception as e:
                    logger.warning(f"Could not load config from ConfigManager: {e}. Using default config.")
                    config = {"initial_capital": 1_000_000.0}

            # 使用最终确定的配置创建新实例
            new_instance = PaperTradingVenue(
                venue_id=f"paper_venue_{account_tag}",
                config=config,
                account_tag=account_tag,
                _match_on_send=_match_on_send,
            )
            PaperTradingVenue._instances[account_tag] = new_instance

        # 如果实例已存在，但提供了新的配置，可以选择性地更新它
        # 为简化起见，当前实现不处理实例的运行时配置更新

        return PaperTradingVenue._instances[account_tag]

    @classmethod
    def clear_instances(cls):
        """清除所有Venue实例，仅用于测试目的。"""
        cls._instances = {}

    def __init__(self, venue_id: str, config: Dict[str, Any], account_tag: str, _match_on_send: bool = False):
        if account_tag and account_tag in PaperTradingVenue._instances:
            logger.warning(
                f"Re-initializing PaperTradingVenue for account_tag '{account_tag}'. This should not happen in the get_instance flow."
            )
            # 在严格的单例模式下，这里应该抛出异常
            # return

        self.venue_id = venue_id
        self.config = config
        self.account_tag = account_tag
        self._match_on_send = _match_on_send or self.config.get("match_on_send", False)

        # 创建与此Venue实例绑定的独立Portfolio
        initial_capital = self.config.get("initial_capital", 1_000_000.0)
        self.portfolio = PaperTradingPortfolio(initial_capital=initial_capital, account_tag=account_tag)

        # 设置费用和滑点模型
        fee_config = self.config.get("fee", {})
        slippage_config = self.config.get("slippage", {})

        fee_model_name = fee_config.get("model", "ConstantFeeModel")
        if fee_model_name == "RealisticFeeModel":
            self.fee_model = RealisticFeeModel(fee_config.get("params", {}))
        else:
            self.fee_model = ConstantFeeModel(fee_config)

        slippage_model_name = slippage_config.get("model", "ConstantSlippageModel")
        if slippage_model_name == "VolumeBasedSlippageModel":
            self.slippage_model = VolumeBasedSlippageModel(slippage_config)
        else:
            self.slippage_model = ConstantSlippageModel(slippage_config)

        self.orders: Dict[str, IOrder] = {}
        self.trades: List[ITrade] = []
        self.current_time = datetime.now()
        self.previous_close_prices: Dict[str, float] = {}

    def set_time(self, new_time: datetime):
        """设置模拟交易所的当前时间"""
        self.current_time = new_time

    def set_previous_close_prices(self, prices: Dict[str, float]):
        """设置前一交易日的收盘价"""
        self.previous_close_prices = prices

    def send_order(self, order: IOrder) -> str:
        # Create a PaperTradingOrder instance to manage state, as the incoming IOrder may not have stateful properties.

        # Explicitly convert enums to lowercase strings before passing to the constructor
        order_type_str = (
            order.order_type.value.lower() if isinstance(order.order_type, Enum) else str(order.order_type).lower()
        )
        side_str = order.side.value.lower() if isinstance(order.side, Enum) else str(order.side).lower()

        internal_order = PaperTradingOrder(
            asset_id=order.asset_id,
            quantity=order.quantity,
            limit_price=order.limit_price,
            order_type=order_type_str,
            side=side_str,
            timestamp=self.current_time,  # Use current venue time
            order_id=order.order_id,  # Preserve original ID
            tags=order.tags,
        )

        if not internal_order.validate():
            internal_order.status = OrderStatus.REJECTED
            internal_order.tags["rejection_reason"] = "Invalid order parameters"
            logger.warning(
                f"[send_order] Order {internal_order.order_id} rejected due to validation failure: {internal_order.to_dict()}"
            )
            self.orders[internal_order.order_id] = internal_order
            return internal_order.order_id

        try:
            # Price Limit Check (only for limit orders)
            if internal_order.order_type == "limit" and internal_order.asset_id in self.previous_close_prices:
                last_close = self.previous_close_prices[internal_order.asset_id]
                upper_limit = round(last_close * 1.1, 2)
                lower_limit = round(last_close * 0.9, 2)
                if internal_order.limit_price > upper_limit or internal_order.limit_price < lower_limit:
                    raise ValueError(
                        f"Order price {internal_order.limit_price} exceeds price limit [{lower_limit}, {upper_limit}]"
                    )

            # 冻结资产
            if internal_order.side == "buy":
                if internal_order.quantity % 100 != 0:
                    raise ValueError("Buy order quantity must be a multiple of 100")

                # For market orders, use the last close price to estimate cost.
                # For limit orders, use the limit price.
                if internal_order.order_type == "market":
                    if internal_order.asset_id not in self.previous_close_prices:
                        raise ValueError(
                            f"Cannot place market order for {internal_order.asset_id} without a reference price."
                        )
                    estimated_price = self.previous_close_prices[internal_order.asset_id]
                else:  # limit order
                    estimated_price = internal_order.limit_price

                # 为计算费用创建一个临时的Trade对象
                temp_trade = PaperTradingTrade(
                    order=internal_order,
                    executed_quantity=internal_order.quantity,
                    executed_price=estimated_price,  # 使用估算价格
                    execution_time=self.current_time,
                )
                estimated_fee = self.fee_model.calculate_fee(temp_trade)
                frozen_amount = internal_order.quantity * estimated_price + estimated_fee

                if self.portfolio.get_cash() < frozen_amount:
                    raise ValueError(
                        f"Insufficient funds to place buy order. Required: {frozen_amount}, Available: {self.portfolio.get_cash()}"
                    )

                print(
                    f"[DEBUG] [send_order] Buy Order {internal_order.order_id}: quantity={internal_order.quantity}, price={estimated_price}, estimated_fee={estimated_fee}, frozen_amount={frozen_amount}"
                )

                self.portfolio.freeze_cash(frozen_amount)
                internal_order.tags["frozen_cash"] = frozen_amount

            elif internal_order.side == "sell":
                # T+1 Rule Check
                available_for_sell = self.portfolio.get_available_position(
                    internal_order.asset_id, self.current_time.date()
                )
                if available_for_sell < internal_order.quantity:
                    raise ValueError("T+1 rule violation")

                self.portfolio.freeze_position(
                    internal_order.asset_id, internal_order.quantity, self.current_time.date()
                )

        except ValueError as e:
            internal_order.status = OrderStatus.REJECTED
            internal_order.tags["rejection_reason"] = str(e)
            logger.warning(f"[send_order] Order {internal_order.order_id} rejected: {e!s}")
            self.orders[internal_order.order_id] = internal_order
            return internal_order.order_id

        logger.info(
            f"[send_order] Order {internal_order.order_id} received with status '{internal_order.status}'. Adding to venue."
        )
        self.orders[internal_order.order_id] = internal_order
        if self._match_on_send:
            # 在即时撮合模式下，我们没有外部市场快照，所以传入None
            self._match_order(internal_order, None)

        return internal_order.order_id

    def process_orders(self, timestamp: datetime, market_snapshot: Dict[str, Any]) -> List[ITrade]:
        """
        根据当前市场快照处理所有待处理的订单。
        Returns a list of trades that were executed.
        """
        self.set_time(timestamp)
        logger.info(f"[process_orders] Starting order processing for {timestamp.date()}.")

        executed_trades = []
        pending_orders = [
            o for o in self.orders.values() if o.status in [OrderStatus.PENDING, OrderStatus.PARTIALLY_FILLED]
        ]
        logger.info(f"[process_orders] Found {len(pending_orders)} pending orders to process.")

        for order in pending_orders:
            trade = self._match_order(order, market_snapshot)
            if trade:
                self.portfolio.update_on_fill(trade)
                executed_trades.append(trade)

        logger.info(
            f"[process_orders] Finished order processing for {timestamp.date()}. Executed {len(executed_trades)} trades."
        )
        return executed_trades

    def cancel_order(self, order_id: str) -> None:
        if order_id in self.orders and self.orders[order_id].status in [
            OrderStatus.PENDING,
            OrderStatus.PARTIALLY_FILLED,
        ]:
            order = self.orders[order_id]
            order.status = OrderStatus.CANCELED

            # 解冻因下单而冻结的资产
            if order.side == "buy":
                # 对于部分成交的订单，只解冻未成交部分的预估金额
                if order.quantity > 0:
                    fill_ratio = order.executed_quantity / order.quantity
                    initial_frozen = order.tags.get("frozen_cash", 0)
                    unfreeze_amount = initial_frozen * (1 - fill_ratio)
                else:
                    unfreeze_amount = 0

                print(f"[DEBUG] [cancel_order] Buy Order {order.order_id}: unfreezing cash {unfreeze_amount}")
                self.portfolio.unfreeze_cash(unfreeze_amount)

            elif order.side == "sell":
                # 解冻未成交的部分
                remaining_quantity = order.quantity - order.executed_quantity
                print(
                    f"[DEBUG] [cancel_order] Sell Order {order.order_id}: unfreezing position {remaining_quantity} for {order.asset_id}"
                )
                self.portfolio.unfreeze_position(order.asset_id, remaining_quantity)

    def get_order_status(self, order_id: str) -> Optional[IOrder]:
        return self.orders.get(order_id)

    def get_positions(self) -> IPortfolio:
        return self.portfolio

    def get_account_balance(self) -> float:
        return self.portfolio.get_cash()

    def _match_order(self, order: IOrder, market_snapshot: Optional[Dict[str, Any]] = None) -> Optional[ITrade]:
        """
        Tries to match an order based on the market snapshot or the order's own price.
        This is the core of the execution simulation.
        Returns a Trade object if a fill occurs, otherwise None.
        """
        logger.info(
            f"\n[_match_order] ==> Trying to match order {order.order_id}: {order.side} {order.quantity} {order.asset_id} @ {order.limit_price} ({order.order_type})"
        )

        if order.status not in [OrderStatus.PENDING, OrderStatus.PARTIALLY_FILLED]:
            logger.info(f"[_match_order] <== Order {order.order_id} has status '{order.status}', skipping match.")
            return None

        # 1. Determine the market price for execution
        market_price = None
        if market_snapshot and order.asset_id in market_snapshot:
            market_price = market_snapshot[order.asset_id].get("close") or market_snapshot[order.asset_id].get("price")
            logger.info(f"[_match_order] Found market price in snapshot: {market_price}")

        # If no live market price, try to use previous close for checks
        if market_price is None:
            market_price = self.previous_close_prices.get(order.asset_id)
            if market_price:
                logger.info(
                    f"[_match_order] Using previous day's close price: {market_price} (type: {type(market_price)})"
                )

        logger.info(f"[_match_order] Market price before check: {market_price} (type: {type(market_price)})")

        # 2. Price Limit Rule (涨跌停)
        prev_close = self.previous_close_prices.get(order.asset_id)
        if prev_close and order.order_type == "limit":
            upper_limit = round(prev_close * 1.1, 2)
            lower_limit = round(prev_close * 0.9, 2)
            logger.info(
                f"[_match_order] Checking price limits for {order.asset_id}: prev_close={prev_close}, limits=[{lower_limit}, {upper_limit}]"
            )
            if order.limit_price > upper_limit or order.limit_price < lower_limit:
                order.status = OrderStatus.REJECTED
                order.tags["rejection_reason"] = (
                    f"Price-limit violation: limit price {order.limit_price} is outside of limits [{lower_limit}, {upper_limit}]"
                )
                logger.info(f"[_match_order] <== Order {order.order_id} rejected due to price limit violation.")
                # Unfreeze assets
                if order.side == "buy":
                    self.portfolio.unfreeze_cash(order.tags.get("frozen_cash", 0))
                elif order.side == "sell":
                    remaining_quantity = order.quantity - order.executed_quantity
                    self.portfolio.unfreeze_position(order.asset_id, remaining_quantity)
                return None

        # 3. Handle cases where market price is still not available
        if market_price is None:
            logger.info(f"[_match_order] Market price for {order.asset_id} is not available.")
            if order.order_type == "market":
                order.status = OrderStatus.REJECTED
                order.tags["rejection_reason"] = "No market price available to execute market order."
                logger.info(f"[_match_order] <== Rejecting market order {order.order_id} due to no price.")
                # Unfreeze assets
                if order.side == "buy":
                    self.portfolio.unfreeze_cash(order.tags.get("frozen_cash", 0))
                elif order.side == "sell":
                    remaining_quantity = order.quantity - order.executed_quantity
                    self.portfolio.unfreeze_position(order.asset_id, remaining_quantity)
                return None
            else:  # Limit order
                if self._match_on_send:
                    market_price = order.limit_price
                    logger.info(
                        f"[_match_order] In 'match_on_send' mode, using order limit_price as market price: {market_price}"
                    )
                else:
                    logger.info("[_match_order] <== No market price for limit order, waiting for next tick.")
                    return None

        # 4. For limit orders, check if the price condition is met
        if order.order_type == "limit" and not self._match_on_send:
            logger.info(
                f"[_match_order] Checking limit order price condition: order_price={order.limit_price}, market_price={market_price}"
            )
            if (order.side == "buy" and order.limit_price < market_price) or (
                order.side == "sell" and order.limit_price > market_price
            ):
                logger.info(
                    f"[_match_order] <== Limit order condition not met for {order.order_id}, waiting for next tick."
                )
                return None

        # 5. Calculate slippage to get the final execution price
        execution_price_base = order.limit_price if order.order_type == "limit" else market_price
        slippage = self.slippage_model.calculate_slippage(order, market_snapshot or {})
        execution_price = execution_price_base + slippage if order.side == "buy" else execution_price_base - slippage
        logger.info(
            f"[_match_order] Calculated execution price: base={execution_price_base}, slippage={slippage}, final={execution_price}"
        )

        fill_quantity = order.quantity - order.executed_quantity
        if fill_quantity <= 1e-6:
            logger.info(f"[_match_order] <== No remaining quantity to fill for order {order.order_id}.")
            return None

        # 6. Create a temporary trade object to calculate the fee for this specific fill
        temp_trade = PaperTradingTrade(
            order=order,
            executed_quantity=fill_quantity,
            executed_price=execution_price,
            execution_time=self.current_time,
        )
        fee = self.fee_model.calculate_fee(temp_trade)
        logger.info(f"[_match_order] Calculated fee for this fill: {fee}")

        # 7. Update the order's state (executed quantity, avg price, fee, status)
        order.fill(execution_price, fill_quantity, fee)
        logger.info(
            f"[_match_order] Order {order.order_id} filled with {fill_quantity} @ {execution_price}. New status: {order.status}"
        )

        # 8. Record the trade. The portfolio will be updated by the backtest engine.

        trade_record = PaperTradingTrade(
            order=order,
            executed_quantity=fill_quantity,
            executed_price=execution_price,
            execution_time=self.current_time,
            fees=fee,
            slippage=slippage,
            trade_id=str(uuid.uuid4()),
        )
        self.trades.append(trade_record)
        logger.info(f"[_match_order] <== Match process completed for order {order.order_id}.")
        return trade_record
