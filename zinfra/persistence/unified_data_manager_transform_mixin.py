"""
文件路径：zinfra/persistence/unified_data_manager_transform_mixin.py
文件名：unified_data_manager_transform_mixin.py
主要职责：UnifiedDataManager 的拆分实现（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""


"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import logging
from typing import TYPE_CHECKING

import pandas as pd

from share.interfaces import IIndicatorCalculator

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖

# 全局实例变量（单例模式）
JsonDict = dict[str, object]


class UnifiedDataManagerTransformMixin:
    if TYPE_CHECKING:
        logger: logging.Logger

        def _get_default_config(self) -> JsonDict: ...

    def preprocess_data(
        self,
        data: pd.DataFrame | None,
        operations: list[str] | None = None,
    ) -> pd.DataFrame | None:
        """数据预处理
        Args:
            data: 原始数据DataFrame
            operations: 预处理操作列表
        Returns:
            pd.DataFrame: 预处理后的数据
        """
        if data is None or data.empty:
            return data

        processed_data = data.copy()

        if operations is None:
            operations = ["fill_missing", "remove_outliers", "normalize_columns"]

        try:
            for operation in operations:
                if operation == "fill_missing":
                    processed_data = self._fill_missing_values(processed_data)
                elif operation == "remove_outliers":
                    processed_data = self._remove_outliers(processed_data)
                elif operation == "normalize_columns":
                    processed_data = self._normalize_columns(processed_data)

            return processed_data

        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("数据预处理失败 %s", e)
            return data

    def _fill_missing_values(self, data: pd.DataFrame) -> pd.DataFrame:
        """填充缺失值"""
        numeric_columns = data.select_dtypes(include=[float, int]).columns
        data[numeric_columns] = data[numeric_columns].ffill()
        return data

    def _remove_outliers(self, data: pd.DataFrame) -> pd.DataFrame:
        """移除异常值"""
        # 简单的异常值处理逻辑
        return data

    def _normalize_columns(self, data: pd.DataFrame) -> pd.DataFrame:
        """标准化列"""
        # 确保日期索引
        if "trade_date" in data.columns and data.index.name != "trade_date":
            data = data.set_index("trade_date")
        elif "date" in data.columns and not isinstance(data.index, pd.DatetimeIndex):
            data["date"] = pd.to_datetime(data["date"])
            data = data.set_index("date")
        return data

    def normalize_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """简单标准化（零均值单位方差），空值填 0"""
        try:
            normalized = data.copy()
            numeric_cols = normalized.select_dtypes(include=["float", "int"]).columns
            for col in numeric_cols:
                series = normalized[col]
                std = series.std(ddof=0)
                if std == 0 or pd.isna(std):
                    normalized[col] = 0.0
                else:
                    normalized[col] = (series - series.mean()) / std
            return normalized.fillna(0)
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("标准化数据失败: %s", e)
            return data

    def aggregate_data(self, data: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
        """按频率聚合（默认基于 date 索引）"""
        try:
            if "date" in data.columns:
                df = data.copy()
                df["date"] = pd.to_datetime(df["date"])
                df = df.set_index("date")
            else:
                df = data.copy()
            agg = df.resample(freq).mean().dropna(how="all")
            return agg.reset_index() if "date" in agg.index.names else agg
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("聚合数据失败: %s", e)
            return data

    def filter_by_date_range(
        self, data: pd.DataFrame, start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        """按日期范围过滤"""
        try:
            if "date" not in data.columns:
                return data
            df = data.copy()
            df["date"] = pd.to_datetime(df["date"])
            if start_date:
                df = df[df["date"] >= pd.to_datetime(start_date)]
            if end_date:
                df = df[df["date"] <= pd.to_datetime(end_date)]
            return df
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("日期过滤失败: %s", e)
            return data

    def filter_by_value(
        self,
        data: pd.DataFrame,
        column: str,
        min_value: float | None = None,
        max_value: float | None = None,
    ) -> pd.DataFrame:
        """按值过滤"""
        try:
            if column not in data.columns:
                return data
            df = data.copy()
            if min_value is not None:
                df = df[df[column] >= min_value]
            if max_value is not None:
                df = df[df[column] <= max_value]
            return df
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("值过滤失败: %s", e)
            return data

    def get_default_config(self) -> JsonDict:
        """获取默认配置

        Returns:
            默认配置字典

        """
        return self._get_default_config()

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表
        Returns:
            可用技术指标名称列表
        """
        try:
            # 使用服务注册机制获取技术指标服务
            from zinfra.di.bootstrap import get_container

            container = get_container()
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("获取技术指标列表失败 %s", e)
            container = None

        if container is not None:
            try:
                indicator_calculator = container.try_resolve(IIndicatorCalculator)
            except (RuntimeError, TypeError, ValueError, AttributeError):
                indicator_calculator = None
            if indicator_calculator and hasattr(indicator_calculator, "get_available_indicators"):
                available = indicator_calculator.get_available_indicators()
                if available:
                    return available
            if indicator_calculator and hasattr(indicator_calculator, "get_supported_indicators"):
                supported = indicator_calculator.get_supported_indicators()
                if supported:
                    return supported

        # 如果类型指标服务不可用，返回默认指标列表。
        return ["sma", "ema", "rsi", "macd", "bollinger_bands"]

    def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """数据预处理
        Args:
            data: 原始数据

        Returns:
            预处理后的数据

        """
        if data is None or data.empty:
            return data

        # 确保日期索引
        if "trade_date" in data.columns and data.index.name != "trade_date":
            data = data.set_index("trade_date")

        # 排序
        data = data.sort_index()

        # 去重
        data = data[~data.index.duplicated(keep="last")]

        # 数据类型转换
        numeric_columns = ["open", "high", "low", "close", "volume", "amount"]
        for col in numeric_columns:
            if col in data.columns:
                data[col] = pd.to_numeric(data[col], errors="coerce")

        return data
