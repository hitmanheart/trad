import logging
from typing import Any, Dict, List
import pandas as pd

from core.exceptions import DataValidationError, DecisionLogicError
from strategies.base_trader import BaseTrader
from core.data.structures import MarketData


class SimpleTrader(BaseTrader):
    """
    一个简单的交易员实现，基于移动平均线交叉信号进行决策。
    """

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.config = config if config else {}
        self.logger = logging.getLogger(self.__class__.__name__)
        
        params = self.config.get("parameters", {})
        self.price_field = params.get("price_field", "close")
        self.short_window = int(params.get("short_window", 5))
        self.long_window = int(params.get("long_window", 20))

        self.logger.info(
            f"[SimpleTrader] Initialized with params: price_field={self.price_field}, "
            f"short_window={self.short_window}, long_window={self.long_window}"
        )

    def _validate_data(self, data: Any) -> None:
        """
        验证输入数据是否为字典。
        """
        super()._validate_data(data)
        if not isinstance(data, dict):
            raise DataValidationError("输入数据必须是字典格式。")

    def _core_decision_logic(self, data: Dict[str, Any], market_data: MarketData, portfolio: Any = None) -> Dict[str, Any]:
        """
        基于移动平均线交叉的核心决策逻辑。

        Args:
            data (Dict[str, Any]): 当前市场快照。
            market_data (MarketData): 完整的市场数据对象，用于访问历史。
            portfolio (Any): 当前投资组合状态。

        Returns:
            Dict[str, Any]: 包含所有标的信号的决策字典。
        """
        signals = {}
        # 获取当前时间戳，假设所有快照数据共享同一时间戳
        # 我们需要从 `data` 中找到一个有效的时间戳
        current_timestamp = None
        for symbol_data in data.values():
            if 'timestamp' in symbol_data:
                current_timestamp = symbol_data['timestamp']
                break
        
        if current_timestamp is None:
            # 如果快照中没有时间戳，我们无法获取历史数据
            self.logger.warning("无法从市场快照中确定当前时间戳，跳过决策。")
            return {"action": "hold", "signals": {}}

        symbols_to_trade = self.config.get("symbols", [])
        
        for symbol in symbols_to_trade:
            if symbol not in data:
                continue

            try:
                # 使用 get_history_for_symbol 获取历史数据
                history = market_data.get_history_for_symbol(symbol, current_timestamp, self.long_window + 5)
                
                if history.empty or len(history) < self.long_window:
                    self.logger.info(f"标的 {symbol} 的历史数据不足 ({len(history)} < {self.long_window})，跳过。")
                    continue

                # 计算移动平均线
                history['short_ma'] = history[self.price_field].rolling(window=self.short_window).mean()
                history['long_ma'] = history[self.price_field].rolling(window=self.long_window).mean()

                if history.empty or pd.isna(history['short_ma'].iloc[-1]) or pd.isna(history['long_ma'].iloc[-1]):
                    continue

                # 金叉/死叉逻辑
                last_short_ma = history['short_ma'].iloc[-1]
                last_long_ma = history['long_ma'].iloc[-1]
                prev_short_ma = history['short_ma'].iloc[-2]
                prev_long_ma = history['long_ma'].iloc[-2]

                target_position = None
                if last_short_ma > last_long_ma and prev_short_ma <= prev_long_ma:
                    # 金叉 - 买入
                    self.logger.info(f"金叉信号 for {symbol} at {current_timestamp}")
                    target_position = 0.8  # 分配80%仓位
                elif last_short_ma < last_long_ma and prev_short_ma >= prev_long_ma:
                    # 死叉 - 卖出
                    self.logger.info(f"死叉信号 for {symbol} at {current_timestamp}")
                    target_position = 0.0  # 清仓

                if target_position is not None:
                    signals[symbol] = {"action": "rebalance", "target_position": target_position}

            except Exception as e:
                self.logger.error(f"为标的 {symbol} 生成决策时出错: {e}", exc_info=True)
                continue
        
        return {"action": "rebalance", "signals": signals}

    def _update_state(self, trade_decision: Dict[str, Any]) -> None:
        """
        更新交易员的内部状态。
        """
        super()._update_state(trade_decision)
        self.logger.debug(f"SimpleTrader 状态已根据决策更新: {trade_decision}")

    def _log_metrics(self, trade_decision: Dict[str, Any]) -> None:
        """
        记录特定于此交易员的指标。
        """
        super()._log_metrics(trade_decision)
        if trade_decision and trade_decision.get("signals"):
            self.logger.info(f"SimpleTrader generated signals: {trade_decision['signals']}")
