"""
训练引擎共享工具函数

本模块提供训练引擎间的通用逻辑，包括：
- 技术指标计算（RSI、MACD、布林带等）
- 特征工程工具（滚动统计、趋势计算等）
- 数据预处理工具（缺失值处理、标准化等）
- 评估指标计算（风险指标、性能指标等）
- 模型工具函数（参数验证、结果格式化等）

通过提取共享逻辑，减少代码重复，提高维护性和一致性。
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class IndicatorType(Enum):
    """技术指标类型"""

    TREND = "trend"
    MOMENTUM = "momentum"
    VOLATILITY = "volatility"
    VOLUME = "volume"


@dataclass
class IndicatorConfig:
    """指标配置"""

    name: str
    indicator_type: IndicatorType
    parameters: dict[str, Any]
    required_columns: list[str]


class TechnicalIndicators:
    """技术指标计算工具类"""

    @staticmethod
    def calculate_rsi(prices: pd.Series, period: int = 14) -> pd.Series:
        """
        计算RSI指标

        Args:
            prices: 价格序列
            period: 计算周期

        Returns:
            RSI值序列
        """
        try:
            if len(prices) < period:
                logger.warning(f"价格数据长度({len(prices)})小于RSI周期({period})")
                return pd.Series(index=prices.index, dtype=float)

            delta = prices.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

            # 避免除零错误
            rs = gain / loss.replace(0, np.nan)
            rsi = 100 - (100 / (1 + rs))

            return rsi.fillna(50)  # 默认中性值

        except Exception as e:
            logger.error(f"计算RSI失败: {e}")
            return pd.Series(index=prices.index, dtype=float).fillna(50)

    @staticmethod
    def calculate_macd(
        prices: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """
        计算MACD指标

        Args:
            prices: 价格序列
            fast: 快速EMA周期
            slow: 慢速EMA周期
            signal: 信号线EMA周期

        Returns:
            (MACD线, 信号线, 柱状图)
        """
        try:
            if len(prices) < max(fast, slow, signal):
                logger.warning("价格数据长度不足以计算MACD")
                empty_series = pd.Series(index=prices.index, dtype=float)
                return empty_series, empty_series, empty_series

            ema_fast = prices.ewm(span=fast).mean()
            ema_slow = prices.ewm(span=slow).mean()
            macd_line = ema_fast - ema_slow
            signal_line = macd_line.ewm(span=signal).mean()
            histogram = macd_line - signal_line

            return macd_line.fillna(0), signal_line.fillna(0), histogram.fillna(0)

        except Exception as e:
            logger.error(f"计算MACD失败: {e}")
            empty_series = pd.Series(index=prices.index, dtype=float).fillna(0)
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_bollinger_bands(
        prices: pd.Series, period: int = 20, std_dev: float = 2.0
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """
        计算布林带

        Args:
            prices: 价格序列
            period: 移动平均周期
            std_dev: 标准差倍数

        Returns:
            (上轨, 中轨, 下轨)
        """
        try:
            if len(prices) < period:
                logger.warning("价格数据长度不足以计算布林带")
                empty_series = pd.Series(index=prices.index, dtype=float)
                return empty_series, empty_series, empty_series

            middle_band = prices.rolling(window=period).mean()
            std = prices.rolling(window=period).std()
            upper_band = middle_band + (std * std_dev)
            lower_band = middle_band - (std * std_dev)

            return (upper_band.bfill(), middle_band.bfill(), lower_band.bfill())

        except Exception as e:
            logger.error(f"计算布林带失败: {e}")
            empty_series = pd.Series(index=prices.index, dtype=float)
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_moving_averages(prices: pd.Series, windows: list[int]) -> dict[str, pd.Series]:
        """
        计算多个周期的移动平均线

        Args:
            prices: 价格序列
            windows: 移动平均周期列表

        Returns:
            移动平均线字典
        """
        try:
            ma_dict = {}
            for window in windows:
                if len(prices) >= window:
                    ma_dict[f"ma_{window}"] = prices.rolling(window=window).mean().bfill()
                else:
                    logger.warning(f"数据长度不足以计算MA{window}")
                    ma_dict[f"ma_{window}"] = pd.Series(index=prices.index, dtype=float)

            return ma_dict

        except Exception as e:
            logger.error(f"计算移动平均线失败: {e}")
            return {f"ma_{w}": pd.Series(index=prices.index, dtype=float) for w in windows}

    @staticmethod
    def calculate_volatility(
        prices: pd.Series, windows: list[int], method: str = "std"
    ) -> dict[str, pd.Series]:
        """
        计算波动率指标

        Args:
            prices: 价格序列
            windows: 计算窗口列表
            method: 计算方法 ("std", "parkinson", "garman_klass")

        Returns:
            波动率指标字典
        """
        try:
            volatility_dict = {}
            returns = prices.pct_change()

            for window in windows:
                if len(returns) >= window:
                    if method == "std":
                        vol = returns.rolling(window=window).std()
                    else:
                        # 简化实现，实际可扩展其他波动率计算方法
                        vol = returns.rolling(window=window).std()

                    volatility_dict[f"volatility_{window}"] = vol.fillna(0)
                else:
                    logger.warning(f"数据长度不足以计算{window}期波动率")
                    volatility_dict[f"volatility_{window}"] = pd.Series(
                        index=prices.index, dtype=float
                    ).fillna(0)

            return volatility_dict

        except Exception as e:
            logger.error(f"计算波动率失败: {e}")
            return {
                f"volatility_{w}": pd.Series(index=prices.index, dtype=float).fillna(0)
                for w in windows
            }


class FeatureEngineering:
    """特征工程工具类"""

    @staticmethod
    def create_lag_features(
        data: pd.DataFrame, columns: list[str], lags: list[int]
    ) -> pd.DataFrame:
        """
        创建滞后特征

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
                    logger.warning(f"列 {col} 不存在，跳过")
                    continue

                for lag in lags:
                    lag_col_name = f"{col}_lag_{lag}"
                    result_data[lag_col_name] = data[col].shift(lag)

            return result_data

        except Exception as e:
            logger.error(f"创建滞后特征失败: {e}")
            return data.copy()

    @staticmethod
    def create_rolling_features(
        data: pd.DataFrame,
        columns: list[str],
        windows: list[int],
        functions: list[str] = None,
    ) -> pd.DataFrame:
        """
        创建滚动窗口特征

        Args:
            data: 原始数据
            columns: 需要创建滚动特征的列
            windows: 滚动窗口大小列表
            functions: 聚合函数列表

        Returns:
            包含滚动特征的数据框
        """
        if functions is None:
            functions = ["mean", "std", "min", "max"]
        try:
            result_data = data.copy()

            for col in columns:
                if col not in data.columns:
                    logger.warning(f"列 {col} 不存在，跳过")
                    continue

                for window in windows:
                    if len(data) < window:
                        logger.warning(f"数据长度不足以计算{window}期滚动特征")
                        continue

                    rolling_obj = data[col].rolling(window=window)

                    for func in functions:
                        try:
                            feature_name = f"{col}_rolling_{window}_{func}"
                            if hasattr(rolling_obj, func):
                                result_data[feature_name] = getattr(rolling_obj, func)().fillna(0)
                            else:
                                logger.warning(f"不支持的聚合函数: {func}")
                        except Exception as func_e:
                            logger.error(f"计算滚动特征 {feature_name} 失败: {func_e}")

            return result_data

        except Exception as e:
            logger.error(f"创建滚动特征失败: {e}")
            return data.copy()

    @staticmethod
    def create_ratio_features(
        data: pd.DataFrame,
        numerator_cols: list[str],
        denominator_cols: list[str],
        suffix: str = "ratio",
    ) -> pd.DataFrame:
        """
        创建比率特征

        Args:
            data: 原始数据
            numerator_cols: 分子列
            denominator_cols: 分母列
            suffix: 特征名后缀

        Returns:
            包含比率特征的数据框
        """
        try:
            result_data = data.copy()

            for num_col in numerator_cols:
                for den_col in denominator_cols:
                    if num_col not in data.columns or den_col not in data.columns:
                        continue

                    ratio_name = f"{num_col}_{den_col}_{suffix}"
                    # 避免除零错误
                    denominator = data[den_col].replace(0, np.nan)
                    result_data[ratio_name] = (data[num_col] / denominator).fillna(0)

            return result_data

        except Exception as e:
            logger.error(f"创建比率特征失败: {e}")
            return data.copy()

    @staticmethod
    def detect_anomalies(
        data: pd.Series,
        method: str = "zscore",
        threshold: float = 3.0,
        window: int | None = None,
    ) -> pd.Series:
        """
        异常值检测

        Args:
            data: 数据序列
            method: 检测方法 ("zscore", "iqr", "isolation")
            threshold: 异常值阈值
            window: 滚动窗口（用于动态阈值）

        Returns:
            异常值标记序列（1为异常，0为正常）
        """
        try:
            if method == "zscore":
                if window:
                    # 滚动Z-score
                    rolling_mean = data.rolling(window=window).mean()
                    rolling_std = data.rolling(window=window).std()
                    z_scores = abs((data - rolling_mean) / rolling_std)
                else:
                    # 全局Z-score
                    z_scores = abs((data - data.mean()) / data.std())

                anomalies = (z_scores > threshold).astype(int)

            elif method == "iqr":
                if window:
                    # 滚动IQR
                    q1 = data.rolling(window=window).quantile(0.25)
                    q3 = data.rolling(window=window).quantile(0.75)
                    iqr = q3 - q1
                    lower_bound = q1 - 1.5 * iqr
                    upper_bound = q3 + 1.5 * iqr
                else:
                    # 全局IQR
                    q1, q3 = data.quantile([0.25, 0.75])
                    iqr = q3 - q1
                    lower_bound = q1 - 1.5 * iqr
                    upper_bound = q3 + 1.5 * iqr

                anomalies = ((data < lower_bound) | (data > upper_bound)).astype(int)

            else:
                logger.warning(f"不支持的异常检测方法: {method}")
                anomalies = pd.Series(0, index=data.index)

            return anomalies.fillna(0)

        except Exception as e:
            logger.error(f"异常值检测失败: {e}")
            return pd.Series(0, index=data.index)


