"""数据访问门面接口定义

定义统一的数据访问门面抽象接口, 封装数据下载相关操作.
通过门面模式简化复杂的数据下载子系统调用, 提供清晰的业务接口.
"""

from abc import ABC, abstractmethod


class IDataAccessFacade(ABC):
    """数据访问门面接口

    定义统一的数据访问抽象, 封装:
    - 统一数据下载操作
    - 基金缺口数据下载操作
    - 数据下载状态查询
    """

    @abstractmethod
    def unified_download(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        use_full_market: bool = False,
        data_type: str | None = None,
    ) -> bool | dict:
        """触发统一数据下载

        Args:
            symbols: 股票代码列表, None表示使用默认配置
            dry_run: 是否为试运行模式
            use_full_market: 是否使用全市场数据
            data_type: 数据类型, None表示使用默认类型

        Returns:
            下载结果, 成功返回True或结果字典, 失败返回False

        Raises:
            DataAccessError: 数据访问失败时抛出
        """
        pass

    @abstractmethod
    def fund_gap_download(self, gaps: dict) -> bool:
        """触发基金缺口数据下载

        Args:
            gaps: 缺口数据字典, 包含需要下载的缺口信息

        Returns:
            下载是否成功

        Raises:
            DataAccessError: 数据访问失败时抛出
        """
        pass

    @abstractmethod
    def get_download_status(self) -> dict:
        """获取数据下载状态

        Returns:
            下载状态信息字典
        """
        pass


class DataAccessError(Exception):
    """数据访问错误"""

    pass
