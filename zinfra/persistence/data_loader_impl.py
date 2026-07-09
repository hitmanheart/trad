"""数据加载器实现
提供统一的数据加载接口实现, 支持股票, 指数等多种数据类型的加载和缓存.
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Protocol, TypeGuard

if TYPE_CHECKING:
    import pandas as pd
else:
    try:
        import pandas as pd
    except ImportError:
        pd = None

from trad_data.loader.data_loader import DataLoader

if TYPE_CHECKING:
    from share.interfaces.i_cache_manager import ICacheManager
else:
    try:
        from share.interfaces.i_cache_manager import ICacheManager
    except ImportError:
        ICacheManager = None
from zinfra.interfaces.i_data_manager import IDataManager

JsonDict = dict[str, object]


class _CacheManagerRuntime(Protocol):
    def clear(self, pattern: str | None = None) -> int: ...

    def get_stats(self) -> Mapping[str, object]: ...


def _is_cache_manager_runtime(value: object) -> TypeGuard[_CacheManagerRuntime]:
    return callable(getattr(value, "clear", None)) and callable(getattr(value, "get_stats", None))


class DataLoaderImpl(IDataManager):
    """数据加载器实现
    提供统一的数据加载接口, 支持多种数据源和缓存策略.
    """

    def __init__(
        self,
        data_loader: DataLoader | None = None,
        cache_manager: _CacheManagerRuntime | None = None,
        validation_provider: object | None = None,
        config_manager: object | None = None,
    ) -> None:
        """初始化数据加载器实现

        Args:
            data_loader: 统一数据加载器实例
            cache_manager: 缓存管理器实例
            validation_provider: 验证服务提供者
            config_manager: 配置管理器

        """
        self._logger = logging.getLogger(__name__)

        # 设置数据加载器
        if data_loader is None:
            self._data_loader = DataLoader()
        else:
            self._data_loader = data_loader

        # 设置缓存管理器
        self._cache_manager: _CacheManagerRuntime | None = cache_manager
        if self._cache_manager is None:
            try:
                if ICacheManager is not None:
                    from zinfra.di.bootstrap import get_container

                    resolved = get_container().try_resolve(ICacheManager)
                    if _is_cache_manager_runtime(resolved):
                        self._cache_manager = resolved
                else:
                    self._cache_manager = None
            except (ImportError, AttributeError, TypeError):
                self._cache_manager = None

        # 设置验证服务提供者
        self._validation_provider = validation_provider

    def get_index_data(
        self,
        index_code: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> object | None:
        """获取指数数据

        Args:
            index_code: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            指数数据, 失败返回None

        """
        try:
            return self._data_loader.get_index_data(
                symbol=index_code,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                **kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self._logger.error("获取指数数据失败: %s", e)
            return None

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> object | None:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率 (daily, 1min, 5min)
            **kwargs: 其他参数

        Returns:
            股票数据, 失败返回None

        """
        try:
            return self._data_loader.get_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                **kwargs,
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self._logger.error("获取股票数据失败: %s", e)
            return None

    def clear_cache(self, symbol: str | None = None, data_type: str | None = None) -> bool:
        """清空缓存

        Args:
            symbol: 指定清空的股票代码，None表示清空所有
            data_type: 指定清空的数据类型，None表示清空所有类型

        Returns:
            清空是否成功

        """
        if self._cache_manager:
            try:
                # 构建缓存键模式
                pattern = None
                if symbol and data_type:
                    pattern = f"{data_type}:{symbol}:*"
                elif symbol:
                    pattern = f"*:{symbol}:*"
                elif data_type:
                    pattern = f"{data_type}:*:*"

                return self._cache_manager.clear(pattern) >= 0
            except (AttributeError, TypeError, ValueError) as e:
                self._logger.error("清理缓存失败: %s", e)
                return False
        return True

    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """
        if self._cache_manager:
            try:
                return dict(self._cache_manager.get_stats())
            except (AttributeError, TypeError, ValueError) as e:
                self._logger.error("获取缓存统计信息失败: %s", e)
                return {}
        return {"status": "no_cache_manager"}

    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs: object,
    ) -> object | None:
        """获取财务数据

        Args:
            symbol: 股票代码
            report_type: 报告类型 (annual, quarterly)
            **kwargs: 其他参数

        Returns:
            财务数据, 失败返回None

        """
        try:
            # 暂时返回空DataFrame，待后续实现具体财务数据获取逻辑
            self._logger.warning(
                "财务数据获取功能待实现: symbol=%s, report_type=%s",
                symbol,
                report_type,
            )
            if pd is not None:
                return pd.DataFrame()
            return None
        except (AttributeError, TypeError, ValueError) as e:
            self._logger.error("获取财务数据失败: %s", e)
            return None

    def get_multiple_stocks_data(
        self,
        symbols: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> JsonDict:
        """批量获取多只股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            股票代码到数据的映射

        """
        result: JsonDict = {}
        for symbol in symbols:
            try:
                data = self.get_stock_data(symbol, start_date, end_date, frequency, **kwargs)
                if data is not None:
                    result[symbol] = data
            except (AttributeError, TypeError, ValueError) as e:
                self._logger.error("获取股票数据失败: %s, 错误: %s", symbol, e)
                result[symbol] = None
        return result

    # ---- IDataManager contract (validation / health) ----

    def validate_data(self, data: object, data_type: str = "stock") -> bool:
        """验证数据完整性和有效性（向后兼容方法）"""
        if self._validation_provider is not None:
            try:
                validator = getattr(self._validation_provider, "validate_data", None)
                if callable(validator):
                    return bool(validator(data, data_type=data_type))
            except (AttributeError, TypeError, ValueError) as e:
                self._logger.warning("验证服务执行失败: %s", e)

        # Minimal built-in validation (keeps production behavior non-blocking).
        if pd is not None and isinstance(data, pd.DataFrame):
            if data.empty:
                return False
            required_cols = {"open", "high", "low", "close", "volume"}
            return required_cols.issubset(set(data.columns))
        return data is not None

    def get_validation_service(self) -> object | None:
        """获取验证服务实例（若未注入则返回 None）"""
        return self._validation_provider

    def health_check(self) -> JsonDict:
        """健康检查"""
        return {
            "status": "ok",
            "has_data_loader": self._data_loader is not None,
            "has_cache_manager": self._cache_manager is not None,
            "has_validation_provider": self._validation_provider is not None,
        }

    # ---- Convenience API expected by integration tests ----

    def _fetch_from_source(
        self,
        symbol: str,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        **_kwargs: object,
    ) -> object:
        """从注入的数据源获取数据（测试/集成用）"""
        data_source = getattr(self, "_data_source", None)
        if data_source is None:
            raise RuntimeError("no data source injected")
        getter = getattr(data_source, "get_market_data", None)
        if not callable(getter):
            raise RuntimeError("data source does not implement get_market_data")
        records = getter(symbol, start_date=start_date, end_date=end_date)
        if pd is None:
            return records
        return pd.DataFrame(records)

    def load_stock_data(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> object | None:
        """Load stock data (compatibility wrapper for tests)."""
        try:
            if getattr(self, "_data_source", None) is not None:
                return self._fetch_from_source(
                    symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            return self.get_stock_data(symbol, start_date, end_date, frequency=frequency, **kwargs)
        except Exception as e:
            self._logger.warning("load_stock_data failed: %s", e)
            return None
