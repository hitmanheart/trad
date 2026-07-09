"""
文件路径：zinfra/persistence/unified_data_manager_indicators_mixin.py
文件名：unified_data_manager_indicators_mixin.py
主要职责：UnifiedDataManager 的拆分实现（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""


"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import logging
import os
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pandas as pd

from share.interfaces import IIndicatorCalculator
from zinfra.config.path_settings import resolve_data_dir

# 全局实例变量（单例模式）
JsonDict = dict[str, object]
JsonRows = list[Mapping[str, object]]


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


def _series_from_indicator_result(value: object, index: pd.Index) -> pd.Series:
    if isinstance(value, pd.Series):
        return value
    return pd.Series(value, index=index)


class UnifiedDataManagerIndicatorsMixin:
    # Type-only contract for mixin composition (avoid mypy attr-defined noise).
    logger: logging.Logger
    base_path: str

    if TYPE_CHECKING:
        def load_stock_data(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            frequency: str = ...,
            source: str | None = ...,
            with_indicators: bool = ...,
            indicator_configs: JsonRows | None = ...,
            use_cache: bool = ...,
            force_refresh: bool = ...,
            **kwargs: object,
        ) -> pd.DataFrame | None: ...

        def load_index_data(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            with_indicators: bool = ...,
            indicator_configs: JsonRows | None = ...,
            use_cache: bool = ...,
            force_refresh: bool = ...,
        ) -> pd.DataFrame | None: ...

        def _ensure_series(self, data: pd.DataFrame | pd.Series, column: str = ...) -> pd.Series: ...
        def _get_indicator_calculator(self) -> IIndicatorCalculator | None: ...

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        with_indicators: bool = False,
        indicator_configs: JsonDict | JsonRows | None = None,
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            with_indicators: 是否包含技术指标
            indicator_configs: 技术指标配置
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame，失败时返回None
        """
        try:
            _ = source
            _ = frequency
            start_date_str = _normalize_date_arg(start_date)
            end_date_str = _normalize_date_arg(end_date)
            load_stock_data = cast(Callable[..., pd.DataFrame | None], self.load_stock_data)
            return load_stock_data(
                symbol=symbol,
                start_date=start_date_str,
                end_date=end_date_str,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs
                if isinstance(indicator_configs, list)
                else None,
                use_cache=use_cache,
                force_refresh=force_refresh,
                **kwargs,
            )

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取股票数据失败 %s: %s", symbol, e)
            return None

    def get_index_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs,
    ) -> pd.DataFrame | None:
        """获取指数数据

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame，失败时返回None
        """
        try:
            _ = source
            _ = frequency
            start_date_str = _normalize_date_arg(start_date)
            end_date_str = _normalize_date_arg(end_date)
            return self.load_index_data(
                symbol=symbol,
                start_date=start_date_str,
                end_date=end_date_str,
                use_cache=use_cache,
                force_refresh=force_refresh,
                **kwargs,
            )

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取指数数据失败 %s: %s", symbol, e)
            return None

    @classmethod
    def get_data_path(cls, data_kind: str, asset_type: str, data_type: str) -> Path:
        """获取数据目录路径（脚本/索引器常用）。

        说明：路径 SSOT 由 `zinfra.config.path_settings.resolve_data_dir()` 提供。
        """
        return Path(resolve_data_dir()) / data_kind / asset_type / data_type

    def _get_legacy_symbol_csv_path(self, symbol: str, data_type: str = "stock") -> str:
        """旧口径：根据实例 base_path 推导 {symbol}.csv 的路径（仅用于旧逻辑/兼容）。"""
        return os.path.join(self.base_path, data_type, f"{symbol}.csv")

    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """获取可用的股票/指数代码列表

        Args:
            data_type: 数据类型

        Returns:
            可用代码列表
        """
        try:
            data_dir = os.path.join(self.base_path, data_type)
            if not os.path.exists(data_dir):
                return []

            symbols = []
            for file in os.listdir(data_dir):
                if file.endswith(".csv"):
                    symbols.append(file[:-4])  # 移除.csv后缀

            return sorted(symbols)

        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取可用代码列表失败: %s", e)
            return []

    def get_data_info(self, symbol: str, data_type: str = "stock") -> JsonDict:
        """获取数据信息

        Args:
            symbol: 股票/指数代码
            data_type: 数据类型

        Returns:
            数据信息字典
        """
        try:
            data_path = self._get_legacy_symbol_csv_path(symbol, data_type)
            if not os.path.exists(data_path):
                return {}

            # 获取文件基本信息
            stat = os.stat(data_path)
            info: JsonDict = {
                "symbol": symbol,
                "data_type": data_type,
                "file_path": data_path,
                "file_size": stat.st_size,
                "last_modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            }

            # 尝试获取数据行数和列数
            try:
                df = pd.read_csv(data_path, nrows=1)
                info["columns"] = list(df.columns)

                # 获取总行数（不加载全部数据）
                with open(data_path) as f:
                    info["row_count"] = sum(1 for _ in f) - 1  # 减去标题行

            except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning("获取数据详细信息失败 %s: %s", symbol, e)

            return info

        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取数据信息失败 %s: %s", symbol, e)
            return {}

    def add_technical_indicators(
        self,
        data: pd.DataFrame,
        indicator_configs: JsonDict | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        """添加技术指标

        Args:
            data: 原始数据
            indicator_configs: 技术指标配置

        Returns:
            包含技术指标的数据
        """
        try:
            _ = kwargs
            if data is None or data.empty:
                return data

            configs = indicator_configs or {
                "ma": {"periods": [5, 10, 20, 60]},
                "rsi": {"period": 14},
                "macd": {"fast": 12, "slow": 26, "signal": 9},
            }

            # 优先使用类型 key；指标服务不可用时保留本地适配器和原始数据保护。
            try:
                from zinfra.di.bootstrap import get_container

                container = get_container()
            except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                container = None

            if container is not None:
                try:
                    indicator_calculator = container.try_resolve(IIndicatorCalculator)
                except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                    indicator_calculator = None
                if indicator_calculator and hasattr(indicator_calculator, "calculate_indicators"):
                    return indicator_calculator.calculate_indicators(data, configs)

            # 兼容：若主 DI 未注册指标计算器，则尝试本地训练适配器（若实现可用）。
            # 说明：该路径不触达 zservices，不引入分层违规。
            try:
                calculator = self._get_indicator_calculator()
                if calculator and hasattr(calculator, "calculate_indicators"):
                    return calculator.calculate_indicators(data, configs)
            except (RuntimeError, TypeError, ValueError, AttributeError):
                pass

            # 不再回退导入 zcore（zinfra -> zcore 分层违规）；由上层通过 container 注册提供实现。
            self.logger.warning(
                "IIndicatorCalculator 未注册，返回原始数据",
            )
            return data

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("添加技术指标失败: %s", e)
            return data

    def calculate_sma(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算简单移动平均线（兼容 period/window 口径）"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_sma"):
                return _series_from_indicator_result(
                    calculator.calculate_sma(series, period=period),
                    series.index,
                )
        except TypeError:
            # 兼容 span/period 不同参数名
            return (
                _series_from_indicator_result(
                    calculator.calculate_sma(series, period=period),
                    series.index,
                )
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except (RuntimeError, OSError, ValueError, AttributeError) as e:
            self.logger.error("SMA 计算失败: %s", e)
        return pd.Series(dtype=float, index=series.index)

    def calculate_ema(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算指数移动平均线"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_ema"):
                return _series_from_indicator_result(
                    calculator.calculate_ema(series, period=period),
                    series.index,
                )
        except TypeError:
            return (
                _series_from_indicator_result(
                    calculator.calculate_ema(series, period=period),
                    series.index,
                )
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except (RuntimeError, OSError, ValueError, AttributeError) as e:
            self.logger.error("EMA 计算失败: %s", e)
        # 最小回退实现
        try:
            return series.ewm(span=period).mean()
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return pd.Series(dtype=float, index=series.index)

    def calculate_rsi(
        self, data: pd.DataFrame | pd.Series, period: int = 14, column: str = "close"
    ) -> pd.Series:
        """计算 RSI 指标"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_rsi"):
                return _series_from_indicator_result(
                    calculator.calculate_rsi(series, period=period),
                    series.index,
                )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("RSI 计算失败: %s", e)
        # 简单回退实现
        try:
            delta = series.diff()
            gain = delta.where(delta > 0, 0.0)
            loss = (-delta.where(delta < 0, 0.0)).fillna(0.0)
            avg_gain = gain.rolling(window=period, min_periods=period).mean()
            avg_loss = loss.rolling(window=period, min_periods=period).mean()
            rs = avg_gain / (avg_loss + 1e-12)
            return 100.0 - (100.0 / (1.0 + rs))
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return pd.Series(dtype=float, index=series.index)
