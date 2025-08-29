import pandas as pd
import talib

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class FeatureCalculator:
    """
    负责根据配置计算各种技术指标。
    """

    def __init__(self, data: pd.DataFrame):
        """
        初始化 FeatureCalculator。

        :param data: 包含 'open', 'high', 'low', 'close', 'volume' 的 DataFrame。
        """
        if not all(col in data.columns for col in ["open", "high", "low", "close", "volume"]):
            raise ValueError("Data must contain 'open', 'high', 'low', 'close', 'volume' columns.")
        self.data = data.copy()

    def calculate_features(self, features: list[str]) -> pd.DataFrame:
        """
        根据功能列表计算并添加指标。

        :param features: 要计算的特征列表, e.g., ['ma', 'macd']。
        :return: 带有计算出的特征的 DataFrame。
        """
        for feature in features:
            method_name = f"_calculate_{feature}"
            if hasattr(self, method_name):
                method = getattr(self, method_name)
                self.data = method()
            else:
                logger.warning(f"未找到特征的计算方法: {feature}")
        return self.data

    def _calculate_ma(self) -> pd.DataFrame:
        """计算移动平均线 (MA)。"""
        self.data["ma5"] = talib.MA(self.data["close"], timeperiod=5)
        self.data["ma10"] = talib.MA(self.data["close"], timeperiod=10)
        self.data["ma20"] = talib.MA(self.data["close"], timeperiod=20)
        self.data["ma60"] = talib.MA(self.data["close"], timeperiod=60)
        return self.data

    def _calculate_macd(self) -> pd.DataFrame:
        """计算移动平均收敛散度 (MACD)。"""
        self.data["macd"], self.data["macdsignal"], self.data["macdhist"] = talib.MACD(
            self.data["close"], fastperiod=12, slowperiod=26, signalperiod=9
        )
        return self.data

    def _calculate_rsi(self) -> pd.DataFrame:
        """计算相对强弱指数 (RSI)。"""
        self.data["rsi14"] = talib.RSI(self.data["close"], timeperiod=14)
        return self.data

    def _calculate_kdj(self) -> pd.DataFrame:
        """计算随机指标 (KDJ)。"""
        self.data["slowk"], self.data["slowd"] = talib.STOCH(
            self.data["high"],
            self.data["low"],
            self.data["close"],
            fastk_period=9,
            slowk_period=3,
            slowk_matype=0,
            slowd_period=3,
            slowd_matype=0,
        )
        # J = 3*K - 2*D
        self.data["fastj"] = 3 * self.data["slowk"] - 2 * self.data["slowd"]
        return self.data

    def _calculate_bollinger_bands(self) -> pd.DataFrame:
        """计算布林带 (Bollinger Bands)。"""
        self.data["upperband"], self.data["middleband"], self.data["lowerband"] = talib.BBANDS(
            self.data["close"], timeperiod=20, nbdevup=2, nbdevdn=2, matype=0
        )
        return self.data

    def _calculate_volume_ma(self) -> pd.DataFrame:
        """计算成交量移动平均线。"""
        self.data["volume_ma5"] = talib.MA(self.data["volume"], timeperiod=5)
        self.data["volume_ma10"] = talib.MA(self.data["volume"], timeperiod=10)
        return self.data
