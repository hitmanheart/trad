from typing import Dict, Any
import pandas as pd
from strategies.base_trader import BaseTrader
from core.data.structures import MarketData
from utils.log_config import get_logger

logger = get_logger(__name__)

class SimpleTrader(BaseTrader):
    """
    一个简单的移动平均线交叉策略。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化 SimpleTrader 策略。

        Args:
            config (Dict[str, Any]): 策略配置，应包含 'params' 字段，
                                     其中含有 'short_window' 和 'long_window'。
        """
        super().__init__(config)
        self.short_window = self.params.get('short_window', 10)
        self.long_window = self.params.get('long_window', 30)
        logger.info(f"SimpleTrader initialized with short_window={self.short_window}, long_window={self.long_window}")

    def _core_decision_logic(self, market_data: MarketData, timestamp: pd.Timestamp) -> Dict[str, float]:
        """
        根据市场数据生成核心交易决策。

        Args:
            market_data (MarketData): 包含所有相关资产历史和当前市场数据的对象。
            timestamp (pd.Timestamp): 当前决策的时间戳。

        Returns:
            Dict[str, float]: 一个字典，键是资产ID，值是目标仓位比例 (0.0 到 1.0)。
        """
        decisions = {}
        for symbol in self.symbols:
            logger.debug(f"Processing symbol: {symbol} for timestamp: {timestamp}")
            
            # 获取该symbol的历史数据, 需要 long_window + 1 的数据来计算移动平均
            history = market_data.get_history_for_symbol(symbol, self.long_window + 1, timestamp)
            
            if history is None or len(history) < self.long_window:
                logger.warning(f"Not enough historical data for {symbol} to compute moving averages. Required: {self.long_window}, Available: {len(history) if history is not None else 0}")
                decisions[symbol] = self.get_current_position(symbol) # 数据不足时维持现有仓位
                continue

            # 计算移动平均线
            try:
                # 使用 .iloc[-1] 获取最新的均线值
                short_mavg = history['close'].rolling(window=self.short_window).mean().iloc[-1]
                long_mavg = history['close'].rolling(window=self.long_window).mean().iloc[-1]
                logger.info(f"[{symbol}] at {timestamp}: Short MAVG={short_mavg:.2f}, Long MAVG={long_mavg:.2f}")

                # 生成交易信号
                # 当短期均线上穿长期均线时，产生买入信号
                if short_mavg > long_mavg:
                    target_position = 1.0
                    logger.info(f"[{symbol}] BUY signal generated: short_mavg > long_mavg")
                # 当短期均线下穿长期均线时，产生卖出信号（清仓）
                elif short_mavg < long_mavg:
                    target_position = 0.0
                    logger.info(f"[{symbol}] SELL signal generated: short_mavg < long_mavg")
                # 如果均线相等或未形成交叉，则维持现有仓位
                else:
                    target_position = self.get_current_position(symbol)
                    logger.debug(f"[{symbol}] HOLD signal: MAVGs are equal or crossing.")

                decisions[symbol] = target_position
            except Exception as e:
                logger.error(f"Error calculating moving averages for {symbol}: {e}", exc_info=True)
                decisions[symbol] = self.get_current_position(symbol) # 异常时维持现有仓位

        logger.debug(f"Final decisions at {timestamp}: {decisions}")
        return decisions