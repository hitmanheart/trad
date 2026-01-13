"""训练工具适配器

为training_utils.py中的技术指标功能提供适配器，
实现与 indicators 系统的无缝集成。
"""

import json
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .bb import BB
from .roc import ROC
from .rsi import RSI
from .sma import SMA

logger = logging.getLogger(__name__)
_CALCULATION_FALLBACKS: Counter[str] = Counter()


def _legacy_fallback_counters_path() -> Path:
    """本地证据落盘路径（best-effort，不作为生产逻辑依赖）。"""
    try:
        from config.path_manager import get_path_manager

        return get_path_manager().get_runtime_dir() / "legacy_fallback_counters.json"
    except Exception:
        return Path("runtime_data") / "legacy_fallback_counters.json"


def _update_legacy_fallback_evidence(*, module_key: str, counters: dict[str, int]) -> None:
    """把 fallback 计数落盘到 runtime_data（原子写入；失败不影响主流程）。"""
    try:
        path = _legacy_fallback_counters_path()
        existing: dict[str, Any] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    existing = raw
            except Exception:
                existing = {}

        raw_modules = existing.get("modules")
        modules = dict(raw_modules) if isinstance(raw_modules, dict) else {}
        modules[module_key] = {str(k): int(v) for k, v in dict(counters).items()}

        payload: dict[str, Any] = {
            "generated_at": datetime.now().isoformat(),
            "schema_version": 1,
            "modules": modules,
        }

        from zinfra.utils.atomic_file_writer import AtomicFileWriter

        AtomicFileWriter(backup=False).write_json_atomic(
            str(path),
            payload,
            indent=2,
            backup=False,
        )
    except Exception:
        # 证据写入失败不应影响训练/选股语义
        return


def get_calculation_fallback_counts() -> dict[str, int]:
    """用于治理/证据：返回当前进程内累计的降级计数。"""
    return {str(k): int(v) for k, v in dict(_CALCULATION_FALLBACKS).items()}


def reset_calculation_fallback_counts() -> None:
    """用于测试/隔离：清空当前进程内累计的降级计数。"""
    _CALCULATION_FALLBACKS.clear()


