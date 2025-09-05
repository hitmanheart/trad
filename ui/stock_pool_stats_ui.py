"""
股票池统计页面
"""

import pandas as pd
import streamlit as st

from utils.error_handler import error_handler


@error_handler
def show_stock_pool_stats():
    """
    显示基础股票池的统计信息。
    """
    st.title("基础股票池统计")

    # 获取股票列表
    stock_list = []  # 这里应该是实际获取股票列表的逻辑

    if not stock_list:
        st.warning("股票池为空。")
        return

    st.write(f"股票池中共有 {len(stock_list)} 只股票。")

    # 获取每只股票的数据时间范围
    all_start_dates = []
    all_end_dates = []

    for _i, _symbol in enumerate(stock_list):
        # 这里应该是实际获取数据时间范围的逻辑
        start_date = None  # 实际获取开始日期
        end_date = None  # 实际获取结束日期

        if start_date and end_date:
            all_start_dates.append(pd.to_datetime(start_date))
            all_end_dates.append(pd.to_datetime(end_date))

    if all_start_dates and all_end_dates:
        min_date = min(all_start_dates).strftime("%Y-%m-%d")
        max_date = max(all_end_dates).strftime("%Y-%m-%d")
        st.write(f"数据覆盖的整体时间范围从 {min_date} 到 {max_date}。")
    else:
        st.warning("未能获取到任何股票的数据时间范围。")
