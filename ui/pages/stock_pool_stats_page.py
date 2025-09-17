"""股票池统计页面（类化实现）

- 继承BasePage基类
- 提供股票池统计功能
- 显示股票池基本信息和数据时间范围
"""

import pandas as pd
import streamlit as st

from trad_data.stock_pool_manager import StockPoolManager
from ui.base import BasePage
from utils.error_handler import error_handler


class StockPoolStatsPage(BasePage):
    """股票池统计页面类

    提供股票池统计功能，显示股票池基本信息和数据时间范围。
    """

    def __init__(self) -> None:
        """初始化股票池统计页面"""
        super().__init__(title="📈 股票池统计")
        self.page_id = "stock_pool_stats"
        self.stock_pool_manager = self._get_stock_pool_manager()

    def _get_stock_pool_manager(self) -> StockPoolManager:
        """获取股票池管理器

        Returns:
            股票池管理器实例
        """
        # 尝试从服务注册表获取
        manager = self._get_service("stock_pool_manager")
        if manager is None:
            # 使用工厂类创建新实例并注册
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            factory = StockPoolManagerFactory.get_instance()
            manager = factory.get_stock_pool_manager()
            self._register_service("stock_pool_manager", manager)
        return manager

    @error_handler
    def render(self) -> None:
        """渲染股票池统计页面"""
        st.title(self.title)
        self._render_stock_pool_overview()
        self._render_data_time_range()

    def _render_stock_pool_overview(self) -> None:
        """渲染股票池概览"""
        st.subheader("股票池概览")

        # 获取股票列表
        stock_list = self._get_stock_list()

        if not stock_list:
            st.warning("股票池为空。")
            return

        # 显示股票池基本信息
        st.metric("股票数量", len(stock_list))

        # 如果有股票数据，显示前10只股票
        if len(stock_list) > 0:
            st.subheader("股票列表示例（前10只）")
            sample_df = pd.DataFrame({"股票代码": stock_list[:10]})
            st.dataframe(sample_df, use_container_width=True)

    def _render_data_time_range(self) -> None:
        """渲染数据时间范围"""
        st.subheader("数据时间范围")

        # 获取股票列表
        stock_list = self._get_stock_list()

        if not stock_list:
            return

        # 获取每只股票的数据时间范围
        all_start_dates, all_end_dates = self._get_data_time_range(stock_list)

        if all_start_dates and all_end_dates:
            min_date = min(all_start_dates).strftime("%Y-%m-%d")
            max_date = max(all_end_dates).strftime("%Y-%m-%d")
            st.info(f"数据覆盖的整体时间范围从 {min_date} 到 {max_date}。")

            # 显示时间范围统计
            date_range_days = (max(all_end_dates) - min(all_start_dates)).days
            st.metric("数据跨度（天）", date_range_days)
        else:
            st.warning("未能获取到任何股票的数据时间范围。")

    def _get_stock_list(self) -> list[str]:
        """获取股票列表

        Returns:
            List[str]: 股票代码列表
        """
        # 这里应该是实际获取股票列表的逻辑
        if self.stock_pool_manager:
            try:
                stock_pool_df = self.stock_pool_manager.get_stock_pool()
                if not stock_pool_df.empty and "code" in stock_pool_df.columns:
                    return stock_pool_df["code"].tolist()
            except Exception as e:
                st.error(f"获取股票池失败: {e}")

        # 如果获取失败，返回空列表
        return []

    def _get_data_time_range(
        self, stock_list: list[str]
    ) -> tuple[list[pd.Timestamp], list[pd.Timestamp]]:
        """获取数据时间范围

        Args:
            stock_list: 股票代码列表

        Returns:
            tuple: (开始日期列表, 结束日期列表)
        """
        all_start_dates = []
        all_end_dates = []

        for _symbol in stock_list:
            # 这里应该是实际获取数据时间范围的逻辑
            # 示例：从数据管理器或数据库中获取股票的数据时间范围
            start_date = None  # 实际获取开始日期
            end_date = None  # 实际获取结束日期

            # 如果成功获取到日期，添加到列表中
            if start_date and end_date:
                all_start_dates.append(pd.to_datetime(start_date))
                all_end_dates.append(pd.to_datetime(end_date))

        return all_start_dates, all_end_dates

    def _get_stock_pool_manager(self) -> StockPoolManager | None:
        """获取股票池管理器

        Returns:
            Optional[StockPoolManager]: 股票池管理器实例
        """
        # 尝试从服务容器获取
        spm = self._get_service("stock_pool_manager")
        if spm is not None and isinstance(spm, StockPoolManager):
            return spm

        # 如果服务容器中没有，使用工厂类创建新实例
        try:
            from config import get_config
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            config = get_config()
            factory = StockPoolManagerFactory.get_instance()
            return factory.get_stock_pool_manager(config)
        except Exception as e:
            st.error(f"创建股票池管理器失败: {e}")
            return None


# 兼容旧入口：保持对外方法名不变
@error_handler
def show_stock_pool_stats() -> None:
    """显示股票池统计信息（兼容旧入口）"""
    page = StockPoolStatsPage()
    page.render()


if __name__ == "__main__":
    show_stock_pool_stats()
