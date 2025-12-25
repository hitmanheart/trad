import uuid
from datetime import date, datetime
from typing import Any, cast

from .i_fee_model import IFeeModel
from .i_order import IOrder, OrderStatus
from .i_slippage_model import ISlippageModel
from .i_trade import ITrade


class PaperTradingOrder(IOrder):
    """模拟订单实体,支持限价市价在测试中使用,方法与真实订单一致"""

    def __init__(
        self,
        asset_id: str,
        quantity: float,
        limit_price: float,
        order_type: str,
        side: str,
        timestamp: datetime,
        order_id: str | None = None,
        tags: dict[str, Any] | None = None,
    ) -> None:
        self.asset_id = asset_id
        self.quantity = float(quantity)
        self.limit_price = float(limit_price)
        self.order_type = str(order_type).lower()
        self.side = str(side).lower()
        self.timestamp = timestamp
        self.order_id = order_id or str(uuid.uuid4())
        self.tags: dict[str, Any] = tags or {}
        self.status: OrderStatus = OrderStatus.PENDING
        self.fee: float = 0.0
        self.executed_price: float = 0.0
        self.executed_quantity: float = 0.0

    def fill(self, executed_price: float, executed_quantity: float, fee: float) -> None:
        """成交回填,支持一次性全成交"""
        self.executed_price = float(executed_price)
        self.executed_quantity = float(executed_quantity)
        self.fee = float(fee)
        # 简单测试是否全成交
        if abs(self.executed_quantity - self.quantity) < 1e-6:
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIALLY_FILLED

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "asset_id": self.asset_id,
            "quantity": self.quantity,
            "limit_price": self.limit_price,
            "order_type": self.order_type,
            "side": self.side,
            "timestamp": self.timestamp.isoformat(),
            "status": self.status.value,  # Use enum value
            "tags": self.tags,
            "fee": self.fee,
            "executed_price": self.executed_price,
            "executed_quantity": self.executed_quantity,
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
    """模拟交易记录"""

    def __init__(
        self,
        order: IOrder,
        executed_quantity: float,
        executed_price: float,
        execution_time: datetime,
        trade_id: str | None = None,
        fees: float | None = None,
        slippage: float | None = None,
        pnl: float | None = None,
        tags: dict[str, Any] | None = None,
    ) -> None:
        self.order = order
        self.executed_quantity = float(executed_quantity)
        self.executed_price = float(executed_price)
        self.execution_time = execution_time
        self.trade_id = trade_id or str(uuid.uuid4())
        self.fees = float(fees or 0.0)
        self.slippage = float(slippage or 0.0)
        self.pnl = pnl
        self.tags = tags or {}

    def to_dict(self) -> dict[str, Any]:
        # 通过to_dict方法获取订单信息,而不是直接访问属性
        order_dict = self.order.to_dict()
        return {
            "trade_id": self.trade_id,
            "order_id": order_dict.get("order_id", ""),
            "asset_id": order_dict.get("asset_id", ""),
            "executed_quantity": self.executed_quantity,
            "executed_price": self.executed_price,
            "execution_time": self.execution_time.isoformat(),
            "fees": self.fees,
            "slippage": self.slippage,
            "pnl": self.pnl,
            "tags": self.tags,
        }

    def get_fill_ratio(self) -> float:
        # 通过to_dict方法获取订单信息
        order_dict = self.order.to_dict()
        quantity = order_dict.get("quantity", 1.0)
        return self.executed_quantity / float(quantity or 1.0)


class PositionLot:
    """持仓批次,用于T+1结算"""

    def __init__(self, quantity: float, purchase_date: date, cost_price: float) -> None:
        self.quantity = float(quantity)
        self.purchase_date = purchase_date
        self.cost_price = float(cost_price)


class ConstantFeeModel(IFeeModel):
    """常量费率模型:成交金额*fee_rate,费用双边收取"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.fee_rate: float = float(cfg.get("fee_rate", 0.0))

    def calculate_fee(self, trade: ITrade) -> float:
        # 通过to_dict方法获取交易信息
        trade_dict = trade.to_dict()
        executed_quantity = trade_dict.get("executed_quantity", 0.0)
        executed_price = trade_dict.get("executed_price", 0.0)
        value = float(executed_quantity) * float(executed_price)
        return round(value * self.fee_rate, 4)

    def to_dict(self) -> dict[str, Any]:
        return {"model_name": "ConstantFeeModel", "fee_rate": self.fee_rate}


class ConstantSlippageModel(ISlippageModel):
    """常量基点滑点:price_offset = price * bps/10000,买入为正,卖出为负"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.slippage_bps: float = float(cfg.get("slippage_bps", 0.0))

    def calculate_slippage(self, order: IOrder, market_data: dict[str, Any]) -> float:
        # 通过to_dict方法获取订单信息
        order_dict = order.to_dict()
        limit_price = order_dict.get("limit_price", 0.0)
        price = float(limit_price)
        offset = price * (self.slippage_bps / 10000.0)
        side = str(order_dict.get("side", "")).lower()
        if side == "sell":
            offset = -offset
        return round(offset, 4)

    def to_dict(self) -> dict[str, Any]:
        return {"model_name": "ConstantSlippageModel", "slippage_bps": self.slippage_bps}


