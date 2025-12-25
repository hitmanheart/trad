"""技术指标计算器实现

基于现有TechnicalIndicators类的适配器实现, 提供符合ITechnicalIndicatorCalculator接口的
技术指标计算功能.
通过适配器模式包装现有的TechnicalIndicators和IndicatorManager, 实现接口统一.
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import pandas as pd

from indicators.manager import IndicatorManager
from share.interfaces import IDataManager, IIndicatorCalculator


class TechnicalIndicatorCalculator(IIndicatorCalculator):
    """技术指标计算器实现

    通过适配器模式包装现有的IndicatorManager, 提供统一的技术指标计算接口.
    支持单个和批量指标计算、缓存机制、并行处理等功能.
    """

    def __init__(
        self,
        data_manager: IDataManager | None = None,
        cache_dir: str = "cache/indicators",
        enable_cache: bool = True,
    ):
        """初始化技术指标计算器

        Args:
            data_manager: 数据管理器实例, 用于获取股票数据
            cache_dir: 缓存目录路径
            enable_cache: 是否启用缓存

        """
        self._data_manager = data_manager
        self.cache_dir = cache_dir
        self.enable_cache = enable_cache
        self.indicator_manager = IndicatorManager()

        # 确保缓存目录存在
        if self.enable_cache:
            os.makedirs(self.cache_dir, exist_ok=True)

    @property
    def data_manager(self) -> IDataManager | None:
        """获取数据管理器实例"""
        return self._data_manager

    def set_data_manager(self, data_manager: IDataManager) -> None:
        """设置数据管理器实例"""
        self._data_manager = data_manager

    def calculate_single_indicator(
        self,
        data: pd.DataFrame,
        config: dict[str, Any],
    ) -> pd.DataFrame:
        """计算单个技术指标

        Args:
            data: 股票数据DataFrame, 必须包含OHLCV字段
            config: 指标配置

        Returns:
            指标计算结果

        Raises:
            ValueError: 计算过程中出现错误

        """
        try:
            # 验证输入数据
            if data.empty:
                return data.copy()

            # 验证必要字段
            required_fields = ["open", "high", "low", "close"]
            missing_fields = [f for f in required_fields if f not in data.columns]
            if missing_fields:
                raise ValueError(f"数据缺少必要字段: {missing_fields}")

            # 转换为IndicatorManager期望的格式
            indicator_configs = [{"name": config["name"], "params": config.get("params", {})}]

            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)

            return result_data

        except Exception as e:
            raise ValueError(f"计算指标 {config['name']} 时出错: {e!s}") from e

    def calculate_multiple_indicators(
        self,
        data: pd.DataFrame,
        configs: list[dict[str, Any]],
    ) -> dict[str, pd.DataFrame]:
        """计算多个技术指标

        Args:
            data: 股票数据DataFrame
            configs: 指标配置列表

        Returns:
            指标名称到计算结果的映射

        """
        results = {}

        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[config["name"]] = result
            except ValueError:
                # 记录错误但继续处理其他指标
                results[config["name"]] = pd.DataFrame()

        return results

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        configs: list[dict[str, Any]],
        start_date: str | None = None,
        end_date: str | None = None,
        max_workers: int = 4,
    ) -> dict[str, dict[str, pd.DataFrame]]:
        """批量计算多个标的的技术指标

        Args:
            symbols: 股票代码列表
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: {indicator_name: pd.DataFrame}} 嵌套字典

        """
        if not self._data_manager:
            raise ValueError("批量计算需要设置数据管理器")

        results = {}

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交任务
            future_to_symbol = {}
            for symbol in symbols:
                future = executor.submit(
                    self._calculate_single_symbol,
                    symbol,
                    configs,
                    start_date,
                    end_date,
                )
                future_to_symbol[future] = symbol

            # 收集结果
            for future in as_completed(future_to_symbol):
                symbol = future_to_symbol[future]
                try:
                    result = future.result()
                    if result:
                        results[symbol] = result
                except Exception:
                    # 记录错误但继续处理其他标的
                    results[symbol] = {config["name"]: pd.DataFrame() for config in configs}

        return results

    def calculate_indicator(
        self,
        data: pd.DataFrame,
        indicator_name: str,
        **params,
    ) -> pd.DataFrame:
        """计算单一技术指标

        Args:
            data: 输入数据DataFrame
            indicator_name: 指标名称 (sma, ema, macd, rsi等)
            **params: 指标参数

        Returns:
            包含指标列的DataFrame

        Raises:
            ValueError: 指标名称不存在或参数无效

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称: {indicator_name}")

        try:
            # 转换为IndicatorManager期望的格式
            indicator_configs = [{"name": indicator_name, "params": params}]

            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)
            return result_data

        except Exception as e:
            raise ValueError(f"计算指标 {indicator_name} 时出错: {e!s}") from e

    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: dict[str, dict[str, Any]],
    ) -> pd.DataFrame:
        """批量计算多个技术指标

        Args:
            data: 输入数据DataFrame
            indicators: 指标配置字典 {indicator_name: params}

        Returns:
            包含所有指标列的DataFrame

        Raises:
            ValueError: 指标名称不存在或参数无效

        """
        try:
            # 转换为IndicatorManager期望的格式
            indicator_configs = [
                {"name": name, "params": params} for name, params in indicators.items()
            ]

            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)
            return result_data

        except Exception as e:
            raise ValueError(f"批量计算指标时出错: {e!s}") from e

    def _calculate_single_symbol(
        self,
        symbol: str,
        configs: list[dict[str, Any]],
        start_date: str | None,
        end_date: str | None,
    ) -> dict[str, pd.DataFrame]:
        """计算单个标的的技术指标

        Args:
            symbol: 股票代码
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            {indicator_name: pd.DataFrame} 字典

        """
        if not self._data_manager:
            raise ValueError("需要设置数据管理器")

        # 获取数据
        data = self._data_manager.get_data(symbol, start_date, end_date)

        # 计算指标
        results = {}
        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[config["name"]] = result
            except ValueError:
                # 记录错误但继续处理其他指标
                results[config["name"]] = pd.DataFrame()

        return results

    def get_available_indicators(self) -> list[str]:
        """获取可用的指标列表

        Returns:
            可用指标名称列表

        """
        return list(self.indicator_manager.indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息字典

        Raises:
            ValueError: 指标不存在

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称: {indicator_name}")

        indicator = self.indicator_manager.indicators[indicator_name]
        return {
            "name": indicator_name,
            "description": getattr(indicator, "description", ""),
            "parameters": getattr(indicator, "parameters", {}),
            "output_columns": getattr(indicator, "output_columns", []),
        }

    def validate_data(self, data: pd.DataFrame) -> bool:
        """验证数据格式是否符合要求

        Args:
            data: 待验证的数据

        Returns:
            是否符合要求

        """
        if data.empty:
            return False

        required_columns = ["open", "high", "low", "close", "volume"]
        return all(col in data.columns for col in required_columns)

    def clear_cache(self) -> None:
        """清空缓存目录"""
        if self.enable_cache and os.path.exists(self.cache_dir):
            for file in os.listdir(self.cache_dir):
                file_path = os.path.join(self.cache_dir, file)
                if os.path.isfile(file_path):
                    os.unlink(file_path)
