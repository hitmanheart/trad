"""
训练工具适配器

为training_utils.py中的技术指标功能提供适配器，
实现与indicators系统的无缝集成，保持向后兼容性。
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

from .bb import BB
from .roc import ROC
from .rsi import RSI
from .sma import SMA

logger = logging.getLogger(__name__)


class IndicatorType(Enum):
    """技术指标类型"""

    TREND = "trend"
    MOMENTUM = "momentum"
    VOLATILITY = "volatility"
    VOLUME = "volume"


@dataclass
class IndicatorConfig:
    """指标配置"""

    name: str
    indicator_type: IndicatorType
    parameters: dict[str, Any]
    required_columns: list[str]


class TechnicalIndicators:
    """技术指标计算工具类 - 适配器模式"""
    
    @staticmethod
    def calculate_rsi(prices: pd.Series, period: int = 14) -> pd.Series:
        """计算RSI指标"""
        try:
            # 构造DataFrame格式以适配indicators系统
            data = pd.DataFrame({'close': prices})
            rsi_indicator = RSI()
            result = rsi_indicator.calculate(data, period=period)
            return result['rsi']
        except Exception as e:
            logger.error(f"计算RSI失败: {e}")
            return pd.Series(dtype=float, index=prices.index)

    @staticmethod
    def calculate_macd(
        prices: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """计算MACD指标"""
        try:
            # 计算快速和慢速EMA
            ema_fast = prices.ewm(span=fast).mean()
            ema_slow = prices.ewm(span=slow).mean()
            
            # MACD线
            macd_line = ema_fast - ema_slow
            
            # 信号线
            signal_line = macd_line.ewm(span=signal).mean()
            
            # 柱状图
            histogram = macd_line - signal_line
            
            return macd_line, signal_line, histogram
        except Exception as e:
            logger.error(f"计算MACD失败: {e}")
            empty_series = pd.Series(dtype=float, index=prices.index)
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_bollinger_bands(
        prices: pd.Series, period: int = 20, std_dev: float = 2.0
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """计算布林带指标"""
        try:
            # 构造DataFrame格式以适配indicators系统
            data = pd.DataFrame({'close': prices})
            bb_indicator = BB()
            result = bb_indicator.calculate(data, period=period, std_dev=std_dev)
            return result['upper'], result['middle'], result['lower']
        except Exception as e:
            logger.error(f"计算布林带失败: {e}")
            empty_series = pd.Series(dtype=float, index=prices.index)
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_moving_averages(prices: pd.Series, windows: list[int]) -> dict[str, pd.Series]:
        """计算多周期移动平均线"""
        try:
            data = pd.DataFrame({'close': prices})
            result = {}
            
            for window in windows:
                sma_indicator = SMA(period=window)
                ma_result = sma_indicator.calculate(data)
                # 保持向后兼容性：使用 bfill() 填充前面的 NaN 值，并重置 name 属性
                ma_series = ma_result[f'sma_{window}'].bfill()
                ma_series.name = None  # 重置 name 属性以匹配测试期望
                result[f'ma_{window}'] = ma_series
            
            return result
        except Exception as e:
            logger.error(f"计算移动平均线失败: {e}")
            return {f'ma_{w}': pd.Series(dtype=float, index=prices.index) for w in windows}

    @staticmethod
    def calculate_volatility(
        prices: pd.Series, windows: list[int], method: str = "std"
    ) -> dict[str, pd.Series]:
        """计算多周期波动率"""
        try:
            result = {}
            
            for window in windows:
                if method == "std":
                    volatility = prices.rolling(window=window).std()
                elif method == "atr":
                    # 简化的ATR计算（仅基于收盘价）
                    high_low = prices.rolling(window=2).max() - prices.rolling(window=2).min()
                    volatility = high_low.rolling(window=window).mean()
                else:
                    volatility = prices.rolling(window=window).std()
                
                result[f'volatility_{window}'] = volatility
            
            return result
        except Exception as e:
            logger.error(f"计算波动率失败: {e}")
            return {
                f'volatility_{w}': pd.Series(dtype=float, index=prices.index) 
                for w in windows
            }

    @staticmethod
    def calculate_sma(data: pd.Series, period: int = 20) -> pd.Series:
        """计算简单移动平均线"""
        try:
            df = pd.DataFrame({'close': data})
            sma_indicator = SMA()
            result = sma_indicator.calculate(df, period=period)
            return result['sma']
        except Exception as e:
            logger.error(f"计算SMA失败: {e}")
            return pd.Series(dtype=float, index=data.index)

    @staticmethod
    def calculate_trend_strength(data: pd.Series, period: int = 14) -> pd.Series:
        """计算趋势强度"""
        try:
            # 使用价格变化的方向性指标
            price_changes = data.diff()
            positive_changes = price_changes.where(price_changes > 0, 0)
            negative_changes = price_changes.where(price_changes < 0, 0).abs()
            
            avg_positive = positive_changes.rolling(window=period).mean()
            avg_negative = negative_changes.rolling(window=period).mean()
            
            # 趋势强度 = 正向变化 / (正向变化 + 负向变化)
            trend_strength = avg_positive / (avg_positive + avg_negative)
            return trend_strength.fillna(0.5)  # 中性值
        except Exception as e:
            logger.error(f"计算趋势强度失败: {e}")
            return pd.Series(0.5, index=data.index)

    @staticmethod
    def calculate_momentum(data: pd.Series, period: int = 10) -> pd.Series:
        """计算动量指标"""
        try:
            momentum = data.diff(period)
            return momentum
        except Exception as e:
            logger.error(f"计算动量失败: {e}")
            return pd.Series(dtype=float, index=data.index)

    @staticmethod
    def calculate_roc(
        data: pd.Series, period: int = 12, periods: list[int] = None
    ) -> pd.Series | dict[str, pd.Series]:
        """计算变化率指标"""
        try:
            if periods is None:
                # 单周期ROC
                df = pd.DataFrame({'close': data})
                roc_indicator = ROC()
                result = roc_indicator.calculate(df, period=period)
                return result['roc']
            else:
                # 多周期ROC
                df = pd.DataFrame({'close': data})
                roc_indicator = ROC()
                result = {}
                
                for p in periods:
                    roc_result = roc_indicator.calculate(df, period=p)
                    result[f'roc_{p}'] = roc_result['roc']
                
                return result
        except Exception as e:
            logger.error(f"计算ROC失败: {e}")
            if periods is None:
                return pd.Series(dtype=float, index=data.index)
            else:
                return {f'roc_{p}': pd.Series(dtype=float, index=data.index) for p in periods}

    @staticmethod
    def calculate_support_resistance_strength(
        data: pd.Series, window: int = 20, threshold: float = 0.02
    ) -> dict[str, pd.Series]:
        """计算支撑阻力强度"""
        try:
            # 计算局部高点和低点
            rolling_max = data.rolling(window=window, center=True).max()
            rolling_min = data.rolling(window=window, center=True).min()
            
            # 支撑强度：当前价格接近局部低点的程度
            support_strength = 1 - ((data - rolling_min) / (rolling_max - rolling_min))
            support_strength = support_strength.clip(0, 1)
            
            # 阻力强度：当前价格接近局部高点的程度
            resistance_strength = (data - rolling_min) / (rolling_max - rolling_min)
            resistance_strength = resistance_strength.clip(0, 1)
            
            return {
                'support_strength': support_strength.fillna(0.5),
                'resistance_strength': resistance_strength.fillna(0.5)
            }
        except Exception as e:
            logger.error(f"计算支撑阻力强度失败: {e}")
            return {
                'support_strength': pd.Series(0.5, index=data.index),
                'resistance_strength': pd.Series(0.5, index=data.index)
            }


# 便捷函数
def safe_divide(
    numerator: float | pd.Series, denominator: float | pd.Series, default: float = 0.0
) -> float | pd.Series:
    """安全除法，避免除零错误"""
    try:
        if isinstance(denominator, pd.Series):
            result = numerator / denominator.replace(0, np.nan)
            return result.fillna(default)
        else:
            return numerator / denominator if denominator != 0 else default
    except (ZeroDivisionError, TypeError, ValueError):
        return default


def ensure_series(data: list | np.ndarray | pd.Series, index: pd.Index | None = None) -> pd.Series:
    """确保数据为pandas Series格式"""
    try:
        if isinstance(data, pd.Series):
            return data
        elif isinstance(data, list | np.ndarray):
            return pd.Series(data, index=index)
        else:
            return pd.Series([data], index=index)
    except (TypeError, ValueError):
        return pd.Series(dtype=float)


def log_execution_time(func):
    """装饰器：记录函数执行时间"""
    import functools
    import time

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time
            logger.info(f"{func.__name__} 执行时间: {execution_time:.4f}秒")
            return result
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"{func.__name__} 执行失败 (耗时: {execution_time:.4f}秒): {e}")
            raise

    return wrapper


# 导出的公共接口
__all__ = [
    "IndicatorType",
    "IndicatorConfig", 
    "TechnicalIndicators",
    "safe_divide",
    "ensure_series",
    "log_execution_time",
]