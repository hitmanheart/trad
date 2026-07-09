"""数据下载服务接口定义

定义统一的数据下载抽象接口，支持多种数据类型的下载。通过接口抽象实现下载层与业务层的解耦，解决循环依赖问题。
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from enum import Enum

from share.types import DataType, normalize_data_type

JsonMapping = Mapping[str, object]


class DownloadMode(Enum):
    """下载模式枚举"""

    DRY_RUN = "dry_run"  # 预演模式, 仅分析不下载
    EXECUTE = "execute"  # 执行模式, 实际下载数据


def coerce_data_type(value: object | None, *, default: DataType = DataType.STOCK) -> DataType:
    """兼容层：将 str/历史枚举对象输入统一规范化为 share.types.DataType。

    约束：仅做类型规范化，不引入业务规则；未知值 fail-fast。
    """

    return normalize_data_type(value, default=default)


class IDataDownloadService(ABC):
    """数据下载服务接口"""

    """
    定义统一的数据下载抽象接口。支持：
    - 多种数据类型下载
    - 批量与单标的下载
    - 预演分析模式
    - 进度跟踪
    - 异常处理与重试
    """

    @abstractmethod
    def trigger_unified_download(
        self,
        symbols: list[str] | None = None,
        data_type: DataType | str = DataType.STOCK,
        dry_run: bool = False,
        use_full_market: bool = True,
        trace_id: str | None = None,
        **kwargs: object,
    ) -> JsonMapping:
        """触发统一数据下载"""
        """
        Args:
            symbols: 指定标的的代码列表，None时根据use_full_market决定范围
            data_type: 数据类型
            dry_run: 是否为预演模式
            use_full_market: 是否使用全市场数据
            trace_id: 跟踪ID,用于审计日志记录
            **kwargs: 其他参数

        Returns:
            下载结果信息字典
        """
        raise NotImplementedError

    @abstractmethod
    def dry_run_analysis(
        self,
        symbols: list[str] | None = None,
        data_type: DataType | str = DataType.STOCK,
        use_full_market: bool = True,
        **kwargs: object,
    ) -> JsonMapping:
        """预演运行分析"""
        """
        分析将执行操作但不实际执行。用于预估时间与数据量。

        Args:
            symbols: 指定标的的代码列表
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            **kwargs: 其他参数

        Returns:
            分析结果字典, 包含缺口信息、预估时间等
        """
        raise NotImplementedError

    @abstractmethod
    def get_download_progress(self, task_id: str | None = None) -> JsonMapping:
        """获取下载进度"""
        """
        Args:
            task_id: 任务ID, None时返回当前活跃任务进度

        Returns:
            进度信息字典
        """
        raise NotImplementedError

    @abstractmethod
    def cancel_download(self, task_id: str | None = None) -> bool:
        """取消下载任务"""
        """
        Args:
            task_id: 任务ID, None时取消当前活跃任务

        Returns:
            是否成功取消
        """
        raise NotImplementedError

    @abstractmethod
    def validate_symbols(
        self,
        symbols: list[str],
        data_type: DataType | str = DataType.STOCK,
    ) -> dict[str, list[str]]:
        """验证标的代码有效性"""
        """
        Args:
            symbols: 标的代码列表
            data_type: 数据类型

        Returns:
            验证结果字典, 包含valid和invalid两个列表
        """
        raise NotImplementedError

    @abstractmethod
    def estimate_download_resources(
        self,
        symbols: list[str],
        data_type: DataType | str = DataType.STOCK,
        date_range: Mapping[str, str] | None = None,
    ) -> dict[str, int | float]:
        """预估下载资源需求"""
        """
        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            date_range: 日期范围, 格式: {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}

        Returns:
            资源预估字典, 包含时间、存储、网络流量等
        """
        raise NotImplementedError
