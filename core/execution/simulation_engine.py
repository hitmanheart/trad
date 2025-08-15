import uuid

from datetime import datetime
from typing import Any, Dict, List, Optional

from .i_execution_venue import IExecutionVenue
from .i_fee_model import IFeeModel
from .i_order import IOrder
from .i_portfolio import IPortfolio
from .i_slippage_model import ISlippageModel
from .i_trade import ITrade


class SimulationOrder(IOrder):
    """模拟订单实现"""

    def __init__(
        self,
        symbol: str,
        quantity: float,
        price: float,
        order_type: str,
        side: str,
        timestamp: datetime,
        order_id: Optional[str] = None,
        tags: Optional[Dict[str, Any]] = None,
    ):
        self.symbol = symbol
        self.quantity = quantity
        self.price = price
        self.order_type = order_type
        self.side = side
        self.timestamp = timestamp
        self.order_id = order_id or str(uuid.uuid4())
        self.tags = tags or {}
        self.status = "pending"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "quantity": self.quantity,
            "price": self.price,
            "order_type": self.order_type,
            "side": self.side,
            "timestamp": self.timestamp.isoformat(),
            "status": self.status,
            "tags": self.tags,
        }

    def validate(self) -> bool:
        if not self.symbol or self.quantity <= 0 or self.price <= 0:
            return False
        if self.order_type not in ["market", "limit"]:
            return False
        if self.side not in ["buy", "sell"]:
            return False
        return True


class SimulationTrade(ITrade):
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
        tags: Optional[Dict[str, Any]] = None,
    ):
        self.order = order
        self.executed_quantity = executed_quantity
        self.executed_price = executed_price
        self.execution_time = execution_time
        self.trade_id = trade_id or str(uuid.uuid4())
        self.fees = fees or 0.0
        self.slippage = slippage or 0.0
        self.tags = tags or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trade_id": self.trade_id,
            "order_id": self.order.order_id,
            "symbol": self.order.symbol,
            "executed_quantity": self.executed_quantity,
            "executed_price": self.executed_price,
            "execution_time": self.execution_time.isoformat(),
            "fees": self.fees,
            "slippage": self.slippage,
            "tags": self.tags,
        }

    def get_fill_ratio(self) -> float:
        return self.executed_quantity / self.order.quantity


class SimulationPortfolio(IPortfolio):
    """模拟持仓实现"""

    def __init__(self, initial_cash: float = 0.0):
        self.cash = initial_cash
        self.positions: Dict[str, float] = {}
        self.trade_history: List[ITrade] = []

    def update_with_trades(self, trades: List[ITrade]) -> None:
        for trade in trades:
            # 更新持仓
            symbol = trade.order.symbol
            quantity = trade.executed_quantity if trade.order.side == "buy" else -trade.executed_quantity
            if symbol in self.positions:
                self.positions[symbol] += quantity
            else:
                self.positions[symbol] = quantity

            # 更新现金
            cash_change = -trade.executed_price * trade.executed_quantity
            if trade.order.side == "sell":
                cash_change = -cash_change
            cash_change -= trade.fees  # 扣除费用
            self.cash += cash_change

            # 记录交易历史
            self.trade_history.append(trade)

    def get_position(self, symbol: str) -> float:
        return self.positions.get(symbol, 0.0)

    def get_all_positions(self) -> Dict[str, float]:
        return self.positions.copy()

    def get_cash(self) -> float:
        return self.cash

    def to_dict(self) -> Dict[str, Any]:
        return {"cash": self.cash, "positions": self.positions, "trade_history_count": len(self.trade_history)}


class ConstantSlippageModel(ISlippageModel):
    """常数滑点模型"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        self.slippage_bps = config.get("slippage_bps", 5.0)  # 默认5bps

    def calculate_slippage(self, order: IOrder, market_data: Dict[str, Any]) -> float:
        # 简单实现：返回固定滑点
        return self.slippage_bps

    def to_dict(self) -> Dict[str, Any]:
        return {"slippage_bps": self.slippage_bps}


class ConstantFeeModel(IFeeModel):
    """常数费用模型"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        config = config or {}
        self.fee_rate = config.get("fee_rate", 0.00015)  # 默认0.015%

    def calculate_fee(self, trade: ITrade) -> float:
        # 计算费用：成交额 * 费率
        return trade.executed_price * trade.executed_quantity * self.fee_rate

    def to_dict(self) -> Dict[str, Any]:
        return {"fee_rate": self.fee_rate}


