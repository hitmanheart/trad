from strategies.base_trader import BaseTrader, TraderStatus
from core.exceptions import DataValidationError
import pandas as pd
from utils.logger import get_logger

logger = get_logger(__name__)

class MAStrategy(BaseTrader):
    def __init__(self, config: dict, data_cache=None):
        super().__init__(config=config)
        self.data_cache = data_cache
        self.parameters = self.config.get('parameters', {})
        self.symbols = self.config.get('symbols', [])
        self.short_window = self.parameters.get('short_window', 5)
        self.long_window = self.parameters.get('long_window', 20)

    def _validate_data(self, data: dict) -> None:
        """
        Validates the presence of necessary data for the strategy.
        `data` is the market_data snapshot for the current tick.
        """
        super()._validate_data(data)

        for symbol in self.symbols:
            # In event-driven backtesting, `data` is a dictionary where keys are symbols.
            if symbol not in data or 'klines' not in data[symbol]:
                raise DataValidationError(f"Market data for symbol '{symbol}' is missing 'klines'.")
            
            df = data[symbol]['klines']
            if not isinstance(df, pd.DataFrame) or df.empty:
                raise DataValidationError(f"K-line data for symbol '{symbol}' is not a valid DataFrame or is empty.")

            if len(df) < self.long_window:
                # This should be a warning, not an exception, as the strategy might just hold.
                logger.warning(f"Not enough data for symbol '{symbol}' to calculate long window moving average. Required: {self.long_window}, Available: {len(df)}")

    def _core_decision_logic(self, data: dict, market_data=None, portfolio=None) -> dict:
        """
        Implements the core logic of the moving average crossover strategy.
        Returns a dictionary of trading signals.
        """
        signals = {}
        for symbol in self.symbols:
            try:
                # We need historical data to calculate MAs.
                # In the event-driven model, `data` is the snapshot for the current event time.
                # It should contain the k-lines up to this point.
                df_full = data[symbol]['klines']

                if len(df_full) < self.long_window:
                    signals[symbol] = {'action': 'hold'}
                    continue

                df = df_full.copy()
                
                # Calculate moving averages
                df['short_ma'] = df['close'].rolling(window=self.short_window, min_periods=1).mean()
                df['long_ma'] = df['close'].rolling(window=self.long_window, min_periods=1).mean()
                
                if len(df) < 2:
                    signals[symbol] = {'action': 'hold'}
                    continue

                # Get the latest MAs
                latest_short_ma = df['short_ma'].iloc[-1]
                latest_long_ma = df['long_ma'].iloc[-1]
                
                # Look at the previous period to detect crossover
                prev_short_ma = df['short_ma'].iloc[-2]
                prev_long_ma = df['long_ma'].iloc[-2]

                # Golden cross: short MA crosses above long MA -> Buy signal
                if latest_short_ma > latest_long_ma and prev_short_ma <= prev_long_ma:
                    signals[symbol] = {'action': 'buy', 'confidence': 1.0}
                    logger.info(f"Golden Cross detected for {symbol}. Signal: BUY.")

                # Death cross: short MA crosses below long MA -> Sell signal
                elif latest_short_ma < latest_long_ma and prev_short_ma >= prev_long_ma:
                    signals[symbol] = {'action': 'sell', 'confidence': 1.0}
                    logger.info(f"Death Cross detected for {symbol}. Signal: SELL.")
                
                # No crossover, maintain current position
                else:
                    signals[symbol] = {'action': 'hold'}
                    logger.debug(f"No crossover for {symbol}. Signal: HOLD.")

            except Exception as e:
                logger.error(f"Error in decision logic for symbol {symbol}: {e}", exc_info=True)
                signals[symbol] = {'action': 'hold'}
        
        # The BaseTrader's make_decision seems to return a single decision dict.
        # Let's return the dict of signals per symbol. The evaluator should handle it.
        return signals