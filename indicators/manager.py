import importlib
import inspect
import pkgutil

import pandas as pd

from .base import BaseIndicator


class IndicatorManager:
    def __init__(self, indicators_dir: str = "indicators"):
        self.indicators_package_name = indicators_dir
        self.indicators = self._load_indicators()

    def _load_indicators(self):
        indicators = {}
        try:
            package = importlib.import_module(self.indicators_package_name)
            for _, module_name, _ in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
                if module_name.endswith((".base", ".manager")) or module_name.split(".")[-1].startswith("_"):
                    continue
                try:
                    module = importlib.import_module(module_name)
                    for name, obj in inspect.getmembers(module, inspect.isclass):
                        if issubclass(obj, BaseIndicator) and obj is not BaseIndicator:
                            # Store the class itself, not an instance
                            indicators[name.lower()] = obj
                except Exception as e:
                    print(f"Error loading indicator from module {module_name}: {e}")
        except Exception as e:
            print(f"Error loading indicators package '{self.indicators_package_name}': {e}")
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
                    indicator_class = self.indicators[name]
                    indicator_instance = indicator_class(**params)
                    df = indicator_instance.calculate(df)
                except Exception as e:
                    print(f"Error calculating indicator {name}: {e}")
            else:
                print(f"Indicator '{name}' not found.")
        return df
