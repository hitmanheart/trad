"""市场数据提供者实现类

实现IMarketDataProvider接口，内部委托给zinfra.persistence.MarketDataProvider。
遵循适配器模式，提供统一的市场数据获取服务。
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

from share.interfaces import (
    DataFrequency,
    IMarketDataProvider,
    MarketDataRequest,
    MarketDataResponse,
    MarketType,
)
from zinfra.persistence.market_data_provider import MarketDataProvider


class MarketDataProviderImpl(IMarketDataProvider):
    """市场数据提供者实现类

    实现IMarketDataProvider接口，提供统一的市场数据获取功能。
    内部委托给zinfra.persistence.MarketDataProvider进行具体实现。
    """

    def __init__(self, market_data_provider: MarketDataProvider | None = None):
        """初始化市场数据提供者实现

        Args:
            market_data_provider: 市场数据提供者实例，None时自动创建
        """
        self._market_data_provider = market_data_provider or MarketDataProvider()
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info("MarketDataProviderImpl初始化完成")

    def get_data(self, request: MarketDataRequest) -> MarketDataResponse:
        """获取市场数据

        Args:
            request: 市场数据请求

        Returns:
            市场数据响应
        """
        try:
            self.logger.info(
                f"获取市场数据: {request.symbols}, {request.start_date}-{request.end_date}"
            )

            # 调用底层服务获取数据
            data = self._market_data_provider.get_all_data(
                symbols=request.symbols, start_date=request.start_date, end_date=request.end_date
            )

            # 构造响应对象
            return MarketDataResponse(
                request_id=f"req_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                data=data,
                symbols=request.symbols,
                start_date=request.start_date,
                end_date=request.end_date,
                frequency=request.frequency,
                market_type=request.market_type,
                total_records=len(data) if data is not None else 0,
                created_at=datetime.now(),
                metadata=request.metadata or {},
            )
        except Exception as e:
            self.logger.error(f"获取市场数据失败: {e}")
            raise

    def get_stock_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        frequency: DataFrequency = DataFrequency.DAILY,
        adjust: bool = True,
    ) -> pd.DataFrame:
        """获取股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            adjust: 是否复权

        Returns:
            股票数据DataFrame
        """
        try:
            self.logger.info(f"获取股票数据: {symbols}, {start_date}-{end_date}")
            # 代理到get_all_data方法
            return self._market_data_provider.get_all_data(symbols, start_date, end_date)
        except Exception as e:
            self.logger.error(f"获取股票数据失败: {e}")
            raise

    def get_index_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        frequency: DataFrequency = DataFrequency.DAILY,
    ) -> pd.DataFrame:
        """获取指数数据

        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率

        Returns:
            指数数据DataFrame
        """
        try:
            self.logger.info(f"获取指数数据: {symbols}, {start_date}-{end_date}")
            # 代理到get_all_data方法
            return self._market_data_provider.get_all_data(symbols, start_date, end_date)
        except Exception as e:
            self.logger.error(f"获取指数数据失败: {e}")
            raise

    def get_all_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        market_type: MarketType = MarketType.STOCK,
        frequency: DataFrequency = DataFrequency.DAILY,
    ) -> pd.DataFrame:
        """获取所有类型数据

        Args:
            symbols: 代码列表
            start_date: 开始日期
            end_date: 结束日期
            market_type: 市场类型
            frequency: 数据频率

        Returns:
            市场数据DataFrame
        """
        try:
            self.logger.info(
                f"获取所有数据: {symbols}, {start_date}-{end_date}, 类型: {market_type.value}"
            )
            return self._market_data_provider.get_all_data(symbols, start_date, end_date)
        except Exception as e:
            self.logger.error(f"获取所有数据失败: {e}")
            raise

    def get_market_calendar(self, start_date: str, end_date: str) -> list[str]:
        """获取交易日历

        Args:
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            交易日期列表
        """
        try:
            self.logger.info(f"获取交易日历: {start_date}-{end_date}")
            # 简单实现：返回一个空列表
            return []
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"获取交易日历失败: {e}")
            return []

    def get_symbol_info(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        """获取标的信息

        Args:
            symbols: 标的代码列表

        Returns:
            标的信息字典
        """
        try:
            self.logger.info(f"获取标的信息: {symbols}")
            # 简单实现：返回一个空字典
            return {}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"获取标的信息失败: {e}")
            return {}

    def validate_symbols(self, symbols: list[str], market_type: MarketType) -> dict[str, bool]:
        """验证标的代码

        Args:
            symbols: 标的代码列表
            market_type: 市场类型

        Returns:
            验证结果字典
        """
        try:
            self.logger.info(f"验证标的代码: {symbols}, 类型: {market_type.value}")
            # 简单实现：假设所有代码都有效
            return {symbol: True for symbol in symbols}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"验证标的代码失败: {e}")
            return {symbol: False for symbol in symbols}

    def get_latest_data(
        self, symbols: list[str], market_type: MarketType = MarketType.STOCK
    ) -> pd.DataFrame:
        """获取最新数据

        Args:
            symbols: 标的代码列表
            market_type: 市场类型

        Returns:
            最新数据DataFrame
        """
        try:
            self.logger.info(f"获取最新数据: {symbols}, 类型: {market_type.value}")
            # 简单实现：返回一个空DataFrame
            return pd.DataFrame()
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"获取最新数据失败: {e}")
            return pd.DataFrame()

    def check_data_availability(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        market_type: MarketType = MarketType.STOCK,
    ) -> dict[str, dict[str, Any]]:
        """检查数据可用性

        Args:
            symbols: 标的代码列表
            start_date: 开始日期
            end_date: 结束日期
            market_type: 市场类型

        Returns:
            数据可用性信息
        """
        try:
            self.logger.info(f"检查数据可用性: {symbols}, {start_date}-{end_date}")
            # 简单实现：返回一个空字典
            return {}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"检查数据可用性失败: {e}")
            return {}

    def get_supported_frequencies(self, market_type: MarketType) -> list[DataFrequency]:
        """获取支持的数据频率

        Args:
            market_type: 市场类型

        Returns:
            支持的频率列表
        """
        try:
            # 简单实现：只支持日线数据
            return [DataFrequency.DAILY]
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"获取支持的数据频率失败: {e}")
            return [DataFrequency.DAILY]
