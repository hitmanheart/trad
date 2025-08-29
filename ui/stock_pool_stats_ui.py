import pandas as pd
import streamlit as st

from data.loader.data_loader import DataLoader


def show_stock_pool_stats():
    """
    显示基础股票池的统计信息。
    """
    st.title("基础股票池统计")

    # 实例化 DataLoader
    # 注意：这里需要一个有效的方式来初始化 DataLoader，可能需要访问配置
    # 暂时使用默认初始化
    try:
        data_loader = DataLoader()
    except Exception as e:
        st.error(f"初始化数据加载器失败: {e}")
        return

    # 获取股票列表
    # 假设有一个方法可以获取所有股票的列表
    # 这里我们暂时使用一个硬编码的列表作为示例
    # 在实际应用中，这应该从一个配置文件或者数据库中获取
    stock_list = ["000001.SZ", "600000.SH", "000725.SZ"]  # 示例股票

    if not stock_list:
        st.warning("股票池为空。")
        return

    st.write(f"股票池中共有 {len(stock_list)} 只股票。")

    # 获取每只股票的数据时间范围
    # 这可能是一个耗时的操作，考虑使用缓存
    all_start_dates = []
    all_end_dates = []

    progress_bar = st.progress(0)
    for i, symbol in enumerate(stock_list):
        try:
            update_info = data_loader.data_cache.get_last_update_info("stock", symbol)
            if update_info:
                start_date = update_info.get("start_date")
                end_date = update_info.get("end_date")
                if start_date:
                    all_start_dates.append(pd.to_datetime(start_date))
                if end_date:
                    all_end_dates.append(pd.to_datetime(end_date))
        except Exception as e:
            st.error(f"获取 {symbol} 的数据范围失败: {e}")
        progress_bar.progress((i + 1) / len(stock_list))

    if all_start_dates and all_end_dates:
        min_date = min(all_start_dates).strftime("%Y-%m-%d")
        max_date = max(all_end_dates).strftime("%Y-%m-%d")
        st.write(f"数据覆盖的整体时间范围从 {min_date} 到 {max_date}。")
    else:
        st.warning("未能获取到任何股票的数据时间范围。")
