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

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.path_settings import resolve_data_dir

# 全局实例变量（单例模式）
_unified_data_manager_instance = None


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


class StockDataLoader:
    """兼容性加载器（测试 patch 点）：统一股票数据加载入口。

    约束：薄封装，仅做委托，禁止引入新业务规则。
    """

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_stock_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class IndexDataLoader:
    """兼容性加载器（测试 patch 点）：统一指数数据加载入口。"""

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_index_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class FundDataLoader:
    """兼容性加载器（测试 patch 点）：向后兼容的资金数据 DataFrame 入口。

    说明：系统内部更推荐通过 `get_fund_data()` 获取分类型字典；该类仅用于
    支撑 legacy 测试/调用方期望的 “load_data -> DataFrame” 模式。
    """

    def __init__(self, manager: "UnifiedDataManager"):
        self._manager = manager

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        fund_data = self._manager.get_fund_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )
        if not fund_data:
            return pd.DataFrame()

        for value in fund_data.values():
            if isinstance(value, pd.DataFrame) and not value.empty:
                return value

        return pd.DataFrame()




class UnifiedDataManagerIndicatorsMixin:
    # Type-only contract for mixin composition (avoid mypy attr-defined noise).
    logger: Any
    base_path: Path

    if TYPE_CHECKING:
        def load_stock_data(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            frequency: str = ...,
            source: str | None = ...,
            use_cache: bool = ...,
            force_refresh: bool = ...,
            **kwargs: Any,
        ) -> pd.DataFrame | None: ...

        def load_index_data(
            self,
            symbol: str,
            start_date: str | None = ...,
            end_date: str | None = ...,
            frequency: str = ...,
            source: str | None = ...,
            use_cache: bool = ...,
            force_refresh: bool = ...,
            **kwargs: Any,
        ) -> pd.DataFrame | None: ...

        def _ensure_series(self, value: Any) -> pd.Series: ...
        def _get_indicator_calculator(self) -> Any: ...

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
        indicator_configs: dict[str, Any] | None = None,
        **kwargs,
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
            return self.load_stock_data(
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

        except Exception as e:
            self.logger.error(f"获取股票数据失败 {symbol}: {e}")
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

        except Exception as e:
            self.logger.error(f"获取指数数据失败 {symbol}: {e}")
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

        except Exception as e:
            self.logger.error(f"获取可用代码列表失败: {e}")
            return []

    def get_data_info(self, symbol: str, data_type: str = "stock") -> dict[str, Any]:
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
            info = {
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

            except Exception as e:
                self.logger.warning(f"获取数据详细信息失败 {symbol}: {e}")

            return info

        except Exception as e:
            self.logger.error(f"获取数据信息失败 {symbol}: {e}")
            return {}

    def add_technical_indicators(
        self,
        data: pd.DataFrame,
        indicator_configs: dict[str, Any] | None = None,
        **kwargs: Any,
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

            # 优先使用服务注册机制（如可用）
            try:
                from share.di import get_global_registry

                registry = get_global_registry()
                indicators_service = registry.get_service("technical_indicators_service")
                if indicators_service and hasattr(indicators_service, "get_technical_indicators"):
                    return indicators_service.get_technical_indicators(data, configs)
            except Exception:
                pass

            # 不再回退导入 zcore（zinfra -> zcore 分层违规）；由上层注册
            # share.di 的 `technical_indicators_service` 来提供实现。
            self.logger.warning(
                "technical_indicators_service 未注册，返回原始数据",
            )
            return data

        except Exception as e:
            self.logger.error(f"添加技术指标失败: {e}")
            return data

    def calculate_sma(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算简单移动平均线（兼容 period/window 口径）"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_sma"):
                return calculator.calculate_sma(series, window=period)
        except TypeError:
            # 兼容 span/period 不同参数名
            return (
                calculator.calculate_sma(series, period=period)
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except Exception as e:
            self.logger.error(f"SMA 计算失败: {e}")
        return pd.Series(dtype=float, index=series.index)

    def calculate_ema(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算指数移动平均线"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_ema"):
                return calculator.calculate_ema(series, span=period)
        except TypeError:
            return (
                calculator.calculate_ema(series, period=period)
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except Exception as e:
            self.logger.error(f"EMA 计算失败: {e}")
        # 最小回退实现
        try:
            return series.ewm(span=period).mean()
        except Exception:
            return pd.Series(dtype=float, index=series.index)

    def calculate_rsi(
        self, data: pd.DataFrame | pd.Series, period: int = 14, column: str = "close"
    ) -> pd.Series:
        """计算 RSI 指标"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_rsi"):
                return calculator.calculate_rsi(series, period=period)
        except Exception as e:
            self.logger.error(f"RSI 计算失败: {e}")
        # 简单回退实现
        try:
            delta = series.diff()
            gain = delta.where(delta > 0, 0.0)
            loss = (-delta.where(delta < 0, 0.0)).fillna(0.0)
            avg_gain = gain.rolling(window=period, min_periods=period).mean()
            avg_loss = loss.rolling(window=period, min_periods=period).mean()
            rs = avg_gain / (avg_loss + 1e-12)
            return 100.0 - (100.0 / (1.0 + rs))
        except Exception:
            return pd.Series(dtype=float, index=series.index)
