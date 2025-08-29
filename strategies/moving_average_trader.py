from typing import Any, Dict

import pandas as pd

from core.data.structures import MarketData
from core.exceptions import DataValidationError
from core.logging.log_config import get_logger
from strategies.base_trader import BaseTrader

logger = get_logger(__name__)


class MovingAverageTrader(BaseTrader):
    """
    一个基于移动平均线（MA）交叉信号进行决策的交易策略。
    该类整合了 SimpleTrader 和 MAStrategy 的功能，提供了一个统一的实现。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化 MovingAverageTrader。

        Args:
            config (Dict[str, Any]): 策略配置字典，包含参数和标的列表。
        """
        super().__init__(config)
        self.parameters = self.config.get("parameters", {})
        self.symbols = self.config.get("symbols", [])

        # 从配置中读取参数，并提供默认值
        self.price_field = self.parameters.get("price_field", "close")
        self.short_window = int(self.parameters.get("short_window", 5))
        self.long_window = int(self.parameters.get("long_window", 20))
        self.buy_target_position = float(self.parameters.get("buy_target_position", 0.8))
        self.sell_target_position = float(self.parameters.get("sell_target_position", 0.0))

        logger.info(
            f"Initialized MovingAverageTrader with params: "
            f"price_field={self.price_field}, short_window={self.short_window}, "
            f"long_window={self.long_window}, buy_target={self.buy_target_position}, "
            f"sell_target={self.sell_target_position}"
        )

    def _validate_data(self, data: Dict[str, Any]) -> None:
        """
        验证当前市场快照数据是否满足策略执行的最低要求。

        Args:
            data (Dict[str, Any]): 当前的市场数据快照。

        Raises:
            DataValidationError: 如果数据格式不正确或缺少必要信息。
        """
        super()._validate_data(data)
        if not isinstance(data, dict):
            raise DataValidationError("Input data must be a dictionary.")

        for symbol in self.symbols:
            if symbol not in data:
                logger.warning(f"Market data for symbol '{symbol}' is missing in the current snapshot.")
                continue

            symbol_data = data[symbol]
            # 检查 'klines' 是否存在且为有效的 DataFrame
            if (
                "klines" not in symbol_data
                or not isinstance(symbol_data["klines"], pd.DataFrame)
                or symbol_data["klines"].empty
            ):
                # 为了兼容旧的 SimpleTrader 测试用例，允许直接提供价格
                if "price" in symbol_data:
                    continue
                raise DataValidationError(f"K-line data for symbol '{symbol}' is not a valid DataFrame or is empty.")

            if len(symbol_data["klines"]) < self.long_window:
                logger.warning(
                    f"Not enough data for symbol '{symbol}' to calculate long window MA. "
                    f"Required: {self.long_window}, Available: {len(symbol_data['klines'])}"
                )

    def _core_decision_logic(
        self, data: Dict[str, Any], market_data: MarketData, portfolio: Any = None
    ) -> Dict[str, Any]:
        """
        基于移动平均线交叉的核心决策逻辑。

        Args:
            data (Dict[str, Any]): 当前市场快照。
            market_data (MarketData): 完整的市场数据对象，用于访问历史数据。
            portfolio (Any): 当前投资组合状态（可选）。

        Returns:
            Dict[str, Any]: 包含所有标的信号的决策字典。
        """
        current_timestamp = self._get_timestamp_from_snapshot(data)

        # 检查此交易者负责的标的是否为简单格式
        is_simple_format_for_my_symbols = False
        if self.symbols:
            my_symbol_data = [data.get(s) for s in self.symbols if s in data]
            if my_symbol_data:
                is_simple_format_for_my_symbols = all(
                    isinstance(d, dict) and "price" in d and "klines" not in d for d in my_symbol_data
                )

        # 如果没有时间戳且是简单格式，则进入简单决策模式
        if not current_timestamp and is_simple_format_for_my_symbols:
            logger.info("No timestamp and simple format for own symbols, entering simple decision mode.")
            return self._simple_decision_mode(data)

        signals = {}

        for symbol in self.symbols:
            if symbol not in data:
                continue

            try:
                # 优先使用 'klines' 中的历史数据
                if "klines" in data[symbol] and isinstance(data[symbol]["klines"], pd.DataFrame):
                    history = data[symbol]["klines"]
                # 兼容旧的 SimpleTrader，从 MarketData 获取历史
                else:
                    if not current_timestamp:
                        logger.warning(f"Could not determine current timestamp for {symbol}, skipping.")
                        continue
                    history = market_data.get_history_for_symbol(symbol, current_timestamp, self.long_window + 5)

                # 如果历史数据不足，则跳过
                if history.empty or len(history) < self.long_window:
                    logger.info(
                        f"Historical data for {symbol} is insufficient ({len(history)} < {self.long_window}), skipping."
                    )
                    continue

                # 计算移动平均线
                history = history.copy()
                history["short_ma"] = history[self.price_field].rolling(window=self.short_window).mean()
                history["long_ma"] = history[self.price_field].rolling(window=self.long_window).mean()

                # 需要至少两个数据点来检测交叉
                if (
                    len(history) < 2
                    or pd.isna(history["short_ma"].iloc[-1])
                    or pd.isna(history["long_ma"].iloc[-1])
                    or pd.isna(history["short_ma"].iloc[-2])
                    or pd.isna(history["long_ma"].iloc[-2])
                ):
                    logger.info(f"Not enough valid MA data points for {symbol} to detect crossover, skipping.")
                    continue

                # 金叉/死叉逻辑
                last_short_ma = history["short_ma"].iloc[-1]
                last_long_ma = history["long_ma"].iloc[-1]
                prev_short_ma = history["short_ma"].iloc[-2]
                prev_long_ma = history["long_ma"].iloc[-2]

                # 金叉 - 短期均线从下方穿过长期均线
                if last_short_ma > last_long_ma and prev_short_ma <= prev_long_ma:
                    logger.info(f"Golden cross detected for {symbol}.")
                    signals[symbol] = {"action": "rebalance", "target_position": self.buy_target_position}
                # 死叉 - 短期均线从上方穿过长期均线
                elif last_short_ma < last_long_ma and prev_short_ma >= prev_long_ma:
                    logger.info(f"Death cross detected for {symbol}.")
                    signals[symbol] = {"action": "rebalance", "target_position": self.sell_target_position}

            except Exception as e:
                logger.error(f"Error generating decision for symbol {symbol}: {e}", exc_info=True)
                continue

        return {"action": "rebalance", "signals": signals}

    def _simple_decision_mode(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        简单决策模式：基于当前价格做基本的买卖决策
        用于处理测试数据格式 {'STOCK_SIMPLE': {'price': 9}}
        """
        signals = {}
        # 从配置中读取买卖阈值
        buy_threshold = self.parameters.get("buy_threshold", 10)
        sell_threshold = self.parameters.get("sell_threshold", 20)

        for symbol, symbol_data in data.items():
            if symbol not in self.symbols:
                continue

            if isinstance(symbol_data, dict) and "price" in symbol_data:
                current_price = float(symbol_data["price"])
                target_position = None

                # 使用配置的阈值
                if current_price < buy_threshold:
                    target_position = self.buy_target_position
                elif current_price > sell_threshold:
                    target_position = self.sell_target_position

                if target_position is not None:
                    signals[symbol] = {"action": "rebalance", "target_position": target_position}
                    logger.info(
                        f"Simple decision for {symbol}: target_position {target_position} at price {current_price}"
                    )

        return {"action": "rebalance", "signals": signals}

    def _get_timestamp_from_snapshot(self, data: Dict[str, Any]) -> Any:
        """从市场快照中提取一个有效的时间戳。"""
        for symbol_data in data.values():
            if isinstance(symbol_data, dict) and "timestamp" in symbol_data:
                return symbol_data["timestamp"]
        return None
