from typing import Any, Dict, List, Optional

from core.logging.log_config import get_logger

from .data.structures import OrderRequest, OrderSide, Signal
from .execution.i_portfolio import IPortfolio  # 修正导入，使用 IPortfolio 接口

logger = get_logger(__name__)


class SignalConverter:
    """
    将策略生成的信号（target positions）转换为具体的交易订单。
    """

    A_SHARE_LOT_SIZE = 100

    def __init__(self, price_field: str = "last_price", min_trade_value: float = 200.0):
        """
        初始化信号转换器。

        Args:
            price_field (str): 用于计算交易价值的市场价格字段，默认为 'last_price'。
            min_trade_value (float): 生成订单的最小交易价值。
        """
        self.price_field = price_field
        self.min_trade_value = min_trade_value

    def convert(
        self,
        signals: List[Signal],
        portfolio: IPortfolio,  # 修正类型提示
        latest_market_data: Dict[str, Dict[str, Any]],
    ) -> List[OrderRequest]:
        """
        将信号列表转换为订单请求列表。

        Args:
            signals (List[Signal]): 策略生成的信号列表。
            portfolio (IPortfolio): 当前的投资组合。
            latest_market_data (Dict[str, Dict[str, Any]]): 最新的市场数据快照。

        Returns:
            List[OrderRequest]: 交易订单请求列表。
        """
        order_requests = []

        def sort_key(signal: Signal):
            """排序函数，优先处理卖单。"""
            latest_price = self._get_latest_price(signal.symbol, latest_market_data)
            if not latest_price or latest_price <= 0:
                return False  # 无法确定价格，视为非卖单

            decision_value = portfolio.get_decision_value()
            target_value = decision_value * signal.target_position
            target_quantity = int(target_value / latest_price)
            current_quantity = portfolio.get_position(signal.symbol)

            # 目标数量小于当前数量，表示是卖单，应优先处理
            return target_quantity < current_quantity

        # 卖单优先，reverse=True 使 True (卖单) 排在前面
        sorted_signals = sorted(signals, key=sort_key, reverse=True)

        for signal in sorted_signals:
            order_request = self._create_order_request_for_signal(signal, portfolio, latest_market_data)

            if order_request:
                latest_price = self._get_latest_price(order_request.asset_id, latest_market_data)
                if latest_price is not None and (order_request.quantity * latest_price) >= self.min_trade_value:
                    order_requests.append(order_request)
                else:
                    logger.info(f"Skipping trade for {signal.symbol} due to small trade value or missing price.")

        return order_requests

    def _create_order_request_for_signal(
        self,
        signal: Signal,
        portfolio: IPortfolio,  # 修正类型提示
        latest_market_data: Dict[str, Dict[str, Any]],
    ) -> Optional[OrderRequest]:
        """
        为单个信号创建订单请求。
        如果不需要交易，则返回 None。
        """
        logger.info(f"--- Creating order request for signal: {signal} ---")
        current_quantity = portfolio.get_position(signal.symbol)

        latest_price = self._get_latest_price(signal.symbol, latest_market_data)

        if not latest_price or latest_price <= 0:
            logger.warning(
                f"[{signal.symbol}] Invalid or missing market data for {signal.symbol}, cannot create order."
            )
            return None

        decision_value = portfolio.get_decision_value()
        target_value = decision_value * signal.target_position
        target_quantity = int(target_value / latest_price)

        logger.info(f"--- Intermediate values for {signal.symbol} ---")
        logger.info(f"  - Portfolio Decision Value: {decision_value:.2f}")
        logger.info(f"  - Signal Target Position: {signal.target_position}")
        logger.info(f"  - => Target Value: {target_value:.2f}")
        logger.info(f"  - Latest Price: {latest_price}")
        logger.info(f"  - => Target Quantity (int): {target_quantity}")
        logger.info(f"  - Current Quantity: {current_quantity}")

        position_difference = target_quantity - current_quantity
        logger.info(f"  - => Position Difference: {position_difference}")

        if abs(position_difference) < self.A_SHARE_LOT_SIZE:
            logger.info(
                f"[{signal.symbol}] Skipping order: absolute position difference ({abs(position_difference)}) "
                f"is less than lot size ({self.A_SHARE_LOT_SIZE})."
            )
            return None

        side = OrderSide.BUY if position_difference > 0 else OrderSide.SELL
        quantity_to_trade = abs(position_difference)
        logger.info(f"[{signal.symbol}] Ideal quantity to trade: {quantity_to_trade}")

        if side == OrderSide.BUY:
            available_cash = portfolio.get_cash()
            # 为交易费用预留一些缓冲
            max_value_to_buy = available_cash * 0.99
            max_quantity_from_cash = int(max_value_to_buy / latest_price)

            logger.info(f"[{signal.symbol}] Cash check for BUY order:")
            logger.info(f"  - Available Cash: {available_cash:.2f}")
            logger.info(f"  - Max Value to Buy (99%): {max_value_to_buy:.2f}")
            logger.info(f"  - Max Quantity from Cash: {max_quantity_from_cash}")

            quantity_to_trade = min(quantity_to_trade, max_quantity_from_cash)
            logger.info(f"[{signal.symbol}] Quantity after cash constraint: {quantity_to_trade}")

        adjusted_quantity = self._round_to_lot_size(quantity_to_trade, self.A_SHARE_LOT_SIZE)
        logger.info(f"[{signal.symbol}] Adjusted quantity (rounded to lot size): {adjusted_quantity}")

        if adjusted_quantity == 0:
            logger.info(f"[{signal.symbol}] Skipping order: adjusted quantity is 0.")
            return None

        # 检查最小交易金额
        if (adjusted_quantity * latest_price) < self.min_trade_value:
            logger.info(
                f"[{signal.symbol}] Skipping order: trade value ({adjusted_quantity * latest_price:.2f}) is less than min_trade_value ({self.min_trade_value})."
            )
            return None

        order_req = OrderRequest(
            asset_id=signal.symbol,
            quantity=adjusted_quantity,
            side=side,
        )
        logger.info(f"Successfully created OrderRequest for {signal.symbol}: {order_req}")
        return order_req

    def _round_to_lot_size(self, quantity: float, lot_size: int) -> int:
        """
        将数量向下取整到最接近的手数。
        """
        return int(quantity // lot_size * lot_size)

    def _get_latest_price(self, symbol: str, latest_market_data: Dict[str, Dict[str, Any]]) -> Optional[float]:
        """
        从市场数据快照中获取标的最新价格。
        如果配置的价格字段不存在，会尝试使用备用字段。
        """
        market_data = latest_market_data.get(symbol)
        if not market_data:
            logger.warning(f"No market data found for symbol '{symbol}'.")
            return None

        # 首先尝试使用配置的价格字段
        price = market_data.get(self.price_field)
        if isinstance(price, (int, float)) and price > 0:
            return price

        # 如果配置的字段不存在或无效，尝试使用备用字段
        fallback_fields = ["close", "price", "last_price", "open"]
        for field in fallback_fields:
            if field != self.price_field:  # 避免重复检查
                price = market_data.get(field)
                if isinstance(price, (int, float)) and price > 0:
                    logger.info(f"Using fallback price field '{field}' for symbol '{symbol}' (value: {price})")
                    return price

        logger.warning(f"Could not find valid price for symbol '{symbol}' with any price field.")
        return None
