import uuid
from collections.abc import Mapping
from datetime import date, datetime
from typing import SupportsFloat, SupportsIndex, cast

from share.contracts.trading_signal_contracts import get_buy_quantity_rule
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict

from .i_fee_model import IFeeModel
from .i_order import IOrder, JsonDict, OrderStatus
from .i_slippage_model import ISlippageModel
from .i_trade import ITrade
from .realistic_fee_model import RealisticFeeModel
from .realistic_slippage_model import VolumeBasedSlippageModel

PAPER_TRADING_PRICE_LIMIT_CHECK_EXCEPTIONS = (
    AttributeError,
    KeyError,
    TypeError,
    ValueError,
    OverflowError,
)


def _float_config(config: JsonDict, key: str, default: float) -> float:
    value = config.get(key, default)
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))


def _float_or_none(value: object) -> float | None:
    if value is None:
        return None
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))




def _str_config(config: JsonDict, key: str, default: str) -> str:
    value = config.get(key, default)
    return value if isinstance(value, str) else default


class PaperTradingOrder(IOrder):
    """模拟订单实体, 支持限价/市价（测试中使用限价）, 买/卖方向与基本字段."""

    def __init__(
        self,
        asset_id: str,
        quantity: float,
        limit_price: float,
        order_type: str,
        side: str,
        timestamp: datetime,
        order_id: str | None = None,
        tags: JsonDict | None = None,
    ) -> None:
        self.asset_id = asset_id
        self.quantity = float(quantity)
        self.limit_price = float(limit_price)
        self.order_type = str(order_type).lower()
        self.side = str(side).lower()
        self.timestamp = timestamp
        self.order_id = order_id or str(uuid.uuid4())
        self.tags: JsonDict = tags or {}
        self.status: OrderStatus = OrderStatus.PENDING
        self.fee: float = 0.0
        self.executed_price: float = 0.0
        self.executed_quantity: float = 0.0

    def fill(self, executed_price: float, executed_quantity: float, fee: float) -> None:
        """按成交回填订单, 支持一次性全成."""
        self.executed_price = float(executed_price)
        self.executed_quantity = float(executed_quantity)
        self.fee = float(fee)
        # 简化: 测试只覆盖一次性撮合
        if abs(self.executed_quantity - self.quantity) < 1e-6:
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIALLY_FILLED

    def to_dict(self) -> JsonDict:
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
    """模拟成交记录."""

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
        tags: JsonDict | None = None,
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

    def to_dict(self) -> JsonDict:
        return {
            "trade_id": self.trade_id,
            "order_id": self.order.order_id,
            "asset_id": self.order.asset_id,
            "executed_quantity": self.executed_quantity,
            "executed_price": self.executed_price,
            "execution_time": self.execution_time.isoformat(),
            "fees": self.fees,
            "slippage": self.slippage,
            "pnl": self.pnl,
            "tags": self.tags,
        }

    def get_fill_ratio(self) -> float:
        return self.executed_quantity / float(self.order.quantity or 1.0)


class PositionLot:
    """持仓批次（用于T+1）."""

    def __init__(self, quantity: float, purchase_date: date, cost_price: float) -> None:
        self.quantity = float(quantity)
        self.purchase_date = purchase_date
        self.cost_price = float(cost_price)


class ConstantFeeModel(IFeeModel):
    """常量费率模型: 按成交额*fee_rate 收费（双边）."""

    def __init__(self, config: JsonDict | None = None) -> None:
        cfg = config or {}
        self.fee_rate: float = _float_config(cfg, "fee_rate", 0.0)

    def calculate_fee(self, trade: ITrade) -> float:
        value = float(trade.executed_quantity) * float(trade.executed_price)
        return round(value * self.fee_rate, 4)

    def to_dict(self) -> JsonDict:
        return {"model_name": "ConstantFeeModel", "fee_rate": self.fee_rate}


