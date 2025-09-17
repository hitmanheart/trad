"""技术指标计算器实现

基于现有TechnicalIndicators类的适配器实现，提供符合ITechnicalIndicatorCalculator接口的技术指标计算功能。
通过适配器模式包装现有的TechnicalIndicators和IndicatorManager，实现接口统一。
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import numpy as np
import pandas as pd

from core.interfaces.i_data_manager import IDataManager
from core.interfaces.i_indicator_calculator import IIndicatorCalculator
from indicators.manager import IndicatorManager


class TechnicalIndicatorCalculator(IIndicatorCalculator):
    """技术指标计算器实现

    通过适配器模式包装现有的IndicatorManager，提供统一的技术指标计算接口。
    支持单个和批量指标计算、缓存机制、并行处理等功能。
    """

    def __init__(
        self,
        data_manager: IDataManager | None = None,
        cache_dir: str = "cache/indicators",
        enable_cache: bool = True,
    ):
        """初始化技术指标计算器

        Args:
            data_manager: 数据管理器实例，用于获取股票数据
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
        self, data: pd.DataFrame, config: dict[str, Any]
    ) -> pd.DataFrame:
        """计算单个技术指标

        Args:
            data: 股票数据DataFrame，必须包含OHLCV字段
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
            raise ValueError(f"计算指标 {config['name']} 时出错: {str(e)}") from e

    def calculate_multiple_indicators(
        self, data: pd.DataFrame, configs: list[dict[str, Any]]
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
                    self._calculate_single_symbol, symbol, configs, start_date, end_date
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
        self, data: pd.DataFrame, indicator_name: str, **params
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
            raise ValueError(f"计算指标 {indicator_name} 时出错: {str(e)}") from e

    def calculate_indicators(
        self, data: pd.DataFrame, indicators: dict[str, dict[str, Any]]
    ) -> pd.DataFrame:
        """批量计算多个技术指标

        Args:
            data: 输入数据DataFrame
            indicators: 指标配置字典 {指标名: {参数字典}}

        Returns:
            包含所有指标列的DataFrame
        """
        result_data = data.copy()

        for indicator_name, params in indicators.items():
            if indicator_name not in self.indicator_manager.indicators:
                continue  # 跳过未知指标

            try:
                # 计算单个指标
                indicator_result = self.calculate_indicator(result_data, indicator_name, **params)

                # 合并结果（只添加新列）
                for col in indicator_result.columns:
                    if col not in result_data.columns:
                        result_data[col] = indicator_result[col]

            except Exception as e:
                print(f"计算指标 {indicator_name} 时出错: {e}")
                continue

        return result_data

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表

        Returns:
            可用指标名称列表
        """
        return list(self.indicator_manager.indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息字典，包含参数说明、默认值等

        Raises:
            ValueError: 指标名称不存在
        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称: {indicator_name}")

        indicator_class = self.indicator_manager.indicators[indicator_name]

        return {
            "name": indicator_name,
            "class": indicator_class.__name__,
            "description": getattr(indicator_class, "__doc__", ""),
            "default_params": getattr(indicator_class, "default_params", {}),
        }

    def register_indicator(
        self,
        name: str,
        calculator_func: callable,
        description: str = "",
        default_params: dict[str, Any] | None = None,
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
        try:
            # 创建动态指标类
            class CustomIndicator:
                def __init__(self):
                    self.name = name
                    self.description = description
                    self.default_params = default_params or {}

                def calculate(self, data: pd.DataFrame, **params) -> pd.DataFrame:
                    return calculator_func(data, **params)

            # 注册到指标管理器
            self.indicator_manager.indicators[name] = CustomIndicator
            return True

        except Exception as e:
            print(f"注册指标 {name} 失败: {e}")
            return False

    def validate_indicator_params(self, indicator_name: str, params: dict[str, Any]) -> bool:
        """验证指标参数有效性

        Args:
            indicator_name: 指标名称
            params: 参数字典

        Returns:
            参数是否有效
        """
        if indicator_name not in self.indicator_manager.indicators:
            return False

        # 基本验证：检查参数类型和值
        try:
            for key, value in params.items():
                if isinstance(value, (int, float)) and value <= 0:
                    # 大多数技术指标参数应该是正数
                    if key in ["period", "window", "span", "length"]:
                        return False
            return True
        except Exception:
            return False

    def validate_indicator_config(self, config: dict[str, Any]) -> bool:
        """验证指标配置是否有效

        Args:
            config: 指标配置

        Returns:
            配置是否有效
        """
        # 检查指标是否存在
        if config.name not in self.indicator_manager.indicators:
            return False

        # 可以添加更多验证逻辑，如参数有效性检查
        return True

    def clear_cache(self, symbol: str | None = None) -> None:
        """清除指标缓存

        Args:
            symbol: 指定清除的股票代码，None表示清除所有缓存
        """
        if not self.enable_cache or not os.path.exists(self.cache_dir):
            return

        if symbol:
            # 清除特定股票的缓存
            for filename in os.listdir(self.cache_dir):
                if filename.startswith(f"{symbol}_") and filename.endswith(".pkl"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass
        else:
            # 清除所有缓存
            for filename in os.listdir(self.cache_dir):
                if filename.endswith(".pkl"):
                    cache_file = os.path.join(self.cache_dir, filename)
                    try:
                        os.remove(cache_file)
                    except OSError:
                        pass

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典
        """
        if not self.enable_cache or not os.path.exists(self.cache_dir):
            return {"enabled": False, "cache_files": 0, "total_size": 0}

        cache_files = [f for f in os.listdir(self.cache_dir) if f.endswith(".pkl")]
        total_size = sum(os.path.getsize(os.path.join(self.cache_dir, f)) for f in cache_files)

        return {
            "enabled": True,
            "cache_dir": self.cache_dir,
            "cache_files": len(cache_files),
            "total_size": total_size,
        }

    def _calculate_single_symbol(
        self,
        symbol: str,
        configs: list[dict[str, Any]],
        start_date: str | None,
        end_date: str | None,
    ) -> dict[str, pd.DataFrame] | None:
        """计算单个标的的指标（内部方法）

        Args:
            symbol: 股票代码
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            指标计算结果字典，失败时返回None
        """
        try:
            # 加载数据
            data = self._data_manager.get_stock_data(
                symbol=symbol, start_date=start_date, end_date=end_date
            )

            if data is None or data.empty:
                return None

            # 计算指标
            return self.calculate_multiple_indicators(data, configs)

        except Exception as e:
            print(f"处理 {symbol} 时出错: {e}")
            return None

    def add_basic_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        """添加基础技术指标（兼容现有逻辑）

        Args:
            data: 股票数据DataFrame

        Returns:
            包含基础指标的DataFrame
        """
        if data.empty or "close" not in data.columns:
            return data.copy()

        result = data.copy()

        try:
            # 收益率和波动率
            result["returns"] = result["close"].pct_change()
            result["volatility"] = result["returns"].rolling(window=20).std() * np.sqrt(252)

            # 移动平均线
            for period in [5, 10, 20, 60]:
                result[f"ma{period}"] = result["close"].rolling(window=period).mean()

            # MACD
            result["ema12"] = result["close"].ewm(span=12, adjust=False).mean()
            result["ema26"] = result["close"].ewm(span=26, adjust=False).mean()
            result["dif"] = result["ema12"] - result["ema26"]
            result["dea"] = result["dif"].ewm(span=9, adjust=False).mean()
            result["macd"] = (result["dif"] - result["dea"]) * 2

        except Exception as e:
            print(f"添加基础指标时出错: {e}")

        return result