class PaperTradingPortfolio:
    """简化版投资组合,支持T+1与资产持仓更新"""

    def __init__(self, initial_capital: float = 0.0) -> None:
        self.reset(initial_capital)

    def reset(self, initial_capital: float | None = None) -> None:
        self.initial_capital = float(initial_capital or 0.0)
        self.cash: float = float(initial_capital or 0.0)
        self.positions: dict[str, list[PositionLot]] = {}

    def set_cash(self, amount: float) -> None:
        self.cash = float(amount)

    def get_cash(self) -> float:
        return float(self.cash)

    def add_position_lot(
        self,
        asset_id: str,
        quantity: float,
        cost_price: float,
        purchase_date: date,
    ) -> None:
        lots = self.positions.setdefault(asset_id, [])
        lots.append(
            PositionLot(quantity=quantity, purchase_date=purchase_date, cost_price=cost_price),
        )

    def get_total_position(self, asset_id: str) -> float:
        lots = self.positions.get(asset_id, [])
        return sum(lot.quantity for lot in lots)

    def get_sellable_position(self, asset_id: str, current_date: date) -> float:
        lots = self.positions.get(asset_id, [])
        return sum(lot.quantity for lot in lots if lot.purchase_date < current_date)

    def update_on_fill(self, trade: ITrade) -> None:
        # 通过to_dict方法获取交易和订单信息
        trade_dict = trade.to_dict()
        order_dict = trade_dict.get("order", {})
        asset_id = trade_dict.get("asset_id", "")
        qty = float(trade_dict.get("executed_quantity", 0.0))
        price = float(trade_dict.get("executed_price", 0.0))
        fee = float(trade_dict.get("fees", 0.0))
        side = str(order_dict.get("side", "")).lower()

        if side == "buy":
            self.cash -= qty * price + fee
            # 注意:这里需要获取execution_time,但我们无法从to_dict中获取
            # 我们需要假设一个默认日期
            from datetime import date

            self.add_position_lot(asset_id, qty, price, date.today())
        elif side == "sell":
            self.cash += qty * price - fee
            remain = qty
            lots = self.positions.get(asset_id, [])
            new_lots: list[PositionLot] = []
            for lot in lots:
                if remain <= 1e-9:
                    new_lots.append(lot)
                    continue
                take = min(lot.quantity, remain)
                lot.quantity -= take
                remain -= take
                if lot.quantity > 1e-9:
                    new_lots.append(lot)
            self.positions[asset_id] = [lot for lot in new_lots if lot.quantity > 1e-9]
            if not self.positions[asset_id]:
                del self.positions[asset_id]


class PaperTradingVenue:
    """交易场所:模拟交易所环境"""

    def __init__(
        self,
        fee_model: IFeeModel | None = None,
        slippage_model: ISlippageModel | None = None,
    ) -> None:
        self.fee_model = fee_model or ConstantFeeModel()
        self.slippage_model = slippage_model or ConstantSlippageModel()

    def execute_order(
        self,
        order: IOrder,
        market_data: dict[str, Any],
        execution_time: datetime,
    ) -> ITrade | None:
        """执行订单,返回交易记录"""
        # 通过to_dict方法检查订单状态
        order_dict = order.to_dict()
        status = order_dict.get("status", "")
        if status != "PENDING":
            return None

        # 获取订单信息
        quantity = float(order_dict.get("quantity", 0.0))
        limit_price = float(order_dict.get("limit_price", 0.0))

        # 计算滑点
        slippage = self.slippage_model.calculate_slippage(order, market_data)
        executed_price = limit_price + slippage

        # 创建交易记录
        trade = PaperTradingTrade(
            order=order,
            executed_quantity=quantity,
            executed_price=executed_price,
            execution_time=execution_time,
        )

        # 计算费用
        fee = self.fee_model.calculate_fee(trade)
        trade.fees = fee

        # 更新订单状态
        # 使用类型转换，因为实际使用的PaperTradingOrder有fill方法
        order_obj = cast("PaperTradingOrder", order)
        order_obj.fill(executed_price, quantity, fee)

        return trade
