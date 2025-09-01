"""
新闻政策训练成果可视化仪表板
提供训练结果展示、模型对比分析、训练过程监控等功能
"""

import json
import os

from datetime import datetime
from typing import Any, Dict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import streamlit as st

from core.logging.log_config import get_logger
from ui.base_page import error_handler

# 设置中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False

logger = get_logger("news_policy_training_dashboard")


class NewsPolicyTrainingDashboard:
    """新闻政策训练成果可视化仪表板"""

    def __init__(self):
        self.models_path = os.path.join(os.path.dirname(__file__), "..", "models")
        self.evaluation_results_path = os.path.join(self.models_path, "evaluation_results.json")
        self.training_status_path = os.path.join(self.models_path, "training_status.json")

    @error_handler
    def load_evaluation_results(self) -> Dict[str, Any]:
        """加载训练评估结果"""
        try:
            if os.path.exists(self.evaluation_results_path):
                with open(self.evaluation_results_path, encoding="utf-8") as f:
                    return json.load(f)
            return {}
        except Exception as e:
            logger.error(f"加载评估结果失败: {e}")
            return {}

    @error_handler
    def load_training_history(self) -> pd.DataFrame:
        """加载训练历史数据"""
        # 这里后续会集成实际的训练历史数据
        # 目前返回模拟数据用于演示
        return pd.DataFrame(
            {
                "date": pd.date_range(start="2024-01-01", periods=30, freq="D"),
                "sharpe_ratio": np.random.normal(1.2, 0.3, 30),
                "max_drawdown": np.random.normal(-0.05, 0.02, 30),
                "win_rate": np.random.normal(0.65, 0.1, 30),
                "model_type": np.random.choice(["stable", "trend", "opportunistic"], 30),
            }
        )

    @error_handler
    def render_header(self):
        """渲染页面标题"""
        st.title("📊 新闻政策训练成果可视化")
        st.markdown("---")

    @error_handler
    def render_training_overview(self, results: Dict[str, Any]):
        """渲染训练概览"""
        st.header("🎯 训练概览")

        col1, col2, col3, col4 = st.columns(4)

        # 计算概览指标
        total_models = len(results)
        successful_models = sum(1 for r in results.values() if "error" not in r)
        avg_sharpe = np.mean([r.get("sharpe_ratio", 0) for r in results.values() if "sharpe_ratio" in r])
        avg_win_rate = np.mean([r.get("win_rate", 0) for r in results.values() if "win_rate" in r])

        with col1:
            st.metric("总模型数", total_models)
        with col2:
            st.metric("成功模型", successful_models)
        with col3:
            st.metric("平均Sharpe", f"{avg_sharpe:.3f}")
        with col4:
            st.metric("平均胜率", f"{avg_win_rate:.1%}")

    @error_handler
    def render_model_comparison(self, results: Dict[str, Any]):
        """渲染模型对比分析"""
        st.header("📈 模型对比分析")

        if not results:
            st.info("暂无训练结果数据")
            return

        # 准备对比数据
        comparison_data = []
        for model_name, metrics in results.items():
            if "error" not in metrics:
                comparison_data.append(
                    {
                        "模型名称": model_name,
                        "Sharpe比率": metrics.get("sharpe_ratio", 0),
                        "最大回撤": abs(metrics.get("max_drawdown", 0)),
                        "胜率": metrics.get("win_rate", 0),
                        "换手率": metrics.get("turnover_rate", 0),
                        "风险触线": metrics.get("risk_violations", 0),
                    }
                )

        if not comparison_data:
            st.warning("没有有效的训练结果")
            return

        df = pd.DataFrame(comparison_data)

        # 雷达图对比
        st.subheader("🎯 模型性能雷达图")
        self._render_radar_chart(df)

        # 热力图对比
        st.subheader("🔥 性能指标热力图")
        self._render_heatmap(df)

    @error_handler
    def _render_radar_chart(self, df: pd.DataFrame):
        """渲染雷达图"""
        fig, ax = plt.subplots(figsize=(10, 8), subplot_kw={"projection": "polar"})

        # 选择要展示的指标
        metrics = ["Sharpe比率", "胜率", "换手率"]

        for _idx, row in df.iterrows():
            values = [row[m] for m in metrics]
            values += values[:1]  # 闭合图形

            angles = np.linspace(0, 2 * np.pi, len(metrics) + 1, endpoint=True)

            ax.plot(angles, values, "o-", linewidth=2, label=row["模型名称"])
            ax.fill(angles, values, alpha=0.25)

        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(metrics)
        ax.set_ylim(0, 1)
        ax.legend()
        ax.set_title("模型性能雷达图")

        st.pyplot(fig)

    @error_handler
    def _render_heatmap(self, df: pd.DataFrame):
        """渲染热力图"""
        # 标准化数据用于热力图
        metrics_cols = ["Sharpe比率", "最大回撤", "胜率", "换手率", "风险触线"]
        heatmap_data = df[["模型名称", *metrics_cols]].set_index("模型名称")

        # 归一化到0-1范围
        heatmap_normalized = heatmap_data.copy()
        for col in metrics_cols:
            if col in ["最大回撤", "风险触线"]:  # 这些指标越小越好
                heatmap_normalized[col] = 1 - (heatmap_data[col] / heatmap_data[col].max())
            else:  # 其他指标越大越好
                heatmap_normalized[col] = heatmap_data[col] / heatmap_data[col].max()

        fig, ax = plt.subplots(figsize=(10, 6))
        sns.heatmap(
            heatmap_normalized, annot=True, fmt=".2f", cmap="RdYlGn", center=0.5, cbar_kws={"label": "标准化得分"}
        )
        plt.title("模型性能指标热力图")
        plt.tight_layout()
        st.pyplot(fig)

    @error_handler
    def render_training_process(self):
        """渲染训练过程监控"""
        st.header("📊 训练过程监控")

        tab1, tab2, tab3 = st.tabs(["训练进度", "Loss曲线", "参数变化"])

        with tab1:
            self._render_training_progress()

        with tab2:
            self._render_loss_curves()

        with tab3:
            self._render_parameter_changes()

    @error_handler
    def _render_training_progress(self):
        """渲染训练进度"""
        # 模拟训练进度数据
        progress_data = {
            "阶段": ["数据准备", "特征工程", "模型训练", "模型评估", "结果保存"],
            "进度": [100, 100, 85, 60, 0],
            "状态": ["完成", "完成", "进行中", "等待", "等待"],
        }

        df = pd.DataFrame(progress_data)

        # 进度条显示
        for _, row in df.iterrows():
            if row["状态"] == "完成":
                st.success(f"✅ {row['阶段']}: {row['进度']}%")
            elif row["状态"] == "进行中":
                st.warning(f"⏳ {row['阶段']}: {row['进度']}%")
                st.progress(row["进度"] / 100)
            else:
                st.info(f"🕐 {row['阶段']}: {row['进度']}%")

    @error_handler
    def _render_loss_curves(self):
        """渲染Loss曲线"""
        # 模拟loss数据
        epochs = np.arange(1, 101)
        train_loss = np.exp(-epochs * 0.05) * 0.8 + np.random.normal(0, 0.02, 100)
        val_loss = np.exp(-epochs * 0.04) * 0.9 + np.random.normal(0, 0.03, 100)

        fig, ax = plt.subplots(figsize=(12, 6))
        ax.plot(epochs, train_loss, label="训练损失", color="blue", linewidth=2)
        ax.plot(epochs, val_loss, label="验证损失", color="red", linewidth=2)
        ax.set_xlabel("训练轮次")
        ax.set_ylabel("损失值")
        ax.set_title("训练与验证损失曲线")
        ax.legend()
        ax.grid(True, alpha=0.3)

        st.pyplot(fig)

    @error_handler
    def _render_parameter_changes(self):
        """渲染参数变化"""
        # 模拟参数变化数据
        param_data = pd.DataFrame(
            {
                "epoch": range(1, 51),
                "learning_rate": [0.001 * (0.95**i) for i in range(50)],
                "epsilon": [0.1 * (0.99**i) for i in range(50)],
                "batch_size": [32] * 50,
            }
        )

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

        # 学习率变化
        ax1.plot(param_data["epoch"], param_data["learning_rate"], "g-", linewidth=2)
        ax1.set_xlabel("训练轮次")
        ax1.set_ylabel("学习率")
        ax1.set_title("学习率衰减曲线")
        ax1.grid(True, alpha=0.3)

        # Epsilon变化
        ax2.plot(param_data["epoch"], param_data["epsilon"], "b-", linewidth=2)
        ax2.set_xlabel("训练轮次")
        ax2.set_ylabel("探索率")
        ax2.set_title("Epsilon衰减曲线")
        ax2.grid(True, alpha=0.3)

        plt.tight_layout()
        st.pyplot(fig)

    @error_handler
    def render_news_policy_specific(self):
        """渲染新闻政策专项分析"""
        st.header("📰 新闻政策专项分析")

        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📊 新闻因子权重")
            # 模拟新闻权重数据
            news_weights = pd.DataFrame(
                {
                    "因子类型": ["政策利好", "行业新闻", "公司公告", "宏观经济"],
                    "权重": [0.35, 0.25, 0.25, 0.15],
                    "影响度": [8.5, 7.2, 6.8, 5.5],
                }
            )

            fig, ax = plt.subplots(figsize=(8, 6))
            bars = ax.bar(news_weights["因子类型"], news_weights["权重"])
            ax.set_ylabel("权重")
            ax.set_title("新闻政策因子权重分布")

            # 添加数值标签
            for bar in bars:
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width() / 2.0, height, f"{height:.2f}", ha="center", va="bottom")

            plt.xticks(rotation=45)
            st.pyplot(fig)

        with col2:
            st.subheader("🎯 政策影响分析")
            # 模拟政策影响数据
            policy_impact = pd.DataFrame(
                {
                    "政策类型": ["货币政策", "财政政策", "监管政策", "产业政策"],
                    "敏感度": [0.8, 0.7, 0.9, 0.6],
                    "响应速度": [1.2, 2.5, 0.8, 1.8],  # 天
                }
            )

            fig, ax = plt.subplots(figsize=(8, 6))
            ax.scatter(
                policy_impact["敏感度"],
                policy_impact["响应速度"],
                s=policy_impact["敏感度"] * 100,
                alpha=0.6,
                c=range(len(policy_impact)),
                cmap="viridis",
            )
            ax.set_xlabel("政策敏感度")
            ax.set_ylabel("响应速度(天)")
            ax.set_title("政策影响分析")

            # 添加标签
            for i, txt in enumerate(policy_impact["政策类型"]):
                ax.annotate(txt, (policy_impact["敏感度"].iloc[i], policy_impact["响应速度"].iloc[i]))

            st.pyplot(fig)

    @error_handler
    def render_download_section(self):
        """渲染下载功能"""
        st.header("📥 结果下载")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("📊 下载评估报告"):
                results = self.load_evaluation_results()
                if results:
                    st.download_button(
                        label="下载JSON格式",
                        data=json.dumps(results, ensure_ascii=False, indent=2),
                        file_name=f"training_evaluation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                        mime="application/json",
                    )

        with col2:
            if st.button("📈 下载图表数据"):
                # 生成CSV格式的数据
                results = self.load_evaluation_results()
                if results:
                    csv_data = self._prepare_csv_data(results)
                    st.download_button(
                        label="下载CSV格式",
                        data=csv_data,
                        file_name=f"training_metrics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv",
                    )

    @error_handler
    def _prepare_csv_data(self, results: Dict[str, Any]) -> str:
        """准备CSV格式数据"""
        import io

        output = io.StringIO()

        # 转换为DataFrame
        data = []
        for model_name, metrics in results.items():
            if "error" not in metrics:
                row = {"model_name": model_name}
                row.update(metrics)
                data.append(row)

        if data:
            df = pd.DataFrame(data)
            df.to_csv(output, index=False)
            return output.getvalue()
        return ""

    @error_handler
    def render(self):
        """渲染整个仪表板"""
        self.render_header()

        # 加载数据
        results = self.load_evaluation_results()

        # 渲染主要内容
        self.render_training_overview(results)
        self.render_model_comparison(results)
        self.render_training_process()
        self.render_news_policy_specific()
        self.render_download_section()

        # 页脚
        st.markdown("---")
        st.caption("新闻政策训练成果可视化仪表板 | 最后更新: {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def main():
    """主函数"""
    st.set_page_config(page_title="新闻政策训练成果", page_icon="📊", layout="wide")

    dashboard = NewsPolicyTrainingDashboard()
    dashboard.render()


if __name__ == "__main__":
    main()
