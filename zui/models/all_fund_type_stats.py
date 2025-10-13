"""AllFundTypeStats 数据模型

用于基金类型统计的数据结构
"""

from dataclasses import dataclass, field

from .catalog_ui_data_model import FundTypeStatistics


@dataclass
class AllFundTypeStats:
    """所有基金类型统计"""

    fund_types: list[FundTypeStatistics] = field(default_factory=list)
    total_count: int = 0

    @property
    def total_coverage(self) -> float:
        """总覆盖度"""
        if not self.fund_types:
            return 0.0
        return sum(ft.coverage for ft in self.fund_types) / len(self.fund_types)

    def add_fund_type(self, fund_type_stats: FundTypeStatistics) -> None:
        """添加基金类型统计"""
        self.fund_types.append(fund_type_stats)
        self.total_count += fund_type_stats.count

    def get_fund_type_by_name(self, fund_type: str) -> FundTypeStatistics | None:
        """根据基金类型名称获取统计"""
        for ft in self.fund_types:
            if ft.fund_type == fund_type:
                return ft
        return None


__all__ = ["AllFundTypeStats"]