class DataPreprocessing:
    """数据预处理工具类"""

    @staticmethod
    def handle_missing_values(
        data: pd.DataFrame, method: str = "forward_fill", columns: list[str] | None = None
    ) -> pd.DataFrame:
        """
        处理缺失值

        Args:
            data: 原始数据
            method: 处理方法 ("forward_fill", "backward_fill", "interpolate", "drop", "zero")
            columns: 指定处理的列，None表示所有列

        Returns:
            处理后的数据
        """
        try:
            result_data = data.copy()
            target_columns = columns if columns else data.columns

            for col in target_columns:
                if col not in data.columns:
                    continue

                if method == "forward_fill":
                    result_data[col] = result_data[col].fillna(method="ffill")
                elif method == "backward_fill":
                    result_data[col] = result_data[col].fillna(method="bfill")
                elif method == "interpolate":
                    result_data[col] = result_data[col].interpolate()
                elif method == "zero":
                    result_data[col] = result_data[col].fillna(0)
                elif method == "drop":
                    result_data = result_data.dropna(subset=[col])
                else:
                    logger.warning(f"不支持的缺失值处理方法: {method}")

            return result_data

        except Exception as e:
            logger.error(f"处理缺失值失败: {e}")
            return data.copy()

    @staticmethod
    def normalize_features(
        data: pd.DataFrame, columns: list[str], method: str = "zscore"
    ) -> tuple[pd.DataFrame, dict[str, dict[str, float]]]:
        """
        特征标准化

        Args:
            data: 原始数据
            columns: 需要标准化的列
            method: 标准化方法 ("zscore", "minmax", "robust")

        Returns:
            (标准化后的数据, 标准化参数)
        """
        try:
            result_data = data.copy()
            normalization_params = {}

            for col in columns:
                if col not in data.columns:
                    continue

                if method == "zscore":
                    mean_val = data[col].mean()
                    std_val = data[col].std()
                    if std_val > 0:
                        result_data[col] = (data[col] - mean_val) / std_val
                        normalization_params[col] = {"mean": mean_val, "std": std_val}
                    else:
                        logger.warning(f"列 {col} 标准差为0，跳过标准化")
                        normalization_params[col] = {"mean": mean_val, "std": 1.0}

                elif method == "minmax":
                    min_val = data[col].min()
                    max_val = data[col].max()
                    if max_val > min_val:
                        result_data[col] = (data[col] - min_val) / (max_val - min_val)
                        normalization_params[col] = {"min": min_val, "max": max_val}
                    else:
                        logger.warning(f"列 {col} 最大值等于最小值，跳过标准化")
                        normalization_params[col] = {"min": min_val, "max": min_val + 1}

                elif method == "robust":
                    median_val = data[col].median()
                    mad_val = (data[col] - median_val).abs().median()
                    if mad_val > 0:
                        result_data[col] = (data[col] - median_val) / mad_val
                        normalization_params[col] = {"median": median_val, "mad": mad_val}
                    else:
                        logger.warning(f"列 {col} MAD为0，跳过标准化")
                        normalization_params[col] = {"median": median_val, "mad": 1.0}

                else:
                    logger.warning(f"不支持的标准化方法: {method}")

            return result_data, normalization_params

        except Exception as e:
            logger.error(f"特征标准化失败: {e}")
            return data.copy(), {}

    @staticmethod
    def split_time_series(
        data: pd.DataFrame,
        train_ratio: float = 0.7,
        val_ratio: float = 0.15,
        test_ratio: float = 0.15,
        time_column: str | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        时间序列数据分割

        Args:
            data: 原始数据
            train_ratio: 训练集比例
            val_ratio: 验证集比例
            test_ratio: 测试集比例
            time_column: 时间列名，None表示使用索引

        Returns:
            (训练集, 验证集, 测试集)
        """
        try:
            # 验证比例总和
            total_ratio = train_ratio + val_ratio + test_ratio
            if abs(total_ratio - 1.0) > 1e-6:
                logger.warning(f"比例总和不等于1.0: {total_ratio}，将自动调整")
                train_ratio /= total_ratio
                val_ratio /= total_ratio
                test_ratio /= total_ratio

            # 按时间排序
            if time_column and time_column in data.columns:
                sorted_data = data.sort_values(time_column)
            else:
                sorted_data = data.sort_index()

            n_total = len(sorted_data)
            n_train = int(n_total * train_ratio)
            n_val = int(n_total * val_ratio)

            train_data = sorted_data.iloc[:n_train]
            val_data = sorted_data.iloc[n_train : n_train + n_val]
            test_data = sorted_data.iloc[n_train + n_val :]

            logger.info(
                f"数据分割完成 - 训练集: {len(train_data)}, 验证集: {len(val_data)}, "
                f"测试集: {len(test_data)}"
            )

            return train_data, val_data, test_data

        except Exception as e:
            logger.error(f"时间序列数据分割失败: {e}")
            # 返回原数据的副本作为训练集，空数据框作为验证集和测试集
            return data.copy(), pd.DataFrame(), pd.DataFrame()


class RiskMetrics:
    """风险指标计算工具类"""

    @staticmethod
    def calculate_var(
        returns: pd.Series, confidence_level: float = 0.05, method: str = "historical"
    ) -> float:
        """
        计算VaR (Value at Risk)

        Args:
            returns: 收益率序列
            confidence_level: 置信水平
            method: 计算方法 ("historical", "parametric")

        Returns:
            VaR值
        """
        try:
            if len(returns) == 0:
                return 0.0

            if method == "historical":
                var = returns.quantile(confidence_level)
            elif method == "parametric":
                mean_return = returns.mean()
                std_return = returns.std()
                from scipy import stats

                var = mean_return + std_return * stats.norm.ppf(confidence_level)
            else:
                logger.warning(f"不支持的VaR计算方法: {method}")
                var = returns.quantile(confidence_level)

            return float(var)

        except Exception as e:
            logger.error(f"计算VaR失败: {e}")
            return 0.0

    @staticmethod
    def calculate_max_drawdown(returns: pd.Series) -> dict[str, float]:
        """
        计算最大回撤

        Args:
            returns: 收益率序列

        Returns:
            包含最大回撤信息的字典
        """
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
                # 找到最大回撤的位置
                max_dd_idx = drawdown.idxmin()
                # 计算从开始回撤到恢复的时间
                drawdown_start = (
                    drawdown[:max_dd_idx][drawdown[:max_dd_idx] == 0].index[-1]
                    if len(drawdown[:max_dd_idx][drawdown[:max_dd_idx] == 0]) > 0
                    else drawdown.index[0]
                )
                recovery_idx = drawdown[max_dd_idx:][drawdown[max_dd_idx:] >= 0].index
                recovery_time = (
                    len(recovery_idx)
                    if len(recovery_idx) > 0
                    else len(drawdown) - drawdown.index.get_loc(max_dd_idx)
                )
                drawdown_duration = drawdown.index.get_loc(max_dd_idx) - drawdown.index.get_loc(
                    drawdown_start
                )
            else:
                drawdown_duration = 0
                recovery_time = 0

            return {
                "max_drawdown": float(max_drawdown),
                "drawdown_duration": int(drawdown_duration),
                "recovery_time": int(recovery_time),
            }

        except Exception as e:
            logger.error(f"计算最大回撤失败: {e}")
            return {"max_drawdown": 0.0, "drawdown_duration": 0, "recovery_time": 0}

    @staticmethod
    def calculate_sharpe_ratio(
        returns: pd.Series, risk_free_rate: float = 0.0, periods_per_year: int = 252
    ) -> float:
        """
        计算夏普比率

        Args:
            returns: 收益率序列
            risk_free_rate: 无风险利率（年化）
            periods_per_year: 每年的期数

        Returns:
            夏普比率
        """
        try:
            if len(returns) == 0 or returns.std() == 0:
                return 0.0

            excess_returns = returns - risk_free_rate / periods_per_year
            sharpe_ratio = excess_returns.mean() / returns.std() * np.sqrt(periods_per_year)

            return float(sharpe_ratio)

        except Exception as e:
            logger.error(f"计算夏普比率失败: {e}")
            return 0.0

    @staticmethod
    def calculate_sortino_ratio(
        returns: pd.Series, target_return: float = 0.0, periods_per_year: int = 252
    ) -> float:
        """
        计算索提诺比率

        Args:
            returns: 收益率序列
            target_return: 目标收益率
            periods_per_year: 每年的期数

        Returns:
            索提诺比率
        """
        try:
            if len(returns) == 0:
                return 0.0

            excess_returns = returns - target_return / periods_per_year
            downside_returns = excess_returns[excess_returns < 0]

            if len(downside_returns) == 0:
                return float("inf")  # 没有下行风险

            downside_deviation = downside_returns.std()
            if downside_deviation == 0:
                return float("inf")

            sortino_ratio = excess_returns.mean() / downside_deviation * np.sqrt(periods_per_year)

            return float(sortino_ratio)

        except Exception as e:
            logger.error(f"计算索提诺比率失败: {e}")
            return 0.0


class ModelUtils:
    """模型工具函数"""

    @staticmethod
    def validate_training_data(data: dict[str, Any]) -> tuple[bool, list[str]]:
        """
        验证训练数据格式

        Args:
            data: 训练数据字典

        Returns:
            (是否有效, 错误信息列表)
        """
        errors = []

        try:
            # 检查必要字段
            required_fields = ["features", "labels"]
            for field in required_fields:
                if field not in data:
                    errors.append(f"缺少必要字段: {field}")

            # 检查数据类型和形状
            if "features" in data:
                features = data["features"]
                if not isinstance(features, pd.DataFrame | np.ndarray):
                    errors.append("features必须是DataFrame或ndarray")
                elif len(features) == 0:
                    errors.append("features不能为空")

            if "labels" in data:
                labels = data["labels"]
                if not isinstance(labels, pd.Series | np.ndarray):
                    errors.append("labels必须是Series或ndarray")
                elif len(labels) == 0:
                    errors.append("labels不能为空")

            # 检查数据长度一致性
            if "features" in data and "labels" in data:
                if len(data["features"]) != len(data["labels"]):
                    errors.append("features和labels长度不一致")

            return len(errors) == 0, errors

        except Exception as e:
            errors.append(f"数据验证异常: {e}")
            return False, errors

    @staticmethod
    def format_training_result(
        success: bool,
        metrics: dict[str, float],
        model_path: str = "",
        training_time: float = 0.0,
        additional_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        格式化训练结果

        Args:
            success: 训练是否成功
            metrics: 评估指标
            model_path: 模型保存路径
            training_time: 训练时间
            additional_info: 额外信息

        Returns:
            格式化的训练结果
        """
        try:
            result = {
                "success": success,
                "metrics": metrics if metrics else {},
                "model_path": model_path,
                "training_time": training_time,
                "timestamp": pd.Timestamp.now().isoformat(),
            }

            if additional_info:
                result.update(additional_info)

            return result

        except Exception as e:
            logger.error(f"格式化训练结果失败: {e}")
            return {
                "success": False,
                "metrics": {},
                "model_path": "",
                "training_time": 0.0,
                "error": str(e),
            }

    @staticmethod
    def calculate_feature_importance(model: Any, feature_names: list[str]) -> dict[str, float]:
        """
        计算特征重要性

        Args:
            model: 训练好的模型
            feature_names: 特征名称列表

        Returns:
            特征重要性字典
        """
        try:
            importance_dict = {}

            # 尝试不同的特征重要性获取方法
            if hasattr(model, "feature_importances_"):
                # 树模型
                importances = model.feature_importances_
                for name, importance in zip(feature_names, importances, strict=False):
                    importance_dict[name] = float(importance)

            elif hasattr(model, "coef_"):
                # 线性模型
                coefficients = model.coef_
                if coefficients.ndim == 1:
                    for name, coef in zip(feature_names, coefficients, strict=False):
                        importance_dict[name] = float(abs(coef))
                else:
                    # 多分类情况，取平均
                    avg_coef = np.mean(np.abs(coefficients), axis=0)
                    for name, coef in zip(feature_names, avg_coef, strict=False):
                        importance_dict[name] = float(coef)

            else:
                logger.warning("模型不支持特征重要性计算")
                # 返回均匀重要性
                uniform_importance = 1.0 / len(feature_names)
                for name in feature_names:
                    importance_dict[name] = uniform_importance

            return importance_dict

        except Exception as e:
            logger.error(f"计算特征重要性失败: {e}")
            # 返回均匀重要性
            uniform_importance = 1.0 / len(feature_names) if feature_names else 0.0
            return {name: uniform_importance for name in feature_names}


# 便捷函数
def safe_divide(
    numerator: float | pd.Series, denominator: float | pd.Series, default: float = 0.0
) -> float | pd.Series:
    """安全除法，避免除零错误"""
    try:
        if isinstance(denominator, pd.Series):
            result = numerator / denominator.replace(0, np.nan)
            return result.fillna(default)
        else:
            return numerator / denominator if denominator != 0 else default
    except (ZeroDivisionError, TypeError, ValueError):
        return default


def ensure_series(data: list | np.ndarray | pd.Series, index: pd.Index | None = None) -> pd.Series:
    """确保数据为pandas Series格式"""
    try:
        if isinstance(data, pd.Series):
            return data
        elif isinstance(data, list | np.ndarray):
            return pd.Series(data, index=index)
        else:
            return pd.Series([data], index=index)
    except (TypeError, ValueError):
        return pd.Series(dtype=float)


def log_execution_time(func):
    """装饰器：记录函数执行时间"""
    import functools
    import time

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time
            logger.info(f"{func.__name__} 执行时间: {execution_time:.4f}秒")
            return result
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"{func.__name__} 执行失败 (耗时: {execution_time:.4f}秒): {e}")
            raise

    return wrapper


# 导出的公共接口
__all__ = [
    "IndicatorType",
    "IndicatorConfig",
    "TechnicalIndicators",
    "FeatureEngineering",
    "DataPreprocessing",
    "RiskMetrics",
    "ModelUtils",
    "safe_divide",
    "ensure_series",
    "log_execution_time",
]
