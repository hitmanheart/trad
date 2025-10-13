"""基础股票池统计界面
显示基础股票池的统计信息和数据覆盖范围
"""

import streamlit as st
from zdata.stock_pool import get_stock_list


def render_stock_pool_stats():
    """渲染股票池统计页面"""
    st.title("基础股票池统计")

    # 获取股票池
    stock_list = get_stock_list()

    if not stock_list:
        st.warning("股票池为空")
        return

    st.write(f"股票池中共有 {len(stock_list)} 只股票")

    # 获取每只股票的数据时间范围
    all_start_dates = []
    all_end_dates = []

    for _stock_code in stock_list:
        start_date = None  # 实际获取开始日期
        end_date = None  # 实际获取结束日期

        # 这里应该调用实际的数据获取函数
        # start_date, end_date = get_stock_data_date_range(stock_code)

        if start_date:
            all_start_dates.append(start_date)
        if end_date:
            all_end_dates.append(end_date)

    if all_start_dates and all_end_dates:
        min_date = min(all_start_dates)
        max_date = max(all_end_dates)
        st.write(f"数据覆盖的整体时间范围从 {min_date} 到 {max_date}")
