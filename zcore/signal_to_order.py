"""
文件路径：zcore/signal_to_order.py
文件名：signal_to_order.py
文件职责：将策略目标仓位信号转换为订单请求，封装基础交易批量与持仓校验规则。
"""

import logging

from share.contracts.trading_signal_contracts import MarketSnapshot, OrderRequest, OrderSide, Signal, get_buy_quantity_rule


class SignalConverter:
    """将策略生成的信号（target positions）转换为具体的交易订单."""

    A_SHARE_LOT_SIZE = 100

    def __init__(self, price_field: str = "last_price", min_trade_value: float = 200.0) -> None:
        """初始化信号转换器.

        Args:
            price_field (str): 用于计算交易价值的市场价格字段, 默认为 'last_price'.
            min_trade_value (float): 生成订单的最小交易价值.

        """
        self.price_field = price_field
        self.min_trade_value = min_trade_value

    def convert(
        self,
        signals: list[Signal],
        portfolio: object,
        latest_market_data: MarketSnapshot,
    ) -> list[OrderRequest]:
        """将信号列表转换为订单请求列表.

        Args:
            signals (List[Signal]): 策略生成的信号列表.
            portfolio (IPortfolio): 当前的投资组合.
            latest_market_data (MarketSnapshot): 最新市场数据快照，形如 {symbol: {field: value}}.

        Returns:
            List[OrderRequest]: 交易订单请求列表.

        """
        order_requests: list[OrderRequest] = []
        decision_value = self._get_decision_value(portfolio, latest_market_data)

        def is_sell_signal(signal: Signal) -> bool:
            """判断信号是否为卖单（目标数量 < 当前数量）."""
            latest_price = self._get_latest_price(signal.symbol, latest_market_data)
            if not latest_price or latest_price <= 0:
                return False
            target_value = decision_value * float(signal.target_position)
            target_quantity = int(target_value / latest_price)
            current_quantity = self._get_current_position(portfolio, signal.symbol)
            return target_quantity < current_quantity

        # 卖单优先
        sorted_signals = sorted(signals, key=is_sell_signal, reverse=True)

        for signal in sorted_signals:
            order_request = self._create_order_request_for_signal(
                signal,
                portfolio,
                latest_market_data,
                decision_value,
            )
            if order_request:
                latest_price = self._get_latest_price(signal.symbol, latest_market_data)
                if latest_price and (order_request.quantity * latest_price) >= self.min_trade_value:
                    order_requests.append(order_request)
        return order_requests

    # -------------------- 回退适配方法 --------------------

    def _get_current_position(self, portfolio: object, symbol: str) -> int:
        """获取当前持仓数量, 适配多种组合接口:
        - get_total_position(symbol)
        - get_position(symbol)
        - positions 字典（{symbol: [lots]}）
        """
        # 优先接口方法
        if hasattr(portfolio, "get_total_position"):
            try:
                return int(portfolio.get_total_position(symbol) or 0)
            except (AttributeError, TypeError, ValueError, OverflowError) as e:
                logging.debug("Probing portfolio.get_total_position for %s failed: %s", symbol, e)
        if hasattr(portfolio, "get_position"):
            try:
                return int(portfolio.get_position(symbol) or 0)
            except (AttributeError, TypeError, ValueError, OverflowError) as e:
                logging.debug("Probing portfolio.get_position for %s failed: %s", symbol, e)
        # 兜底从 positions 聚合
        lots = None
        try:
            lots = getattr(portfolio, "positions", {}).get(symbol, [])
        except (AttributeError, TypeError) as e:
            logging.warning("Could not get lots for %s from portfolio.positions: %s", symbol, e)
            lots = []
        try:
            return int(sum(getattr(lot, "quantity", 0) for lot in lots))
        except (AttributeError, TypeError, ValueError, OverflowError) as e:
            logging.exception("Could not sum quantity from lots for %s: %s", symbol, e)
            return 0
        return 0

    def _get_available_cash(self, portfolio: object) -> float:
        """获取可用现金, 适配多种 portfolio 实现."""
        # 优先使用方法
        if hasattr(portfolio, "get_available_cash"):
            try:
                return float(portfolio.get_available_cash() or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError) as e:
                logging.debug("Probing portfolio.get_available_cash failed: %s", e)
        if hasattr(portfolio, "get_cash"):
            try:
                return float(portfolio.get_cash() or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError) as e:
                logging.debug("Probing portfolio.get_cash failed: %s", e)

        # 其次尝试属性, 优先 current_cash
        for attr in ["current_cash", "cash"]:
            if hasattr(portfolio, attr):
                try:
                    value = getattr(portfolio, attr)
                    return float(value or 0.0)
                except (AttributeError, TypeError, ValueError, OverflowError) as e:
                    logging.warning("Could not get cash from portfolio.%s attribute: %s", attr, e)

        return 0.0

    def _get_decision_value(
        self,
        portfolio: object,
        latest_market_data: MarketSnapshot,
    ) -> float:
        """获取用于按权重分配的决策价值:
        - 优先 portfolio.get_decision_value()
        - 否则估算: 现金 + Σ(各标的总持仓 * 最新价)
        """
        if hasattr(portfolio, "get_decision_value"):
            try:
                v = float(portfolio.get_decision_value())
                if v > 0:
                    return v
            except (AttributeError, TypeError, ValueError, OverflowError) as e:
                logging.debug("Probing portfolio.get_decision_value failed: %s", e)

        cash = self._get_available_cash(portfolio)
        holdings_value = 0.0
        for symbol, _md in (latest_market_data or {}).items():
            qty = self._get_current_position(portfolio, symbol)
            if qty <= 0:
                continue
            price = self._get_latest_price(symbol, latest_market_data) or 0.0
            if price > 0:
                holdings_value += qty * price
        return cash + holdings_value

    # -------------------- 内部核心计算 --------------------

    def _create_order_request_for_signal(
        self,
        signal: Signal,
        portfolio: object,
        latest_market_data: MarketSnapshot,
        decision_value: float,
    ) -> OrderRequest | None:
        """为单个信号创建订单请求.
        如果不需要交易, 则返回 None.
        """
        current_quantity = self._get_current_position(portfolio, signal.symbol)
        latest_price = self._get_latest_price(signal.symbol, latest_market_data)

        if not latest_price or latest_price <= 0:
            return None

        target_value = decision_value * float(signal.target_position)
        target_quantity = int(target_value / latest_price)
        position_difference = target_quantity - current_quantity

        buy_rule = get_buy_quantity_rule(signal.symbol)
        minimum_quantity = buy_rule.minimum if position_difference > 0 else self.A_SHARE_LOT_SIZE
        if abs(position_difference) < minimum_quantity:
            return None

        side = OrderSide.BUY if position_difference > 0 else OrderSide.SELL
        quantity_to_trade = abs(position_difference)

        if side == OrderSide.BUY:
            available_cash = self._get_available_cash(portfolio)
            max_value_to_buy = available_cash * 0.99  # 预留 1% 缓冲
            max_quantity_from_cash = int(max_value_to_buy / latest_price)
            quantity_to_trade = min(quantity_to_trade, max_quantity_from_cash)

        adjusted_quantity = (
            buy_rule.floor(quantity_to_trade)
            if side == OrderSide.BUY
            else self._round_to_lot_size(quantity_to_trade, self.A_SHARE_LOT_SIZE)
        )

        if adjusted_quantity == 0:
            return None

        if (adjusted_quantity * latest_price) < self.min_trade_value:
            return None

        return OrderRequest(asset_id=signal.symbol, side=side, quantity=int(adjusted_quantity))

    def _round_to_lot_size(self, quantity: float, lot_size: int) -> int:
        """将数量向下取整到最接近的手数."""
        return int(quantity // lot_size * lot_size)

    def _get_latest_price(
        self,
        symbol: str,
        latest_market_data: MarketSnapshot,
    ) -> float | None:
        """从市场数据快照中获取标的最新价格.
        如果配置的价格字段不存在, 会尝试使用备用字段.
        """
        market_data = (latest_market_data or {}).get(symbol)
        if not market_data:
            return None

        price = market_data.get(self.price_field)
        if isinstance(price, int | float) and price > 0:
            return float(price)

        fallback_fields = ["close", "price", "last_price", "open"]
        for field in fallback_fields:
            if field == self.price_field:
                continue
            price = market_data.get(field)
            if isinstance(price, int | float) and price > 0:
                return float(price)

        return None