class SimulationEngine(IExecutionVenue):
    """模拟撮合引擎实现"""

    def __init__(self, venue_id: str, config: Optional[Dict[str, Any]] = None):
        self.venue_id = venue_id
        self.config = config or {}
        self.slippage_model = ConstantSlippageModel(self.config.get("slippage", {}))
        self.fee_model = ConstantFeeModel(self.config.get("fee", {}))
        self.execution_reports: Dict[str, Any] = {}

    def match(self, orders: List[IOrder], portfolio: IPortfolio, market_data: Dict[str, Any]) -> List[ITrade]:
        trades = []
        execution_id = str(uuid.uuid4())
        timestamp = datetime.now()

        # 初始化执行报告
        report = {
            "execution_id": execution_id,
            "timestamp": timestamp.isoformat(),
            "orders_count": len(orders),
            "filled_orders_count": 0,
            "total_executed_value": 0.0,
            "avg_fill_ratio": 0.0,
            "avg_slippage_bps": 0.0,
            "total_fees": 0.0,
            "order_details": [],
        }

        for order in orders:
            if not order.validate():
                # 订单无效，跳过
                order_info = {
                    "order_id": order.order_id,
                    "symbol": order.symbol,
                    "status": "rejected",
                    "reason": "invalid_order",
                }
                report["order_details"].append(order_info)
                continue

            # 检查持仓是否足够（对于卖单）
            if order.side == "sell" and portfolio.get_position(order.symbol) < order.quantity:
                order_info = {
                    "order_id": order.order_id,
                    "symbol": order.symbol,
                    "status": "rejected",
                    "reason": "insufficient_position",
                }
                report["order_details"].append(order_info)
                continue

            # 检查现金是否足够（对于买单）
            if order.side == "buy":
                required_cash = order.quantity * order.price
                if portfolio.get_cash() < required_cash:
                    order_info = {
                        "order_id": order.order_id,
                        "symbol": order.symbol,
                        "status": "rejected",
                        "reason": "insufficient_cash",
                    }
                    report["order_details"].append(order_info)
                    continue

            # 获取市场价格
            market_price = market_data.get(order.symbol, {}).get("price", order.price)

            # 计算滑点
            slippage_bps = self.slippage_model.calculate_slippage(order, market_data)
            slippage = market_price * (slippage_bps / 10000)

            # 确定成交价格（买单滑点向上，卖单滑点向下）
            executed_price = market_price + slippage if order.side == "buy" else market_price - slippage

            # 假设完全成交（简化实现）
            executed_quantity = order.quantity

            # 计算费用
            trade = SimulationTrade(
                order=order,
                executed_quantity=executed_quantity,
                executed_price=executed_price,
                execution_time=timestamp,
            )
            fees = self.fee_model.calculate_fee(trade)
            trade.fees = fees
            trade.slippage = slippage_bps

            # 添加到成交列表
            trades.append(trade)

            # 更新执行报告
            report["filled_orders_count"] += 1
            report["total_executed_value"] += executed_price * executed_quantity
            report["total_fees"] += fees

            order_info = {
                "order_id": order.order_id,
                "symbol": order.symbol,
                "status": "filled",
                "executed_quantity": executed_quantity,
                "executed_price": executed_price,
                "slippage_bps": slippage_bps,
                "fees": fees,
            }
            report["order_details"].append(order_info)

        # 计算平均成交率和平均滑点
        if report["filled_orders_count"] > 0:
            report["avg_fill_ratio"] = 1.0  # 假设全部成交
            report["avg_slippage_bps"] = (
                sum(od["slippage_bps"] for od in report["order_details"] if od["status"] == "filled")
                / report["filled_orders_count"]
            )

        # 保存执行报告
        self.execution_reports[execution_id] = report

        return trades

    def get_execution_report(self) -> Dict[str, Any]:
        # 返回最新的执行报告
        if not self.execution_reports:
            return {}
        return list(self.execution_reports.values())[-1]
