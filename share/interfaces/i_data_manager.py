"""数据管理接口定义

定义统一的数据管理抽象接口，支持多种数据和缓存策略。
通过接口抽象实现数据层与业务层的解耦。
"""

from abc import ABC, abstractmethod
from datetime import datetime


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

    def get_data(
        self,
        data_type: str,
        symbol: str | None = None,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        **kwargs: object,
    ) -> object | None:
        """通用数据获取接口（迁移期兼容）

        说明：
        - 迁移/端到端测试会以 `get_data(...)` 作为统一入口进行 Mock；
        - 该方法不设为 abstractmethod，以避免强制破坏现有 IDataManager 实现。

        Args:
            data_type: 数据类型（如 stock/index/fundamental 等）
            symbol: 标的代码，可选
            start_date: 起始日期，可选
            end_date: 结束日期，可选
            **kwargs: 其他参数

        Returns:
            任意数据结构，失败返回 None
        """
        raise NotImplementedError

    def save_data(
        self,
        data_type: str,
        symbol: str,
        data: object,
        **kwargs: object,
    ) -> bool:
        """通用数据保存接口（迁移期兼容）

        说明：
        - 迁移/集成测试会以 `save_data(...)` 作为统一入口进行 Mock；
        - 该方法不设为 abstractmethod，以避免强制破坏现有 IDataManager 实现。

        Args:
            data_type: 数据类型（如 stock/index/fundamental 等）
            symbol: 标的/代码
            data: 待保存的数据
            **kwargs: 其他保存参数

        Returns:
            保存成功返回 True，否则 False
        """
        raise NotImplementedError

    def delete_data(
        self,
        data_type: str,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        **kwargs: object,
    ) -> bool:
        """通用数据删除接口（迁移期兼容）

        说明：
        - 部分迁移/兼容测试会断言该方法存在；
        - 不设为 abstractmethod，避免强制破坏现有 IDataManager 实现。

        Args:
            data_type: 数据类型（如 stock/index/fundamental 等）
            symbol: 标的/代码
            start_date: 起始日期（可选）
            end_date: 结束日期（可选）
            **kwargs: 其他删除参数

        Returns:
            删除成功返回 True，否则 False
        """
        raise NotImplementedError

    def update_data(
        self,
        data_type: str,
        symbol: str,
        data: object | None = None,
        **kwargs: object,
    ) -> bool:
        """通用数据更新接口（迁移期兼容）

        说明：
        - 迁移契约测试期望该方法存在；
        - 不设为 abstractmethod，避免强制破坏现有 IDataManager 实现。
        """
        raise NotImplementedError

    def get_metadata(self, data_type: str, symbol: str, **kwargs: object) -> dict[str, object]:
        """获取数据元数据（迁移期兼容）。"""
        # 默认行为与 get_data_info 语义一致（实现方可覆盖）
        return self.get_data_info(data_type=data_type, symbol=symbol, **kwargs)

    def update_metadata(self, data_type: str, symbol: str, **kwargs: object) -> bool:
        """更新数据元数据（迁移期兼容）。"""
        raise NotImplementedError

    def list_available_data(
        self,
        data_type: str,
        symbol: str | None = None,
        **kwargs: object,
    ) -> object:
        """列出可用数据范围/摘要（迁移期兼容别名）。"""
        raise NotImplementedError

    def get_available_data(self, data_type: str, symbol: str, **kwargs: object) -> object:
        """查询可用数据范围/摘要（迁移期兼容）"""
        raise NotImplementedError

    def get_data_info(self, data_type: str, symbol: str, **kwargs: object) -> dict[str, object]:
        """查询数据元信息（迁移期兼容）"""
        raise NotImplementedError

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
    ) -> dict[str, object]:
        """批量获取多只股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            frequency: 数据频率
            **kwargs: 其他参数

        Returns:
            字典，键为股票代码，值为对应数据

        """

    @abstractmethod
    def validate_data(self, data: object, **kwargs: object) -> bool:
        """验证数据有效性

        Args:
            data: 待验证数据
            **kwargs: 验证参数

        Returns:
            验证结果

        """

    @abstractmethod
    def clear_cache(self, pattern: str | None = None) -> bool:
        """清理缓存

        Args:
            pattern: 缓存键模式，None表示清理所有

        Returns:
            清理结果

        """

    @abstractmethod
    def get_cache_stats(self) -> dict[str, object]:
        """获取缓存统计信息

        Returns:
            缓存统计数据

        """

    @abstractmethod
    def health_check(self) -> dict[str, object]:
        """健康检查

        Returns:
            健康状态信息

        """
