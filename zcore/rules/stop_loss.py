import pandas as pd

from indicators.base import BaseIndicator


class ATRStopLoss(BaseIndicator):
    """ATR 止损策略"""

    def __init__(self, atr_period: int = 14, multiplier: float = 2.0) -> None:
        self.atr_period = atr_period
        self.multiplier = multiplier

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """使用预先计算的 ATR 值来计算止损线。
        期望 data DataFrame 中包含 'high', 'low', 'close', 和 'atr' 列。
        """
        # NOTE:
        # - AutoGen/回测链路可能只提供基础 OHLCV，不一定预先计算 atr。
        # - 为避免在上层"策略生成/评估"阶段出现大量噪声失败，这里做确定性的
        #   本地计算（不触网、无随机），并保留 `atr` 列作为事实证据。
        atr_col = "atr"
        if atr_col not in data.columns:
            # True Range (TR) + rolling mean ATR (simple, deterministic).
            if not {"high", "low", "close"}.issubset(set(getattr(data, "columns", []))):
                raise ValueError("ATRStopLoss requires columns: high, low, close (or precomputed atr).")
            prev_close = data["close"].shift(1)
            tr1 = (data["high"] - data["low"]).abs()
            tr2 = (data["high"] - prev_close).abs()
            tr3 = (data["low"] - prev_close).abs()
            tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
            data[atr_col] = tr.rolling(window=int(self.atr_period), min_periods=1).mean()

        # 计算 ATR 止损
        # 注意：这是一个简单的示例，实际的 ATR 止损通常是状态相关的，
        # 并且会根据价格是上涨还是下跌来调整止损位。
        data["atr_stop_loss_long"] = data["close"] - (data[atr_col] * self.multiplier)
        data["atr_stop_loss_short"] = data["close"] + (data[atr_col] * self.multiplier)

        return data


class TrailingStopLoss(BaseIndicator):
    """跟踪止损策略"""

    def __init__(self, percentage: float = 0.05) -> None:
        if not 0 < percentage < 1:
            raise ValueError("Percentage must be between 0 and 1.")
        self.percentage = percentage

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """计算基于百分比的跟踪止损。
        这是一个简单的无状态版本，仅用于演示。
        实际的跟踪止损策略路径依赖且有状态的。
        """
        # 对于多头头寸，止损位是当前价格下方一定百分比
        data["trailing_stop_long"] = data["close"] * (1 - self.percentage)

        # 对于空头头寸，止损位是当前价格上方一定百分比
        data["trailing_stop_short"] = data["close"] * (1 + self.percentage)

        return data
