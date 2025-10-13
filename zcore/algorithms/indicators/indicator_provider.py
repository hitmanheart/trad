"""技术指标提供器实现

提供高级的技术指标管理功能，包括指标注册、配置管理、预设指标组合等。
作为技术指标计算器的上层封装，提供更便捷的使用接口。
"""

import json
import os
from typing import Any

import pandas as pd
from zcore.interfaces.i_data_manager import IDataManager

from share.interfaces import IIndicatorCalculator

from .cached_indicator_calculator import CachedIndicatorCalculator


class IndicatorProvider:
    """技术指标提供器

    提供高级的技术指标管理功能，包括:
    - 预设指标组合管理
    - 指标配置的保存和加载
    - 批量指标计算的便捷接口
    - 指标依赖关系管理
    """

    def __init__(
        self,
        calculator: IIndicatorCalculator | None = None,
        config_dir: str = "config/indicators",
    ):
        """初始化指标提供器

        Args:
            calculator: 技术指标计算器实例
            config_dir: 指标配置文件目录

        """
        self._calculator = calculator or CachedIndicatorCalculator()
        self.config_dir = config_dir
        self._presets: dict[str, list[dict[str, Any]]] = {}
        self._load_presets()
        # 确保配置目录存在
        os.makedirs(self.config_dir, exist_ok=True)

    @property
    def calculator(self) -> IIndicatorCalculator | CachedIndicatorCalculator:
        """获取技术指标计算器"""
        return self._calculator

    def set_data_manager(self, data_manager: IDataManager) -> None:
        """设置数据管理器"""
        if hasattr(self._calculator, "set_data_manager"):
            self._calculator.set_data_manager(data_manager)

    def register_preset(self, name: str, configs: list[dict[str, Any]]) -> None:
        """注册预设指标组合

        Args:
            name: 预设名称
            configs: 指标配置列表

        """
        self._presets[name] = configs
        self._save_preset(name, configs)

    def get_preset(self, name: str) -> list[dict[str, Any]] | None:
        """获取预设指标组合

        Args:
            name: 预设名称

        Returns:
            指标配置列表，不存在时返回None

        """
        return self._presets.get(name)

    def list_presets(self) -> list[str]:
        """列出所有预设名称

        Returns:
            预设名称列表

        """
        return list(self._presets.keys())

    def calculate_preset(self, data: pd.DataFrame, preset_name: str) -> dict[str, pd.DataFrame]:
        """使用预设计算指标

        Args:
            data: 股票数据DataFrame
            preset_name: 预设名称

        Returns:
            指标计算结果字典

        Raises:
            ValueError: 预设不存在时抛出异常

        """
        configs = self.get_preset(preset_name)
        if configs is None:
            raise ValueError(f"预设'{preset_name}'不存在")
        if hasattr(self._calculator, "calculate_multiple_indicators"):
            return self._calculator.calculate_multiple_indicators(data, configs)
        # 如果没有calculate_multiple_indicators方法，逐个计算
        results = {}
        for config in configs:
            if hasattr(self._calculator, "calculate_single_indicator"):
                result = self._calculator.calculate_single_indicator(data, config)
                results[config["name"]] = result
        return results

    def calculate_trend_indicators(self, data: pd.DataFrame) -> dict[str, pd.DataFrame]:
        """计算趋势类指标

        Args:
            data: 股票数据DataFrame

        Returns:
            趋势指标计算结果

        """
        trend_configs = [
            {"name": "sma", "parameters": {"period": 5}},
            {"name": "sma", "parameters": {"period": 10}},
            {"name": "sma", "parameters": {"period": 20}},
            {"name": "sma", "parameters": {"period": 60}},
            {"name": "macd", "parameters": {}},
        ]
        if hasattr(self._calculator, "calculate_multiple_indicators"):
            return self._calculator.calculate_multiple_indicators(data, trend_configs)
        # 如果没有calculate_multiple_indicators方法，逐个计算
        results = {}
        for config in trend_configs:
            if hasattr(self._calculator, "calculate_single_indicator"):
                result = self._calculator.calculate_single_indicator(data, config)
                results[config["name"]] = result
        return results

    def calculate_momentum_indicators(self, data: pd.DataFrame) -> dict[str, pd.DataFrame]:
        """计算动量类指标

        Args:
            data: 股票数据DataFrame

        Returns:
            动量指标计算结果

        """
        momentum_configs = [
            {"name": "rsi", "parameters": {"period": 14}},
            {"name": "momentum", "parameters": {"period": 10}},
            {"name": "roc", "parameters": {"period": 12}},
        ]
        if hasattr(self._calculator, "calculate_multiple_indicators"):
            return self._calculator.calculate_multiple_indicators(data, momentum_configs)
        # 如果没有calculate_multiple_indicators方法，逐个计算
        results = {}
        for config in momentum_configs:
            if hasattr(self._calculator, "calculate_single_indicator"):
                result = self._calculator.calculate_single_indicator(data, config)
                results[config["name"]] = result
        return results

    def calculate_volatility_indicators(self, data: pd.DataFrame) -> dict[str, pd.DataFrame]:
        """计算波动率类指标

        Args:
            data: 股票数据DataFrame

        Returns:
            波动率指标计算结果

        """
        volatility_configs = [
            {"name": "bb", "parameters": {"period": 20, "std_dev": 2}},
            {"name": "atr", "parameters": {"period": 14}},
            {"name": "volatility", "parameters": {"period": 20}},
        ]
        if hasattr(self._calculator, "calculate_multiple_indicators"):
            return self._calculator.calculate_multiple_indicators(data, volatility_configs)
        # 如果没有calculate_multiple_indicators方法，逐个计算
        results = {}
        for config in volatility_configs:
            if hasattr(self._calculator, "calculate_single_indicator"):
                result = self._calculator.calculate_single_indicator(data, config)
                results[config["name"]] = result
        return results

    def calculate_volume_indicators(self, data: pd.DataFrame) -> dict[str, pd.DataFrame]:
        """计算成交量类指标

        Args:
            data: 股票数据DataFrame

        Returns:
            成交量指标计算结果

        """
        volume_configs = [
            {"name": "obv", "parameters": {}},
        ]
        if hasattr(self._calculator, "calculate_multiple_indicators"):
            return self._calculator.calculate_multiple_indicators(data, volume_configs)
        # 如果没有calculate_multiple_indicators方法，逐个计算
        results = {}
        for config in volume_configs:
            if hasattr(self._calculator, "calculate_single_indicator"):
                result = self._calculator.calculate_single_indicator(data, config)
                results[config["name"]] = result
        return results

    def calculate_all_categories(self, data: pd.DataFrame) -> dict[str, dict[str, pd.DataFrame]]:
        """计算所有类别的指标

        Args:
            data: 股票数据DataFrame

        Returns:
            按类别分组的指标计算结果

        """
        return {
            "trend": self.calculate_trend_indicators(data),
            "momentum": self.calculate_momentum_indicators(data),
            "volatility": self.calculate_volatility_indicators(data),
            "volume": self.calculate_volume_indicators(data),
        }

    def get_available_indicators(self) -> list[str]:
        """获取可用指标列表

        Returns:
            可用指标名称列表

        """
        if hasattr(self._calculator, "get_available_indicators"):
            return self._calculator.get_available_indicators()
        return []

    def validate_config(self, config: dict[str, Any]) -> bool:
        """验证指标配置

        Args:
            config: 指标配置

        Returns:
            配置是否有效

        """
        if hasattr(self._calculator, "validate_indicator_config"):
            return self._calculator.validate_indicator_config(config)
        return True

    def get_indicator_dependencies(self, indicator_name: str) -> set[str]:
        """获取指标依赖关系

        Args:
            indicator_name: 指标名称

        Returns:
            依赖的数据字段

        """
        # 基础依赖映射
        dependencies_map = {
            "sma": {"close"},
            "ema": {"close"},
            "macd": {"close"},
            "rsi": {"close"},
            "bb": {"close"},
            "atr": {"high", "low", "close"},
            "obv": {"close", "volume"},
            "kdj": {"high", "low", "close"},
            "cci": {"high", "low", "close"},
            "wr": {"high", "low", "close"},
            "momentum": {"close"},
            "roc": {"close"},
            "volatility": {"close"},
        }
        return dependencies_map.get(indicator_name, {"open", "high", "low", "close", "volume"})

    def _load_presets(self) -> None:
        """加载预设配置"""
        if not os.path.exists(self.config_dir):
            return
        for filename in os.listdir(self.config_dir):
            if filename.endswith(".json"):
                preset_name = filename[:-5]  # 去掉.json后缀
                try:
                    self._load_preset(preset_name)
                except Exception as e:
                    print(f"加载预设{preset_name}失败: {e}")

    def _load_preset(self, name: str) -> None:
        """加载单个预设配置

        Args:
            name: 预设名称

        """
        config_file = os.path.join(self.config_dir, f"{name}.json")
        if os.path.exists(config_file):
            with open(config_file, encoding="utf-8") as f:
                data = json.load(f)
                configs = [
                    {"name": item["name"], "parameters": item.get("parameters", {})}
                    for item in data
                ]
                self._presets[name] = configs

    def _save_preset(self, name: str, configs: list[dict[str, Any]]) -> None:
        """保存预设配置

        Args:
            name: 预设名称
            configs: 指标配置列表

        """
        config_file = os.path.join(self.config_dir, f"{name}.json")
        # 确保目录存在
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(configs, f, ensure_ascii=False, indent=2)

    def create_default_presets(self) -> None:
        """创建默认预设"""
        # 基础趋势分析预设
        basic_trend = [
            {"name": "sma", "parameters": {"period": 5}},
            {"name": "sma", "parameters": {"period": 20}},
            {"name": "macd", "parameters": {}},
        ]
        self.register_preset("basic_trend", basic_trend)

        # 完整技术分析预设
        full_analysis = [
            {"name": "sma", "parameters": {"period": 5}},
            {"name": "sma", "parameters": {"period": 10}},
            {"name": "sma", "parameters": {"period": 20}},
            {"name": "sma", "parameters": {"period": 60}},
            {"name": "macd", "parameters": {}},
            {"name": "rsi", "parameters": {"period": 14}},
            {"name": "bb", "parameters": {"period": 20, "std_dev": 2}},
            {"name": "atr", "parameters": {"period": 14}},
        ]
        self.register_preset("full_analysis", full_analysis)

        # 短线交易预设
        short_term = [
            {"name": "sma", "parameters": {"period": 5}},
            {"name": "sma", "parameters": {"period": 10}},
            {"name": "rsi", "parameters": {"period": 9}},
            {"name": "kdj", "parameters": {}},
        ]
        self.register_preset("short_term", short_term)
