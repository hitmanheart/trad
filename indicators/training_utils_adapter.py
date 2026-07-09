"""训练工具完整适配器

为training_utils.py中的所有功能类提供适配器，
包括FeatureEngineering、DataPreprocessing、RiskMetrics、ModelUtils等。
"""

import logging
from collections import Counter
from collections.abc import Callable, Mapping, Sized
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypedDict, runtime_checkable

import numpy as np
import pandas as pd

TRAINING_UTILS_RECOVERABLE_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]


class PredictionResult(TypedDict, total=False):
    predictions: object | None
    timestamp: pd.Timestamp
    status: str
    confidence: object
    error: str


@runtime_checkable
class _RollingCorrWindow(Protocol):
    def corr(self, other: object) -> pd.Series: ...


@runtime_checkable
class _RollingCorrInput(Protocol):
    def rolling(self, window: int) -> _RollingCorrWindow: ...


@runtime_checkable
class _FeatureImportanceModel(Protocol):
    @property
    def feature_importances_(self) -> object: ...


@runtime_checkable
class _CoefficientModel(Protocol):
    @property
    def coef_(self) -> object: ...


def _as_2d_float(x):  # noqa: ANN001
    if isinstance(x, pd.DataFrame):
        return x.to_numpy(dtype=float, copy=False)
    if isinstance(x, pd.Series):
        return x.to_numpy(dtype=float, copy=False).reshape(-1, 1)
    arr = np.asarray(x, dtype=float)
    if arr.ndim == 1:
        arr = arr.reshape(-1, 1)
    return arr


class _FallbackStandardScaler:  # noqa: D101
    def __init__(self) -> None:
        self.mean_: np.ndarray | None = None
        self.scale_: np.ndarray | None = None

    def fit(self, x):  # noqa: ANN001
        arr = _as_2d_float(x)
        self.mean_ = np.nanmean(arr, axis=0)
        self.scale_ = np.nanstd(arr, axis=0)
        self.scale_ = np.where(self.scale_ == 0, 1.0, self.scale_)
        return self

    def transform(self, x):  # noqa: ANN001
        arr = _as_2d_float(x)
        if self.mean_ is None or self.scale_ is None:
            raise RuntimeError("StandardScaler 未 fit。")
        return (arr - self.mean_) / self.scale_

    def fit_transform(self, x):  # noqa: ANN001
        return self.fit(x).transform(x)


class _FallbackMinMaxScaler:  # noqa: D101
    def __init__(self, feature_range: tuple[float, float] = (0.0, 1.0)) -> None:
        self.feature_range = feature_range
        self.data_min_: np.ndarray | None = None
        self.data_max_: np.ndarray | None = None

    def fit(self, x):  # noqa: ANN001
        arr = _as_2d_float(x)
        self.data_min_ = np.nanmin(arr, axis=0)
        self.data_max_ = np.nanmax(arr, axis=0)
        return self

    def transform(self, x):  # noqa: ANN001
        arr = _as_2d_float(x)
        if self.data_min_ is None or self.data_max_ is None:
            raise RuntimeError("MinMaxScaler 未 fit。")
        denom = np.where(
            (self.data_max_ - self.data_min_) == 0,
            1.0,
            (self.data_max_ - self.data_min_),
        )
        scaled = (arr - self.data_min_) / denom
        lo, hi = self.feature_range
        return scaled * (hi - lo) + lo

    def fit_transform(self, x):  # noqa: ANN001
        return self.fit(x).transform(x)


def _take_rows(value: object, row_idx: np.ndarray) -> object:
    if isinstance(value, (pd.DataFrame, pd.Series)):
        return value.iloc[row_idx]
    return np.asarray(value)[row_idx]


def _zero_series_like(value: object) -> pd.Series:
    if isinstance(value, (pd.DataFrame, pd.Series)):
        return pd.Series([0.0] * len(value), index=value.index)
    if isinstance(value, Sized):
        return pd.Series([0.0] * len(value))
    return pd.Series([0.0])


def _fallback_train_test_split(
    X, y, *, test_size: float = 0.2, random_state: int = 42
):  # noqa: N802, ANN001
    # Minimal pandas-friendly split (shuffle=True) for this project's training utils.
    n = len(X)
    if n == 0:
        return X, X, y, y
    rs = np.random.RandomState(int(random_state))
    idx = np.arange(n)
    rs.shuffle(idx)
    n_test = int(round(n * float(test_size)))
    n_test = min(max(n_test, 1), n - 1) if n >= 2 else 0
    test_idx = idx[:n_test]
    train_idx = idx[n_test:]
    return (
        _take_rows(X, train_idx),
        _take_rows(X, test_idx),
        _take_rows(y, train_idx),
        _take_rows(y, test_idx),
    )


