import importlib
import inspect
import logging
import pkgutil
from collections.abc import Mapping, Sequence

import pandas as pd

from .base import BaseIndicator

logger = logging.getLogger(__name__)

INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

IndicatorParams = dict[str, object]


def _as_params(value: object) -> IndicatorParams:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


class IndicatorManager:
    """Manages the loading and calculation of technical indicators."""

    def __init__(self, indicators_dir: str = "indicators", auto_load: bool = False):
        """Initializes the IndicatorManager.

        Args:
            indicators_dir (str): The directory where indicator modules are located.

        """
        self.indicators_package_name = indicators_dir
        self.indicators: dict[str, BaseIndicator | type[BaseIndicator]] = {}
        if auto_load:
            # auto_load 为兼容旧行为，可显式关闭以满足"空仓库"测试期望
            self.indicators.update(self._load_indicators())

    def add_indicator(self, name: str, indicator: BaseIndicator) -> None:
        """手动注册指标实例。"""
        if not name or indicator is None:
            return
        self.indicators[name] = indicator

    def calculate_all(self, data: pd.DataFrame) -> pd.DataFrame:
        """计算已注册的所有指标，返回包含原始数据的 DataFrame。"""
        df = data.copy()
        for name, indicator in self.indicators.items():
            try:
                input_cols = set(df.columns)
                indicator_instance = (
                    indicator if isinstance(indicator, BaseIndicator) else indicator()
                )
                result = indicator_instance.calculate(df)
                if isinstance(result, pd.Series):
                    df[name] = result
                    continue
                if isinstance(result, pd.DataFrame):
                    for col in result.columns:
                        if col not in input_cols and col not in df.columns:
                            df[col] = result[col]
            except INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                logger.warning("计算指标失败: %s: %s", name, e)
        return df

    def _load_indicators(self) -> dict[str, type[BaseIndicator]]:
        """Dynamically loads all indicator classes from the specified package.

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
                        f".{module_name}",
                        package=self.indicators_package_name,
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
                except INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                    logger.warning("加载指标模块失败: %s: %s", module_name, e)
        except INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS as e:
            logger.warning("加载指标包失败: %s: %s", self.indicators_package_name, e)
        return indicators

    def calculate(
        self,
        data: pd.DataFrame,
        indicator_configs: Sequence[Mapping[str, object]],
    ) -> pd.DataFrame:
        """Calculates the specified indicators on the given data.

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
            name = str(config.get("name", ""))
            params = _as_params(config.get("params", {}))
            if not name:
                continue
            indicator_entry = self.indicators.get(name.lower())
            if indicator_entry:
                try:
                    input_cols = set(df.columns)
                    indicator_instance: BaseIndicator
                    if isinstance(indicator_entry, BaseIndicator):
                        indicator_instance = indicator_entry
                    else:
                        indicator_instance = indicator_entry(**params)
                    indicator_data = indicator_instance.calculate(df)
                    if isinstance(indicator_data, pd.Series):
                        df[name] = indicator_data
                        continue
                    if isinstance(indicator_data, pd.DataFrame):
                        for col in indicator_data.columns:
                            if col not in input_cols and col not in df.columns:
                                df[col] = indicator_data[col]
                except INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                    logger.warning("计算指标失败: %s: %s", name, e)
            else:
                logger.warning("指标未找到: %s", name)
        return df

    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: list[str],
    ) -> dict[str, pd.Series]:
        """计算指定的技术指标（为测试兼容性添加的方法）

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
            if indicator_cls is None:
                # 懒加载内置指标以支持即时使用
                indicator_cls = self._load_indicators().get(base_name.lower())
                if indicator_cls:
                    self.indicators[base_name.lower()] = indicator_cls
            if indicator_cls:
                try:
                    # 根据指标类型传递参数
                    if isinstance(indicator_cls, BaseIndicator):
                        indicator_instance = indicator_cls
                    else:
                        if param_value is not None:
                            if base_name.lower() in ["sma", "rsi"]:
                                indicator_instance = indicator_cls(period=param_value)
                            elif base_name.lower() == "bb":
                                indicator_instance = indicator_cls(window=param_value)
                            else:
                                indicator_instance = indicator_cls()
                        else:
                            indicator_instance = indicator_cls()

                    input_df = data.copy()
                    input_cols = set(input_df.columns)
                    indicator_data = indicator_instance.calculate(input_df)

                    if isinstance(indicator_data, pd.Series):
                        result[indicator_name] = indicator_data
                        continue

                    if not isinstance(indicator_data, pd.DataFrame) or indicator_data.empty:
                        result[indicator_name] = pd.Series(dtype=float, index=data.index)
                        continue

                    # 兼容两类实现：
                    # 1) 只返回指标列（如 SMA）
                    # 2) 在原始 DataFrame 上新增指标列并返回全量（如 RSI/BB/MACD）
                    expected_col: str | None = None
                    if base_name.lower() == "rsi" and param_value is not None:
                        expected_col = f"rsi_{param_value}"
                    elif base_name.lower() == "bb" and param_value is not None:
                        num_std = getattr(indicator_instance, "num_std", 2)
                        expected_col = f"bb_middle_{param_value}_{num_std}"
                    elif base_name.lower() == "macd":
                        fast = getattr(indicator_instance, "fast_period", 12)
                        slow = getattr(indicator_instance, "slow_period", 26)
                        signal = getattr(indicator_instance, "signal_period", 9)
                        expected_col = f"macd_{fast}_{slow}_{signal}"

                    if expected_col and expected_col in indicator_data.columns:
                        result[indicator_name] = indicator_data[expected_col]
                        continue

                    if indicator_name in indicator_data.columns:
                        result[indicator_name] = indicator_data[indicator_name]
                        continue

                    new_cols = [c for c in indicator_data.columns if c not in input_cols]
                    if len(new_cols) == 1:
                        result[indicator_name] = indicator_data[new_cols[0]]
                    elif len(new_cols) > 1:
                        result[indicator_name] = indicator_data[new_cols[0]]
                    elif len(indicator_data.columns) == 1:
                        result[indicator_name] = indicator_data.iloc[:, 0]
                    else:
                        result[indicator_name] = pd.Series(dtype=float, index=data.index)
                except INDICATOR_MANAGER_RECOVERABLE_EXCEPTIONS as e:
                    logger.warning("计算指标失败: %s: %s", indicator_name, e)
                    # 返回空Series以保持接口一致性
                    result[indicator_name] = pd.Series(dtype=float)
            else:
                logger.warning("指标未找到: %s", base_name)
                # 返回空Series以保持接口一致性
                result[indicator_name] = pd.Series(dtype=float)
        return result