def _record_calculation_fallback(func_name: str, exc: Exception) -> None:
    _CALCULATION_FALLBACKS[func_name] += 1
    count = _CALCULATION_FALLBACKS[func_name]
    # 证据化：把“静默降级/跳过”的计数落盘，供后续治理闭环消费（best-effort）。
    if count == 1 or (count % 10 == 0):
        _update_legacy_fallback_evidence(
            module_key="indicators.training_adapter.calculation_fallbacks",
            counters=get_calculation_fallback_counts(),
        )
    if count == 1:
        logger.warning(
            'TechnicalIndicators.%s 计算失败，已降级为空结果（首次告警）：%s',
            func_name,
            exc,
        )
    else:
        logger.debug(
            'TechnicalIndicators.%s 计算失败，已降级为空结果（累计=%d）：%s',
            func_name,
            count,
            exc,
        )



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
    """技术指标计算工具类 - 适配器模式"""

    @staticmethod
    def _to_series(prices: Any) -> pd.Series:
        """宽容地把输入转成 Series，兼容标量/列表/ndarray。"""
        if isinstance(prices, pd.DataFrame):
            if "close" in prices.columns:
                return prices["close"]
            # 取第一个列作为价格列
            first_col = prices.columns[0]
            return prices[first_col]
        if isinstance(prices, pd.Series):
            return prices
        try:
            return pd.Series(prices)
        except Exception:
            return pd.Series([prices])

    @staticmethod
    def calculate_rsi(prices: pd.Series, period: int = 14, *, strict: bool = False) -> pd.Series:
        """计算RSI指标"""
        try:
            series = TechnicalIndicators._to_series(prices)
            clean = pd.to_numeric(series, errors="coerce")
            data = pd.DataFrame({"close": clean.fillna(method="ffill").fillna(0.0)})
            rsi_indicator = RSI(period=period)
            result = rsi_indicator.calculate(data)
            key = f"rsi_{period}"
            return result.get(key, result.get("rsi", pd.Series(dtype=float, index=prices.index)))
        except Exception as e:
            if strict:
                raise
            _record_calculation_fallback("calculate_rsi", e)
            return pd.Series(dtype=float, index=getattr(prices, "index", None))

    @staticmethod
    def calculate_macd(
        prices: pd.Series,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
        *,
        strict: bool = False,
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """计算MACD指标"""
        try:
            series = TechnicalIndicators._to_series(prices)
            clean = pd.to_numeric(series, errors="coerce").fillna(method="ffill").fillna(0.0)
            # 计算快速和慢速EMA
            ema_fast = clean.ewm(span=fast).mean()
            ema_slow = clean.ewm(span=slow).mean()

            # MACD线
            macd_line = ema_fast - ema_slow

            # 信号线
            signal_line = macd_line.ewm(span=signal).mean()

            # 柱状图
            histogram = macd_line - signal_line

            return macd_line, signal_line, histogram
        except Exception as e:
            if strict:
                raise
            _record_calculation_fallback("calculate_macd", e)
            empty_series = pd.Series(dtype=float, index=getattr(prices, "index", None))
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_bollinger_bands(
        prices: pd.Series,
        period: int = 20,
        std_dev: float = 2.0,
        *,
        window: int | None = None,
        num_std: float | None = None,
        strict: bool = False,
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """计算布林带指标"""
        try:
            if window is not None:
                period = int(window)
            if num_std is not None:
                std_dev = float(num_std)

            series = TechnicalIndicators._to_series(prices)
            clean = pd.to_numeric(series, errors="coerce")
            data = pd.DataFrame({"close": clean.fillna(method="ffill").fillna(0.0)})
            num_std_value = float(std_dev)
            num_std_label = f"{num_std_value:.1f}"
            bb_indicator = BB(window=period, num_std=num_std_value)
            result = bb_indicator.calculate(data)
            upper_key = f"bb_upper_{period}_{num_std_label}"
            middle_key = f"bb_middle_{period}_{num_std_label}"
            lower_key = f"bb_lower_{period}_{num_std_label}"
            empty_series = pd.Series(dtype=float, index=prices.index)
            return (
                result.get(upper_key, empty_series),
                result.get(middle_key, empty_series),
                result.get(lower_key, empty_series),
            )
        except Exception as e:
            if strict:
                raise
            _record_calculation_fallback("calculate_bollinger_bands", e)
            empty_series = pd.Series(dtype=float, index=getattr(prices, "index", None))
            return empty_series, empty_series, empty_series

    @staticmethod
    def calculate_moving_averages(prices: pd.Series, windows: list[int]) -> dict[str, pd.Series]:
        """计算多周期移动平均线"""
        try:
            data = pd.DataFrame({"close": prices})
            result = {}

            for window in windows:
                sma_indicator = SMA(period=window)
                ma_result = sma_indicator.calculate(data)
                # 保持向后兼容性：使用 bfill() 填充前面的 NaN 值，并重置 name 属性
                ma_series = ma_result[f"sma_{window}"].bfill()
                ma_series.name = None  # 重置 name 属性以匹配测试期望
                result[f"ma_{window}"] = ma_series

            return result
        except Exception as e:
            logger.error(f"计算移动平均线失败: {e}")
            return {f"ma_{w}": pd.Series(dtype=float, index=prices.index) for w in windows}

    @staticmethod
    def calculate_volatility(
        prices: pd.Series,
        windows: list[int],
        method: str = "std",
    ) -> dict[str, pd.Series]:
        """计算多周期波动率"""
        try:
            result = {}

            for window in windows:
                if method == "std":
                    volatility = prices.rolling(window=window).std()
                elif method == "atr":
                    # 简化的ATR计算（仅基于收盘价）
                    high_low = prices.rolling(window=2).max() - prices.rolling(window=2).min()
                    volatility = high_low.rolling(window=window).mean()
                else:
                    volatility = prices.rolling(window=window).std()

                result[f"volatility_{window}"] = volatility

            return result
        except Exception as e:
            logger.error(f"计算波动率失败: {e}")
            return {f"volatility_{w}": pd.Series(dtype=float, index=prices.index) for w in windows}

    @staticmethod
    def calculate_realized_volatility(prices: pd.Series, window: int = 20) -> pd.Series:
        """计算实现波动率（Realized Volatility）

        兼容口径：返回与输入 index 对齐的 Series，用于训练特征工程；
        这里采用 rolling std 的最小实现，避免引入新的业务口径假设。
        """
        try:
            if prices is None or len(prices) == 0:
                return pd.Series(dtype=float)

            if window <= 1:
                window = 2

            returns = prices.pct_change().fillna(0.0)
            realized_vol = returns.rolling(window=window, min_periods=1).std(ddof=0)
            return realized_vol.fillna(0.0)
        except Exception as e:
            logger.error(f"计算实现波动率失败: {e}")
            return pd.Series(dtype=float, index=getattr(prices, "index", None))

    @staticmethod
    def calculate_sma(data: pd.Series, window: int = 20, period: int | None = None) -> pd.Series:
        """计算简单移动平均线（兼容 period/window 参数）。"""
        try:
            period_val = int(period if period is not None else window)
            if period_val <= 0:
                period_val = 1
            df = pd.DataFrame({"close": data})
            sma_indicator = SMA(period=period_val)
            result = sma_indicator.calculate(df)
            key = f"sma_{period_val}"
            return result.get(
                key, result.get("sma", pd.Series(dtype=float, index=data.index))
            ).bfill()
        except Exception as e:
            logger.error(f"计算SMA失败: {e}")
            return pd.Series(dtype=float, index=data.index)

    @staticmethod
    def calculate_true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
        """计算真实波幅 (True Range)"""
        try:
            prev_close = close.shift(1)
            tr1 = high - low
            tr2 = (high - prev_close).abs()
            tr3 = (low - prev_close).abs()
            return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        except Exception as e:
            logger.error(f"计算True Range失败: {e}")
            return pd.Series(dtype=float, index=close.index)

    @staticmethod
    def calculate_atr(
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        period: int = 14,
    ) -> pd.Series:
        """计算ATR (Average True Range) - minimal pandas implementation."""
        try:
            tr = TechnicalIndicators.calculate_true_range(high, low, close)
            return tr.rolling(window=period, min_periods=1).mean()
        except Exception as e:
            logger.error(f"计算ATR失败: {e}")
            return pd.Series(dtype=float, index=close.index)

    @staticmethod
    def calculate_williams_r(
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        period: int = 14,
    ) -> pd.Series:
        """计算 Williams %R 指标（最小实现）"""
        try:
            highest_high = high.rolling(window=period, min_periods=1).max()
            lowest_low = low.rolling(window=period, min_periods=1).min()
            denom = (highest_high - lowest_low).replace(0, np.nan)
            williams_r = -100.0 * (highest_high - close) / denom
            return williams_r.fillna(0.0)
        except Exception as e:
            logger.error(f"计算Williams %R失败: {e}")
            return pd.Series(dtype=float, index=close.index)

    @staticmethod
    def calculate_volume_stability(volume: pd.Series, window: int = 30) -> pd.Series:
        """计算成交量稳定性（0~1，越大越稳定）"""
        try:
            if volume is None or len(volume) == 0:
                return pd.Series(dtype=float)

            if window <= 1:
                window = 2

            rolling_mean = volume.rolling(window=window, min_periods=1).mean()
            rolling_std = volume.rolling(window=window, min_periods=1).std(ddof=0)
            cv = rolling_std / (rolling_mean.abs() + 1e-12)
            stability = 1.0 / (1.0 + cv)
            return stability.clip(0.0, 1.0).fillna(0.0)
        except Exception as e:
            logger.error(f"计算成交量稳定性失败: {e}")
            return pd.Series(dtype=float, index=getattr(volume, "index", None))

    @staticmethod
    def calculate_trend_strength(data: pd.Series, period: int = 14) -> pd.Series:
        """计算趋势强度"""
        try:
            # 使用价格变化的方向性指标
            price_changes = data.diff()
            positive_changes = price_changes.where(price_changes > 0, 0)
            negative_changes = price_changes.where(price_changes < 0, 0).abs()

            avg_positive = positive_changes.rolling(window=period).mean()
            avg_negative = negative_changes.rolling(window=period).mean()

            # 趋势强度 = 正向变化 / (正向变化 + 负向变化)
            trend_strength = avg_positive / (avg_positive + avg_negative)
            return trend_strength.fillna(0.5)  # 中性值
        except Exception as e:
            logger.error(f"计算趋势强度失败: {e}")
            return pd.Series(0.5, index=data.index)

    @staticmethod
    def calculate_trend_consistency(
        data: pd.Series,
        window: int = 60,
        method: str = "hybrid",
        min_periods: int | None = None,
        outlier_threshold: float = 3.0,
    ) -> float:
        """计算趋势一致性指标

        趋势一致性衡量价格趋势在时间窗口内的稳定性和可靠性。
        与趋势强度不同，一致性关注趋势方向的稳定程度而非强度大小。

        Args:
            data: 价格序列（通常是收盘价）
            window: 计算窗口大小，默认60期
            method: 计算方法 ("direction", "regression", "hybrid")
                - "direction": 基于价格变化方向的一致性
                - "regression": 基于线性回归拟合度
                - "hybrid": 综合两种方法（推荐）
            min_periods: 最小有效期数，默认为window的一半
            outlier_threshold: 异常值检测阈值（标准差倍数）

        Returns:
            float: 趋势一致性评分（取最后一个有效窗口值），范围[0, 1]
                - 0.0: 完全不一致（随机波动）
                - 0.5: 中性（无明显趋势）
                - 1.0: 完全一致（单调趋势）

        Business Logic:
            - 用于AI交易引擎的特征工程
            - 帮助模型评估趋势的可靠性
            - 与trend_strength配合使用，提供更全面的趋势分析

        """
        try:
            if data.empty or len(data) < 2:
                logger.warning("数据不足，返回中性一致性值")
                return 0.5

            # 参数验证和默认值设置
            if not isinstance(window, int):
                raise TypeError(f"window 必须是 int，当前类型: {type(window).__name__}")
            if window <= 0:
                raise ValueError(f"window 必须为正整数，当前值: {window}")

            if window < 3:
                logger.warning(f"窗口大小过小 ({window})，调整为3")
                window = 3

            if min_periods is None:
                min_periods = max(window // 2, 3)

            # 异常值处理：使用滚动Z-score检测
            rolling_mean = data.rolling(window=min(window, len(data))).mean()
            rolling_std = data.rolling(window=min(window, len(data))).std()
            z_scores = np.abs((data - rolling_mean) / rolling_std)

            # 对异常值进行平滑处理
            cleaned_data = data.copy()
            outlier_mask = z_scores > outlier_threshold
            if outlier_mask.any():
                cleaned_data[outlier_mask] = rolling_mean[outlier_mask]
                logger.debug(f"检测到 {outlier_mask.sum()} 个异常值并进行平滑处理")

            # 根据方法选择计算逻辑
            if method == "direction":
                consistency = TechnicalIndicators._calculate_direction_consistency(
                    cleaned_data,
                    window,
                    min_periods,
                )
            elif method == "regression":
                consistency = TechnicalIndicators._calculate_regression_consistency(
                    cleaned_data,
                    window,
                    min_periods,
                )
            elif method == "hybrid":
                # 混合方法：结合方向一致性和回归拟合度
                dir_consistency = TechnicalIndicators._calculate_direction_consistency(
                    cleaned_data,
                    window,
                    min_periods,
                )
                reg_consistency = TechnicalIndicators._calculate_regression_consistency(
                    cleaned_data,
                    window,
                    min_periods,
                )
                # 加权平均：方向一致性权重0.6，回归拟合度权重0.4
                consistency = 0.6 * dir_consistency + 0.4 * reg_consistency
            else:
                raise ValueError(f"不支持的计算方法: {method}")

            # 确保结果在[0, 1]范围内
            consistency = pd.Series(np.clip(consistency, 0.0, 1.0), index=consistency.index)

            # 处理NaN值：用中性值填充
            consistency = consistency.fillna(0.5)

            # 对外返回全窗口平均一致性，并叠加“方向稳定性”惩罚：
            # - 单调趋势：窗口净变化方向高度一致 -> stability≈1
            # - 振荡序列：窗口净变化方向正负交替 -> stability≈0.5，从而降低最终一致性
            try:
                valid = consistency.dropna()
                if len(valid) == 0:
                    return 0.5

                mean_consistency = float(valid.mean())

                # 方向稳定性：统计窗口净变化方向（上/下）的主导比例
                def _net_change_sign(window_data: pd.Series) -> float:
                    if len(window_data) < min_periods:
                        return np.nan
                    delta = float(window_data.iloc[-1] - window_data.iloc[0])
                    if not np.isfinite(delta) or abs(delta) < 1e-12:
                        return 0.0
                    return 1.0 if delta > 0 else -1.0

                signs = cleaned_data.rolling(window=window, min_periods=min_periods).apply(
                    _net_change_sign,
                    raw=False,
                )
                valid_signs = signs.dropna()
                pos = int((valid_signs > 0).sum())
                neg = int((valid_signs < 0).sum())
                total = pos + neg
                stability = (max(pos, neg) / total) if total > 0 else 0.5

                return float(np.clip(mean_consistency * stability, 0.0, 1.0))
            except Exception:
                return 0.5

        except (ValueError, TypeError):
            # 参数校验类错误：应显式抛出，避免静默降级掩盖上游调用问题
            raise
        except Exception as e:
            logger.error(f"计算趋势一致性失败: {e}")
            return 0.5

    @staticmethod
    def _calculate_direction_consistency(
        data: pd.Series,
        window: int,
        min_periods: int,
    ) -> pd.Series:
        """基于价格变化方向计算一致性

        算法逻辑：
        1. 计算价格变化（diff）
        2. 确定主导趋势方向（上涨/下跌）
        3. 统计与主导方向一致的变化比例
        """
        try:
            # 计算价格变化
            price_changes = data.diff()

            def _rolling_direction_consistency(window_data):
                if len(window_data) < min_periods:
                    return np.nan

                # 过滤掉接近零的变化（噪声）
                threshold = window_data.std() * 0.1
                significant_changes = window_data[np.abs(window_data) > threshold]

                if len(significant_changes) < 2:
                    return 0.5  # 无显著变化，返回中性值

                # 确定主导方向
                positive_count = (significant_changes > 0).sum()
                negative_count = (significant_changes < 0).sum()
                total_count = len(significant_changes)

                # 计算主导方向的比例
                dominant_ratio = max(positive_count, negative_count) / total_count

                # 转换为一致性评分：比例越高，一致性越强
                return dominant_ratio

            # 滚动计算方向一致性
            consistency = price_changes.rolling(
                window=window,
                min_periods=min_periods,
            ).apply(_rolling_direction_consistency, raw=False)

            return consistency

        except Exception as e:
            logger.error(f"计算方向一致性失败: {e}")
            return pd.Series(0.5, index=data.index)

    @staticmethod
    def _calculate_regression_consistency(
        data: pd.Series,
        window: int,
        min_periods: int,
    ) -> pd.Series:
        """基于线性回归拟合度计算一致性

        算法逻辑：
        1. 对时间窗口内的价格进行线性回归
        2. 计算R²（决定系数）作为拟合度指标
        3. R²越高，趋势一致性越强
        """
        try:

            def _rolling_regression_consistency(window_data):
                if len(window_data) < min_periods:
                    return np.nan

                # 创建时间序列索引（0, 1, 2, ...）
                x = np.arange(len(window_data))
                y = window_data.values

                # 处理常数序列
                if np.std(y) < 1e-10:
                    return 0.5  # 常数序列，返回中性值

                # 线性回归计算
                try:
                    # 使用numpy的最小二乘法
                    A = np.vstack([x, np.ones(len(x))]).T
                    coeffs, residuals, rank, s = np.linalg.lstsq(A, y, rcond=None)

                    # 计算R²
                    y_pred = coeffs[0] * x + coeffs[1]
                    ss_res = np.sum((y - y_pred) ** 2)
                    ss_tot = np.sum((y - np.mean(y)) ** 2)

                    if ss_tot < 1e-10:
                        return 0.5  # 避免除零

                    r_squared = 1 - (ss_res / ss_tot)

                    # 确保R²在合理范围内
                    r_squared = max(0.0, min(1.0, r_squared))

                    return r_squared

                except np.linalg.LinAlgError:
                    return 0.5  # 线性代数计算失败，返回中性值

            # 滚动计算回归一致性
            consistency = data.rolling(
                window=window,
                min_periods=min_periods,
            ).apply(_rolling_regression_consistency, raw=False)

            return consistency

        except Exception as e:
            logger.error(f"计算回归一致性失败: {e}")
            return pd.Series(0.5, index=data.index)

    @staticmethod
    def calculate_momentum(data: pd.Series, period: int = 10) -> pd.Series:
        """计算动量指标"""
        try:
            momentum = data.diff(period)
            return momentum
        except Exception as e:
            logger.error(f"计算动量失败: {e}")
            return pd.Series(dtype=float, index=data.index)

    @staticmethod
    def calculate_roc(
        data: pd.Series,
        period: int = 12,
        periods: list[int] | None = None,
    ) -> pd.Series | dict[str, pd.Series]:
        """计算变化率指标"""
        try:
            if periods is None:
                # 单周期ROC
                df = pd.DataFrame({"close": data})
                roc_indicator = ROC(period=period)
                result = roc_indicator.calculate(df)
                key = f"roc_{period}"
                return result.get(key, result.get("roc", pd.Series(dtype=float, index=data.index)))
            # 多周期ROC
            df = pd.DataFrame({"close": data})
            roc_dict: dict[str, pd.Series] = {}

            for p in periods:
                roc_indicator = ROC(period=p)
                roc_result = roc_indicator.calculate(df)
                key = f"roc_{p}"
                roc_dict[key] = roc_result.get(
                    key, roc_result.get("roc", pd.Series(dtype=float, index=data.index))
                )

            return roc_dict
        except Exception as e:
            logger.error(f"计算ROC失败: {e}")
            if periods is None:
                return pd.Series(dtype=float, index=data.index)
            return {f"roc_{p}": pd.Series(dtype=float, index=data.index) for p in periods}

    @staticmethod
    def calculate_support_resistance_strength(
        *args: pd.Series,
        window: int = 20,
        threshold: float = 0.02,
    ) -> dict[str, pd.Series]:
        """计算支撑阻力强度

        兼容两种调用形态：
        - (close, window=...)：仅基于收盘价的近似口径
        - (high, low, close, window=...)：基于 OHLC 的口径（role_training_engines 使用）
        """
        try:
            _ = threshold  # 兼容保留：当前最小实现不使用阈值

            if len(args) == 1:
                prices = args[0]
                rolling_max = prices.rolling(window=window, center=True).max()
                rolling_min = prices.rolling(window=window, center=True).min()
                denom = (rolling_max - rolling_min) + 1e-12
                support_strength = 1 - ((prices - rolling_min) / denom)
                resistance_strength = (prices - rolling_min) / denom
                index = prices.index
            elif len(args) == 3:
                high, low, close = args
                rolling_high = high.rolling(window=window, center=True).max()
                rolling_low = low.rolling(window=window, center=True).min()
                denom = (rolling_high - rolling_low) + 1e-12
                support_strength = 1 - ((close - rolling_low) / denom)
                resistance_strength = (close - rolling_low) / denom
                index = close.index
            else:
                raise ValueError("calculate_support_resistance_strength expects 1 or 3 series args")

            support_strength = support_strength.clip(0, 1).reindex(index).fillna(0.5)
            resistance_strength = resistance_strength.clip(0, 1).reindex(index).fillna(0.5)
            return {
                "support_strength": support_strength,
                "resistance_strength": resistance_strength,
            }
        except Exception as e:
            logger.error(f"计算支撑阻力强度失败: {e}")
            fallback_index = args[0].index if args else None
            return {
                "support_strength": pd.Series(0.5, index=fallback_index),
                "resistance_strength": pd.Series(0.5, index=fallback_index),
            }


# 便捷函数
def safe_divide(
    numerator: float | pd.Series,
    denominator: float | pd.Series,
    default: float = 0.0,
) -> float | pd.Series:
    """安全除法，避免除零错误"""
    try:
        if isinstance(denominator, pd.Series):
            result = numerator / denominator.replace(0, np.nan)
            return result.fillna(default)
        return numerator / denominator if denominator != 0 else default
    except (ZeroDivisionError, TypeError, ValueError):
        return default


def ensure_series(data: list | np.ndarray | pd.Series, index: pd.Index | None = None) -> pd.Series:
    """确保数据为pandas Series格式"""
    try:
        if isinstance(data, pd.Series):
            return data
        if isinstance(data, list | np.ndarray):
            return pd.Series(data, index=index)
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
    "IndicatorConfig",
    "IndicatorType",
    "TechnicalIndicators",
    "ensure_series",
    "log_execution_time",
    "safe_divide",
]
