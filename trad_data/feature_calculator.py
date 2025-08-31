import pandas as pd
import talib

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class FeatureCalculator:
    """
    负责根据配置计算各种技术指标。
    """

    def __init__(self, data: pd.DataFrame = None):
        """
        初始化 FeatureCalculator。

        :param data: 包含 'open', 'high', 'low', 'close', 'volume' 的 DataFrame。
        """
        self.data = data.copy() if data is not None else None
        if self.data is not None:
            self._validate_data()

    def _validate_data(self):
        """验证数据是否包含必要的列"""
        if self.data is not None:
            required_cols = ["open", "high", "low", "close", "volume"]
            missing_cols = [col for col in required_cols if col not in self.data.columns]
            if missing_cols:
                raise ValueError(f"Data must contain {required_cols} columns. Missing: {missing_cols}")

    def set_data(self, data: pd.DataFrame):
        """
        设置要计算特征的数据。

        :param data: 包含 'open', 'high', 'low', 'close', 'volume' 的 DataFrame。
        """
        self.data = data.copy()
        self._validate_data()

    def calculate_features(self, features: list[str]) -> pd.DataFrame:
        """
        根据功能列表计算并添加指标。

        :param features: 要计算的特征列表, e.g., ['ma', 'macd']。
        :return: 带有计算出的特征的 DataFrame。
        """
        if self.data is None:
            raise ValueError("No data provided. Please set data first using set_data() method.")

        for feature in features:
            method_name = f"_calculate_{feature}"
            if hasattr(self, method_name):
                method = getattr(self, method_name)
                self.data = method()
            else:
                logger.warning(f"未找到特征的计算方法: {feature}")
        return self.data

    def calculate_technical_indicators(self, indicator_configs: list) -> pd.DataFrame:
        """
        根据指定配置计算技术指标

        :param indicator_configs: 指标配置列表
        :return: 带有技术指标的DataFrame
        """
        if self.data is None:
            raise ValueError("No data provided. Please set data first using set_data() method.")

        df_with_indicators = self.data.copy()

        # 按照指标定义中的 'order' 字段对指标进行排序
        sorted_indicators = sorted(indicator_configs, key=lambda item: item.get("order", float("inf")))

        for config in sorted_indicators:
            name = config.get("name").lower()
            params = config.get("params", {})

            method_name = f"_calculate_{name}"
            if hasattr(self, method_name):
                method = getattr(self, method_name)
                df_with_indicators = method(df_with_indicators, **params)
            else:
                logger.warning(f"未找到指标的计算方法: {name}")

        return df_with_indicators

    def _calculate_ma(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算移动平均线 (MA)。"""
        if df is None:
            df = self.data
        period5 = kwargs.get("period5", 5)
        period10 = kwargs.get("period10", 10)
        period20 = kwargs.get("period20", 20)
        period60 = kwargs.get("period60", 60)

        df[f"ma{period5}"] = talib.MA(df["close"], timeperiod=period5)
        df[f"ma{period10}"] = talib.MA(df["close"], timeperiod=period10)
        df[f"ma{period20}"] = talib.MA(df["close"], timeperiod=period20)
        df[f"ma{period60}"] = talib.MA(df["close"], timeperiod=period60)
        return df

    def _calculate_macd(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算移动平均收敛散度 (MACD)。"""
        if df is None:
            df = self.data
        fast_period = kwargs.get("fast_period", 12)
        slow_period = kwargs.get("slow_period", 26)
        signal_period = kwargs.get("signal_period", 9)

        (
            df[f"dif_{fast_period}_{slow_period}"],
            df[f"dea_{fast_period}_{slow_period}_{signal_period}"],
            df[f"macd_{fast_period}_{slow_period}_{signal_period}"],
        ) = talib.MACD(df["close"], fastperiod=fast_period, slowperiod=slow_period, signalperiod=signal_period)
        return df

    def _calculate_rsi(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算相对强弱指数 (RSI)。"""
        if df is None:
            df = self.data
        timeperiod = kwargs.get("timeperiod", 14)

        df[f"rsi{timeperiod}"] = talib.RSI(df["close"], timeperiod=timeperiod)
        return df

    def _calculate_kdj(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算随机指标 (KDJ)。"""
        if df is None:
            df = self.data
        n = kwargs.get("n", 9)
        m1 = kwargs.get("m1", 3)
        m2 = kwargs.get("m2", 3)

        # 计算 RSV
        low_list = df["low"].rolling(window=n, min_periods=1).min()
        high_list = df["high"].rolling(window=n, min_periods=1).max()
        rsv = (df["close"] - low_list) / (high_list - low_list).replace(0, 1e-6) * 100

        # 计算 K, D, J
        df["K"] = rsv.ewm(com=m1 - 1, adjust=False).mean()
        df["D"] = df["K"].ewm(com=m2 - 1, adjust=False).mean()
        df["J"] = 3 * df["K"] - 2 * df["D"]
        return df

    def _calculate_bollinger_bands(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算布林带 (Bollinger Bands)。"""
        if df is None:
            df = self.data
        timeperiod = kwargs.get("timeperiod", 20)
        nbdevup = kwargs.get("nbdevup", 2)
        nbdevdn = kwargs.get("nbdevdn", 2)

        (
            df[f"upperband_{timeperiod}_{nbdevup}"],
            df[f"middleband_{timeperiod}"],
            df[f"lowerband_{timeperiod}_{nbdevdn}"],
        ) = talib.BBANDS(df["close"], timeperiod=timeperiod, nbdevup=nbdevup, nbdevdn=nbdevdn, matype=0)
        return df

    def _calculate_atr(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算平均真实波幅 (ATR)。"""
        if df is None:
            df = self.data
        timeperiod = kwargs.get("period", 14)
        df["ATR"] = talib.ATR(df["high"], df["low"], df["close"], timeperiod=timeperiod)
        return df

    def _calculate_roc(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算变动率指标 (ROC)。"""
        if df is None:
            df = self.data
        timeperiod = kwargs.get("period", 12)
        df["ROC"] = talib.ROC(df["close"], timeperiod=timeperiod)
        return df

    def _calculate_cci(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算顺势指标 (CCI)。"""
        if df is None:
            df = self.data
        timeperiod = kwargs.get("period", 14)
        df["CCI"] = talib.CCI(df["high"], df["low"], df["close"], timeperiod=timeperiod)
        return df

    def _calculate_volume_ma(self, df: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """计算成交量移动平均线。"""
        if df is None:
            df = self.data
        period5 = kwargs.get("period5", 5)
        period10 = kwargs.get("period10", 10)

        df[f"volume_ma{period5}"] = talib.MA(df["volume"], timeperiod=period5)
        df[f"volume_ma{period10}"] = talib.MA(df["volume"], timeperiod=period10)
        return df

    def calculate_minute_env_indicators(
        self, df: pd.DataFrame, market_index_df: pd.DataFrame, frequency: str = "30min"
    ) -> pd.DataFrame:
        """计算分钟级环境指标（通用版本）
        :param df: 股票分钟级数据
        :param market_index_df: 市场指数分钟级数据
        :param frequency: 分钟频率，默认30min
        :return: 包含分钟级环境指标的数据
        """
        # 基础列健壮性检查
        if "trade_time" not in df.columns or "trade_time" not in market_index_df.columns:
            logger.warning("分钟级环境指标：缺少 trade_time 列，已跳过计算")
            return df

        # 规范化trade_time类型
        df = df.copy()
        market_index_df = market_index_df.copy()
        df["trade_time"] = pd.to_datetime(df["trade_time"], errors="coerce")
        market_index_df["trade_time"] = pd.to_datetime(market_index_df["trade_time"], errors="coerce")
        df = df.dropna(subset=["trade_time"])
        market_index_df = market_index_df.dropna(subset=["trade_time"])

        # 计算板块相对强度 RS (Relative Strength)
        if "pct_chg" in df.columns and "pct_chg" in market_index_df.columns:
            # 使用副本并设置索引
            df = df.copy().set_index("trade_time")
            market_index_df = market_index_df.copy().set_index("trade_time")

            # 对齐时间索引
            common_index = df.index.intersection(market_index_df.index)
            df = df.loc[common_index].copy()
            market_index_df = market_index_df.loc[common_index].copy()

            # 计算相对强度（对齐后按index操作避免链式赋值告警）
            df.loc[:, "rs_relative_strength"] = df["pct_chg"] - market_index_df["pct_chg"]

            # 重置索引
            df = df.reset_index()
            market_index_df = market_index_df.reset_index()

        # 计算成交额脉冲 (分位≥95%)
        if "amount" in df.columns:
            # 窗口长度根据频率调整，30min窗口取20，15min取20，5min取10
            window = 20 if frequency in ("30min", "15min") else 10
            df["amount_quantile_95"] = df["amount"].rolling(window=window).quantile(0.95)
            df["amount_pulse"] = (df["amount"] >= df["amount_quantile_95"]).astype(int)

        return df

    def calculate_financial_ratios(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算财务比率"""
        # 盈利能力比率
        if "net_profit" in df.columns and "total_revenue" in df.columns:
            df["net_profit_margin"] = df["net_profit"] / df["total_revenue"]

        if "gross_profit" in df.columns and "total_revenue" in df.columns:
            df["gross_profit_margin"] = df["gross_profit"] / df["total_revenue"]

        # 成长能力比率
        if "revenue_growth" in df.columns:
            df["revenue_growth"] = pd.to_numeric(df["revenue_growth"], errors="coerce")

        if "net_profit_growth" in df.columns:
            df["net_profit_growth"] = pd.to_numeric(df["net_profit_growth"], errors="coerce")

        # 偿债能力比率
        if "total_assets" in df.columns and "total_liabilities" in df.columns:
            df["asset_liability_ratio"] = df["total_liabilities"] / df["total_assets"]

        return df
