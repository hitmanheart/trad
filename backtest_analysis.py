import json
import logging
import os

from datetime import datetime, timedelta

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import streamlit as st

# 设置matplotlib中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False  # 解决负号显示问题

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler(os.path.join(PROJECT_ROOT, "logs/backtest_analysis.log")), logging.StreamHandler()],
)
logger = logging.getLogger("backtest_analysis")


# 加载配置
def load_config():
    config_path = os.path.join(PROJECT_ROOT, "config/config.json")
    try:
        with open(config_path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"加载配置文件失败: {e}")
        return {"backtest": {"default_view": "daily", "chart_types": ["line", "bar", "scatter"]}}


# 模拟回测数据 - 实际应用中应从数据库或文件加载
def load_backtest_data():
    # 模拟最近100次回测数据
    np.random.seed(42)  # 设置随机种子以确保结果可重现
    dates = [datetime.now() - timedelta(days=i) for i in range(100)]
    dates.reverse()  # 从过去到现在

    strategies = ["AI策略1", "AI策略2", "AI策略3", "AI策略4", "AI策略5"]

    data = []
    for date in dates:
        for strategy in strategies:
            # 生成模拟收益率，AI策略1表现较好
            if strategy == "AI策略1":
                daily_return = np.random.normal(0.005, 0.01)
            else:
                daily_return = np.random.normal(0, 0.01)

            # 计算累计收益（假设初始资金为1）
            cum_return = (1 + daily_return) ** (i + 1) - 1 if i < 50 else (1 + daily_return) ** (100 - i) - 1

            # 计算最大回撤
            max_drawdown = np.random.uniform(0, 0.1)

            # 计算夏普比率
            sharpe_ratio = np.random.uniform(0.5, 2.5)

            data.append(
                {
                    "date": date,
                    "strategy": strategy,
                    "daily_return": daily_return,
                    "cum_return": cum_return,
                    "max_drawdown": max_drawdown,
                    "sharpe_ratio": sharpe_ratio,
                    "win_rate": np.random.uniform(0.4, 0.7),
                }
            )

    return pd.DataFrame(data)


# 获取最后一次回测数据
def get_last_backtest_data(data):
    last_date = data["date"].max()
    last_data = data[data["date"] == last_date]
    return last_data, last_date


# 按不同时间粒度聚合数据
def aggregate_data(data, view_type):
    if view_type == "daily":
        return data
    elif view_type == "weekly":
        # 按周聚合
        data["week"] = data["date"].dt.isocalendar().week
        data["year"] = data["date"].dt.year
        weekly_data = (
            data.groupby(["year", "week", "strategy"])
            .agg(
                {
                    "daily_return": "mean",
                    "cum_return": "last",
                    "max_drawdown": "mean",
                    "sharpe_ratio": "mean",
                    "win_rate": "mean",
                }
            )
            .reset_index()
        )
        # 创建周标签
        weekly_data["week_label"] = weekly_data.apply(lambda x: f"{x['year']}-W{x['week']}", axis=1)
        return weekly_data
    elif view_type == "monthly":
        # 按月聚合
        data["month"] = data["date"].dt.month
        data["year"] = data["date"].dt.year
        monthly_data = (
            data.groupby(["year", "month", "strategy"])
            .agg(
                {
                    "daily_return": "mean",
                    "cum_return": "last",
                    "max_drawdown": "mean",
                    "sharpe_ratio": "mean",
                    "win_rate": "mean",
                }
            )
            .reset_index()
        )
        # 创建月标签
        monthly_data["month_label"] = monthly_data.apply(lambda x: f"{x['year']}-{x['month']:02d}", axis=1)
        return monthly_data
    elif view_type == "backtest_count":
        # 按回测次数聚合（假设每次回测是独立的）
        data["backtest_id"] = data["date"].dt.strftime("%Y%m%d")
        count_data = (
            data.groupby(["backtest_id", "strategy"])
            .agg(
                {
                    "daily_return": "mean",
                    "cum_return": "last",
                    "max_drawdown": "mean",
                    "sharpe_ratio": "mean",
                    "win_rate": "mean",
                }
            )
            .reset_index()
        )
        # 按回测ID排序
        count_data = count_data.sort_values("backtest_id")
        # 添加回测次数列
        count_data["backtest_number"] = count_data.groupby("strategy").cumcount() + 1
        return count_data


