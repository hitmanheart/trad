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
