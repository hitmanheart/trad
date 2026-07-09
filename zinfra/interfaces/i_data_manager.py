"""数据管理接口定义

定义统一的数据管理抽象接口，支持多种数据和缓存策略。通过接口抽象实现数据层与业务层的解耦。
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime

JsonMapping = Mapping[str, object]


class IDataManager(ABC):
    """数据管理接口

    定义统一的数据访问接口，支持:
    - 股票/指数数据获取
    - 财务数据获取
    - 缓存管理
    - 数据验证
    """

    @abstractmethod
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

    @abstractmethod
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

    @abstractmethod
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

    @abstractmethod
    def get_multiple_stocks_data(
        self,
        symbols: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs: object,
    ) -> JsonMapping:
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

    @abstractmethod
    def validate_data(self, data: object, data_type: str = "stock") -> bool:
        """验证数据完整性和有效性（向后兼容方法）
        Args:
            data: 待验证的数据
            data_type: 数据类型 (stock, index, financial)

        Returns:
            验证是否通过

        Warning:
            此方法已废弃，建议使用get_validation_service() 获取统一验证服务实例

        Note:
            此方法已迁移到统一验证服务，建议使用get_validation_service() 获取验证服务实例

        """

    @abstractmethod
    def get_validation_service(self) -> object | None:
        """获取验证服务实例

        Returns:
            IUnifiedDataValidationService: 统一验证服务实例

        """

    @abstractmethod
    def clear_cache(self, symbol: str | None = None, data_type: str | None = None) -> bool:
        """清空缓存

        Args:
            symbol: 指定清空的股票代码，None表示清空所有
            data_type: 指定清空的数据类型，None表示清空所有类型
        Returns:
            清空是否成功

        """

    @abstractmethod
    def get_cache_stats(self) -> JsonMapping:
        """获取缓存统计信息

        Returns:
            缓存统计信息字典

        """

    @abstractmethod
    def health_check(self) -> JsonMapping:
        """健康检查
        Returns:
            健康状态信息字典
        """