def _split_train_test(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    test_size: float,
    random_state: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    split_result = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
    )
    if not isinstance(split_result, tuple) or len(split_result) != 4:
        raise RuntimeError("train_test_split returned invalid result")
    x_train_raw, x_test_raw, y_train_raw, y_test_raw = split_result
    if not isinstance(x_train_raw, pd.DataFrame) or not isinstance(x_test_raw, pd.DataFrame):
        raise RuntimeError("train_test_split returned non-DataFrame features")
    if not isinstance(y_train_raw, pd.Series) or not isinstance(y_test_raw, pd.Series):
        raise RuntimeError("train_test_split returned non-Series labels")
    return x_train_raw, x_test_raw, y_train_raw, y_test_raw


# Optional dependency: scikit-learn may be unavailable in some runtimes (e.g. newer Python versions).
# Provide small compatible fallbacks so core utilities/tests can still run.
class _ScalerLike(Protocol):
    def fit_transform(self, x: object) -> np.ndarray: ...


try:  # pragma: no cover
    from sklearn.model_selection import train_test_split as _sklearn_train_test_split
    from sklearn.preprocessing import (
        MinMaxScaler as _SklearnMinMaxScaler,
        StandardScaler as _SklearnStandardScaler,
    )
except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS:  # noqa: BLE001
    StandardScaler: type[_ScalerLike] = _FallbackStandardScaler
    MinMaxScaler: type[_ScalerLike] = _FallbackMinMaxScaler
    train_test_split: Callable[..., object] = _fallback_train_test_split
else:
    StandardScaler = _SklearnStandardScaler
    MinMaxScaler = _SklearnMinMaxScaler
    train_test_split = _sklearn_train_test_split

from zinfra.utils.fallback_evidence import write_fallback_evidence

logger = logging.getLogger(__name__)
_UNSUPPORTED_ROLLING_FUNCTIONS: Counter[str] = Counter()


def _finite_series(series: pd.Series, *, default: float = 0.0) -> pd.Series:
    return series.replace([np.inf, -np.inf], np.nan).fillna(default)


def _finite_float(value: float, *, default: float = 0.0) -> float:
    if not np.isfinite(value):
        return default
    return float(value)


def _runtime_dir_best_effort() -> Path | None:
    try:
        from config.path_manager import get_path_manager

        return get_path_manager().get_runtime_dir()
    except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS:
        return None


def get_unsupported_rolling_function_counts() -> dict[str, int]:
    """用于治理/证据：返回当前进程内累计的"未支持 rolling func"计数。"""
    return {str(k): int(v) for k, v in dict(_UNSUPPORTED_ROLLING_FUNCTIONS).items()}


