from typing import Any, cast

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage

logger = get_logger(__name__)


class NewsPolicyTrainingPage(ZBasePage):
    """新闻政策训练页面"""

    def __init__(self) -> None:
        """初始化新闻政策训练页面"""
        super().__init__(page_name="news_policy_training", title="🗞 新闻政策训练")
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

    # UnifiedBaseManager抽象方法实现
    def _initialize_impl(self) -> None:
        """初始化实现"""
        pass

    def _start_impl(self) -> None:
        """启动实现"""
        pass

    def _stop_impl(self) -> None:
        """停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass

    def render_content(self) -> None:
        """渲染新闻政策训练主界面"""
        st.markdown("---")

        # 创建标签页
        tab1, tab2, tab3 = st.tabs(["🏋️ 训练管理", "📚 训练历史", "⚙️ 配置管理"])

        with tab1:
            self._render_training_management()

        with tab2:
            self._render_training_history()

        with tab3:
            self._render_config_management()

    def _render_training_management(self) -> None:
        """渲染训练管理标签页"""
        st.subheader("🏋️ 训练管理")

        # 模型选择配置数据
        model_selection_config = [
            {
                "type": "selectbox",
                "label": "选择模型",
                "options": list(self.training_models.keys()),
                "format_func": lambda x: self.training_models[x]["name"],
                "help": "选择要训练的模型",
                "key": "model_id",
            }
        ]

        # 渲染模型选择
        col1, col2 = st.columns(2)
        with col1:
            for config in model_selection_config:
                if config["type"] == "selectbox":
                    model_id = st.selectbox(
                        config["label"],
                        config["options"],
                        format_func=config["format_func"],
                        help=config["help"],
                    )

        with col2:
            model_info = self.training_models[model_id]
            st.info(f"模型类型: {model_info['type']} | 状态: {model_info['status']}")

        # 训练参数配置数据
        st.subheader("⚙️ 训练参数")

        training_params_config: list[dict[str, Any]] = [
            {
                "type": "selectbox",
                "label": "数据集",
                "options": ["最新新闻数据", "历史政策数据", "混合数据集"],
                "key": "dataset",
            },
            {
                "type": "number_input",
                "label": "训练轮数",
                "min_value": 1,
                "max_value": 100,
                "value": 10,
                "help": "设置模型训练的轮数",
                "key": "training_epochs",
            },
            {
                "type": "number_input",
                "label": "学习率",
                "min_value": 0.0001,
                "max_value": 0.1,
                "value": 0.001,
                "step": 0.0001,
                "format": "%.4f",
                "help": "设置模型的学习率",
                "key": "learning_rate",
            },
            {
                "type": "number_input",
                "label": "批次大小",
                "min_value": 8,
                "max_value": 128,
                "value": 32,
                "help": "设置训练的批次大小",
                "key": "batch_size",
            },
            {
                "type": "slider",
                "label": "验证集比例",
                "min_value": 0.1,
                "max_value": 0.5,
                "value": 0.2,
                "step": 0.05,
                "help": "设置验证集占总数据的比例",
                "key": "validation_split",
            },
            {
                "type": "number_input",
                "label": "早停容忍值",
                "min_value": 3,
                "max_value": 20,
                "value": 5,
                "help": "连续多少轮无改善即停止训练",
                "key": "early_stopping_patience",
            },
        ]

        # 渲染训练参数（3列布局）
        cols = st.columns(3)
        param_values: dict[str, Any] = {}

        for i, config in enumerate(training_params_config):
            with cols[i % 3]:
                key = str(config["key"])
                if config["type"] == "selectbox":
                    param_values[key] = st.selectbox(config["label"], config["options"])
                elif config["type"] == "number_input":
                    label = str(config["label"])
                    min_value = cast(int | float, config["min_value"])
                    max_value = cast(int | float, config["max_value"])
                    value = cast(int | float, config["value"])
                    help_text = str(config["help"])

                    step = config.get("step")
                    fmt = config.get("format")

                    if step is not None and fmt is not None:
                        param_values[key] = st.number_input(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                            step=cast(int | float, step),
                            format=str(fmt),
                            help=help_text,
                        )
                    elif step is not None:
                        param_values[key] = st.number_input(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                            step=cast(int | float, step),
                            help=help_text,
                        )
                    elif fmt is not None:
                        param_values[key] = st.number_input(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                            format=str(fmt),
                            help=help_text,
                        )
                    else:
                        param_values[key] = st.number_input(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                            help=help_text,
                        )
                elif config["type"] == "slider":
                    param_values[key] = st.slider(
                        config["label"],
                        min_value=config["min_value"],
                        max_value=config["max_value"],
                        value=config["value"],
                        step=config["step"],
                        help=config["help"],
                    )

        # 提取参数值
        dataset = param_values.get("dataset")
        training_epochs = param_values.get("training_epochs")
        learning_rate = param_values.get("learning_rate")
        batch_size = param_values.get("batch_size")
        validation_split = param_values.get("validation_split")
        early_stopping_patience = param_values.get("early_stopping_patience")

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

        # 训练进度指标配置
        current_epoch = self.current_training_task.get("current_epoch", 0)
        total_epochs = self.current_training_task.get("total_epochs", 1)
        training_progress = f"{current_epoch}/{total_epochs}"

        training_metrics_data = [
            {"label": "训练进度", "value": training_progress, "help": "当前训练轮次/总轮次"},
            {
                "label": "损失值",
                "value": f"{self.current_training_task.get('loss', 0.0):.4f}",
                "help": "当前训练损失值",
            },
            {
                "label": "准确率",
                "value": f"{self.current_training_task.get('accuracy', 0.0):.2%}",
                "help": "当前模型准确率",
            },
            {
                "label": "已用时间",
                "value": self.current_training_task.get("elapsed_time", "00:00:00"),
                "help": "训练已用时间",
            },
        ]

        # 渲染训练进度指标
        cols = st.columns(4)
        for i, metric in enumerate(training_metrics_data):
            with cols[i]:
                st.metric(metric["label"], metric["value"], help=metric.get("help"))

                # 为训练进度添加进度条
                if metric["label"] == "训练进度":
                    current_epoch = self.current_training_task.get("current_epoch", 0)
                    total_epochs = self.current_training_task.get("total_epochs", 1)
                    progress = current_epoch / total_epochs
                    st.progress(progress)

        # 训练日志
        st.subheader("📋 训练日志")
        logs = self.current_training_task.get("logs", [])
        if logs:
            for log in logs[-5:]:  # 只显示最近5条日志
                st.text(log)
        else:
            st.info("暂无训练日志")

    def _render_training_history(self) -> None:
        """渲染训练历史标签页"""
        st.subheader("📚 训练历史")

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
            if status == "运行中":
                return "🟡 运行中"
            if status == "失败":
                return "❌ 失败"
            return status

        df["状态"] = df["状态"].apply(format_status)

        # 显示历史记录表格
        st.dataframe(df, use_container_width=True)

        # 训练统计
        st.subheader("📊 训练统计")

        # 计算训练统计指标
        total_trainings = len(df)
        successful_trainings = len(df[df["状态"] == "✅ 完成"])
        success_rate = successful_trainings / total_trainings if total_trainings > 0 else 0

        # 计算平均准确率（仅针对成功训练）
        successful_data = df[df["状态"] == "✅ 完成"]
        avg_accuracy = successful_data["准确率"].mean() if len(successful_data) > 0 else 0

        # 训练统计指标配置
        training_stats_data: list[dict[str, Any]] = [
            {"label": "总训练次数", "value": total_trainings, "help": "历史总训练任务数量"},
            {"label": "成功率", "value": f"{success_rate:.1%}", "help": "训练成功率比例"},
            {"label": "平均准确率", "value": f"{avg_accuracy:.2%}", "help": "成功训练的平均准确率"},
        ]

        # 渲染训练统计指标
        cols = st.columns(3)
        for i, metric in enumerate(training_stats_data):
            with cols[i]:
                st.metric(metric["label"], metric["value"], help=metric.get("help"))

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

        # 训练环境配置数据
        training_env_config = [
            {"type": "checkbox", "label": "启用GPU加速", "value": True, "key": "gpu_enabled"},
            {
                "type": "number_input",
                "label": "最大工作进程数",
                "min_value": 1,
                "max_value": 16,
                "value": 4,
                "help": "设置并行训练的最大工作进程数",
                "key": "max_workers",
            },
            {
                "type": "selectbox",
                "label": "内存限制",
                "options": ["4GB", "8GB", "16GB", "32GB"],
                "index": 1,
                "help": "设置训练进程的内存使用限制",
                "key": "memory_limit",
            },
            {
                "type": "number_input",
                "label": "检查点保存间隔",
                "min_value": 1,
                "max_value": 100,
                "value": 10,
                "help": "每多少轮保存一次模型检查点",
                "key": "checkpoint_interval",
            },
        ]

        # 渲染训练环境配置（2列布局）
        cols = st.columns(2)
        env_values = {}

        for i, config in enumerate(training_env_config):
            with cols[i % 2]:
                if config["type"] == "checkbox":
                    env_values[config["key"]] = st.checkbox(config["label"], value=config["value"])
                elif config["type"] == "number_input":
                    env_values[config["key"]] = st.number_input(
                        config["label"],
                        min_value=config["min_value"],
                        max_value=config["max_value"],
                        value=config["value"],
                        help=config["help"],
                    )
                elif config["type"] == "selectbox":
                    env_values[config["key"]] = st.selectbox(
                        config["label"],
                        config["options"],
                        index=config["index"],
                        help=config["help"],
                    )

        # 数据预处理配置
        st.subheader("🧪 数据预处理")

        # 数据预处理配置数据
        preprocessing_config: list[dict[str, Any]] = [
            {
                "type": "multiselect",
                "label": "文本预处理选项",
                "options": ["去除停用词", "词干提取", "小写转换", "去除标点"],
                "default": ["小写转换", "去除标点"],
                "key": "text_preprocessing",
            },
            {
                "type": "number_input",
                "label": "最大序列长度",
                "min_value": 50,
                "max_value": 1000,
                "value": 256,
                "help": "设置文本序列的最大长度",
                "key": "max_sequence_length",
            },
            {
                "type": "checkbox",
                "label": "启用数据增强",
                "value": False,
                "key": "data_augmentation",
            },
            {
                "type": "selectbox",
                "label": "优化器",
                "options": ["Adam", "SGD", "RMSprop", "AdamW"],
                "index": 0,
                "help": "选择训练使用的优化器",
                "key": "optimizer",
            },
        ]

        # 渲染数据预处理配置（2列布局）
        cols = st.columns(2)
        preprocessing_values: dict[str, Any] = {}

        for i, config in enumerate(preprocessing_config):
            with cols[i % 2]:
                key = str(config["key"])
                if config["type"] == "multiselect":
                    preprocessing_values[key] = st.multiselect(
                        config["label"], config["options"], default=config["default"]
                    )
                elif config["type"] == "number_input":
                    preprocessing_values[key] = st.number_input(
                        config["label"],
                        min_value=config["min_value"],
                        max_value=config["max_value"],
                        value=config["value"],
                        help=config["help"],
                    )
                elif config["type"] == "checkbox":
                    preprocessing_values[key] = st.checkbox(config["label"], value=config["value"])
                elif config["type"] == "selectbox":
                    preprocessing_values[key] = st.selectbox(
                        config["label"],
                        config["options"],
                        index=config["index"],
                        help=config["help"],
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
            # NLP模型配置数据
            nlp_config = [
                {
                    "type": "number_input",
                    "label": "嵌入维度",
                    "min_value": 50,
                    "max_value": 512,
                    "value": 128,
                    "key": "embedding_dim",
                },
                {
                    "type": "number_input",
                    "label": "隐藏层大小",
                    "min_value": 64,
                    "max_value": 1024,
                    "value": 256,
                    "key": "hidden_size",
                },
                {
                    "type": "number_input",
                    "label": "层数",
                    "min_value": 1,
                    "max_value": 10,
                    "value": 2,
                    "key": "num_layers",
                },
                {
                    "type": "slider",
                    "label": "Dropout率",
                    "min_value": 0.0,
                    "max_value": 0.5,
                    "value": 0.1,
                    "key": "dropout_rate",
                },
            ]

            # 渲染NLP模型配置（2列布局）
            cols = st.columns(2)
            config_values = {}

            for i, config in enumerate(nlp_config):
                with cols[i % 2]:
                    if config["type"] == "number_input":
                        config_values[config["key"]] = st.number_input(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                        )
                    elif config["type"] == "slider":
                        config_values[config["key"]] = st.slider(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                        )

            return config_values

        if model_info["type"] == "ML":
            # 机器学习模型配置数据
            ml_config: list[dict[str, Any]] = [
                {
                    "type": "number_input",
                    "label": "估计器数量",
                    "min_value": 10,
                    "max_value": 1000,
                    "value": 100,
                    "key": "n_estimators",
                },
                {
                    "type": "number_input",
                    "label": "最大深度",
                    "min_value": 3,
                    "max_value": 20,
                    "value": 10,
                    "key": "max_depth",
                },
                {
                    "type": "number_input",
                    "label": "学习率",
                    "min_value": 0.01,
                    "max_value": 1.0,
                    "value": 0.1,
                    "key": "learning_rate",
                },
                {
                    "type": "slider",
                    "label": "子采样率",
                    "min_value": 0.5,
                    "max_value": 1.0,
                    "value": 0.8,
                    "key": "subsample",
                },
            ]

            # 渲染ML模型配置（2列布局）
            cols = st.columns(2)
            ml_config_values: dict[str, Any] = {}

            for i, config in enumerate(ml_config):
                with cols[i % 2]:
                    key = str(config["key"])
                    if config["type"] == "number_input":
                        label = str(config["label"])
                        min_value = cast(int | float, config["min_value"])
                        max_value = cast(int | float, config["max_value"])
                        value = cast(int | float, config["value"])
                        ml_config_values[key] = st.number_input(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                        )
                    elif config["type"] == "slider":
                        label = str(config["label"])
                        min_value = cast(int | float, config["min_value"])
                        max_value = cast(int | float, config["max_value"])
                        value = cast(int | float, config["value"])
                        ml_config_values[key] = st.slider(
                            label,
                            min_value=min_value,
                            max_value=max_value,
                            value=value,
                        )

            return ml_config_values

        return {}

    def _start_training(self, model_id: str, params: dict) -> None:
        """开始训练任务"""
        # 这里应该调用真实的训练逻辑
        self.current_training_task = {
            "model_id": model_id,
            "params": params,
            "status": "运行中",
            "current_epoch": 0,
            "total_epochs": params["epochs"],
            "loss": 0.0,
            "accuracy": 0.0,
            "logs": [f"开始训练 {self.training_models[model_id]['name']}"],
        }

        st.success(f"🚀 {self.training_models[model_id]['name']} 训练任务已启动")


def render_news_policy_training() -> None:
    """兼容性入口的新闻政策训练渲染函数"""
    page = NewsPolicyTrainingPage()
    page.render()
