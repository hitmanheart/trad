import pandas as pd
import streamlit as st

from trad_data.loader.data_loader import DataLoader


def show_stock_pool_stats():
    """
    显示基础股票池的统计信息。
    """
    st.title("基础股票池统计")

    # 获取DataLoader实例
    try:
        data_loader = DataLoader.get_instance()
    except Exception as e:
        st.error(f"初始化数据加载器失败: {e}")
        return

    # 获取股票列表
    try:
        from trad_data.loader.data_source_manager import DataSourceManager

        dsm = DataSourceManager.get_instance()
        stock_list = dsm.get_stock_pool()
    except Exception as e:
        st.error(f"获取股票池失败: {e}")
        # 回退到示例股票
        stock_list = ["000001.SZ", "600000.SH", "000725.SZ"]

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
            update_info = data_loader.cache.get_last_update_info("stock", symbol)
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
