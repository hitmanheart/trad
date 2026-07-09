from collections.abc import Callable
from typing import cast

import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage

logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_MODEL_STATUS_LABELS: dict[str, str] = {
    "available": "可用",
    "unavailable": "不可用",
    "unknown": "未知",
}


def _humanize_model_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "未知"
    return _MODEL_STATUS_LABELS.get(key, str(value))


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


class NewsPolicyTrainingPage(ZBasePage):
    """新闻政策训练页面"""

    def __init__(self) -> None:
        """初始化新闻政策训练页面"""
        super().__init__(page_name="news_policy_training", title="🗞 新闻政策训练")
        self.current_training_task: JsonDict | None = None
        self.training_models: dict[str, JsonDict] = {
            "sentiment_model": {
                "name": "情感分析模型",
                "type": "NLP",
                # 约束：未接入真实训练后端前，禁止用“演示/模拟指标”冒充真能力。
                "status": "unavailable",
                "reason": "未接入真实训练后端（已移除演示/模拟训练数据）",
            },
            "policy_model": {
                "name": "政策影响模型",
                "type": "ML",
                "status": "unavailable",
                "reason": "未接入真实训练后端（已移除演示/模拟训练数据）",
            },
            "news_classifier": {
                "name": "新闻分类模型",
                "type": "NLP",
                "status": "unavailable",
                "reason": "未接入真实训练后端（已移除演示/模拟训练数据）",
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
        st.info(
            "该页面当前仅用于配置查看；真实训练后端尚未接入（为避免误导，已移除演示/模拟训练能力）。"
        )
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
                    label = cast(str, config["label"])
                    options = cast(list[str], config["options"])
                    format_func = cast(Callable[[str], str], config["format_func"])
                    help_text = cast(str, config["help"])
                    key = cast(str, config["key"])

                    model_id = st.selectbox(
                        label,
                        options,
                        format_func=format_func,
                        help=help_text,
                        key=key,
                    )

        with col2:
            model_info = self.training_models[model_id]
            status = model_info.get("status", "unknown")
            reason = model_info.get("reason")
            st.info(
                f"模型类型：{model_info['type']}；"
                f"当前状态：{_humanize_model_status(status)}。"
            )
            if status != "available" and reason:
                st.warning(f"当前不能开始真实训练：{reason}")

        # 训练参数配置数据
        st.subheader("⚙️ 训练参数")

        training_params_config: JsonRows = [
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
        param_values: JsonDict = {}

        for i, config in enumerate(training_params_config):
            with cols[i % 3]:
                key = str(config["key"])
                if config["type"] == "selectbox":
                    label = cast(str, config["label"])
                    options = cast(list[str], config["options"])
                    param_values[key] = st.selectbox(label, options)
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
                    label = cast(str, config["label"])
                    min_value = cast(float, config["min_value"])
                    max_value = cast(float, config["max_value"])
                    value = cast(float, config["value"])
                    step = cast(float, config["step"])
                    help_text = cast(str, config["help"])
                    param_values[key] = st.slider(
                        label,
                        min_value=min_value,
                        max_value=max_value,
                        value=value,
                        step=step,
                        help=help_text,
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

        # 约束：真实训练未接入前，loss/accuracy 等指标必须为 N/A（fail-fast，不造假）。
        status = self.current_training_task.get("status", "unknown")
        error = self.current_training_task.get("error")
        st.info(f"当前状态：{status}")
        if error:
            st.error(str(error))

        # 训练进度指标配置
        current_epoch = _int_or_zero(self.current_training_task.get("current_epoch"))
        total_epochs = _int_or_zero(self.current_training_task.get("total_epochs"))
        training_progress = f"{current_epoch}/{total_epochs}"

        loss_val = self.current_training_task.get("loss")
        acc_val = self.current_training_task.get("accuracy")
        loss_float = _float_or_none(loss_val)
        acc_float = _float_or_none(acc_val)
        loss_str = "N/A" if loss_float is None else f"{loss_float:.4f}"
        acc_str = "N/A" if acc_float is None else f"{acc_float:.2%}"

        training_metrics_data: JsonRows = [
            {"label": "训练进度", "value": training_progress, "help": "当前训练轮次/总轮次"},
            {
                "label": "损失值",
                "value": loss_str,
                "help": "当前训练损失值（真实训练未接入则为 N/A）",
            },
            {
                "label": "准确率",
                "value": acc_str,
                "help": "当前模型准确率（真实训练未接入则为 N/A）",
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
                st.metric(str(metric["label"]), str(metric["value"]), help=str(metric.get("help") or ""))

                # 为训练进度添加进度条
                if metric["label"] == "训练进度":
                    denom = total_epochs if total_epochs > 0 else 1
                    progress = current_epoch / denom
                    st.progress(progress)

        # 训练日志
        st.subheader("📋 训练日志")
        logs = _list_or_empty(self.current_training_task.get("logs"))
        if logs:
            for log in logs[-5:]:  # 只显示最近5条日志
                st.text(log)
        else:
            st.info("暂无训练日志")

    def _render_training_history(self) -> None:
        """渲染训练历史标签页

        说明：已移除演示/模拟训练历史，避免误导。
        """
        st.subheader("📚 训练历史")
        st.info("暂无真实训练历史记录（已移除演示/模拟数据）。")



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
        env_values: JsonDict = {}

        for i, config in enumerate(training_env_config):
            with cols[i % 2]:
                if config["type"] == "checkbox":
                    key = cast(str, config["key"])
                    label = cast(str, config["label"])
                    checked_value = cast(bool, config["value"])
                    env_values[key] = st.checkbox(label, value=checked_value)
                elif config["type"] == "number_input":
                    key = cast(str, config["key"])
                    label = cast(str, config["label"])
                    min_value = cast(int, config["min_value"])
                    max_value = cast(int, config["max_value"])
                    input_value = cast(int, config["value"])
                    help_text = cast(str, config["help"])
                    env_values[key] = st.number_input(
                        label,
                        min_value=min_value,
                        max_value=max_value,
                        value=input_value,
                        help=help_text,
                    )
                elif config["type"] == "selectbox":
                    key = cast(str, config["key"])
                    label = cast(str, config["label"])
                    options = cast(list[str], config["options"])
                    index = cast(int, config["index"])
                    help_text = cast(str, config["help"])
                    env_values[key] = st.selectbox(
                        label,
                        options,
                        index=index,
                        help=help_text,
                    )

        # 数据预处理配置
        st.subheader("🧪 数据预处理")

        # 数据预处理配置数据
        preprocessing_config: JsonRows = [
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
        preprocessing_values: JsonDict = {}

        for i, config in enumerate(preprocessing_config):
            with cols[i % 2]:
                key = str(config["key"])
                if config["type"] == "multiselect":
                    label = cast(str, config["label"])
                    options = cast(list[str], config["options"])
                    default = cast(list[str], config["default"])
                    preprocessing_values[key] = st.multiselect(
                        label,
                        options,
                        default=default,
                    )
                elif config["type"] == "number_input":
                    label = cast(str, config["label"])
                    min_value = cast(int, config["min_value"])
                    max_value = cast(int, config["max_value"])
                    input_value = cast(int, config["value"])
                    help_text = cast(str, config["help"])
                    preprocessing_values[key] = st.number_input(
                        label,
                        min_value=min_value,
                        max_value=max_value,
                        value=input_value,
                        help=help_text,
                    )
                elif config["type"] == "checkbox":
                    label = cast(str, config["label"])
                    checked_value = cast(bool, config["value"])
                    preprocessing_values[key] = st.checkbox(label, value=checked_value)
                elif config["type"] == "selectbox":
                    label = cast(str, config["label"])
                    options = cast(list[str], config["options"])
                    index = cast(int, config["index"])
                    help_text = cast(str, config["help"])
                    preprocessing_values[key] = st.selectbox(
                        label,
                        options,
                        index=index,
                        help=help_text,
                    )

        # 模型配置
        st.subheader("🤖 模型配置")

        # 为每个模型提供特定配置
        model_options = list(self.training_models.keys())
        selected_model = st.selectbox(
            "配置模型",
            model_options,
            format_func=lambda x: str(self.training_models[str(x)]["name"]),
        )

        self._get_model_config_ui(selected_model)

        # 保存配置按钮
        if st.button("💾 保存配置", type="primary"):
            st.success("配置已保存到当前页面状态。注意：真实训练后端尚未接入，本页仍不会启动正式训练。")

    def _get_model_config_ui(self, model_id: str) -> JsonDict:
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
            config_values: JsonDict = {}

            for i, config in enumerate(nlp_config):
                with cols[i % 2]:
                    if config["type"] == "number_input":
                        key = cast(str, config["key"])
                        label = cast(str, config["label"])
                        min_value_int = cast(int, config["min_value"])
                        max_value_int = cast(int, config["max_value"])
                        value_int = cast(int, config["value"])
                        config_values[key] = st.number_input(
                            label,
                            min_value=min_value_int,
                            max_value=max_value_int,
                            value=value_int,
                        )
                    elif config["type"] == "slider":
                        key = cast(str, config["key"])
                        label = cast(str, config["label"])
                        min_value_float = cast(float, config["min_value"])
                        max_value_float = cast(float, config["max_value"])
                        value_float = cast(float, config["value"])
                        config_values[key] = st.slider(
                            label,
                            min_value=min_value_float,
                            max_value=max_value_float,
                            value=value_float,
                        )

            return config_values

        if model_info["type"] == "ML":
            # 机器学习模型配置数据
            ml_config: JsonRows = [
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
            ml_config_values: JsonDict = {}

            for i, config in enumerate(ml_config):
                with cols[i % 2]:
                      key = str(config["key"])
                      if config["type"] == "number_input":
                          label = cast(str, config["label"])
                          min_raw = cast(int | float, config["min_value"])
                          max_raw = cast(int | float, config["max_value"])
                          value_raw = cast(int | float, config["value"])

                          if (
                              isinstance(min_raw, int)
                              and isinstance(max_raw, int)
                              and isinstance(value_raw, int)
                          ):
                              ml_config_values[key] = st.number_input(
                                  label,
                                  min_value=min_raw,
                                  max_value=max_raw,
                                  value=value_raw,
                              )
                          else:
                              ml_config_values[key] = st.number_input(
                                  label,
                                  min_value=float(min_raw),
                                  max_value=float(max_raw),
                                  value=float(value_raw),
                              )
                      elif config["type"] == "slider":
                          label = cast(str, config["label"])
                          min_value = float(cast(int | float, config["min_value"]))
                          max_value = float(cast(int | float, config["max_value"]))
                          value = float(cast(int | float, config["value"]))
                          ml_config_values[key] = st.slider(
                              label,
                              min_value=min_value,
                              max_value=max_value,
                              value=value,
                          )

            return ml_config_values

        return {}

    def _start_training(self, model_id: str, params: JsonDict) -> None:
        """开始训练任务"""
        model_info = self.training_models.get(model_id, {"name": model_id})

        # fail-fast：未接入真实训练后端时，显式标记为失败，不产生“看起来像真的”loss/accuracy。
        err = "新闻/政策训练后端尚未接入：当前不支持真实训练（已移除演示/模拟训练能力）。"
        logger.error(err)
        self.current_training_task = {
            "model_id": model_id,
            "params": params,
            "status": "失败",
            "error": err,
            "current_epoch": 0,
            "total_epochs": params.get("epochs", 0),
            "loss": None,
            "accuracy": None,
            "logs": [f"训练启动失败: {model_info.get('name')} - {err}"],
        }

        st.error(f"❌ {model_info.get('name')}：{err}")


def render_news_policy_training() -> None:
    """兼容性入口的新闻政策训练渲染函数"""
    page = NewsPolicyTrainingPage()
    page.render()
