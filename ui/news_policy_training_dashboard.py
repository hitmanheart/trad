"""新闻政策训练仪表板 - 提供新闻政策数据的训练和监控功能"""

from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

from utils.error_handler import error_handler


@error_handler
def render_news_policy_training():
    """渲染新闻策略训练页面"""
    st.title("📰 新闻策略训练")

    # 创建标签页
    tab1, tab2, tab3 = st.tabs(["📊 训练概览", "🔍 策略配置", "📈 结果分析"])

    with tab1:
        st.subheader("训练概览")
        # 模拟训练数据
        training_data = pd.DataFrame(
            {
                "日期": pd.date_range(start="2024-01-01", periods=30, freq="D"),
                "准确率": np.random.uniform(0.6, 0.85, 30),
                "收益": np.random.uniform(-0.05, 0.15, 30),
            }
        )
        st.line_chart(training_data.set_index("日期")[["准确率", "收益"]])

        # 关键指标
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("当前准确率", "78.5%", "+2.3%")
        with col2:
            st.metric("平均收益", "+8.7%", "+1.2%")
        with col3:
            st.metric("训练样本", "15,420", "+1,250")

    with tab2:
        st.subheader("策略配置")
        # 策略参数配置
        with st.form("strategy_config"):
            st.write("配置新闻策略参数")
            # 新闻权重
            news_weight = st.slider(
                "新闻情感权重", min_value=0.0, max_value=1.0, value=0.7, step=0.1
            )
            # 技术指标权重
            tech_weight = st.slider(
                "技术指标权重", min_value=0.0, max_value=1.0, value=0.3, step=0.1
            )
            # 时间窗口
            time_window = st.select_slider("时间窗口", options=[1, 3, 5, 7, 14, 30], value=7)
            # 风险阈值
            risk_threshold = st.number_input(
                "风险阈值", min_value=0.0, max_value=1.0, value=0.05, step=0.01
            )

            submitted = st.form_submit_button("保存配置")
            if submitted:
                config = {
                    "news_weight": news_weight,
                    "tech_weight": tech_weight,
                    "time_window": time_window,
                    "risk_threshold": risk_threshold,
                }
                st.success("配置已保存!")
                st.json(config)

    with tab3:
        st.subheader("结果分析")
        # 模拟策略结果
        results_df = pd.DataFrame(
            {
                "日期": pd.date_range(start="2024-01-01", periods=20, freq="D"),
                "预测涨跌": np.random.choice(["涨", "跌"], 20),
                "实际涨跌": np.random.choice(["涨", "跌"], 20),
                "置信度": np.random.uniform(0.5, 0.95, 20),
            }
        )

        # 计算准确率
        results_df["正确"] = results_df["预测涨跌"] == results_df["实际涨跌"]
        accuracy = results_df["正确"].mean()
        st.metric("策略准确率", f"{accuracy:.1%}")

        # 显示结果表格
        st.dataframe(results_df, use_container_width=True)

        # 下载按钮
        col1, col2 = st.columns(2)
        with col1:
            # JSON格式下载
            json_str = results_df.to_json(orient="records", force_ascii=False)
            st.download_button(
                label="📥 下载JSON格式",
                data=json_str,
                file_name=f"news_strategy_results_{datetime.now().strftime('%Y%m%d')}.json",
                mime="application/json",
            )

        with col2:
            # CSV格式下载
            csv_str = results_df.to_csv(index=False)
            st.download_button(
                label="📥 下载CSV格式",
                data=csv_str,
                file_name=f"news_strategy_results_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
            )


if __name__ == "__main__":
    render_news_policy_training()
