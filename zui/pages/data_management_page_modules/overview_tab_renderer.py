"""数据概览标签页渲染器

此模块负责渲染数据概览标签页的UI界面。
采用纯函数设计，接收 page_instance 参数以访问页面状态。
"""

import logging
from datetime import datetime, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

_module_logger = logging.getLogger(__name__)


def render_overview_tab(page_instance) -> None:
    """渲染数据概览标签页

    Args:
        page_instance: DataManagementPage 实例（访问其属性）
    """
    try:
        st.subheader("📊 数据概览")

        # 数据统计指标配置
        data_overview_metrics = [
            {
                "label": "总数据量",
                "value": "2.5TB",
                "delta": "↗️ 12%",
                "help": "系统中存储的总数据量",
            },
            {
                "label": "股票数量",
                "value": "4,856",
                "delta": "↗️ 23",
                "help": "数据库中的股票总数",
            },
            {
                "label": "数据更新率",
                "value": "98.5%",
                "delta": "↗️ 1.2%",
                "help": "数据的实时更新覆盖率",
            },
            {
                "label": "数据质量",
                "value": "99.2%",
                "delta": "↗️ 0.3%",
                "help": "数据质量评估得分",
            },
        ]

        # 使用数据驱动的指标网格渲染
        page_instance._render_metrics_grid(
            title=None,  # 已在上级容器中有标题
            metrics_data=data_overview_metrics,
            num_columns=4,
        )

        # 数据分布图表
        data_distribution_config = {
            "columns": 2,
            "left_content": "data_type_pie_chart",
            "right_content": "data_update_trend_chart",
        }

        distribution_cols = st.columns(data_distribution_config["columns"])

        with distribution_cols[0]:
            # 数据类型分布
            data_types = {
                "股票行情": 45,
                "财务数据": 25,
                "指数数据": 15,
                "基金数据": 10,
                "其他": 5,
            }

            fig_pie = px.pie(
                values=list(data_types.values()),
                names=list(data_types.keys()),
                title="数据类型分布",
            )
            st.plotly_chart(fig_pie, use_container_width=True)

        with distribution_cols[1]:
            # 数据更新趋势
            dates = pd.date_range(
                start=datetime.now() - timedelta(days=7),
                end=datetime.now(),
                freq="D",
            )
            # Ensure update_counts matches the length of dates array
            num_days = len(dates)
            update_counts = [120, 135, 128, 142, 156, 148, 162, 175][:num_days]

            # Validate data length consistency
            if len(update_counts) != len(dates):
                # Pad or truncate to match dates length
                if len(update_counts) < len(dates):
                    # Extend with last value
                    update_counts.extend(
                        [update_counts[-1]] * (len(dates) - len(update_counts))
                    )
                else:
                    # Truncate to match dates length
                    update_counts = update_counts[: len(dates)]

            fig_line = px.line(
                x=dates,
                y=update_counts,
                title="数据更新趋势",
                labels={"x": "日期", "y": "更新数量"},
            )
            st.plotly_chart(fig_line, use_container_width=True)

        # 数据质量报告
        st.subheader("📋 数据质量报告")

        quality_data = [
            {
                "数据源": "Wind",
                "完整性": "99.8%",
                "准确性": "99.5%",
                "及时性": "98.2%",
                "状态": "优秀",
            },
            {
                "数据源": "同花顺",
                "完整性": "98.5%",
                "准确性": "99.1%",
                "及时性": "97.8%",
                "状态": "良好",
            },
            {
                "数据源": "东方财富",
                "完整性": "97.2%",
                "准确性": "98.8%",
                "及时性": "96.5%",
                "状态": "良好",
            },
            {
                "数据源": "Tushare",
                "完整性": "96.8%",
                "准确性": "98.2%",
                "及时性": "95.1%",
                "状态": "一般",
            },
        ]

        df_quality = pd.DataFrame(quality_data)
        st.dataframe(df_quality, use_container_width=True)

    except Exception as e:
        _module_logger.error(f"渲染数据概览标签页失败: {e}", exc_info=True)
        st.error(f"数据概览显示失败: {e!s}")
