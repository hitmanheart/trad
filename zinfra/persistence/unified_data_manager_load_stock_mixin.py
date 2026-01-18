"""
文件路径：zinfra/persistence/unified_data_manager_load_mixin.py
文件名：unified_data_manager_load_mixin.py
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
from typing import Any, TYPE_CHECKING

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.path_settings import resolve_data_dir

# 全局实例变量（单例模式）

if TYPE_CHECKING:
    from .unified_data_manager import UnifiedDataManager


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




class UnifiedDataManagerLoadStockMixin:
    if TYPE_CHECKING:
        base_path: str
        data_loader: Any
        logger: Any
        technical_indicators: Any

        def _preprocess_data(self, data: Any) -> Any: ...

    def _generate_cache_key(
        self,
        data_type: str,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> str:
        """生成缓存键（兼容测试与 legacy 调用）"""
        parts = [data_type or "data", symbol or "unknown"]
        if start_date:
            parts.append(str(start_date))
        if end_date:
            parts.append(str(end_date))
        if kwargs:
            parts.append(str(sorted(kwargs.items())))
        return "|".join(parts)

    def _ensure_series(self, data: pd.DataFrame | pd.Series, column: str = "close") -> pd.Series:
        """从 DataFrame/Series 提取 Series（用于指标计算）"""
        if isinstance(data, pd.Series):
            return data
        if isinstance(data, pd.DataFrame):
            if column in data.columns:
                return data[column]
            if len(data.columns) > 0:
                return data.iloc[:, 0]
        return pd.Series(dtype=float)

    def _get_indicator_calculator(self):
        """获取可用的技术指标计算器"""
        try:
            from indicators.training_adapter import TechnicalIndicators as AdapterIndicators

            return AdapterIndicators
        except Exception:
            pass

        try:
            from indicators.training_utils_adapter import TechnicalIndicators as UtilsIndicators

            return UtilsIndicators
        except Exception:
            self.logger.warning("技术指标模块不可用，返回空结果占位")
            return None

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        data_type: str = "stock",
        **kwargs,
    ) -> pd.DataFrame | None:
        """兼容性 patch 点：从底层数据源加载 DataFrame。

        约束：薄委托，不引入新业务规则；用于测试/legacy 调用方的 patch。
        """
        if not self.data_loader:
            return None

        # 优先走旧 load_* 接口（此前 load_stock_data/load_index_data 依赖此表面）
        if data_type == "stock":
            if hasattr(self.data_loader, "load_stock_data"):
                return self.data_loader.load_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            if hasattr(self.data_loader, "get_stock_data"):
                return self.data_loader.get_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            return None

        if data_type == "index":
            if hasattr(self.data_loader, "load_index_data"):
                return self.data_loader.load_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            if hasattr(self.data_loader, "get_index_data"):
                return self.data_loader.get_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            return None

        if data_type == "fund":
            # fund 可能返回 dict（多种资金数据）或 DataFrame（兼容模式）
            if hasattr(self.data_loader, "load_fund_data"):
                result = self.data_loader.load_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            elif hasattr(self.data_loader, "get_fund_data"):
                result = self.data_loader.get_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            else:
                return None

            if isinstance(result, pd.DataFrame):
                return result
            if isinstance(result, dict):
                for value in result.values():
                    if isinstance(value, pd.DataFrame) and not value.empty:
                        return value
            return None

        return None

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """加载股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            股票数据DataFrame，若无数据则返回None

        """
        try:
            data = None

            # 优先使用兼容性加载器（便于测试 patch）
            try:
                # 说明：
                # - 统一 patch 点：测试默认 patch `zinfra.persistence.unified_data_manager.StockDataLoader`；
                # - 这里通过运行时导入避免 module import 期循环依赖风险。
                from zinfra.persistence.unified_data_manager import (
                    StockDataLoader as LegacyStockDataLoader,
                )

                loader = (
                    LegacyStockDataLoader(self.data_loader)
                    if self.data_loader is not None
                    else LegacyStockDataLoader(None)
                )
                data = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            except Exception:
                data = None

            # 回退到底层数据源
            if data is None or getattr(data, "empty", False):
                data = self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="stock",
                )

            if data is None or data.empty:
                self.logger.warning(f"股票数据为空, 跳过保存: {symbol}")
                return None

            # 数据预处理
            data = self._preprocess_data(data)

            # 添加技术指标
            if with_indicators:
                if indicator_configs:
                    # 使用指定的指标配置
                    data = self.technical_indicators.calculate_indicators(
                        data,
                        indicator_configs,
                        symbol,
                        use_cache and not force_refresh,
                    )
                else:
                    # 添加基础指标
                    data = self.technical_indicators.add_basic_indicators(data)

            return data

        except Exception as e:
            self.logger.error(f"加载股票数据失败 {symbol}: {e}")
            return None

    def get_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        indicators: list[str] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """获取股票数据（兼容接口）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            indicators: 指标名称列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            股票数据DataFrame

        """
        # 转换指标配置
        indicator_configs = None
        if indicators:
            indicator_configs = [{"name": ind} for ind in indicators]

        return self.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=bool(indicators),
            indicator_configs=indicator_configs,
            use_cache=use_cache,
            force_refresh=force_refresh,
        )

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载数据（兼容接口）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            数据DataFrame

        """
        return self.get_data(symbol, start_date, end_date, **kwargs)

    def update_metadata(
        self,
        symbol: str,
        data_type: str,
        **kwargs,
    ) -> bool:
        """更新元数据
        Args:
            symbol: 股票代码
            data_type: 数据类型
            **kwargs: 其他参数

        Returns:
            是否更新成功

        """
        try:
            # 这里可以实现具体的元数据更新逻辑
            # 目前作为兼容接口返回True
            self.logger.debug(f"更新元数据 {symbol}, {data_type}")
            return True
        except Exception as e:
            self.logger.error(f"更新元数据失败 {e}")
            return False

    def load_stock_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
    ) -> dict[str, pd.DataFrame]:
        """批量加载股票池数据
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: DataFrame} 字典

        """
        if with_indicators and indicator_configs:
            # 使用技术指标管理器的批量处理
            return self.technical_indicators.calculate_batch_indicators(
                symbols=symbols,
                indicators=indicator_configs,
                start_date=start_date,
                end_date=end_date,
                max_workers=max_workers,
                use_cache=use_cache and not force_refresh,
            )
        # 传统方式逐个加载
        results = {}
        for symbol in symbols:
            data = self.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            if data is not None:
                results[symbol] = data
        return results

    def load_batch_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载股票数据（向后兼容接口）"""
        results: dict[str, pd.DataFrame | None] = {}
        for symbol in symbols:
            data = self.load_stock_data(symbol, start_date=start_date, end_date=end_date, **kwargs)
            results[symbol] = data
        return results

    def load_equity_market_data(
        self,
        *,
        as_of_date: str,
        universe: list[str],
        **kwargs: Any,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载权益类行情快照（面向选股/评估等上层场景）。"""
        # 以 as_of_date 作为单日快照：start_date=end_date=as_of_date
        return self.load_batch_stock_data(
            symbols=list(universe),
            start_date=str(as_of_date),
            end_date=str(as_of_date),
            **kwargs,
        )
