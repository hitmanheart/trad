from typing import Any

import pandas as pd
import streamlit as st
from zui.base.page import ZBasePage

from zinfra.logging import get_logger

logger = get_logger(__name__)


class NewsPolicyTrainingPage(ZBasePage):
    """新闻政策训练页面"""

    def __init__(self) -> None:
        """初始化新闻政策训练页面"""
        super().__init__()
        self.title = "📰 新闻政策训练"
        _ = "news_policy_training"
        self.current_training_task: dict[str, Any] | None = None
        self.training_models = {
            "sentiment_model": {
                "name": "情感分析模型",
                "type": "NLP",
                "status": "active",
            },
            "policy_model": {
                "name": "政策影响模型",
                "type": "ML",
                "status": "active",
            },
            "news_classifier": {
                "name": "新闻分类模型",
                "type": "NLP",
                "status": "inactive",
            },
        }

    def render(self) -> None:
        """渲染新闻政策训练主界面"""
        st.title(self.title)
        st.markdown("---")

        # 创建标签页
        tab1, tab2, tab3 = st.tabs(["🏋️ 训练管理", "📈 训练历史", "⚙️ 配置管理"])

        with tab1:
            self._render_training_management()

        with tab2:
            self._render_training_history()

        with tab3:
            self._render_config_management()

    def _render_training_management(self) -> None:
        """渲染训练管理标签页"""
        st.subheader("🏋️ 训练管理")

        # 模型选择
        col1, col2 = st.columns(2)

        with col1:
            model_id = st.selectbox(
                "选择模型",
                list(self.training_models.keys()),
                format_func=lambda x: self.training_models[x]["name"],
                help="选择要训练的模型",
            )

        with col2:
            model_info = self.training_models[model_id]
            st.info(f"模型类型: {model_info['type']} | 状态: {model_info['status']}")

        # 训练参数配置
        st.subheader("⚙️ 训练参数")

        col1, col2, col3 = st.columns(3)

        with col1:
            # 数据集选择
            dataset = st.selectbox(
                "数据集",
                options=["最新新闻数据", "历史政策数据", "混合数据集"],
            )

            # 限制输入范围以避免过长的训练时间
            training_epochs = st.number_input(
                "训练轮数",
                min_value=1,
                max_value=100,
                value=10,
                help="设置模型训练的轮数",
            )

        with col2:
            # 学习率
            learning_rate = st.number_input(
                "学习率",
                min_value=0.0001,
                max_value=0.1,
                value=0.001,
                step=0.0001,
                format="%.4f",
                help="设置模型的学习率",
            )

            # 限制输入范围以避免过大的批次
            batch_size = st.number_input(
                "批次大小",
                min_value=8,
                max_value=128,
                value=32,
                help="设置训练的批次大小",
            )

        with col3:
            # 限制输入范围以避免过高的验证比例
            validation_split = st.slider(
                "验证集比例",
                min_value=0.1,
                max_value=0.5,
                value=0.2,
                step=0.05,
                help="设置验证集占总数据的比例",
            )

            # 早停耐心值
            early_stopping_patience = st.number_input(
                "早停耐心值",
                min_value=3,
                max_value=20,
                value=5,
                help="连续多少轮无改善后停止训练",
            )

        # 开始训练按钮
        if st.button("🚀 开始训练", type="primary"):
            self._start_training(
                model_id,
                {
                    "dataset": dataset,
                    "epochs": training_epochs,
                    "learning_rate": learning_rate,
                    "batch_size": batch_size,
                    "validation_split": validation_split,
                    "early_stopping_patience": early_stopping_patience,
                },
            )

        # 显示当前训练任务状态
        if self.current_training_task:
            self._render_current_training_status()

    def _render_current_training_status(self) -> None:
        """渲染当前训练状态"""
        st.subheader("📊 当前训练状态")

        if not self.current_training_task:
            st.info("当前无训练任务")
            return

        # 训练进度
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            current_epoch = self.current_training_task.get("current_epoch", 0)
            total_epochs = self.current_training_task.get("total_epochs", 1)
            progress = current_epoch / total_epochs
            st.metric("训练进度", f"{current_epoch}/{total_epochs}")
            st.progress(progress)

        with col2:
            st.metric("损失值", f"{self.current_training_task.get('loss', 0.0):.4f}")

        with col3:
            st.metric("准确率", f"{self.current_training_task.get('accuracy', 0.0):.2%}")

        with col4:
            elapsed_time = self.current_training_task.get("elapsed_time", "00:00:00")
            st.metric("已用时间", elapsed_time)

        # 训练日志
        st.subheader("📝 训练日志")
        logs = self.current_training_task.get("logs", [])
        if logs:
            for log in logs[-5:]:  # 只显示最近5条日志
                st.text(log)
        else:
            st.info("暂无训练日志")

    def _render_training_history(self) -> None:
        """渲染训练历史标签页"""
        st.subheader("📈 训练历史")

        # 模拟训练历史数据
        history_data = [
            {
                "时间": "2024-01-15 10:30:00",
                "模型": "情感分析模型",
                "数据集": "最新新闻数据",
                "状态": "完成",
                "准确率": 0.85,
                "耗时": "2小时15分钟",
            },
            {
                "时间": "2024-01-14 14:20:00",
                "模型": "政策影响模型",
                "数据集": "历史政策数据",
                "状态": "完成",
                "准确率": 0.78,
                "耗时": "4小时30分钟",
            },
            {
                "时间": "2024-01-13 09:15:00",
                "模型": "新闻分类模型",
                "数据集": "混合数据集",
                "状态": "失败",
                "准确率": 0.0,
                "耗时": "1小时10分钟",
            },
        ]

        # 转换为DataFrame
        df = pd.DataFrame(history_data)

        # 添加状态格式化
        def format_status(status):
            if status == "完成":
                return "✅ 完成"
            if status == "进行中":
                return "🟡 进行中"
            if status == "失败":
                return "❌ 失败"
            return status

        df["状态"] = df["状态"].apply(format_status)

        # 显示历史记录表格
        st.dataframe(df, use_container_width=True)

        # 训练统计
        st.subheader("📊 训练统计")

        col1, col2, col3 = st.columns(3)

        with col1:
            total_trainings = len(history_data)
            st.metric("总训练次数", total_trainings)

        with col2:
            success_rate = (
                len(df[df["状态"].str.contains("完成")]) / total_trainings
                if total_trainings > 0
                else 0
            )
            st.metric("成功率", f"{success_rate:.1%}")

        with col3:
            avg_accuracy = (
                df[df["准确率"] > 0]["准确率"].mean()
                if len(df[df["准确率"] > 0]) > 0
                else 0
            )
            st.metric("平均准确率", f"{avg_accuracy:.2%}")

        # 训练趋势图
        if len(df) > 0:
            st.subheader("📈 准确率趋势")
            accuracy_data = df[df["准确率"] > 0]
            if len(accuracy_data) > 0:
                st.line_chart(accuracy_data.set_index("时间")["准确率"])

    def _render_config_management(self) -> None:
        """渲染配置管理标签页"""
        st.subheader("⚙️ 配置管理")

        # 训练环境配置
        st.subheader("🖥️ 训练环境")

        col1, col2 = st.columns(2)

        with col1:
            _ = st.checkbox("启用GPU加速", value=True)

            # 限制输入范围以避免过多的工作进程
            _ = st.number_input(
                "最大工作进程数",
                min_value=1,
                max_value=16,
                value=4,
                help="设置并行训练的最大工作进程数",
            )

        with col2:
            _ = st.selectbox(
                "内存限制",
                ["4GB", "8GB", "16GB", "32GB"],
                index=1,
                help="设置训练过程的内存使用限制",
            )

            _ = st.number_input(
                "检查点保存间隔",
                min_value=1,
                max_value=100,
                value=10,
                help="每多少轮保存一次模型检查点",
            )

        # 数据预处理配置
        st.subheader("🔧 数据预处理")

        col1, col2 = st.columns(2)

        with col1:
            _ = st.multiselect(
                "文本预处理选项",
                ["去除停用词", "词干提取", "小写转换", "去除标点"],
                default=["小写转换", "去除标点"],
            )

            # 限制输入范围以避免过长的序列
            _ = st.number_input(
                "最大序列长度",
                min_value=50,
                max_value=1000,
                value=256,
                help="设置文本序列的最大长度",
            )

        with col2:
            _ = st.checkbox("启用数据增强", value=False)

            # 优化器选择
            _ = st.selectbox(
                "优化器",
                ["Adam", "SGD", "RMSprop", "AdamW"],
                index=0,
                help="选择训练使用的优化器",
            )

        # 模型配置
        st.subheader("🤖 模型配置")

        # 为每个模型提供特定配置
        selected_model = st.selectbox(
            "配置模型",
            list(self.training_models.keys()),
            format_func=lambda x: self.training_models[x]["name"],
        )

        self._get_model_config_ui(selected_model)

        # 保存配置按钮
        if st.button("💾 保存配置", type="primary"):
            st.success("训练配置已保存")

    def _get_model_config_ui(self, model_id: str) -> dict:
        """获取特定模型的配置UI"""
        model_info = self.training_models[model_id]

        if model_info["type"] == "NLP":
            # NLP模型配置
            col1, col2 = st.columns(2)

            with col1:
                embedding_dim = st.number_input("嵌入维度", min_value=50, max_value=512, value=128)
                hidden_size = st.number_input("隐藏层大小", min_value=64, max_value=1024, value=256)

            with col2:
                num_layers = st.number_input("层数", min_value=1, max_value=10, value=2)
                dropout_rate = st.slider("Dropout率", min_value=0.0, max_value=0.5, value=0.1)

            return {
                "embedding_dim": embedding_dim,
                "hidden_size": hidden_size,
                "num_layers": num_layers,
                "dropout_rate": dropout_rate,
            }

        if model_info["type"] == "ML":
            # 机器学习模型配置
            col1, col2 = st.columns(2)

            with col1:
                n_estimators = st.number_input(
                    "估计器数量",
                    min_value=10,
                    max_value=1000,
                    value=100,
                )
                max_depth = st.number_input(
                    "最大深度",
                    min_value=3,
                    max_value=20,
                    value=10,
                )

            with col2:
                learning_rate = st.number_input(
                    "学习率",
                    min_value=0.01,
                    max_value=1.0,
                    value=0.1,
                )
                subsample = st.slider(
                    "子采样率",
                    min_value=0.5,
                    max_value=1.0,
                    value=0.8,
                )

            return {
                "n_estimators": n_estimators,
                "max_depth": max_depth,
                "learning_rate": learning_rate,
                "subsample": subsample,
            }

        return {}

    def _start_training(self, model_id: str, params: dict) -> None:
        """开始训练任务"""
        # 这里应该调用真实的训练逻辑
        self.current_training_task = {
            "model_id": model_id,
            "params": params,
            "status": "进行中",
            "current_epoch": 0,
            "total_epochs": params["epochs"],
            "loss": 0.0,
            "accuracy": 0.0,
            "logs": [f"开始训练 {self.training_models[model_id]['name']}"],
        }

        st.success(f"🚀 {self.training_models[model_id]['name']} 训练任务已启动")


def render_news_policy_training() -> None:
    """兼容旧入口的新闻政策训练渲染函数
    """
    page = NewsPolicyTrainingPage()
    page.render()
