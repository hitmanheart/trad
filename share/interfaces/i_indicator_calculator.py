#!/usr/bin/env python3
"""技术指标计算器接口定义

定义统一的技术指标计算抽象接口，提供各类技术指标的计算能力。
通过接口抽象实现指标计算与业务逻辑的解耦，解决循环依赖问题。

设计原则：
1. 零依赖 - 不依赖任何具体实现
2. 抽象优先 - 面向接口编程
3. 类型安全 - 完整的类型注解
4. 可扩展 - 支持自定义指标

Author: AI Assistant
Date: 2024-12-19
"""

from abc import ABC, abstractmethod
from typing import Any

import numpy as np
import pandas as pd


class IIndicatorCalculator(ABC):
    """技术指标计算器接口
    
    提供统一的技术指标计算抽象接口，支持：
    - 趋势指标 (MA, EMA, MACD)
    - 震荡指标 (RSI, KDJ, CCI)
    - 成交量指标 (OBV, VWAP)
    - 波动率指标 (ATR, Bollinger Bands)
    - 自定义指标
    """

    @abstractmethod
    def calculate_sma(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int,
        **kwargs,
    ) -> pd.Series | np.ndarray:
        """计算简单移动平均线 (SMA)
        
        Args:
            data: 价格数据
            period: 计算周期
            **kwargs: 其他参数
            
        Returns:
            SMA计算结果

        """

    @abstractmethod
    def calculate_ema(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int,
        alpha: float | None = None,
        **kwargs,
    ) -> pd.Series | np.ndarray:
        """计算指数移动平均线 (EMA)
        
        Args:
            data: 价格数据
            period: 计算周期
            alpha: 平滑系数，默认为2/(period+1)
            **kwargs: 其他参数
            
        Returns:
            EMA计算结果

        """

    @abstractmethod
    def calculate_rsi(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int = 14,
        **kwargs,
    ) -> pd.Series | np.ndarray:
        """计算相对强弱指标 (RSI)
        
        Args:
            data: 价格数据
            period: 计算周期，默认14
            **kwargs: 其他参数
            
        Returns:
            RSI计算结果

        """

    @abstractmethod
    def calculate_macd(
        self,
        data: pd.Series | np.ndarray | list[float],
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
        **kwargs,
    ) -> dict[str, pd.Series | np.ndarray]:
        """计算MACD指标
        
        Args:
            data: 价格数据
            fast_period: 快线周期，默认12
            slow_period: 慢线周期，默认26
            signal_period: 信号线周期，默认9
            **kwargs: 其他参数
            
        Returns:
            包含MACD、信号线、柱状图的字典

        """

    @abstractmethod
    def calculate_bollinger_bands(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int = 20,
        std_dev: float = 2.0,
        **kwargs,
    ) -> dict[str, pd.Series | np.ndarray]:
        """计算布林带指标
        
        Args:
            data: 价格数据
            period: 计算周期，默认20
            std_dev: 标准差倍数，默认2.0
            **kwargs: 其他参数
            
        Returns:
            包含上轨、中轨、下轨的字典

        """

    @abstractmethod
    def calculate_atr(
        self,
        high: pd.Series | np.ndarray | list[float],
        low: pd.Series | np.ndarray | list[float],
        close: pd.Series | np.ndarray | list[float],
        period: int = 14,
        **kwargs,
    ) -> pd.Series | np.ndarray:
        """计算平均真实波幅 (ATR)
        
        Args:
            high: 最高价数据
            low: 最低价数据
            close: 收盘价数据
            period: 计算周期，默认14
            **kwargs: 其他参数
            
        Returns:
            ATR计算结果

        """

    @abstractmethod
    def calculate_kdj(
        self,
        high: pd.Series | np.ndarray | list[float],
        low: pd.Series | np.ndarray | list[float],
        close: pd.Series | np.ndarray | list[float],
        k_period: int = 9,
        d_period: int = 3,
        j_period: int = 3,
        **kwargs,
    ) -> dict[str, pd.Series | np.ndarray]:
        """计算KDJ指标
        
        Args:
            high: 最高价数据
            low: 最低价数据
            close: 收盘价数据
            k_period: K值周期，默认9
            d_period: D值周期，默认3
            j_period: J值周期，默认3
            **kwargs: 其他参数
            
        Returns:
            包含K、D、J值的字典

        """

    @abstractmethod
    def calculate_custom_indicator(
        self,
        indicator_name: str,
        data: dict[str, Any],
        params: dict[str, Any],
        **kwargs,
    ) -> Any:
        """计算自定义指标
        
        Args:
            indicator_name: 指标名称
            data: 输入数据
            params: 计算参数
            **kwargs: 其他参数
            
        Returns:
            自定义指标计算结果

        """

    @abstractmethod
    def batch_calculate(
        self,
        indicators: list[str],
        data: dict[str, Any],
        params: dict[str, dict[str, Any]],
        **kwargs,
    ) -> dict[str, Any]:
        """批量计算指标
        
        Args:
            indicators: 指标名称列表
            data: 输入数据
            params: 各指标参数字典
            **kwargs: 其他参数
            
        Returns:
            批量计算结果字典

        """

    @abstractmethod
    def get_supported_indicators(self) -> list[str]:
        """获取支持的指标列表
        
        Returns:
            支持的指标名称列表

        """

    @abstractmethod
    def validate_data(
        self,
        data: Any,
        indicator_type: str,
    ) -> bool:
        """验证数据是否适用于指定指标计算
        
        Args:
            data: 输入数据
            indicator_type: 指标类型
            
        Returns:
            是否有效

        """
