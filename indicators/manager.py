import importlib
import inspect
import pkgutil
from typing import Any

import pandas as pd

from .base import BaseIndicator


class IndicatorManager:
    """
    Manages the loading and calculation of technical indicators.
    """

    def __init__(self, indicators_dir: str = "indicators"):
        """
        Initializes the IndicatorManager.

        Args:
            indicators_dir (str): The directory where indicator modules are located.
        """
        self.indicators_package_name = indicators_dir
        self.indicators: dict[str, type[BaseIndicator]] = self._load_indicators()

    def _load_indicators(self) -> dict[str, type[BaseIndicator]]:
        """
        Dynamically loads all indicator classes from the specified package.

        Returns:
            A dictionary mapping indicator names to their corresponding classes.
        """
        indicators: dict[str, type[BaseIndicator]] = {}
        try:
            package = importlib.import_module(self.indicators_package_name)
            for _, module_name, _ in pkgutil.walk_packages(package.__path__):
                if module_name.endswith((".base", ".manager")) or module_name.startswith("_"):
                    continue
                try:
                    module = importlib.import_module(
                        f".{module_name}", package=self.indicators_package_name
                    )
                    for name, obj in inspect.getmembers(module):
                        if (
                            inspect.isclass(obj)
                            and issubclass(obj, BaseIndicator)
                            and obj is not BaseIndicator
                        ):
                            # Store the class itself, not an instance
                            indicator_name = getattr(obj, "name", name.lower())
                            indicators[indicator_name] = obj
                except Exception as e:
                    print(f"Error loading indicator from module {module_name}: {e}")
        except Exception as e:
            print(f"Error loading indicators package '{self.indicators_package_name}': {e}")
        return indicators

    def calculate(
        self, data: pd.DataFrame, indicator_configs: list[dict[str, Any]]
    ) -> pd.DataFrame:
        """
        Calculates the specified indicators on the given data.

        Args:
            data (pd.DataFrame): DataFrame with price data.
            indicator_configs (list): A list of dictionaries, where each dictionary
                specifies the indicator name and its parameters.
                Example: [
                    {"name": "sma", "params": {"period": 20}},
                    {"name": "bb", "params": {"window": 20, "num_std": 2}}
                ]

        Returns:
            pd.DataFrame: DataFrame with the calculated indicators added.
        """
        df = data.copy()
        for config in indicator_configs:
            name = config.get("name")
            params = config.get("params", {})
            if not name:
                continue
            indicator_cls = self.indicators.get(name.lower())
            if indicator_cls:
                try:
                    indicator_instance = indicator_cls(**params)
                    indicator_data = indicator_instance.calculate(df)
                    # The calculate method should return a DataFrame with new columns
                    df = pd.concat([df, indicator_data], axis=1)
                except Exception as e:
                    print(f"Error calculating indicator {name}: {e}")
            else:
                print(f"Indicator '{name}' not found.")
        return df

    def calculate_indicators(
        self, data: pd.DataFrame, indicators: list[str]
    ) -> dict[str, pd.Series]:
        """
        计算指定的技术指标（为测试兼容性添加的方法）

        Args:
            data (pd.DataFrame): 价格数据
            indicators (list[str]): 指标名称列表，支持带参数的格式如'sma_20', 'rsi_14'

        Returns:
            dict[str, pd.Series]: 指标名称到计算结果的映射
        """
        result = {}
        for indicator_name in indicators:
            # 解析指标名称和参数
            if "_" in indicator_name:
                base_name, param_str = indicator_name.split("_", 1)
                try:
                    param_value = int(param_str)
                except ValueError:
                    param_value = None
            else:
                base_name = indicator_name
                param_value = None

            indicator_cls = self.indicators.get(base_name.lower())
            if indicator_cls:
                try:
                    # 根据指标类型传递参数
                    if param_value is not None:
                        if base_name.lower() in ["sma", "rsi"]:
                            indicator_instance = indicator_cls(period=param_value)
                        elif base_name.lower() == "bb":
                            indicator_instance = indicator_cls(window=param_value)
                        else:
                            indicator_instance = indicator_cls()
                    else:
                        indicator_instance = indicator_cls()

                    indicator_data = indicator_instance.calculate(data)
                    # 假设calculate返回DataFrame，取第一列作为Series
                    if isinstance(indicator_data, pd.DataFrame) and len(indicator_data.columns) > 0:
                        result[indicator_name] = indicator_data.iloc[:, 0]
                    elif isinstance(indicator_data, pd.Series):
                        result[indicator_name] = indicator_data
                except Exception as e:
                    print(f"Error calculating indicator {indicator_name}: {e}")
                    # 返回空Series以保持接口一致性
                    result[indicator_name] = pd.Series(dtype=float)
            else:
                print(f"Indicator '{base_name}' not found.")
                # 返回空Series以保持接口一致性
                result[indicator_name] = pd.Series(dtype=float)
        return result
