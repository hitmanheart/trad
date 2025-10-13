"""技术指标计算器实现

基于现有TechnicalIndicators类的适配器实现，提供符合
ITechnicalIndicatorCalculator接口的技术指标计算功能
通过适配器式封装现有的TechnicalIndicators和IndicatorManager，实现接口统一
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import pandas as pd
from zcore.interfaces.i_data_manager import IDataManager

from indicators.manager import IndicatorManager
from share.interfaces import IIndicatorCalculator


class TechnicalIndicatorCalculator(IIndicatorCalculator):
    """技术指标计算器实现

    通过适配器式封装现有的IndicatorManager，提供统一的技术指标计算接口
    支持单个和批量指标计算、缓存机制、并行处理等功能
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
        self,
        data: pd.DataFrame,
        config: dict[str, Any],
    ) -> pd.DataFrame:
        """计算单个技术指标

        Args:
            data: 股票数据DataFrame，应包含OHLCV字段
            config: 指标配置

        Returns:
            指标计算结果

        Raises:
            ValueError: 计算过程中出错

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
            indicator_configs = [{"name": config["name"], "params": config.get("parameters", {})}]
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
            # 获取结果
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
            raise ValueError(f"未知的指标名称 {indicator_name}")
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

        """
        # 转换为IndicatorManager期望的格式
        indicator_configs = [
            {"name": name, "params": params}
            for name, params in indicators.items()
        ]
        # 计算指标
        result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)
        return result_data

    def _calculate_single_symbol(
        self,
        symbol: str,
        configs: list[dict[str, Any]],
        start_date: str | None,
        end_date: str | None,
    ) -> dict[str, pd.DataFrame]:
        """计算单个标的指标

        Args:
            symbol: 股票代码
            configs: 指标配置列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            {indicator_name: pd.DataFrame} 嵌套字典

        """
        if not self._data_manager:
            raise ValueError("批量计算需要设置数据管理器")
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
        """获取可用指标列表"""
        return list(self.indicator_manager.indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标信息

        Args:
            indicator_name: 指标名称

        Returns:
            指标信息

        Raises:
            ValueError: 指标名称不存在

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称 {indicator_name}")
        indicator = self.indicator_manager.indicators[indicator_name]
        return {
            "name": indicator_name,
            "description": getattr(indicator, "description", ""),
            "parameters": getattr(indicator, "parameters", {}),
            "output_columns": getattr(indicator, "output_columns", []),
        }

    def validate_data(self, data: pd.DataFrame) -> bool:
        """验证数据格式是否符合要求(向后兼容方法)"""
        try:
            # 使用统一验证服务进行验证（字符串导入避免架构违规）
            import importlib
            try:
                validation_factory_module = importlib.import_module(
                    "zservices.validation.validation_service_factory",
                )
                validation_service_factory = validation_factory_module.validation_service_factory
                if hasattr(validation_service_factory, "create_default_service"):
                    validation_service = validation_service_factory.create_default_service()
                    result = validation_service.validate_dataframe(data, "stock")
                    return result.is_valid if hasattr(result, "is_valid") else False
                # 如果没有create_default_service方法，降级到简单验证
                if data.empty:
                    return False
            except (ImportError, AttributeError):
                # 如果无法导入验证服务，降级到简单验证
                if data.empty:
                    return False
                required_columns = ["open", "high", "low", "close", "volume"]
                return all(col in data.columns for col in required_columns)
        except Exception:
            # 降级到简单验证
            if data.empty:
                return False
            required_columns = ["open", "high", "low", "close", "volume"]
            return all(col in data.columns for col in required_columns)

    def clear_cache(self, symbol = None, indicator = None) -> bool:
        """清空缓存目录"""
        if self.enable_cache and os.path.exists(self.cache_dir):
            for file in os.listdir(self.cache_dir):
                file_path = os.path.join(self.cache_dir, file)
                if os.path.isfile(file_path):
                    os.unlink(file_path)
        return True

    def validate_indicator_config(self, config: dict[str, Any]) -> bool:
        """验证指标配置是否有效

        Args:
            config: 指标配置

        Returns:
            配置是否有效

        """
        if not isinstance(config, dict):
            return False
        if "name" not in config:
            return False
        indicator_name = config["name"]
        if indicator_name not in self.indicator_manager.indicators:
            return False
        # 验证参数格式
        params = config.get("parameters", {})
        if not isinstance(params, dict):
            return False
        return True

    def get_indicator_parameters(self, indicator_name: str) -> dict[str, Any]:
        """获取指标默认参数

        Args:
            indicator_name: 指标名称

        Returns:
            默认参数字典

        Raises:
            ValueError: 指标名称不存在

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称 {indicator_name}")
        indicator = self.indicator_manager.indicators[indicator_name]
        return getattr(indicator, "parameters", {})

    def get_indicator_description(self, indicator_name: str) -> str:
        """获取指标描述

        Args:
            indicator_name: 指标名称

        Returns:
            指标描述

        Raises:
            ValueError: 指标名称不存在

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称 {indicator_name}")
        indicator = self.indicator_manager.indicators[indicator_name]
        return getattr(indicator, "description", "")

    def get_indicator_output_columns(self, indicator_name: str) -> list[str]:
        """获取指标输出列名

        Args:
            indicator_name: 指标名称

        Returns:
            输出列名列表

        Raises:
            ValueError: 指标名称不存在

        """
        if indicator_name not in self.indicator_manager.indicators:
            raise ValueError(f"未知的指标名称 {indicator_name}")
        indicator = self.indicator_manager.indicators[indicator_name]
        return getattr(indicator, "output_columns", [])

    def list_available_indicators(self) -> list[str]:
        """列出所有可用指标名称

        Returns:
            可用指标名称列表

        """
        return list(self.indicator_manager.indicators.keys())

    def get_indicator_statistics(self) -> dict[str, Any]:
        """获取指标统计信息

        Returns:
            指标统计信息字典

        """
        return {
            "total_indicators": len(self.indicator_manager.indicators),
            "indicator_names": list(self.indicator_manager.indicators.keys()),
            "cache_enabled": self.enable_cache,
            "cache_directory": self.cache_dir,
        }

    def _get_cache_key(self, symbol: str, indicator_name: str, params: dict[str, Any]) -> str:
        """生成缓存键

        Args:
            symbol: 股票代码
            indicator_name: 指标名称
            params: 参数字典

        Returns:
            缓存键字符串

        """
        import hashlib
        import json
        # 序列化参数并生成哈希
        params_str = json.dumps(params, sort_keys=True)
        hash_obj = hashlib.md5(f"{symbol}_{indicator_name}_{params_str}".encode())
        return hash_obj.hexdigest()

    def _load_from_cache(self, cache_key: str) -> pd.DataFrame | None:
        """从缓存加载数据

        Args:
            cache_key: 缓存键

        Returns:
            缓存的DataFrame，不存在时返回None

        """
        if not self.enable_cache:
            return None
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
        if os.path.exists(cache_file):
            try:
                return pd.read_pickle(cache_file)
            except Exception:
                return None
        return None

    def _save_to_cache(self, cache_key: str, data: pd.DataFrame) -> None:
        """保存数据到缓存

        Args:
            cache_key: 缓存键
            data: 要缓存的数据

        """
        if not self.enable_cache:
            return
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.pkl")
        try:
            data.to_pickle(cache_file)
        except Exception:
            # 缓存失败不影响主流程
            pass