class ConstantSlippageModel(ISlippageModel):
    """常量基点滑点: price_offset = price * bps/10000（买入+, 卖出-）."""

    def __init__(self, config: JsonDict | None = None) -> None:
        cfg = config or {}
        self.slippage_bps: float = _float_config(cfg, "slippage_bps", 0.0)

    def calculate_slippage(self, order: IOrder, market_data: JsonDict) -> float:
        price = float(order.limit_price or 0.0)
        offset = price * (self.slippage_bps / 10000.0)
        side = str(getattr(order, "side", "")).lower()
        if side == "sell":
            offset = -offset
        return round(offset, 4)

    def to_dict(self) -> JsonDict:
        return {"model_name": "ConstantSlippageModel", "slippage_bps": self.slippage_bps}


class PaperTradingPortfolio:
    """简化版投资组合, 支持T+1与资金、持仓更新."""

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
        asset_id = trade.order.asset_id
        qty = float(trade.executed_quantity)
        price = float(trade.executed_price)
        fee = float(trade.fees or 0.0)
        side = trade.order.side.lower()
        if side == "buy":
            self.cash -= qty * price + fee
            self.add_position_lot(asset_id, qty, price, trade.execution_time.date())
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
    """撮合场内: 负责校验规则、撮合成交、记录订单与成交."""

    def __init__(
        self,
        name: str,
        config: Mapping[str, object] | None,
        _match_on_send: bool = False,
    ) -> None:
        self.name = name
        self.config: JsonDict = dict(config or {})
        self._match_on_send = bool(_match_on_send)
        initial_capital = _float_config(self.config, "initial_capital", 1_000_000.0)
        self.portfolio = PaperTradingPortfolio(initial_capital=initial_capital)
        self.trades: list[PaperTradingTrade] = []
        self.orders: dict[str, PaperTradingOrder] = {}
        self.now: datetime = datetime(1970, 1, 1)
        self.prev_close: dict[str, float] = {}
        self.market_data: JsonDict = {}
        self.price_limits: dict[str, dict[str, float]] = {}
        self.suspended_stocks: set[str] = set()

        fee_cfg = _json_dict(self.config.get("fee", {}))
        fee_model_name = _str_config(fee_cfg, "model", "ConstantFeeModel")
        fee_params = _json_dict(fee_cfg.get("params", fee_cfg))
        if fee_model_name == "RealisticFeeModel":
            self.fee_model: IFeeModel = RealisticFeeModel(fee_params)
        else:
            self.fee_model = ConstantFeeModel(fee_params)

        slp_cfg = _json_dict(self.config.get("slippage", {}))
        slp_model_name = _str_config(slp_cfg, "model", "ConstantSlippageModel")
        slp_params = _json_dict(slp_cfg.get("params", slp_cfg))
        if slp_model_name == "VolumeBasedSlippageModel":
            self.slippage_model: ISlippageModel = VolumeBasedSlippageModel(slp_params)
        else:
            self.slippage_model = ConstantSlippageModel(slp_params)

    def set_time(self, now: datetime) -> None:
        self.now = now

    def set_previous_close_prices(self, mapping: dict[str, float]) -> None:
        self.prev_close = {k: float(v) for k, v in (mapping or {}).items()}

    def update_market_data(self, market_data: Mapping[str, object] | None) -> None:
        """更新撮合所使用的最新行情快照（逐日回测引擎会在撮合前注入）。"""
        self.market_data = dict(market_data or {})

    def update_price_limits(self, limits: dict[str, dict[str, float]]) -> None:
        """注入当日涨跌停价。limits: {symbol: {"up_limit": x, "down_limit": y}}"""
        self.price_limits = dict(limits or {})

    def update_suspended_stocks(self, suspended: set[str] | list[str]) -> None:
        """注入当日停牌股集合。"""
        self.suspended_stocks = set(suspended or [])

    def get_order_status(self, order_id: str) -> PaperTradingOrder | None:
        return self.orders.get(order_id)

    def _check_quantity_rules(self, order: PaperTradingOrder) -> str | None:
        if order.side == "buy":
            rule = get_buy_quantity_rule(order.asset_id)
            if not rule.is_valid(order.quantity):
                return (
                    "Buy quantity must be at least 200 whole shares"
                    if rule.minimum == 200
                    else "Buy quantity must be a multiple of 100"
                )
        return None

    def _check_t1_rule(self, order: PaperTradingOrder) -> str | None:
        if order.side != "sell":
            return None
        total_pos = self.portfolio.get_total_position(order.asset_id)
        sellable = self.portfolio.get_sellable_position(order.asset_id, self.now.date())
        if total_pos >= order.quantity and sellable < order.quantity:
            return "T+1 rule violation: shares bought today cannot be sold today"
        if total_pos < order.quantity:
            return "Insufficient position"
        return None

    def _check_price_limit(self, order: PaperTradingOrder) -> str | None:
        limit = self.price_limits.get(order.asset_id)
        if limit:
            upper = float(limit["up_limit"])
            lower = float(limit["down_limit"])

            # Defensive consistency check:
            # In offline tests / injected market_data runs, local SSOT price-limit snapshots may
            # not correspond to the synthetic/injected OHLCV bars. If today's bar trades
            # meaningfully beyond the injected limits, treat the snapshot as unreliable and
            # fall back to prev_close-derived limits (best-effort).
            try:
                h = _float_or_none(self.market_data.get("high"))
                low = _float_or_none(self.market_data.get("low"))
                if h is not None and h > upper + 1e-6:
                    limit = None
                if low is not None and low < lower - 1e-6:
                    limit = None
            except PAPER_TRADING_PRICE_LIMIT_CHECK_EXCEPTIONS:
                # If we cannot validate, keep the snapshot limits.
                pass

        if limit:
            # use snapshot limits
            upper = float(limit["up_limit"])
            lower = float(limit["down_limit"])
        else:
            prev = self.prev_close.get(order.asset_id)
            if prev is None:
                return None
            upper = prev * 1.1
            lower = prev * 0.9
        # CN A-share practical constraint (conservative):
        # - limit-up: effectively cannot buy at/above upper (lack of liquidity);
        # - limit-down: effectively cannot sell at/below lower.
        #
        # We treat equality as blocked to avoid "paper fills" that are rarely executable.
        if order.side == "buy" and order.limit_price is not None and order.limit_price >= upper - 1e-8:
            return "Order price exceeds price limit"
        if order.side == "sell" and order.limit_price is not None and order.limit_price <= lower + 1e-8:
            return "Order price exceeds price limit"
        return None

    def _check_suspension(self, order: PaperTradingOrder) -> str | None:
        if order.asset_id in self.suspended_stocks:
            return "Stock is suspended"
        return None

    def send_order(self, order: PaperTradingOrder) -> str:
        if not order.validate():
            order.status = OrderStatus.REJECTED
            order.tags["rejection_reason"] = "Invalid order"
            self.orders[order.order_id] = order
            return order.order_id

        for checker in (self._check_suspension, self._check_quantity_rules, self._check_t1_rule, self._check_price_limit):
            reason = checker(order)
            if reason:
                order.status = OrderStatus.REJECTED
                order.tags["rejection_reason"] = reason
                self.orders[order.order_id] = order
                return order.order_id

        base_price = order.limit_price or 0.0
        price_offset = self.slippage_model.calculate_slippage(order, self.market_data)
        exec_price = round(base_price + price_offset, 4)

        # Enforce cash constraint at execution time (T+1 open):
        # - Do not allow negative cash "silent leverage".
        # - If insufficient cash, attempt partial fill by reducing to the max affordable
        #   A-share lot size. If still 0, reject.
        requested_qty = float(order.quantity)
        executed_qty = requested_qty

        # First pass fee estimate uses requested quantity.
        tmp_trade = PaperTradingTrade(
            order=order,
            executed_quantity=executed_qty,
            executed_price=exec_price,
            execution_time=self.now,
        )
        fee = float(self.fee_model.calculate_fee(tmp_trade))

        if order.side == "buy":
            cash = float(self.portfolio.get_cash())
            required = executed_qty * exec_price + fee
            if required > cash + 1e-6:
                # Approximate max affordable quantity under constant fee-rate:
                # required ~= qty * price * (1 + fee_rate)
                fee_rate = 0.0
                if isinstance(self.fee_model, ConstantFeeModel):
                    fee_rate = float(getattr(self.fee_model, "fee_rate", 0.0) or 0.0)
                denom = exec_price * (1.0 + fee_rate)
                if denom <= 0:
                    order.status = OrderStatus.REJECTED
                    order.tags["rejection_reason"] = "Insufficient cash"
                    self.orders[order.order_id] = order
                    return order.order_id

                max_qty = int(cash / denom)
                # This is a partial fill of an already valid submitted order.
                # STAR fills may contain fewer than the 200-share submission minimum.
                increment = get_buy_quantity_rule(order.asset_id).increment
                max_qty = int(max_qty // increment * increment)
                if max_qty <= 0:
                    order.status = OrderStatus.REJECTED
                    order.tags["rejection_reason"] = "Insufficient cash"
                    self.orders[order.order_id] = order
                    return order.order_id

                executed_qty = float(min(max_qty, int(requested_qty)))
                if executed_qty < float(requested_qty) - 1e-9:
                    order.tags["cash_constrained_partial_fill"] = True
                    order.tags["cash_constrained_requested_qty"] = float(requested_qty)
                    order.tags["cash_constrained_executed_qty"] = float(executed_qty)
                    order.tags["cash_constrained_max_qty"] = int(max_qty)

                tmp_trade = PaperTradingTrade(
                    order=order,
                    executed_quantity=executed_qty,
                    executed_price=exec_price,
                    execution_time=self.now,
                )
                fee = float(self.fee_model.calculate_fee(tmp_trade))
                if increment == 1:
                    # Minimum commissions also consume cash. Find a feasible
                    # whole-share partial fill without inventing a new order.
                    low, high = 0, int(executed_qty)
                    while low < high:
                        probe_qty = (low + high + 1) // 2
                        probe_trade = PaperTradingTrade(
                            order=order, executed_quantity=float(probe_qty),
                            executed_price=exec_price, execution_time=self.now,
                        )
                        probe_fee = float(self.fee_model.calculate_fee(probe_trade))
                        if probe_qty * exec_price + probe_fee <= cash + 1e-6:
                            low = probe_qty
                        else:
                            high = probe_qty - 1
                    if low == 0:
                        order.status = OrderStatus.REJECTED
                        order.tags["rejection_reason"] = "Insufficient cash"
                        self.orders[order.order_id] = order
                        return order.order_id
                    executed_qty = float(low)
                    tmp_trade = PaperTradingTrade(
                        order=order, executed_quantity=executed_qty,
                        executed_price=exec_price, execution_time=self.now,
                    )
                    fee = float(self.fee_model.calculate_fee(tmp_trade))
                    order.tags["cash_constrained_partial_fill"] = True
                    order.tags["cash_constrained_requested_qty"] = requested_qty
                    order.tags["cash_constrained_executed_qty"] = executed_qty
                    order.tags["cash_constrained_max_qty"] = low

        trade = PaperTradingTrade(
            order=order,
            executed_quantity=executed_qty,
            executed_price=exec_price,
            execution_time=self.now,
        )
        trade.fees = fee
        trade.slippage = round(price_offset, 4)

        order.fill(exec_price, executed_qty, fee)
        self.orders[order.order_id] = order
        self.trades.append(trade)
        self.portfolio.update_on_fill(trade)

        return order.order_id
