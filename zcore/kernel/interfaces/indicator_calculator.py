"""共享核心 - 指标计算器接口
接口系统中指标计算对象的核心接口，是各类技术指标类和计算策略的抽象契约。
作为共享核心的核心接口，任何指标计算模块都应该遵循此接口。
设计原则：
1. 接口稳定，保持向后兼容性
2. 低耦合，不依赖任何特定实现
3. 类型安全，使用抽象类确保契约一致性
4. 职责分离，计算层与业务层职责分明
"""

from abc import ABC, abstractmethod
from collections.abc import Callable

import pandas as pd

JsonDict = dict[str, object]
IndicatorConfigMap = dict[str, JsonDict]
IndicatorCalculatorFunc = Callable[..., object]


class IIndicatorCalculator(ABC):
    """指标计算器接口
    接口系统中指标计算对象的核心接口，包括：
    - 单个指标计算
    - 批量指标计算
    - 指标缓存管理
    - 自定义指标注册
    """

    @abstractmethod
    def calculate_indicator(
        self,
        data: pd.DataFrame,
        indicator_name: str,
        **params: object,
    ) -> pd.DataFrame:
        """计算单个技术指标
        Args:
            data: 输入数据DataFrame
            indicator_name: 指标名称 (sma, ema, macd, rsi等)
            **params: 指标参数

        Returns:
            包含指标列的DataFrame

        Raises:
            ValueError: 指标名称不存在或参数无效

        """

    @abstractmethod
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: IndicatorConfigMap,
    ) -> pd.DataFrame:
        """批量计算多个技术指标
        Args:
            data: 输入数据DataFrame
            indicators: 指标配置字典 {指标名称: {参数字典}}

        Returns:
            包含所有指标列的DataFrame

        """

    @abstractmethod
    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表
        Returns:
            可用指标名称列表
        """

    @abstractmethod
    def get_indicator_info(self, indicator_name: str) -> JsonDict:
        """获取指标详细信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息字典，包含参数说明等

        Raises:
            ValueError: 指标名称不存在

        """

    @abstractmethod
    def register_indicator(
        self,
        name: str,
        calculator_func: IndicatorCalculatorFunc,
        description: str = "",
        default_params: JsonDict | None = None,
    ) -> bool:
        """注册自定义技术指标
        Args:
            name: 指标名称
            calculator_func: 计算函数，接受(data, **params)参数
            description: 指标描述
            default_params: 默认参数

        Returns:
            注册是否成功

        """

    @abstractmethod
    def validate_indicator_params(self, indicator_name: str, params: JsonDict) -> bool:
        """验证指标参数有效性
        Args:
            indicator_name: 指标名称
            params: 参数字典

        Returns:
            参数是否有效

        """

    @abstractmethod
    def clear_cache(self, symbol: str | None = None, indicator: str | None = None) -> bool:
        """清空指标缓存

        Args:
            symbol: 需要清空的股票代码，None表示清空所有
            indicator: 需要清空的指标，None表示清空所有指标
        Returns:
            清空是否成功

        """

    @abstractmethod
    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """


class IIndicatorProvider(ABC):
    """指标提供者接口
    接口系统中指标计算的提供者接口，用于指标的模块化实现。
    每个指标模块应该实现此接口，确保计算逻辑的一致性。
    """

    @abstractmethod
    def get_name(self) -> str:
        """获取指标名称

        Returns:
            指标名称

        """

    @abstractmethod
    def get_description(self) -> str:
        """获取指标描述

        Returns:
            指标描述

        """

    @abstractmethod
    def get_default_params(self) -> JsonDict:
        """获取默认参数

        Returns:
            默认参数字典

        """

    @abstractmethod
    def calculate(self, data: pd.DataFrame, **params: object) -> pd.DataFrame:
        """计算指标

        Args:
            data: 输入数据DataFrame
            **params: 指标参数

        Returns:
            包含指标列的DataFrame

        """

    @abstractmethod
    def validate_params(self, params: JsonDict) -> bool:
        """验证参数有效性
        Args:
            params: 参数字典

        Returns:
            参数是否有效

        """
