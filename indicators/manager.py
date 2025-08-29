import importlib
import inspect
import os

import pandas as pd

from .base import BaseIndicator


class IndicatorManager:
    def __init__(self, indicators_dir: str = "indicators"):
        self.indicators_dir = indicators_dir
        self.indicators = self._load_indicators()

    def _load_indicators(self):
        indicators = {}
        for filename in os.listdir(self.indicators_dir):
            if (
                filename.endswith(".py")
                and not filename.startswith("__")
                and filename != "base.py"
                and filename != "manager.py"
            ):
                module_name = f"{self.indicators_dir}.{filename[:-3]}"
                try:
                    module = importlib.import_module(module_name)
                    for name, obj in inspect.getmembers(module, inspect.isclass):
                        if issubclass(obj, BaseIndicator) and obj is not BaseIndicator:
                            indicators[name.lower()] = obj()
                except Exception as e:
                    print(f"Error loading indicator from {filename}: {e}")
        return indicators

    def calculate(self, data: pd.DataFrame, indicator_configs: list) -> pd.DataFrame:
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
            name = config.get("name").lower()
            params = config.get("params", {})
            if name in self.indicators:
                try:
                    df = self.indicators[name].calculate(df, **params)
                except Exception as e:
                    print(f"Error calculating indicator {name}: {e}")
            else:
                print(f"Indicator '{name}' not found.")
        return df
