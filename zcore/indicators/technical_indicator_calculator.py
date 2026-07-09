"""技术指标计算器实现

基于现有TechnicalIndicators类的适配器实现, 提供符合ITechnicalIndicatorCalculator接口的
技术指标计算功能.
通过适配器模式包装现有的TechnicalIndicators和IndicatorManager, 实现接口统一.
"""

import os
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd

from indicators.base import BaseIndicator
from indicators.manager import IndicatorManager
from share.interfaces import IDataManager, IIndicatorCalculator

TECHNICAL_INDICATOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _config_name(config: Mapping[str, object]) -> str:
    raw_name = config.get("name")
    if not isinstance(raw_name, str) or not raw_name:
        raise ValueError("indicator config requires non-empty string name")
    return raw_name


def _positive_int(value: object, default: int) -> int:
    if isinstance(value, bool) or value is None:
        return default
    try:
        if isinstance(value, int):
            parsed = value
        elif isinstance(value, float | str | bytes | bytearray):
            parsed = int(value)
        else:
            return default
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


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
    ) -> None:
        """初始化技术指标计算器

        Args:
            data_manager: 数据管理器实例, 用于获取股票数据
            cache_dir: 缓存目录路径
            enable_cache: 是否启用缓存

        """
        self._data_manager = data_manager
        self.cache_dir = cache_dir
        self.enable_cache = enable_cache
        self.indicator_manager = IndicatorManager(auto_load=True)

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
        config: dict[str, object],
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

            indicator_name = _config_name(config)
            params = config.get("params")
            if params is None:
                params = config.get("parameters", {})
            indicator_configs = self._normalize_indicator_configs(
                {indicator_name: params if isinstance(params, dict) else {}},
            )

            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)

            return result_data

        except TECHNICAL_INDICATOR_RECOVERABLE_EXCEPTIONS as e:
            indicator_name = str(config.get("name", "<unknown>"))
            raise ValueError(f"计算指标 {indicator_name} 时出错: {e!s}") from e

    def calculate_multiple_indicators(
        self,
        data: pd.DataFrame,
        configs: list[dict[str, object]],
    ) -> dict[str, pd.DataFrame]:
        """计算多个技术指标

        Args:
            data: 股票数据DataFrame
            configs: 指标配置列表

        Returns:
            指标名称到计算结果的映射

        """
        results: dict[str, pd.DataFrame] = {}

        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[_config_name(config)] = result
            except ValueError:
                # 记录错误但继续处理其他指标
                results[str(config.get("name", "<unknown>"))] = pd.DataFrame()

        return results

    def calculate_batch_indicators(
        self,
        symbols: list[str],
        configs: list[dict[str, object]],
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

        results: dict[str, dict[str, pd.DataFrame]] = {}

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
                except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):
                    # 记录错误但继续处理其他标的
                    results[symbol] = {
                        str(config.get("name", "<unknown>")): pd.DataFrame()
                        for config in configs
                    }

        return results

    def calculate_indicator(
        self,
        data: pd.DataFrame,
        indicator_name: str,
        **params: object,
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
        normalized_configs = self._normalize_indicator_configs({indicator_name: params})
        if not any(
            str(config.get("name", "")).lower() in self.indicator_manager.indicators
            for config in normalized_configs
        ):
            raise ValueError(f"未知的指标名称: {indicator_name}")

        try:
            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), normalized_configs)
            return result_data

        except TECHNICAL_INDICATOR_RECOVERABLE_EXCEPTIONS as e:
            raise ValueError(f"计算指标 {indicator_name} 时出错: {e!s}") from e

    @staticmethod
    def _normalize_indicator_configs(
        indicators: dict[str, dict[str, object]],
    ) -> list[dict[str, object]]:
        """Normalize legacy indicator config aliases into IndicatorManager configs."""
        normalized: list[dict[str, object]] = []
        for raw_name, raw_params in indicators.items():
            name = str(raw_name).lower()
            params = dict(raw_params or {})
            if name in {"ma", "sma"}:
                periods = params.pop("periods", None)
                period = params.pop("period", params.pop("window", None))
                if periods is None:
                    periods = [period if period is not None else 20]
                elif not isinstance(periods, (list, tuple, set)):
                    periods = [periods]
                for item in periods:
                    item_params = dict(params)
                    item_params["period"] = _positive_int(item, 20)
                    normalized.append({"name": "sma", "params": item_params})
                continue
            if name == "macd":
                if "fast" in params:
                    params["fast_period"] = params.pop("fast")
                if "slow" in params:
                    params["slow_period"] = params.pop("slow")
                if "signal" in params:
                    params["signal_period"] = params.pop("signal")
            elif name in {"bollinger_bands", "bollinger"}:
                name = "bb"
            normalized.append({"name": name, "params": params})
        return normalized

    def calculate_indicators(
        self,
        data: pd.DataFrame,
        indicators: dict[str, dict[str, object]],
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
            indicator_configs = self._normalize_indicator_configs(indicators)

            # 计算指标
            result_data = self.indicator_manager.calculate(data.copy(), indicator_configs)
            return result_data

        except TECHNICAL_INDICATOR_RECOVERABLE_EXCEPTIONS as e:
            raise ValueError(f"批量计算指标时出错: {e!s}") from e

    @staticmethod
    def _to_series(data: pd.Series | np.ndarray | list[float]) -> pd.Series:
        if isinstance(data, pd.Series):
            return data
        if isinstance(data, np.ndarray):
            return pd.Series(data.astype(float))
        return pd.Series([float(x) for x in data])

    def calculate_sma(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int,
        **kwargs: object,
    ) -> pd.Series | np.ndarray:
        series = self._to_series(data)
        window = int(period) if period and period > 0 else 1
        return series.rolling(window=window, min_periods=1).mean()

    def calculate_ema(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int,
        alpha: float | None = None,
        **kwargs: object,
    ) -> pd.Series | np.ndarray:
        series = self._to_series(data)
        span = int(period) if period and period > 0 else 1
        if alpha is None:
            return series.ewm(span=span, adjust=False).mean()
        return series.ewm(alpha=float(alpha), adjust=False).mean()

    def calculate_rsi(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int = 14,
        **kwargs: object,
    ) -> pd.Series | np.ndarray:
        series = self._to_series(data)
        p = int(period) if period and period > 0 else 1
        delta = series.diff().fillna(0.0)
        gain = delta.where(delta > 0.0, 0.0)
        loss = (-delta).where(delta < 0.0, 0.0)
        avg_gain = gain.rolling(window=p, min_periods=1).mean()
        avg_loss = loss.rolling(window=p, min_periods=1).mean()
        rs = avg_gain / (avg_loss.replace(0.0, np.nan))
        rsi = 100.0 - (100.0 / (1.0 + rs))
        return rsi.fillna(0.0)

    def calculate_macd(
        self,
        data: pd.Series | np.ndarray | list[float],
        fast_period: int = 12,
        slow_period: int = 26,
        signal_period: int = 9,
        **kwargs: object,
    ) -> dict[str, pd.Series | np.ndarray]:
        series = self._to_series(data)
        fast = int(fast_period) if fast_period and fast_period > 0 else 1
        slow = int(slow_period) if slow_period and slow_period > 0 else 1
        signal = int(signal_period) if signal_period and signal_period > 0 else 1
        ema_fast = series.ewm(span=fast, adjust=False).mean()
        ema_slow = series.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - signal_line
        return {"macd": macd_line, "signal": signal_line, "histogram": histogram}

    def calculate_bollinger_bands(
        self,
        data: pd.Series | np.ndarray | list[float],
        period: int = 20,
        std_dev: float = 2.0,
        **kwargs: object,
    ) -> dict[str, pd.Series | np.ndarray]:
        series = self._to_series(data)
        p = int(period) if period and period > 0 else 1
        rolling_mean = series.rolling(window=p, min_periods=1).mean()
        rolling_std = series.rolling(window=p, min_periods=1).std(ddof=0)
        multiplier = float(std_dev)
        upper = rolling_mean + (rolling_std * multiplier)
        lower = rolling_mean - (rolling_std * multiplier)
        return {"upper": upper, "middle": rolling_mean, "lower": lower}

    def calculate_atr(
        self,
        high: pd.Series | np.ndarray | list[float],
        low: pd.Series | np.ndarray | list[float],
        close: pd.Series | np.ndarray | list[float],
        period: int = 14,
        **kwargs: object,
    ) -> pd.Series | np.ndarray:
        high_s = self._to_series(high)
        low_s = self._to_series(low)
        close_s = self._to_series(close)
        p = int(period) if period and period > 0 else 1
        prev_close = close_s.shift(1)
        tr1 = high_s - low_s
        tr2 = (high_s - prev_close).abs()
        tr3 = (low_s - prev_close).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=p, min_periods=1).mean()

    def calculate_kdj(
        self,
        high: pd.Series | np.ndarray | list[float],
        low: pd.Series | np.ndarray | list[float],
        close: pd.Series | np.ndarray | list[float],
        k_period: int = 9,
        d_period: int = 3,
        j_period: int = 3,
        **kwargs: object,
    ) -> dict[str, pd.Series | np.ndarray]:
        high_s = self._to_series(high)
        low_s = self._to_series(low)
        close_s = self._to_series(close)
        n = int(k_period) if k_period and k_period > 0 else 1
        m1 = int(d_period) if d_period and d_period > 0 else 1
        m2 = int(j_period) if j_period and j_period > 0 else 1
        low_n = low_s.rolling(window=n, min_periods=1).min()
        high_n = high_s.rolling(window=n, min_periods=1).max()
        denom = (high_n - low_n).replace(0.0, np.nan)
        rsv = ((close_s - low_n) / denom * 100.0).fillna(0.0)
        k = rsv.ewm(com=m1 - 1, adjust=False).mean()
        d = k.ewm(com=m2 - 1, adjust=False).mean()
        j = 3.0 * k - 2.0 * d
        return {"k": k, "d": d, "j": j}

    def calculate_custom_indicator(
        self,
        indicator_name: str,
        data: dict[str, object],
        params: dict[str, object],
        **kwargs: object,
    ) -> object:
        if not isinstance(data, dict):
            raise ValueError("custom indicator data must be a dict[str, object]")
        df = pd.DataFrame(data)
        indicator_configs = [{"name": indicator_name, "params": params}]
        return self.indicator_manager.calculate(df, indicator_configs)

    def batch_calculate(
        self,
        indicators: list[str],
        data: dict[str, object],
        params: dict[str, dict[str, object]],
        **kwargs: object,
    ) -> dict[str, object]:
        results: dict[str, object] = {}
        for name in indicators:
            results[name] = self.calculate_custom_indicator(
                name,
                data=data,
                params=params.get(name, {}),
                **kwargs,
            )
        return results

    def get_supported_indicators(self) -> list[str]:
        base = {"sma", "ema", "rsi", "macd", "bollinger_bands", "atr", "kdj"}
        available = set(self.indicator_manager.indicators.keys())
        return sorted(available | base)

    def _calculate_single_symbol(
        self,
        symbol: str,
        configs: list[dict[str, object]],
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
        if not isinstance(data, pd.DataFrame):
            return {str(config.get("name", "<unknown>")): pd.DataFrame() for config in configs}

        # 计算指标
        results: dict[str, pd.DataFrame] = {}
        for config in configs:
            try:
                result = self.calculate_single_indicator(data, config)
                results[_config_name(config)] = result
            except ValueError:
                # 记录错误但继续处理其他指标
                results[str(config.get("name", "<unknown>"))] = pd.DataFrame()

        return results

    def validate_indicator_config(self, config: Mapping[str, object]) -> bool:
        """验证指标配置是否包含可计算的指标名称和参数结构。"""
        try:
            indicator_name = _config_name(config)
        except ValueError:
            return False
        params = config.get("params")
        if params is None:
            params = config.get("parameters", {})
        return params is None or isinstance(params, dict) and bool(indicator_name)

    def register_indicator(
        self,
        name: str,
        calculator_func: Callable[..., object],
        description: str = "",
        default_params: dict[str, object] | None = None,
    ) -> bool:
        """注册自定义指标函数，适配 IndicatorManager 的 BaseIndicator 入口。"""
        if not name:
            return False

        class _FunctionIndicator(BaseIndicator):
            def __init__(self, **params: object) -> None:
                base_params = dict(default_params or {})
                base_params.update(params)
                self.params = base_params
                self.description = description
                self.parameters = base_params

            def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
                result = calculator_func(data, **self.params)
                if isinstance(result, pd.DataFrame):
                    return result
                out = data.copy()
                if isinstance(result, pd.Series):
                    out[name] = result
                else:
                    out[name] = pd.Series(result, index=out.index)
                return out

        self.indicator_manager.indicators[name.lower()] = _FunctionIndicator
        return True

    def validate_indicator_params(self, indicator_name: str, params: dict[str, object]) -> bool:
        """验证指标参数结构；具体合法性由指标实现计算时判断。"""
        return bool(indicator_name) and isinstance(params, dict)

    def get_available_indicators(self) -> list[str]:
        """获取可用的指标列表

        Returns:
            可用指标名称列表

        """
        return list(self.indicator_manager.indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> dict[str, object]:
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

    def validate_data(self, data: object, indicator_type: str = "stock") -> bool:
        """验证数据是否适用于指定指标计算（share.interfaces.IIndicatorCalculator 契约）"""
        if data is None:
            return False
        if isinstance(data, (pd.Series, np.ndarray, list)):
            return True
        if isinstance(data, pd.DataFrame):
            if data.empty:
                return False
            required_columns = ["open", "high", "low", "close"]
            return all(col in data.columns for col in required_columns)
        if isinstance(data, dict):
            t = (indicator_type or "").lower()
            if t in {"atr", "kdj"}:
                return all(k in data for k in ("high", "low", "close"))
            return len(data) > 0
        return False

    def clear_cache(self) -> None:
        """清空缓存目录"""
        if self.enable_cache and os.path.exists(self.cache_dir):
            for file in os.listdir(self.cache_dir):
                file_path = os.path.join(self.cache_dir, file)
                if os.path.isfile(file_path):
                    os.unlink(file_path)
