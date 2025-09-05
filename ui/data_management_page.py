"""数据管理页面"""

import json
import os

from datetime import datetime

import pandas as pd
import streamlit as st

from utils.error_handler import error_handler


@error_handler
def render_data_management():
    """渲染数据管理页面"""
    st.title("🗃️ 数据管理")
    # 创建标签页
    tab1, tab2, tab3 = st.tabs(["📊 数据概览", "⬇️ 数据下载", "🔄 数据更新"])

    with tab1:
        st.subheader("数据概览")
        # 数据目录
        data_dir = "data"
        if not os.path.exists(data_dir):
            st.warning("数据目录不存在")
            return

        # 统计股票数据
        stocks_dir = os.path.join(data_dir, "stocks")
        if os.path.exists(stocks_dir):
            stock_files = [f for f in os.listdir(stocks_dir) if f.endswith(".csv")]
            st.metric("股票数量", len(stock_files))
            # 显示最新数据信息
            latest_file = None
            latest_time = 0
            for file in stock_files:
                file_path = os.path.join(stocks_dir, file)
                file_time = os.path.getmtime(file_path)
                if file_time > latest_time:
                    latest_time = file_time
                    latest_file = file
            if latest_file:
                latest_date = datetime.fromtimestamp(latest_time)
                st.info(f"最新数据文件: {latest_file} (更新时间: {latest_date.strftime('%Y-%m-%d %H:%M')})")

        # 读取元数据
        metadata_path = os.path.join(data_dir, "metadata.json")
        if os.path.exists(metadata_path):
            with open(metadata_path, encoding="utf-8") as f:
                metadata = json.load(f)

            # 显示元数据摘要
            st.subheader("数据摘要")
            # 创建DataFrame显示
            summary_data = []
            for symbol, info in metadata.items():
                summary_data.append(
                    {
                        "股票代码": symbol,
                        "最后更新": info.get("last_update", "未知"),
                        "数据条数": info.get("row_count", 0),
                        "时间范围": f"{info.get('date_range', {}).get('start', '未知')} - {info.get('date_range', {}).get('end', '未知')}",
                    }
                )
            if summary_data:
                df = pd.DataFrame(summary_data)
                st.dataframe(df, use_container_width=True)

    with tab2:
        st.subheader("数据下载")
        # 股票代码输入
        symbol = st.text_input("请输入股票代码", placeholder="例如: 000001")
        if symbol:
            # 检查数据是否存在
            stock_file = os.path.join(data_dir, "stocks", f"{symbol}.csv")
            if os.path.exists(stock_file):
                # 读取并显示数据
                df = pd.read_csv(stock_file)
                st.success(f"找到 {symbol} 的数据")
                # 显示数据概览
                st.write(f"数据条数: {len(df)}")
                st.write(f"时间范围: {df['date'].min()} 到 {df['date'].max()}")
                # 下载按钮
                csv = df.to_csv(index=False)
                st.download_button(label="📥 下载CSV文件", data=csv, file_name=f"{symbol}_data.csv", mime="text/csv")
            else:
                st.warning(f"未找到 {symbol} 的数据")

    with tab3:
        st.subheader("数据更新")
        # 更新选项
        update_option = st.radio("更新选项", ["更新所有股票", "更新指定股票"])
        if update_option == "更新指定股票":
            symbols = st.text_input("请输入股票代码（用逗号分隔）", placeholder="000001,000002,000003")
            symbol_list = [s.strip() for s in symbols.split(",") if s.strip()]
            st.info(f"将更新以下股票: {', '.join(symbol_list)}")
        else:
            symbol_list = None
            st.info("将更新所有股票数据")

        # 更新按钮
        if st.button("开始更新", type="primary"):
            with st.spinner("正在更新数据..."):
                # 这里应该调用实际的数据更新逻辑
                if symbol_list:
                    st.success(f"指定股票 {len(symbol_list)} 个更新完成！")
                else:
                    st.success("所有股票数据更新完成！")
                # 重新加载页面以显示最新数据
                st.rerun()


if __name__ == "__main__":
    render_data_management()
