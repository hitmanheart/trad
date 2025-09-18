from typing import Any

import pandas as pd

from core.data.structures import MarketData
from core.exceptions import DataValidationError
from core.logging.log_config import get_logger
from strategies.base_trader import BaseTrader
from strategies.fundamental_analyzer import FundamentalAnalyzer

logger = get_logger(__name__)


class MovingAverageTrader(BaseTrader):
    """
    一个基于移动平均线（MA）交叉信号进行决策的交易策略。
    该类整合了 SimpleTrader 和 MAStrategy 的功能，提供了一个统一的实现。
    """

    def __init__(self, config: dict[str, Any]):
        """
        初始化 MovingAverageTrader。

        Args:
            config (Dict[str, Any]): 策略配置字典，包含参数和标的列表。
        """
        super().__init__(config)
        self.parameters = self.config.get("parameters", {})
        self.symbols = self.config.get("symbols", [])

        # 初始化基本面分析器
        self.fundamental_analyzer = FundamentalAnalyzer()

        # 从配置中读取参数，并提供默认值
        self.price_field = self.parameters.get("price_field", "close")
        self.short_window = int(self.parameters.get("short_window", 5))
        self.long_window = int(self.parameters.get("long_window", 20))
        self.buy_target_position = float(self.parameters.get("buy_target_position", 0.8))
        self.sell_target_position = float(self.parameters.get("sell_target_position", 0.0))

        # 基本面分析相关参数
        self.enable_fundamental_filter = self.parameters.get("enable_fundamental_filter", True)
        self.fundamental_weight = self.parameters.get("fundamental_weight", 0.3)  # 基本面权重

        logger.info(
            "Initialized MovingAverageTrader with params: "
            f"price_field={self.price_field}, short_window={self.short_window}, "
            f"long_window={self.long_window}, buy_target={self.buy_target_position}, "
            f"sell_target={self.sell_target_position}"
        )

    def _validate_data(self, data: dict[str, Any]) -> None:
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
                logger.warning(
                    f"Market data for symbol '{symbol}' is missing in the current snapshot."
                )
                continue

            symbol_data = data[symbol]
            if (
                "klines" not in symbol_data
                or not isinstance(symbol_data["klines"], pd.DataFrame)
                or symbol_data["klines"].empty
            ):
                # 为了兼容旧的 SimpleTrader 测试用例，允许直接提供价格
                if "price" in symbol_data:
                    continue
                raise DataValidationError(
                    f"K-line data for symbol '{symbol}' is not a valid DataFrame or is empty."
                )

            if len(symbol_data["klines"]) < self.long_window:
                logger.warning(
                    "Not enough data for symbol '%s' to calculate long window MA. "
                    "Required: %s, Available: %s",
                    symbol,
                    self.long_window,
                    len(symbol_data["klines"]),
                )

    def _core_decision_logic(
        self, data: dict[str, Any], market_data: MarketData, portfolio: Any = None
    ) -> dict[str, Any]:
        """
        基于移动平均线交叉的核心决策逻辑。

        Args:
            data (Dict[str, Any]): 当前市场快照。
            market_data (MarketData): 完整的市场数据对象，用于访问历史数据。
            portfolio (Any): 当前投资组合状态（可选）。

        Returns:
            Dict[str, Any]: 包含所有标的信号的决策字典。
        """
        signals = {}
        current_timestamp = self._get_timestamp_from_snapshot(data)

        # 检查是否所有自己的标的都是简单格式（仅包含价格）
        my_symbol_data = [data[s] for s in self.symbols if s in data]
        if all(isinstance(d, dict) and "price" in d and "klines" not in d for d in my_symbol_data):
            # 如果没有时间戳且是简单格式，则进入简单决策模式
            logger.info(
                "No timestamp and simple format for own symbols, entering simple decision mode."
            )
            return self._simple_decision_mode(data)

        for symbol in self.symbols:
            if symbol not in data:
                continue

            try:
                # 优先使用 'klines' 中的历史数据
                if "klines" in data[symbol] and isinstance(data[symbol]["klines"], pd.DataFrame):
                    history = data[symbol]["klines"]
                    if not current_timestamp:
                        logger.warning(
                            f"Could not determine current timestamp for {symbol}, skipping."
                        )
                        continue

                    if len(history) < self.long_window:
                        logger.info(
                            f"Historical data for {symbol} is insufficient "
                            f"({len(history)} < {self.long_window}), skipping."
                        )
                        continue

                    # 计算移动平均线
                    history["short_ma"] = (
                        history[self.price_field].rolling(window=self.short_window).mean()
                    )
                    history["long_ma"] = (
                        history[self.price_field].rolling(window=self.long_window).mean()
                    )

                    # 需要至少两个数据点来检测交叉
                    if (
                        len(history) < 2
                        or pd.isna(history["short_ma"].iloc[-1])
                        or pd.isna(history["long_ma"].iloc[-1])
                        or pd.isna(history["short_ma"].iloc[-2])
                        or pd.isna(history["long_ma"].iloc[-2])
                    ):
                        logger.info(
                            f"Not enough valid MA data points for {symbol} "
                            f"to detect crossover, skipping."
                        )
                        continue

                    # 获取最新和前一个时刻的均线值
                    last_short_ma = history["short_ma"].iloc[-1]
                    last_long_ma = history["long_ma"].iloc[-1]
                    prev_short_ma = history["short_ma"].iloc[-2]
                    prev_long_ma = history["long_ma"].iloc[-2]

                    # 金叉/死叉逻辑
                    if last_short_ma > last_long_ma and prev_short_ma <= prev_long_ma:
                        # 金叉 - 短期均线从下方穿过长期均线
                        logger.info(f"Golden cross detected for {symbol}.")
                        signal_strength = self._calculate_signal_strength(
                            last_short_ma, last_long_ma, prev_short_ma, prev_long_ma, symbol
                        )
                        adjusted_position = self._apply_risk_management(
                            symbol, self.buy_target_position, signal_strength
                        )
                        signals[symbol] = {
                            "action": "rebalance",
                            "target_position": adjusted_position,
                            "signal_type": "golden_cross",
                            "signal_strength": signal_strength,
                            "confidence": min(0.9, 0.5 + signal_strength * 0.4),
                        }
                    elif last_short_ma < last_long_ma and prev_short_ma >= prev_long_ma:
                        # 死叉 - 短期均线从上方穿过长期均线
                        logger.info(f"Death cross detected for {symbol}.")
                        signal_strength = self._calculate_signal_strength(
                            last_short_ma, last_long_ma, prev_short_ma, prev_long_ma, symbol
                        )
                        adjusted_position = self._apply_risk_management(
                            symbol, self.sell_target_position, signal_strength
                        )
                        signals[symbol] = {
                            "action": "rebalance",
                            "target_position": adjusted_position,
                            "signal_type": "death_cross",
                            "signal_strength": signal_strength,
                            "confidence": min(0.9, 0.5 + signal_strength * 0.4),
                        }

            except Exception as e:
                logger.error(f"Error generating decision for symbol {symbol}: {e}", exc_info=True)
                continue

        return {"action": "rebalance", "signals": signals}

    def _simple_decision_mode(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        简单决策模式：基于当前价格做基本的买卖决策
        用于处理测试数据格式 {'STOCK_SIMPLE': {'price': 9}}
        当没有足够历史数据时，使用简单的价格阈值策略
        """
        signals = {}

        for symbol, symbol_data in data.items():
            if symbol not in self.symbols:
                continue

            if isinstance(symbol_data, dict) and "price" in symbol_data:
                current_price = symbol_data["price"]
                target_position = None

                # 简单的价格阈值策略：价格上涨趋势买入，下跌趋势卖出
                # 这里可以根据实际业务需求调整阈值逻辑
                price_threshold_high = self.parameters.get("price_threshold_high", 100.0)
                price_threshold_low = self.parameters.get("price_threshold_low", 50.0)

                if current_price > price_threshold_high:
                    target_position = self.sell_target_position
                    logger.info(f"Price {current_price} > {price_threshold_high}, selling {symbol}")
                elif current_price < price_threshold_low:
                    target_position = self.buy_target_position
                    logger.info(f"Price {current_price} < {price_threshold_low}, buying {symbol}")
                else:
                    # 价格在中间区间，保持当前仓位或小幅调整
                    target_position = self.parameters.get("neutral_position", 0.5)
                    logger.info(f"Price {current_price} in neutral zone, holding {symbol}")

                if target_position is not None:
                    signals[symbol] = {"action": "rebalance", "target_position": target_position}
                    logger.info(
                        f"Simple decision for {symbol}: target_position {target_position} "
                        f"at price {current_price}"
                    )

        return {"action": "rebalance", "signals": signals}

    def _get_timestamp_from_snapshot(self, data: dict[str, Any]) -> Any:
        """从市场快照中提取一个有效的时间戳。"""
        for symbol_data in data.values():
            if isinstance(symbol_data, dict) and "timestamp" in symbol_data:
                return symbol_data["timestamp"]
        return None

    def _calculate_signal_strength(
        self,
        short_ma: float,
        long_ma: float,
        prev_short_ma: float,
        prev_long_ma: float,
        symbol: str = None,
    ) -> float:
        """
        计算信号强度，用于风险管理和仓位调整
        集成基本面分析结果调整信号强度

        Args:
            short_ma: 当前短期均线值
            long_ma: 当前长期均线值
            prev_short_ma: 前一期短期均线值
            prev_long_ma: 前一期长期均线值
            symbol: 股票代码，用于基本面分析

        Returns:
            float: 信号强度，范围0-1
        """
        # 计算技术面信号强度
        technical_strength = self._calculate_technical_strength(
            short_ma, long_ma, prev_short_ma, prev_long_ma
        )

        # 如果未启用基本面过滤或无股票代码，直接返回技术面强度
        if not self.enable_fundamental_filter or not symbol:
            return technical_strength

        # 获取基本面分析结果
        try:
            fundamental_score = self._get_fundamental_score(symbol)
            # 综合技术面和基本面信号强度
            combined_strength = (
                technical_strength * (1 - self.fundamental_weight)
                + fundamental_score * self.fundamental_weight
            )

            logger.debug(
                f"Signal strength for {symbol}: technical={technical_strength:.3f}, "
                f"fundamental={fundamental_score:.3f}, combined={combined_strength:.3f}"
            )

            return combined_strength

        except Exception as e:
            logger.warning(f"Failed to get fundamental analysis for {symbol}: {e}")
            return technical_strength

    def _calculate_technical_strength(
        self, short_ma: float, long_ma: float, prev_short_ma: float, prev_long_ma: float
    ) -> float:
        """
        计算纯技术面信号强度
        """
        # 计算均线差值和变化率
        current_diff = abs(short_ma - long_ma)
        prev_diff = abs(prev_short_ma - prev_long_ma)

        # 避免除零错误
        if prev_diff == 0:
            return 0.5

        # 差值变化率作为信号强度的基础
        diff_change_rate = current_diff / prev_diff

        # 归一化到0-1范围
        signal_strength = min(max(diff_change_rate - 1, 0), 1)

        return signal_strength

    def _get_fundamental_score(self, symbol: str) -> float:
        """
        获取股票的基本面评分

        Args:
            symbol: 股票代码

        Returns:
            float: 基本面评分，范围0-1
        """
        try:
            # 获取估值分析结果
            valuation_result = self.fundamental_analyzer.analyze_valuation(symbol)

            if not valuation_result or "valuation_score" not in valuation_result:
                logger.debug(f"No valuation data available for {symbol}")
                return 0.5  # 中性评分

            # 将估值评分转换为0-1范围
            valuation_score = valuation_result["valuation_score"]

            # 估值评分通常在0-100范围，转换为0-1
            normalized_score = min(max(valuation_score / 100.0, 0.0), 1.0)

            # 对于买入信号，低估值（高分）更好；对于卖出信号，高估值（低分）更好
            # 这里返回原始评分，具体应用在调用处处理
            return normalized_score

        except Exception as e:
            logger.warning(f"Error getting fundamental score for {symbol}: {e}")
            return 0.5  # 出错时返回中性评分

    def _apply_risk_management(
        self, symbol: str, base_target_position: float, signal_strength: float
    ) -> float:
        """
        应用风险管理规则调整目标仓位

        Args:
            symbol: 标的代码
            base_target_position: 基础目标仓位
            signal_strength: 信号强度

        Returns:
            float: 调整后的目标仓位
        """
        # 获取风险管理参数
        max_position_per_symbol = self.parameters.get("max_position_per_symbol", 1.0)
        min_signal_strength = self.parameters.get("min_signal_strength", 0.1)

        # 信号强度过低时，减少仓位
        if signal_strength < min_signal_strength:
            logger.info(
                f"Signal strength {signal_strength} below threshold "
                f"{min_signal_strength} for {symbol}"
            )
            return 0.0

        # 根据信号强度调整仓位
        adjusted_position = base_target_position * signal_strength

        # 应用单标的最大仓位限制
        adjusted_position = min(adjusted_position, max_position_per_symbol)

        logger.info(
            f"Risk-adjusted position for {symbol}: {base_target_position} -> {adjusted_position} "
            f"(strength: {signal_strength})"
        )

        return adjusted_position

    def generate_trading_signals(
        self, data: dict[str, Any], market_data: Any = None, portfolio: Any = None
    ) -> dict[str, Any]:
        """
        生成交易信号的主要接口，兼容现有系统调用

        Args:
            data: 市场数据快照
            market_data: 完整市场数据对象
            portfolio: 投资组合状态

        Returns:
            Dict[str, Any]: 交易信号字典
        """
        return self._core_decision_logic(data, market_data, portfolio)
