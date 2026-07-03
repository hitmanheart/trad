# ruff: noqa: E402
from collections.abc import Callable
from typing import Literal, TypedDict

from zinfra.logging import get_logger

"""Training Controls Component

Handles training control panel UI including data selection,
training parameters, and execution controls.
"""

import logging

import streamlit as st

logger = get_logger(__name__)


class _SelectboxConfig(TypedDict):
    type: Literal["selectbox"]
    label: str
    options: list[str]
    help: str


class _SliderConfig(TypedDict):
    type: Literal["slider"]
    label: str
    min_value: float
    max_value: float
    value: float
    step: float
    help: str


class _NumberInputConfig(TypedDict):
    label: str
    min_value: int | float
    max_value: int | float
    value: int | float
    step: int | float
    help: str


class _ButtonConfig(TypedDict):
    label: str
    type: Literal["primary", "secondary"]
    action: Callable[[], None]


_DataComponentConfig = _SelectboxConfig | _SliderConfig


class TrainingControlsRenderer:
    """Training controls UI renderer"""

    def __init__(self, logger_instance: logging.Logger | None = None) -> None:
        self.logger = logger_instance or logger

    def render(
        self,
        start_training_callback: Callable[[], None],
        pause_training_callback: Callable[[], None],
        stop_training_callback: Callable[[], None],
    ) -> None:
        """Render training controls UI

        Args:
            start_training_callback: Callback to start training
            pause_training_callback: Callback to pause training
            stop_training_callback: Callback to stop training
        """
        st.subheader("🎯 模型训练")

        # Training data selection
        self._render_data_selection()

        # Training parameters
        self._render_training_params()

        # Training controls
        st.subheader("⚡ 训练控制")
        self._render_training_execution(
            start_training_callback,
            pause_training_callback,
            stop_training_callback,
        )

        # Progress display
        self._render_progress_display()

    def _render_data_selection(self) -> None:
        """Render training data selection UI"""
        num_columns = 2
        data_components: list[_DataComponentConfig] = [
            {
                "type": "selectbox",
                "label": "训练数据周期",
                "options": ["1年", "2年", "3年", "5年", "自定义"],
                "help": "选择训练数据的时间范围",
            },
            {
                "type": "slider",
                "label": "验证集比例",
                "min_value": 0.1,
                "max_value": 0.5,
                "value": 0.2,
                "step": 0.05,
                "help": "验证集占训练数据的比例",
            },
        ]

        data_cols = st.columns(num_columns)
        for idx, component in enumerate(data_components):
            with data_cols[idx % len(data_cols)]:
                if component["type"] == "selectbox":
                    _ = st.selectbox(
                        component["label"],
                        component["options"],
                        help=component["help"],
                    )
                elif component["type"] == "slider":
                    _ = st.slider(
                        component["label"],
                        min_value=component["min_value"],
                        max_value=component["max_value"],
                        value=component["value"],
                        step=component["step"],
                        help=component["help"],
                    )

    def _render_training_params(self) -> None:
        """Render training parameters UI"""
        with st.expander("🔧 训练参数"):
            num_columns = 3
            components: list[_NumberInputConfig] = [
                {
                    "label": "学习率",
                    "min_value": 0.0001,
                    "max_value": 0.1,
                    "value": 0.001,
                    "step": 0.0001,
                    "help": "模型训练的学习率",
                },
                {
                    "label": "批次大小",
                    "min_value": 16,
                    "max_value": 512,
                    "value": 32,
                    "step": 16,
                    "help": "训练时的批次大小",
                },
                {
                    "label": "训练轮次",
                    "min_value": 10,
                    "max_value": 1000,
                    "value": 100,
                    "step": 10,
                    "help": "模型训练的轮次",
                },
            ]

            params_cols = st.columns(num_columns)
            for idx, component in enumerate(components):
                with params_cols[idx % len(params_cols)]:
                    _ = st.number_input(
                        component["label"],
                        min_value=component["min_value"],
                        max_value=component["max_value"],
                        value=component["value"],
                        step=component["step"],
                        help=component["help"],
                    )

    def _render_training_execution(
        self,
        start_callback: Callable[[], None],
        pause_callback: Callable[[], None],
        stop_callback: Callable[[], None],
    ) -> None:
        """Render training execution controls"""
        num_columns = 3
        buttons: list[_ButtonConfig] = [
            {
                "label": "🎯 开始训练",
                "type": "primary",
                "action": start_callback,
            },
            {
                "label": "⏸️ 暂停训练",
                "type": "secondary",
                "action": pause_callback,
            },
            {
                "label": "⏹️ 停止训练",
                "type": "secondary",
                "action": stop_callback,
            },
        ]

        training_cols = st.columns(num_columns)
        for idx, button_config in enumerate(buttons):
            with training_cols[idx % len(training_cols)]:
                button_type = button_config.get("type")
                action = button_config.get("action")
                if button_type == "primary":
                    if st.button(button_config["label"], type="primary"):
                        action()
                else:
                    if st.button(button_config["label"]):
                        action()

    def _render_progress_display(self) -> None:
        """Render training progress display"""
        if st.session_state.get("training_in_progress", False):
            progress_bar = st.progress(0)
            status_text = st.empty()

            # Simulate training progress
            for i in range(100):
                progress_bar.progress(i + 1)
                status_text.text(f"训练进度: {i + 1}%")
