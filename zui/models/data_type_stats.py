"""DataTypeStats 数据模型

用于数据类型统计的数据结构
"""

from dataclasses import dataclass


@dataclass
class DataTypeStats:
    """数据类型统计"""

    name: str  # 数据类型名称
    count: int = 0  # 数据数量
    percentage: float = 0.0  # 占比百分比

    def __post_init__(self) -> None:
        """初始化后处理"""
        if self.percentage < 0:
            self.percentage = 0.0
        elif self.percentage > 100:
            self.percentage = 100.0


@dataclass
class FundTypeStats:
    """基金类型统计"""

    fund_type: str  # 基金类型
    count: int = 0  # 数量
    percentage: float = 0.0  # 占比百分比

    def __post_init__(self) -> None:
        """初始化后处理"""
        if self.percentage < 0:
            self.percentage = 0.0
        elif self.percentage > 100:
            self.percentage = 100.0


__all__ = ["DataTypeStats", "FundTypeStats"]
