"""数据加载器实现
提供统一的数据加载接口实现, 支持股票, 指数等多种数据类型的加载和缓存.
"""
import logging
from datetime import datetime
from typing import Any

try:
    import pandas as pd
except ImportError:
    pd = None

from trad_data.loader.data_loader import DataLoader

try:
    from zinfra.interfaces.i_cache_manager import ICacheManager
except ImportError:
    ICacheManager = None
from zinfra.interfaces.i_data_manager import IDataManager


class DataLoaderImpl(IDataManager):
    """数据加载器实现
    提供统一的数据加载接口, 支持多种数据源和缓存策略.
    """

    def __init__(
        self,
        data_loader: DataLoader | None = None,
        cache_manager = None,
        validation_provider=None,
        config_manager=None,
    ):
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
        self._cache_manager = cache_manager
        if self._cache_manager is None:
            try:
                from zinfra.di.service_locator import get_service_locator
                service_locator = get_service_locator()

                def try_get_service(service_type):
                    try:
                        return service_locator.get_service(
                            service_type.__name__.lower().replace("i", "", 1),
                        )
                    except Exception:
                        return None

                if ICacheManager is not None:
                    self._cache_manager = try_get_service(ICacheManager)
                else:
                    self._cache_manager = None
            except ImportError:
                self._cache_manager = None

        # 设置验证服务提供者
        self._validation_provider = validation_provider

    def get_index_data(
        self,
        index_code: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> Any | None:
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
        except Exception as e:
            self._logger.error(f"获取指数数据失败: {e}")
            return None

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> Any | None:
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
        except Exception as e:
            self._logger.error(f"获取股票数据失败: {e}")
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

                return self._cache_manager.clear_cache(pattern)
            except Exception as e:
                self._logger.error(f"清理缓存失败: {e}")
                return False
        return True

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """
        if self._cache_manager:
            try:
                return self._cache_manager.get_cache_info()
            except Exception as e:
                self._logger.error(f"获取缓存统计信息失败: {e}")
                return {}
        return {"status": "no_cache_manager"}

    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs,
    ) -> Any | None:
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
                f"财务数据获取功能待实现: symbol={symbol}, report_type={report_type}",
            )
            if pd is not None:
                return pd.DataFrame()
            return None
        except Exception as e:
            self._logger.error(f"获取财务数据失败: {e}")
            return None

    def get_multiple_stocks_data(
        self,
        symbols: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> dict[str, Any]:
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
        result = {}
        for symbol in symbols:
            try:
                data = self.get_stock_data(symbol, start_date, end_date, frequency, **kwargs)
                if data is not None:
                    result[symbol] = data
            except Exception as e:
                self._logger.error(f"获取股票数据失败: {symbol}, 错误: {e}")
                result[symbol] = None
        return result