class TechnicalIndicators:
    """技术指标工具（training_utils 口径）

    注意：
    - 该类用于 `indicators.training_utils_adapter` 的测试/兼容口径；
    - 与 indicators.training_adapter.TechnicalIndicators（特征工程口径）相互独立，
      避免一处变更影响另一处。
    """

    @staticmethod
    def calculate_sma(prices: pd.Series, window: int = 20) -> pd.Series:
        return prices.rolling(window=window).mean()

    @staticmethod
    def calculate_ema(prices: pd.Series, span: int = 20) -> pd.Series:
        return prices.ewm(span=span).mean()

    @staticmethod
    def calculate_rsi(prices: pd.Series, window: int = 14) -> pd.Series:
        delta = prices.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta.where(delta < 0, 0.0)).fillna(0.0)
        avg_gain = gain.rolling(window=window, min_periods=window).mean()
        avg_loss = loss.rolling(window=window, min_periods=window).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100.0 - (100.0 / (1.0 + rs))
        rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
        rsi = rsi.mask((avg_loss > 0) & (avg_gain == 0), 0.0)
        rsi = rsi.mask((avg_loss == 0) & (avg_gain == 0), 50.0)
        return _finite_series(rsi, default=np.nan)

    @staticmethod
    def calculate_macd(
        prices: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        ema_fast = prices.ewm(span=fast).mean()
        ema_slow = prices.ewm(span=slow).mean()
        macd = ema_fast - ema_slow
        signal_line = macd.ewm(span=signal).mean()
        histogram = macd - signal_line
        return macd, signal_line, histogram

    @staticmethod
    def calculate_bollinger_bands(
        prices: pd.Series, window: int = 20, num_std: float = 2.0
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        middle = prices.rolling(window=window).mean()
        std = prices.rolling(window=window).std()
        upper = middle + num_std * std
        lower = middle - num_std * std
        return upper, middle, lower

    @staticmethod
    def calculate_volatility(
        prices: pd.Series, windows: list[int], method: str = "std"
    ) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for w in windows:
            if method == "std":
                result[f"volatility_{w}"] = prices.rolling(window=w).std()
            else:
                result[f"volatility_{w}"] = prices.rolling(window=w).std()
        return result


class FeatureEngineering:
    """特征工程工具类"""

    @staticmethod
    def create_lag_features(
        data: pd.DataFrame,
        columns: list[str],
        lags: list[int],
    ) -> pd.DataFrame:
        """创建滞后特征

        Args:
            data: 原始数据
            columns: 需要创建滞后特征的列
            lags: 滞后期数列表

        Returns:
            包含滞后特征的数据框

        """
        try:
            result_data = data.copy()

            for col in columns:
                if col not in data.columns:
                    logger.warning("列 %s 不存在，跳过", col)
                    continue

                for lag in lags:
                    lag_col_name = f"{col}_lag_{lag}"
                    result_data[lag_col_name] = data[col].shift(lag)

            return result_data

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("创建滞后特征失败: %s", e)
            return data.copy()

    @staticmethod
    def create_rolling_features(
        data: pd.DataFrame | pd.Series,
        columns: list[str] | None = None,
        windows: list[int] | None = None,
        functions: list[str] | None = None,
        *,
        features: list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """创建滚动窗口特征（兼容旧接口）。

        - DataFrame 模式：data + columns + windows (+ functions)
        - Series 模式（旧调用方）：data(Series) + windows (+ features/functions)
          返回仅包含滚动特征的 DataFrame，列名采用旧口径：ma_{w}/std_{w}/sum_{w} 等。
        """
        try:
            if windows is None:
                windows = [5, 10, 20]

            effective_functions = functions if functions is not None else features
            if effective_functions is None:
                effective_functions = ["mean", "std"]

            # 旧口径：Series 输入，返回滚动特征 DataFrame
            if isinstance(data, pd.Series):
                s = data
                result = pd.DataFrame(index=s.index)
                for window in windows:
                    for func in effective_functions:
                        if func == "mean":
                            result[f"ma_{window}"] = s.rolling(window=window).mean().fillna(0)
                        elif func == "std":
                            result[f"std_{window}"] = s.rolling(window=window).std().fillna(0)
                        elif func == "sum":
                            result[f"sum_{window}"] = s.rolling(window=window).sum().fillna(0)
                        elif func == "min":
                            result[f"min_{window}"] = s.rolling(window=window).min().fillna(0)
                        elif func == "max":
                            result[f"max_{window}"] = s.rolling(window=window).max().fillna(0)
                        else:
                            _UNSUPPORTED_ROLLING_FUNCTIONS[func] += 1
                            count = _UNSUPPORTED_ROLLING_FUNCTIONS[func]
                            if count == 1 or (count % 10 == 0):
                                write_fallback_evidence(
                                    module_key="indicators.training_utils_adapter.unsupported_rolling_functions",
                                    counters=get_unsupported_rolling_function_counts(),
                                    runtime_dir=_runtime_dir_best_effort(),
                                )
                            if strict:
                                raise ValueError(f"不支持的 rolling func: {func}")
                            logger.warning(
                                "未支持的 rolling func=%s，已跳过（兼容模式）。count=%s",
                                func,
                                count,
                            )
                            continue
                return result

            # DataFrame 模式（新口径）
            df = data
            if columns is None:
                raise ValueError("columns is required when data is a DataFrame")

            result_data = df.copy()
            for col in columns:
                if col not in df.columns:
                    logger.warning("列 %s 不存在，跳过", col)
                    continue
                for window in windows:
                    for func in effective_functions:
                        feature_name = f"{col}_rolling_{window}_{func}"
                        if func == "mean":
                            result_data[feature_name] = df[col].rolling(window=window).mean().fillna(0)
                        elif func == "std":
                            result_data[feature_name] = df[col].rolling(window=window).std().fillna(0)
                        elif func == "sum":
                            result_data[feature_name] = df[col].rolling(window=window).sum().fillna(0)
                        elif func == "min":
                            result_data[feature_name] = df[col].rolling(window=window).min().fillna(0)
                        elif func == "max":
                            result_data[feature_name] = df[col].rolling(window=window).max().fillna(0)
                        else:
                            _UNSUPPORTED_ROLLING_FUNCTIONS[func] += 1
                            count = _UNSUPPORTED_ROLLING_FUNCTIONS[func]
                            if count == 1 or (count % 10 == 0):
                                write_fallback_evidence(
                                    module_key="indicators.training_utils_adapter.unsupported_rolling_functions",
                                    counters=get_unsupported_rolling_function_counts(),
                                    runtime_dir=_runtime_dir_best_effort(),
                                )
                            if strict:
                                raise ValueError(f"不支持的 rolling func: {func}")
                            logger.warning(
                                "未支持的 rolling func=%s，已跳过（兼容模式）。count=%s",
                                func,
                                count,
                            )
                            continue
            return result_data
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            if strict:
                raise
            logger.error("创建滚动特征失败: %s", e)
            return data.to_frame() if isinstance(data, pd.Series) else data.copy()

    @staticmethod
    def create_ratio_features(
        data: pd.DataFrame,
        numerator_cols: list[str],
        denominator_cols: list[str],
        suffix: str = "ratio",
    ) -> pd.DataFrame:
        """创建比率特征（用于训练域/策略域的轻量特征工程）。"""
        result = pd.DataFrame(index=data.index)
        for num in numerator_cols:
            if num not in data.columns:
                continue
            for den in denominator_cols:
                if den not in data.columns:
                    continue
                denom = data[den].replace(0, np.nan)
                series = (data[num] / denom).replace([np.inf, -np.inf], np.nan).fillna(0.0)
                result[f"{num}_{den}_{suffix}"] = series
        return result

    @staticmethod
    def create_interaction_features(
        data: pd.DataFrame,
        column_pairs: list[tuple[str, str]],
    ) -> pd.DataFrame:
        """创建交互特征

        Args:
            data: 原始数据
            column_pairs: 需要创建交互特征的列对

        Returns:
            包含交互特征的数据框

        """
        try:
            result_data = data.copy()

            for col1, col2 in column_pairs:
                if col1 not in data.columns or col2 not in data.columns:
                    logger.warning("列 %s 或 %s 不存在，跳过", col1, col2)
                    continue

                # 乘积特征
                result_data[f"{col1}_x_{col2}"] = data[col1] * data[col2]

                # 比值特征（安全除法）
                result_data[f"{col1}_div_{col2}"] = data[col1] / (data[col2] + 1e-8)

                # 差值特征
                result_data[f"{col1}_minus_{col2}"] = data[col1] - data[col2]

            return result_data

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("创建交互特征失败: %s", e)
            return data.copy()

    @staticmethod
    def create_rolling_correlation(
        data: object,
        col_x: object | None = None,
        col_y: object | None = None,
        window: int = 20,
    ) -> pd.Series:
        """创建滚动相关系数特征（用于训练域特征工程兼容）。"""
        try:
            # Calling convention A: (series_x, series_y, window=...)
            if isinstance(data, _RollingCorrInput) and isinstance(col_x, _RollingCorrInput):
                corr = data.rolling(window=window).corr(col_x)
                return corr.fillna(0.0)

            # Calling convention B: (dataframe, "col_x", "col_y", window=...)
            if isinstance(data, pd.DataFrame) and isinstance(col_x, str) and isinstance(col_y, str):
                if col_x not in data.columns or col_y not in data.columns:
                    logger.warning("列 %s 或 %s 不存在，无法计算滚动相关", col_x, col_y)
                    return pd.Series([0.0] * len(data), index=data.index)
                corr = data[col_x].rolling(window=window).corr(data[col_y])
                return corr.fillna(0.0)

            logger.warning("create_rolling_correlation received unsupported inputs")
            return _zero_series_like(data)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("创建滚动相关特征失败: %s", e)
            return _zero_series_like(data)

    @staticmethod
    def create_trend_features(data: pd.DataFrame, price_column: str = "close") -> pd.DataFrame:
        """创建趋势特征

        Args:
            data: 原始数据
            price_column: 价格列名

        Returns:
            包含趋势特征的数据框

        """
        try:
            result_data = data.copy()

            if price_column not in data.columns:
                logger.warning("价格列 %s 不存在", price_column)
                return result_data

            prices = data[price_column]

            # 价格变化率
            result_data["price_change"] = prices.pct_change()

            # 累积收益
            result_data["cumulative_return"] = (1 + prices.pct_change()).cumprod() - 1

            # 趋势方向（上升/下降）
            result_data["trend_direction"] = np.where(prices.diff() > 0, 1, -1)

            # 价格相对位置（在一定周期内的位置）
            for window in [5, 10, 20]:
                rolling_min = prices.rolling(window=window).min()
                rolling_max = prices.rolling(window=window).max()
                result_data[f"price_position_{window}"] = (prices - rolling_min) / (
                    rolling_max - rolling_min + 1e-8
                )

            return result_data

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("创建趋势特征失败: %s", e)
            return data.copy()

    @staticmethod
    def detect_anomalies(
        data: pd.DataFrame | pd.Series,
        columns: list[str] | None = None,
        method: str = "zscore",
        threshold: float = 3.0,
        window: int | None = None,
    ) -> pd.DataFrame | pd.Series:
        """异常检测（测试兼容方法）

        Args:
            data: 原始数据（可以是 DataFrame 或 Series）
            columns: 需要检测的列
            method: 检测方法
            threshold: 阈值

        Returns:
            包含异常标记的数据

        """
        try:
            # 处理 Series 输入
            if isinstance(data, pd.Series):
                if method == "zscore":
                    if window is None:
                        z_scores = np.abs((data - data.mean()) / (data.std() + 1e-12))
                    else:
                        rolling_mean = data.rolling(window=window, min_periods=1).mean()
                        rolling_std = data.rolling(window=window, min_periods=1).std(ddof=0)
                        z_scores = np.abs((data - rolling_mean) / (rolling_std + 1e-12))
                    anomalies = (z_scores > threshold).astype(int)
                elif method == "iqr":
                    Q1 = data.quantile(0.25)
                    Q3 = data.quantile(0.75)
                    IQR = Q3 - Q1
                    lower_bound = Q1 - 1.5 * IQR
                    upper_bound = Q3 + 1.5 * IQR
                    anomalies = ((data < lower_bound) | (data > upper_bound)).astype(int)
                else:
                    anomalies = pd.Series([0] * len(data), index=data.index)

                return anomalies

            # 处理 DataFrame 输入
            result_data = data.copy()
            target_columns = (
                columns
                if columns is not None
                else list(data.select_dtypes(include=[np.number]).columns)
            )

            for col in target_columns:
                if col not in data.columns:
                    continue

                if method == "zscore":
                    series = data[col]
                    if window is None:
                        z_scores = np.abs((series - series.mean()) / (series.std() + 1e-12))
                    else:
                        rolling_mean = series.rolling(window=window, min_periods=1).mean()
                        rolling_std = series.rolling(window=window, min_periods=1).std(ddof=0)
                        z_scores = np.abs((series - rolling_mean) / (rolling_std + 1e-12))
                    result_data[f"{col}_anomaly"] = z_scores > threshold
                elif method == "iqr":
                    Q1 = data[col].quantile(0.25)
                    Q3 = data[col].quantile(0.75)
                    IQR = Q3 - Q1
                    lower_bound = Q1 - 1.5 * IQR
                    upper_bound = Q3 + 1.5 * IQR
                    result_data[f"{col}_anomaly"] = (data[col] < lower_bound) | (
                        data[col] > upper_bound
                    )

            return result_data

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("异常检测失败: %s", e)
            if isinstance(data, pd.Series):
                return pd.Series([0] * len(data), index=data.index)
            return data.copy()


class DataPreprocessing:
    """数据预处理工具类"""

    @staticmethod
    def handle_missing_values(
        data: pd.DataFrame,
        method: str = "forward_fill",
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        """处理缺失值

        Args:
            data: 原始数据
            method: 处理方法 ('forward_fill', 'backward_fill', 'interpolate', 'drop')
            columns: 需要处理的列，None 表示所有列

        Returns:
            处理后的数据框
        """
        try:
            result_data = data.copy()
            target_columns = columns if columns is not None else list(data.columns)

            for col in target_columns:
                if col not in data.columns:
                    continue

                if method == "forward_fill":
                    result_data[col] = result_data[col].ffill()
                elif method == "backward_fill":
                    result_data[col] = result_data[col].bfill()
                elif method == "interpolate":
                    result_data[col] = result_data[col].interpolate()
                elif method == "drop":
                    result_data = result_data.dropna(subset=[col])
                elif method == "mean":
                    result_data[col] = result_data[col].fillna(result_data[col].mean(skipna=True))
                elif method == "median":
                    result_data[col] = result_data[col].fillna(result_data[col].median(skipna=True))

            return result_data

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("处理缺失值失败: %s", e)
            return data.copy()

    @staticmethod
    def normalize_data(
        data: pd.DataFrame,
        method: str = "standard",
        columns: list[str] | None = None,
    ) -> tuple[pd.DataFrame, _ScalerLike | None]:
        """数据标准化

        Args:
            data: 原始数据
            method: 标准化方法 ('standard', 'minmax')
            columns: 需要标准化的列

        Returns:
            标准化后的数据框和标准化器

        """
        try:
            result_data = data.copy()
            target_columns = (
                columns if columns is not None else data.select_dtypes(include=[np.number]).columns
            )

            scaler: _ScalerLike
            if method == "standard":
                scaler = StandardScaler()
            elif method == "minmax":
                scaler = MinMaxScaler()
            else:
                logger.warning("未知的标准化方法: %s，使用标准标准化", method)
                scaler = StandardScaler()

            result_data[target_columns] = scaler.fit_transform(result_data[target_columns])

            return result_data, scaler

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("数据标准化失败: %s", e)
            return data.copy(), None

    @staticmethod
    def split_data(
        data: pd.DataFrame,
        target_column: str,
        test_size: float = 0.2,
        random_state: int = 42,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
        """分割训练和测试数据

        Args:
            data: 原始数据
            target_column: 目标列名
            test_size: 测试集比例
            random_state: 随机种子

        Returns:
            X_train, X_test, y_train, y_test

        """
        try:
            X = data.drop(columns=[target_column])
            y = data[target_column]

            X_train, X_test, y_train, y_test = _split_train_test(
                X,
                y,
                test_size=test_size,
                random_state=random_state,
            )

            return X_train, X_test, y_train, y_test

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("数据分割失败: %s", e)
            # 返回空的DataFrame和Series
            empty_df = pd.DataFrame()
            empty_series = pd.Series(dtype=float)
            return empty_df, empty_df, empty_series, empty_series

    @staticmethod
    def normalize_features(
        data: pd.DataFrame,
        columns: list[str],
        method: str = "zscore",
    ) -> tuple[pd.DataFrame, dict]:
        """特征标准化（测试兼容方法）

        Args:
            data: 原始数据
            columns: 需要标准化的列
            method: 标准化方法

        Returns:
            标准化后的数据框和统计信息

        """
        try:
            result_data = data.copy()
            stats = {}

            for col in columns:
                if col not in data.columns:
                    continue

                if method == "zscore":
                    mean_val = data[col].mean()
                    std_val = data[col].std()
                    result_data[col] = (data[col] - mean_val) / std_val
                    stats[col] = {"mean": mean_val, "std": std_val}
                elif method == "minmax":
                    min_val = data[col].min()
                    max_val = data[col].max()
                    result_data[col] = (data[col] - min_val) / (max_val - min_val)
                    stats[col] = {"min": min_val, "max": max_val}

            return result_data, stats

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("特征标准化失败: %s", e)
            return data.copy(), {}

    @staticmethod
    def split_time_series(
        data: pd.DataFrame,
        train_ratio: float = 0.6,
        val_ratio: float = 0.2,
        test_ratio: float = 0.2,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """时间序列分割（测试兼容方法）

        Args:
            data: 原始数据
            train_ratio: 训练集比例
            val_ratio: 验证集比例
            test_ratio: 测试集比例

        Returns:
            train, val, test

        """
        try:
            total_len = len(data)
            train_end = int(total_len * train_ratio)
            val_end = int(total_len * (train_ratio + val_ratio))

            train = data.iloc[:train_end]
            val = data.iloc[train_end:val_end]
            test = data.iloc[val_end:]

            return train, val, test

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("时间序列分割失败: %s", e)
            empty_df = pd.DataFrame()
            return empty_df, empty_df, empty_df


class RiskMetrics:
    """风险指标计算工具类"""

    @staticmethod
    def calculate_sharpe_ratio(returns: pd.Series, risk_free_rate: float = 0.0) -> float:
        """计算夏普比率"""
        try:
            excess_returns = returns - risk_free_rate
            std = float(excess_returns.std())
            if np.isclose(std, 0.0):
                return 0.0
            return _finite_float(float(excess_returns.mean()) / std)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算夏普比率失败: %s", e)
            return 0.0

    @staticmethod
    def calculate_sortino_ratio(returns: pd.Series, risk_free_rate: float = 0.0) -> float:
        """计算索提诺比率（测试兼容方法）"""
        try:
            excess_returns = returns - risk_free_rate
            downside_returns = excess_returns[excess_returns < 0]

            downside_std = float(downside_returns.std())
            if len(downside_returns) == 0 or np.isclose(downside_std, 0.0):
                return 0.0

            return _finite_float(float(excess_returns.mean()) / downside_std)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算索提诺比率失败: %s", e)
            return 0.0

    @staticmethod
    def calculate_max_drawdown(returns: pd.Series) -> dict[str, float]:
        """计算最大回撤"""
        try:
            if len(returns) == 0:
                return {"max_drawdown": 0.0, "drawdown_duration": 0, "recovery_time": 0}

            cumulative_returns = (1 + returns).cumprod()
            rolling_max = cumulative_returns.expanding().max()
            drawdown = (cumulative_returns - rolling_max) / rolling_max

            max_drawdown = drawdown.min()

            # 计算回撤持续时间
            drawdown_periods = (drawdown < 0).astype(int)
            if drawdown_periods.sum() > 0:
                # 找到最大回撤的位置（使用整数位置，避免重复索引导致 slice）
                max_dd_label = drawdown.idxmin()
                max_dd_pos_arr = drawdown.index.get_indexer_for(pd.Index([max_dd_label]))
                max_dd_pos_val = max_dd_pos_arr[0] if len(max_dd_pos_arr) > 0 else -1
                max_dd_pos = int(max_dd_pos_val if max_dd_pos_val >= 0 else 0)

                before_dd = drawdown.iloc[: max_dd_pos + 1]
                zeros_before = before_dd[before_dd == 0]
                drawdown_start_label = zeros_before.index[-1] if len(zeros_before) > 0 else drawdown.index[0]
                drawdown_start_pos_arr = drawdown.index.get_indexer_for(pd.Index([drawdown_start_label]))
                drawdown_start_pos_val = drawdown_start_pos_arr[0] if len(drawdown_start_pos_arr) > 0 else -1
                drawdown_start_pos = int(drawdown_start_pos_val if drawdown_start_pos_val >= 0 else 0)

                after_dd = drawdown.iloc[max_dd_pos:]
                recovery_idx = after_dd[after_dd >= 0].index
                recovery_time = int(len(recovery_idx)) if len(recovery_idx) > 0 else int(len(drawdown) - max_dd_pos)
                drawdown_duration = int(max_dd_pos - drawdown_start_pos)
            else:
                drawdown_duration = 0
                recovery_time = 0

            return {
                "max_drawdown": float(max_drawdown),
                "drawdown_duration": int(drawdown_duration),
                "recovery_time": int(recovery_time),
            }

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算最大回撤失败: %s", e)
            return {"max_drawdown": 0.0, "drawdown_duration": 0, "recovery_time": 0}

    @staticmethod
    def calculate_var(returns: pd.Series, confidence_level: float = 0.05) -> float:
        """计算风险价值(VaR)"""
        try:
            return returns.quantile(confidence_level)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算VaR失败: %s", e)
            return 0.0

    @staticmethod
    def calculate_historical_volatility(prices: pd.Series, window: int = 20) -> pd.Series:
        """计算历史波动率（训练域兼容方法）"""
        try:
            returns = prices.pct_change()
            vol = returns.rolling(window=window).std()
            return vol.fillna(0.0)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算历史波动率失败: %s", e)
            return pd.Series(dtype=float, index=prices.index)

    @staticmethod
    def calculate_downside_risk(
        returns: pd.Series, window: int = 60, mar: float = 0.0
    ) -> pd.Series:
        """计算滚动下行风险（Downside Risk）"""
        try:
            downside = returns.where(returns < mar, 0.0)
            risk = downside.rolling(window=window, min_periods=1).std(ddof=0)
            return risk.fillna(0.0)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算下行风险失败: %s", e)
            return pd.Series(dtype=float, index=returns.index)

    @staticmethod
    def calculate_rolling_sharpe_ratio(
        returns: pd.Series,
        window: int = 60,
        risk_free_rate: float = 0.0,
    ) -> pd.Series:
        """计算滚动夏普比率"""
        try:
            excess = returns - risk_free_rate
            mean = excess.rolling(window=window, min_periods=1).mean()
            std = excess.rolling(window=window, min_periods=1).std(ddof=0)
            sharpe = mean / std.where(~np.isclose(std, 0.0), other=np.nan)
            return _finite_series(sharpe)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算滚动夏普比率失败: %s", e)
            return pd.Series(dtype=float, index=returns.index)

    @staticmethod
    def calculate_rolling_max_drawdown(prices: pd.Series, window: int = 60) -> pd.Series:
        """计算滚动最大回撤（返回正值幅度）"""
        try:
            rolling_max = prices.rolling(window=window, min_periods=1).max()
            drawdown = (prices - rolling_max) / (rolling_max.replace(0, np.nan))
            max_drawdown = -drawdown.rolling(window=window, min_periods=1).min()
            return max_drawdown.fillna(0.0)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算滚动最大回撤失败: %s", e)
            return pd.Series(dtype=float, index=prices.index)

    @staticmethod
    def calculate_information_ratio(
        returns: pd.Series,
        benchmark_returns: pd.Series,
        window: int = 60,
    ) -> pd.Series:
        """计算滚动信息比率（Information Ratio）"""
        try:
            aligned = returns.align(benchmark_returns, join="inner")
            active = aligned[0] - aligned[1]
            mean = active.rolling(window=window, min_periods=1).mean()
            std = active.rolling(window=window, min_periods=1).std(ddof=0)
            ir = mean / std.where(~np.isclose(std, 0.0), other=np.nan)
            return _finite_series(ir.reindex(returns.index))
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算信息比率失败: %s", e)
            return pd.Series(dtype=float, index=returns.index)

    @staticmethod
    def calculate_volatility(returns: pd.Series, annualize: bool = True) -> float:
        """计算波动率"""
        try:
            vol = returns.std()
            if annualize:
                vol *= np.sqrt(252)  # 假设252个交易日
            return vol
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算波动率失败: %s", e)
            return 0.0


class ModelUtils:
    """模型工具函数类"""

    @staticmethod
    def validate_model_parameters(params: Mapping[str, object]) -> bool:
        """验证模型参数"""
        try:
            # 基本参数检查
            required_params = ["model_type", "features"]
            for param in required_params:
                if param not in params:
                    logger.error("缺少必需参数: %s", param)
                    return False

            # 参数类型检查
            if not isinstance(params.get("features"), list):
                logger.error("features参数必须是列表")
                return False

            return True

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("参数验证失败: %s", e)
            return False

    @staticmethod
    def format_prediction_results(
        predictions: object,
        confidence: object | None = None,
    ) -> PredictionResult:
        """格式化预测结果"""
        try:
            result: PredictionResult = {
                "predictions": predictions,
                "timestamp": pd.Timestamp.now(),
                "status": "success",
            }

            if confidence is not None:
                result["confidence"] = confidence

            return result

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("格式化预测结果失败: %s", e)
            return {
                "predictions": None,
                "timestamp": pd.Timestamp.now(),
                "status": "error",
                "error": str(e),
            }

    @staticmethod
    def validate_training_data(data: object) -> tuple[bool, list[str]]:
        """验证训练数据

        Args:
            data: 包含特征和标签的字典

        Returns:
            tuple: (is_valid, errors)

        """
        errors = []

        if not isinstance(data, Mapping):
            errors.append("数据必须是字典格式")
            return False, errors

        # 检查是否包含必要的键（支持多种键名格式）
        feature_keys = ["X", "features", "feature"]
        label_keys = ["y", "labels", "label", "target"]

        feature_key = None
        label_key = None

        for key in feature_keys:
            if key in data:
                feature_key = key
                break

        for key in label_keys:
            if key in data:
                label_key = key
                break

        if feature_key is None:
            errors.append(f"数据必须包含特征键，支持的键名: {feature_keys}")

        if label_key is None:
            errors.append(f"数据必须包含标签键，支持的键名: {label_keys}")

        if feature_key is None or label_key is None:
            return False, errors

        X, y = data[feature_key], data[label_key]

        if not isinstance(X, Sized) or not isinstance(y, Sized):
            errors.append("特征或标签数据必须支持长度检查")
            return False, errors

        if len(X) == 0 or len(y) == 0:
            errors.append("特征或标签数据为空")

        if len(X) != len(y):
            errors.append("特征和标签数据长度不匹配")

        try:
            x_array = np.asarray(X, dtype=float)
            y_array = np.asarray(y, dtype=float)
        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS:
            errors.append("特征或标签数据无法转换为数值数组")
        else:
            if np.any(np.isnan(x_array)) or np.any(np.isnan(y_array)):
                errors.append("数据包含 NaN 值")

        return len(errors) == 0, errors

    @staticmethod
    def format_training_result(
        success: bool,
        metrics: Mapping[str, object] | None = None,
        model_path: str | None = None,
        training_time: float | None = None,
    ) -> JsonDict:
        """格式化训练结果

        Args:
            success: 训练是否成功
            metrics: 训练指标
            model_path: 模型保存路径
            training_time: 训练时间

        Returns:
            dict: 格式化的训练结果

        """
        result = {
            "success": success,
            "metrics": dict(metrics or {}),
            "model_path": model_path,
            "training_time": training_time,
            "timestamp": pd.Timestamp.now().isoformat(),
        }
        return result

    @staticmethod
    def calculate_feature_importance(model: object, feature_names: list[str]) -> dict[str, float]:
        """计算特征重要性"""
        try:
            # 尝试获取特征重要性
            if isinstance(model, _FeatureImportanceModel):
                importances = np.asarray(model.feature_importances_, dtype=float).flatten()
            elif isinstance(model, _CoefficientModel):
                importances = np.abs(np.asarray(model.coef_, dtype=float)).flatten()
            else:
                logger.warning("模型不支持特征重要性计算")
                uniform_importance = 1.0 / len(feature_names) if feature_names else 0.0
                return dict.fromkeys(feature_names, uniform_importance)

            # 归一化重要性
            if len(importances) != len(feature_names):
                logger.error("特征重要性数量与特征名称数量不匹配")
                uniform_importance = 1.0 / len(feature_names) if feature_names else 0.0
                return dict.fromkeys(feature_names, uniform_importance)

            if not feature_names:
                return {}

            total_importance = float(np.sum(importances))
            if total_importance > 0:
                normalized_importances = importances / total_importance
            else:
                normalized_importances = np.ones(len(importances)) / len(importances)

            return {
                feature_name: float(importance)
                for feature_name, importance in zip(feature_names, normalized_importances, strict=False)
            }

        except TRAINING_UTILS_RECOVERABLE_EXCEPTIONS as e:
            logger.error("计算特征重要性失败: %s", e)
            # 返回均匀重要性
            uniform_importance = 1.0 / len(feature_names) if feature_names else 0.0
            return dict.fromkeys(feature_names, uniform_importance)


@dataclass
class TrainingConfig:
    """Minimal training config for legacy training_utils compatibility."""

    model_type: str
    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001
    validation_split: float = 0.2

    def validate(self) -> bool:
        allowed_models = {"xgboost", "random_forest", "lightgbm", "linear", "mlp"}
        if self.model_type not in allowed_models:
            return False
        if self.epochs <= 0:
            return False
        if self.batch_size <= 0:
            return False
        if self.learning_rate <= 0:
            return False
        if not (0.0 <= self.validation_split <= 1.0):
            return False
        return True


@dataclass
class TrainingMetrics:
    accuracy: float
    precision: float
    recall: float
    f1_score: float
    mse: float


@dataclass
class TrainingResult:
    success: bool
    metrics: TrainingMetrics | None
    model_path: str | None
    training_time: float
    error_message: str | None = None


# 导出的公共接口
__all__ = [
    "DataPreprocessing",
    "FeatureEngineering",
    "ModelUtils",
    "RiskMetrics",
    "TechnicalIndicators",
    "TrainingConfig",
    "TrainingMetrics",
    "TrainingResult",
]
