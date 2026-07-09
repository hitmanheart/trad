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

import logging
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, cast

import pandas as pd

from zinfra.persistence.unified_data_manager_config_mixin import IndicatorBatchAdapter

# 全局实例变量（单例模式）
JsonRows = list[Mapping[str, object]]

def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


class UnifiedDataManagerLoadStockMixin:
    if TYPE_CHECKING:
        base_path: str
        data_loader: object | None
        logger: logging.Logger

        def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame: ...

        @property
        def technical_indicators(self) -> IndicatorBatchAdapter: ...

    @staticmethod
    def _as_dataframe(data: object) -> pd.DataFrame | None:
        return data if isinstance(data, pd.DataFrame) else None

    def _generate_cache_key(
        self,
        data_type: str,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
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
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            pass

        try:
            from indicators.training_utils_adapter import TechnicalIndicators as UtilsIndicators

            return UtilsIndicators
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
            self.logger.warning("技术指标模块不可用，返回空结果占位")
            return None

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        data_type: str = "stock",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """兼容性 patch 点：从底层数据源加载 DataFrame。

        约束：薄委托，不引入新业务规则；用于测试/legacy 调用方的 patch。
        """
        if not self.data_loader:
            return None

        # 优先走旧 load_* 接口（此前 load_stock_data/load_index_data 依赖此表面）
        if data_type == "stock":
            if hasattr(self.data_loader, "load_stock_data"):
                load_stock_data = cast(Callable[..., object], self.data_loader.load_stock_data)
                result = load_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                return result if isinstance(result, pd.DataFrame) else None
            if hasattr(self.data_loader, "get_stock_data"):
                get_stock_data = cast(Callable[..., object], self.data_loader.get_stock_data)
                result = get_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                return result if isinstance(result, pd.DataFrame) else None
            return None

        if data_type == "index":
            if hasattr(self.data_loader, "load_index_data"):
                load_index_data = cast(Callable[..., object], self.data_loader.load_index_data)
                result = load_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                return result if isinstance(result, pd.DataFrame) else None
            if hasattr(self.data_loader, "get_index_data"):
                get_index_data = cast(Callable[..., object], self.data_loader.get_index_data)
                result = get_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
                return result if isinstance(result, pd.DataFrame) else None
            return None

        if data_type == "fund":
            # fund 可能返回 dict（多种资金数据）或 DataFrame（兼容模式）
            if hasattr(self.data_loader, "load_fund_data"):
                load_fund_data = cast(Callable[..., object], self.data_loader.load_fund_data)
                result = load_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            elif hasattr(self.data_loader, "get_fund_data"):
                get_fund_data = cast(Callable[..., object], self.data_loader.get_fund_data)
                result = get_fund_data(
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
        frequency: str = "daily",
        source: str | None = None,
        with_indicators: bool = False,
        indicator_configs: JsonRows | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs: object,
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
        _ = frequency
        _ = source
        _ = kwargs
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
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
                data = None

            # 回退到底层数据源
            data_frame = self._as_dataframe(data)
            if data_frame is None or data_frame.empty:
                data = self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="stock",
                )
                data_frame = self._as_dataframe(data)

            if data_frame is None or data_frame.empty:
                self.logger.warning("股票数据为空, 跳过保存: %s", symbol)
                return None

            # 数据预处理
            data_frame = self._preprocess_data(data_frame)

            # 添加技术指标
            if with_indicators:
                if indicator_configs:
                    # 使用指定的指标配置
                    data_frame = self.technical_indicators.calculate_indicators(
                        data_frame,
                        indicator_configs,
                        symbol,
                        use_cache and not force_refresh,
                    )
                else:
                    # 添加基础指标
                    data_frame = self.technical_indicators.add_basic_indicators(data_frame)

            return data_frame

        except Exception as e:
            self.logger.error("加载股票数据失败 %s: %s", symbol, e)
            return None

    def load_cyq_perf(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """加载单票筹码表现（cyq_perf，symbol_based，本地 SSOT only）。"""
        from config.path_manager import PathManager
        from share.contracts.unified_storage_layout import get_raw_subdir
        from share.types import DataType

        sym = str(symbol or "").strip()
        if not sym:
            return pd.DataFrame()
        s = _normalize_yyyymmdd(start_date)
        e = _normalize_yyyymmdd(end_date)
        if s and e and s > e:
            return pd.DataFrame()

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        subdir = get_raw_subdir(DataType.CYQ_PERF)
        fp = raw_root / subdir / f"{sym}_cyq_perf.csv"
        if not fp.exists():
            return pd.DataFrame()

        try:
            df = pd.read_csv(fp)
        except (OSError, UnicodeDecodeError, TypeError, ValueError, AttributeError) as exc:
            self.logger.warning("load_cyq_perf unreadable file: %s: %s", fp, exc)
            return pd.DataFrame()
        if df.empty:
            return pd.DataFrame()
        out = df.copy()
        if "ts_code" in out.columns:
            out["ts_code"] = out["ts_code"].astype(str)
        else:
            out["ts_code"] = str(sym)
        if "trade_date" in out.columns:
            td = pd.to_datetime(out["trade_date"].astype(str), errors="coerce")
            out["trade_date"] = td.dt.strftime("%Y%m%d")
        if s and "trade_date" in out.columns:
            out = out[out["trade_date"] >= s]
        if e and "trade_date" in out.columns:
            out = out[out["trade_date"] <= e]
        return out.reset_index(drop=True)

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
        indicator_configs: JsonRows | None = None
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
        **kwargs: object,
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
        get_data = cast(Callable[..., pd.DataFrame | None], self.get_data)
        return get_data(symbol, start_date, end_date, **kwargs)

    def update_metadata(
        self,
        symbol: str,
        data_type: str,
        **kwargs: object,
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
            self.logger.debug("更新元数据 %s, %s", symbol, data_type)
            return True
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("更新元数据失败 %s", e)
            return False

    def load_stock_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: JsonRows | None = None,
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
            batch = self.technical_indicators.calculate_batch_indicators(
                symbols=symbols,
                indicators=indicator_configs,
                start_date=start_date,
                end_date=end_date,
                max_workers=max_workers,
                use_cache=use_cache and not force_refresh,
            )
            return cast(dict[str, pd.DataFrame], batch)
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
        **kwargs: object,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载权益类行情快照（面向选股/评估等上层场景）。"""
        # 以 as_of_date 作为单日快照：start_date=end_date=as_of_date
        return self.load_batch_stock_data(
            symbols=list(universe),
            start_date=str(as_of_date),
            end_date=str(as_of_date),
            **kwargs,
        )
