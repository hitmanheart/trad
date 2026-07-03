from __future__ import annotations

import importlib
from typing import Protocol, cast

import numpy as np
import numpy.typing as npt
import pandas as pd

try:
    _talib_module: object | None = importlib.import_module("talib")
except ImportError:  # 运行环境缺失时降级到 pandas 实现
    _talib_module = None


class _TalibLike(Protocol):
    def MACD(
        self,
        real: npt.NDArray[np.float64],
        *,
        fastperiod: int,
        slowperiod: int,
        signalperiod: int,
    ) -> tuple[
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
    ]: ...

    def RSI(self, real: npt.NDArray[np.float64], *, timeperiod: int) -> npt.NDArray[np.float64]: ...


ta = cast(_TalibLike | None, _talib_module)

from zinfra.logging.log_config import get_logger


class FeatureCalculator:
    """负责根据配置计算各种技术指标。

    对外契约（保持不变）：
    - __init__(data: pd.DataFrame | None = None)
    - set_data(data: pd.DataFrame) -> None
    - calculate(df: pd.DataFrame | None = None, indicators: dict | None = None) -> pd.DataFrame
        indicators: {name: {param: value}}
    - calculate_features(features: list[str]) -> pd.DataFrame  # 使用默认参数
    """

    def __init__(self, data: pd.DataFrame | None = None):
        self.data = data
        self.logger = get_logger(__name__)

    # -------------------- 对外API --------------------
    def set_data(self, data: pd.DataFrame) -> None:
        """设置指标计算的数据，并做必要字段校验。"""
        self.data = data.copy()
        self._validate_data(self.data)

    def calculate(
        self,
        df: pd.DataFrame | None = None,
        indicators: dict | None = None,
    ) -> pd.DataFrame:
        """根据传入的指标配置批量计算指标，并返回新增列后的 DataFrame。
        - df 为空时使用 self.data；
        - 未找到方法名时仅记录告警，不抛出异常（向后兼容）。
        """
        base = df if df is not None else self.data
        if base is None or base.empty:
            raise ValueError("输入数据为空")
        self._validate_data(base)

        indicators = indicators or {}
        out = base.copy()

        for name, params in indicators.items():
            params = params or {}
            method_name = f"_calculate_{name}"
            if hasattr(self, method_name):
                try:
                    out = getattr(self, method_name)(out, **params)
                except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    # 不中断执行，记录并继续其它指标
                    self.logger.warning("计算指标失败 %s: %s", name, e)
            else:
                self.logger.warning("未找到指标的计算方法: %s", name)
        return out

    def calculate_features(self, features: list[str]) -> pd.DataFrame:
        """使用默认参数计算给定特征列表（依赖已设置的 self.data）。"""
        if self.data is None or self.data.empty:
            raise ValueError("No data provided. Please set data first using set_data() method.")

        df = self.data.copy()
        self._validate_data(df)

        for feature in features:
            method_name = f"_calculate_{feature}"
            if hasattr(self, method_name):
                try:
                    df = getattr(self, method_name)(df)
                except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.warning("计算特征失败 %s: %s", feature, e)
            else:
                self.logger.warning("未找到特征的计算方法: %s", feature)

        self.data = df
        return df

    # -------------------- 基础校验 --------------------
    def _validate_data(self, df: pd.DataFrame) -> None:
        """验证数据是否包含必要的列。"""
        required_cols = ["open", "high", "low", "close", "volume"]
        missing_cols = [c for c in required_cols if c not in df.columns]
        if missing_cols:
            raise ValueError(f"Data must contain {required_cols} columns. Missing: {missing_cols}")

    # -------------------- 各指标实现（尽量使用向量化，避免多余拷贝） --------------------
    def _calculate_ma(self, df: pd.DataFrame, window: int = 20) -> pd.DataFrame:
        """简单移动平均线 MA。"""
        if window <= 0:
            raise ValueError("window 必须为正整数")
        df[f"ma_{window}"] = df["close"].rolling(window=window, min_periods=1).mean()
        return df

    def _calculate_macd(
        self,
        df: pd.DataFrame,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> pd.DataFrame:
        """MACD 指标，优先使用 TA-Lib，降级到 pandas 实现。"""
        close = df["close"].astype(float)
        if ta is not None:
            close_values = cast(npt.NDArray[np.float64], close.to_numpy(dtype=np.float64))
            macd, macd_signal, macd_hist = ta.MACD(
                close_values,
                fastperiod=fast,
                slowperiod=slow,
                signalperiod=signal,
            )
            df["macd"] = macd
            df["macd_signal"] = macd_signal
            df["macd_hist"] = macd_hist
        else:
            ema_fast = close.ewm(span=fast, adjust=False).mean()
            ema_slow = close.ewm(span=slow, adjust=False).mean()
            macd_line = ema_fast - ema_slow
            signal_line = macd_line.ewm(span=signal, adjust=False).mean()
            df["macd"] = macd_line
            df["macd_signal"] = signal_line
            df["macd_hist"] = macd_line - signal_line
        return df

    def _calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
        """RSI 指标，优先使用 TA-Lib，降级到 pandas 实现。"""
        close = df["close"].astype(float)
        if ta is not None:
            close_values = cast(npt.NDArray[np.float64], close.to_numpy(dtype=np.float64))
            df["rsi"] = ta.RSI(close_values, timeperiod=period)
            return df

        delta = close.diff()
        gain = delta.clip(lower=0).rolling(window=period, min_periods=period).mean()
        loss = (-delta.clip(upper=0)).rolling(window=period, min_periods=period).mean()
        rs = gain / loss.replace(0, pd.NA)
        df["rsi"] = 100 - (100 / (1 + rs))
        return df

    def _calculate_kdj(self, df: pd.DataFrame, n: int = 9) -> pd.DataFrame:
        """KDJ 指标。"""
        low_n = df["low"].rolling(window=n, min_periods=1).min()
        high_n = df["high"].rolling(window=n, min_periods=1).max()
        denom = (high_n - low_n).replace(0, pd.NA)
        rsv = (df["close"] - low_n) / denom * 100
        k = rsv.ewm(com=2, adjust=False).mean()
        d = k.ewm(com=2, adjust=False).mean()
        j = 3 * k - 2 * d
        df["kdj_k"], df["kdj_d"], df["kdj_j"] = k, d, j
        return df

    def _calculate_bollinger_bands(
        self,
        df: pd.DataFrame,
        window: int = 20,
        std_factor: float = 2.0,
    ) -> pd.DataFrame:
        """布林带。"""
        ma = df["close"].rolling(window=window, min_periods=1).mean()
        std = df["close"].rolling(window=window, min_periods=1).std()
        df["bb_upper"] = ma + std_factor * std
        df["bb_lower"] = ma - std_factor * std
        return df

    def _calculate_atr(self, df: pd.DataFrame, window: int = 14) -> pd.DataFrame:
        """平均真实波幅 ATR。"""
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        close = df["close"].astype(float)
        prev_close = close.shift(1)

        tr = pd.concat(
            [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
            axis=1,
        ).max(axis=1)

        df["atr"] = tr.rolling(window=window, min_periods=1).mean()
        return df

    def _calculate_roc(self, df: pd.DataFrame, period: int = 12) -> pd.DataFrame:
        """变动率 ROC。"""
        df["roc"] = df["close"].pct_change(periods=period)
        return df

    def _calculate_cci(self, df: pd.DataFrame, n: int = 20) -> pd.DataFrame:
        """CCI 指标。"""
        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        ma = tp.rolling(window=n, min_periods=1).mean()
        md = (tp - ma).abs().rolling(window=n, min_periods=1).mean()
        denom = (0.015 * md).replace(0, pd.NA)
        df["cci"] = (tp - ma) / denom
        return df

    def _calculate_volume_ma(self, df: pd.DataFrame, window: int = 20) -> pd.DataFrame:
        """成交量均线。"""
        df[f"vol_ma_{window}"] = df["volume"].rolling(window=window, min_periods=1).mean()
        return df