# 绘制回测结果趋势图
def plot_backtest_trend(data, view_type, metric, chart_type):
    plt.figure(figsize=(12, 6))

    if view_type == "daily":
        x_column = "date"
        x_label = "日期"
    elif view_type == "weekly":
        x_column = "week_label"
        x_label = "周"
    elif view_type == "monthly":
        x_column = "month_label"
        x_label = "月"
    elif view_type == "backtest_count":
        x_column = "backtest_number"
        x_label = "回测次数"

    if chart_type == "line":
        for strategy in data["strategy"].unique():
            strategy_data = data[data["strategy"] == strategy]
            plt.plot(strategy_data[x_column], strategy_data[metric], label=strategy)
    elif chart_type == "bar":
        # 为了清晰显示，我们只绘制最后几个时间点
        latest_data = data.groupby("strategy").tail(10)
        sns.barplot(data=latest_data, x=x_column, y=metric, hue="strategy")
    elif chart_type == "scatter":
        for strategy in data["strategy"].unique():
            strategy_data = data[data["strategy"] == strategy]
            plt.scatter(strategy_data[x_column], strategy_data[metric], label=strategy, alpha=0.7)

    plt.title(f"{metric}趋势图 ({view_type})")
    plt.xlabel(x_label)
    plt.ylabel(metric)
    plt.legend()
    plt.tight_layout()

    # 对于日期类型的x轴，优化显示
    if view_type == "daily":
        plt.gca().xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
        plt.gca().xaxis.set_major_locator(mdates.WeekdayLocator())
        plt.xticks(rotation=45)
    elif view_type in ["weekly", "monthly"] and len(data[x_column].unique()) > 12:
        # 只显示部分标签，避免拥挤
        ticks = plt.gca().get_xticks()
        plt.xticks(ticks[:: len(ticks) // 12])
        plt.xticks(rotation=45)

    return plt


# 主函数
def main():
    # 页面配置
    st.set_page_config(page_title="回测专题 - AI智能炒股系统", page_icon="📊", layout="wide")

    # 标题
    st.title("回测专题分析")

    # 加载配置
    config = load_config()

    # 加载回测数据
    try:
        backtest_data = load_backtest_data()
        logger.info(f"成功加载回测数据，共 {len(backtest_data)} 条记录")
    except Exception as e:
        logger.error(f"加载回测数据失败: {e}")
        st.error("加载回测数据失败，请检查日志")
        return

    # 获取最后一次回测数据
    last_backtest_data, last_backtest_date = get_last_backtest_data(backtest_data)

    # 显示最后回测信息
    st.subheader("最后回测信息")
    col1, col2 = st.columns(2)
    with col1:
        st.write(f"最后回测时间: {last_backtest_date.strftime('%Y-%m-%d')}")
        st.write(f"回测策略数量: {len(last_backtest_data['strategy'].unique())}")
    with col2:
        st.write(
            f"数据时间范围: {backtest_data['date'].min().strftime('%Y-%m-%d')} 至 {backtest_data['date'].max().strftime('%Y-%m-%d')}"
        )
        st.write(f"总回测次数: {len(backtest_data['date'].unique())}")

    # 显示最后回测结果表格
    st.subheader("最后回测结果")
    st.dataframe(last_backtest_data)

    # 可视化配置
    st.subheader("回测结果可视化")
    col1, col2, col3 = st.columns(3)
    with col1:
        view_type = st.selectbox(
            "查看方式",
            ["daily", "weekly", "monthly", "backtest_count"],
            format_func=lambda x: {
                "daily": "按日",
                "weekly": "按周",
                "monthly": "按月",
                "backtest_count": "按回测次数",
            }[x],
            index=0,
        )
    with col2:
        metric = st.selectbox(
            "指标选择",
            ["daily_return", "cum_return", "max_drawdown", "sharpe_ratio", "win_rate"],
            format_func=lambda x: {
                "daily_return": "日收益率",
                "cum_return": "累计收益率",
                "max_drawdown": "最大回撤",
                "sharpe_ratio": "夏普比率",
                "win_rate": "胜率",
            }[x],
            index=1,
        )
    with col3:
        chart_type = st.selectbox(
            "图表类型",
            ["line", "bar", "scatter"],
            format_func=lambda x: {"line": "折线图", "bar": "柱状图", "scatter": "散点图"}[x],
            index=0,
        )

    # 聚合数据
    aggregated_data = aggregate_data(backtest_data, view_type)

    # 绘制图表
    fig = plot_backtest_trend(aggregated_data, view_type, metric, chart_type)
    st.pyplot(fig)

    # 策略对比分析
    st.subheader("策略对比分析")
    # 计算各策略的平均指标
    strategy_metrics = (
        backtest_data.groupby("strategy")
        .agg(
            {
                "daily_return": "mean",
                "cum_return": "last",
                "max_drawdown": "mean",
                "sharpe_ratio": "mean",
                "win_rate": "mean",
            }
        )
        .reset_index()
    )

    # 显示策略对比表格
    st.dataframe(strategy_metrics)

    # 绘制策略对比热力图
    plt.figure(figsize=(10, 6))
    # 标准化数据以便比较
    normalized_data = strategy_metrics.set_index("strategy").apply(lambda x: (x - x.min()) / (x.max() - x.min()))
    sns.heatmap(normalized_data, annot=True, cmap="coolwarm")
    plt.title("策略指标对比热力图 (标准化)")
    st.pyplot(plt)

    # 返回主页面链接
    st.markdown("[返回主页面](dashboard.py)")


if __name__ == "__main__":
    main()
