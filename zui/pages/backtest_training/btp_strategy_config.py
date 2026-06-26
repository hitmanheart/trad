# ruff: noqa: E402
# mypy: ignore-errors
from collections.abc import Callable

from zinfra.logging import get_logger

"""Strategy Configuration Component

提供策略配置界面，包括策略类型选择、基础参数和高级参数设置。
"""

import logging
from typing import Any

import streamlit as st

logger = get_logger(__name__)


class StrategyConfigRenderer:
    """Strategy configuration UI renderer

    Handles all strategy configuration UI elements including:
    - Strategy type selection
    - Strategy name input
    - Basic parameters (lookback period, entry/exit thresholds)
    - Advanced parameters (risk factor, position size, stop loss/take profit)
    """

    def __init__(self, logger_instance: logging.Logger | None = None) -> None:
        """Initialize strategy config renderer

        Args:
            logger_instance: Optional logger instance
        """
        self.logger = logger_instance or logger

    def render(self, save_callback: Callable) -> None:
        """Render strategy configuration UI

        Args:
            save_callback: Callback function to save strategy config
        """
        st.subheader("⚙️ 策略配置")

        # Strategy selection
        strategy_type, strategy_name = self._render_strategy_selection()

        # Strategy parameters
        st.subheader("📊 策略参数")
        basic_params = self._render_basic_params()
        advanced_params = self._render_advanced_params()

        # Save button
        if st.button("💾 保存策略配置"):
            config = {
                "strategy_type": strategy_type,
                "strategy_name": strategy_name,
                **basic_params,
                **advanced_params,
            }
            save_callback(config)

    def _render_strategy_selection(self) -> tuple[str, str]:
        """Render strategy selection UI

        Returns:
            Tuple of (strategy_type, strategy_name)
        """
        # Strategy selection data-driven config
        strategy_selection_data = [
            {
                "type": "selectbox",
                "label": "选择策略类型",
                "options": ["趋势跟踪", "均值回归", "动量策略", "套利策略", "机器学习"],
                "help": "选择要回测的策略类型",
                "key": "strategy_type",
            },
            {
                "type": "text_input",
                "label": "策略名称",
                "value": "趋势跟踪_策略",
                "help": "为策略设置一个名称",
                "key": "strategy_name",
            },
        ]

        cols = st.columns(2)
        strategy_type = ""
        strategy_name = ""

        for idx, config in enumerate(strategy_selection_data):
            with cols[idx]:
                if config["type"] == "selectbox":
                    strategy_type = st.selectbox(
                        config["label"],
                        config["options"],
                        help=config["help"],
                    )
                elif config["type"] == "text_input":
                    strategy_name = st.text_input(
                        config["label"],
                        value=f"{strategy_type}_策略",
                        help=config["help"],
                    )

        return strategy_type, strategy_name

    def _render_basic_params(self) -> dict[str, Any]:
        """Render basic parameters UI

        Returns:
            Dictionary of basic parameter values
        """
        # Basic params data-driven config
        basic_params_data = [
            {
                "type": "slider",
                "label": "回看周期",
                "min_value": 5,
                "max_value": 100,
                "value": 20,
                "help": "策略回看的历史数据周期数",
                "key": "lookback_period",
            },
            {
                "type": "slider",
                "label": "入场阈值",
                "min_value": 0.01,
                "max_value": 0.5,
                "value": 0.05,
                "step": 0.01,
                "help": "触发入场信号的阈值",
                "key": "entry_threshold",
            },
            {
                "type": "slider",
                "label": "出场阈值",
                "min_value": 0.01,
                "max_value": 0.5,
                "value": 0.03,
                "step": 0.01,
                "help": "触发出场信号的阈值",
                "key": "exit_threshold",
            },
        ]

        params = {}
        cols = st.columns(3)

        for idx, config in enumerate(basic_params_data):
            with cols[idx]:
                if config["type"] == "slider":
                    if "step" in config:
                        params[config["key"]] = st.slider(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                            step=config["step"],
                            help=config["help"],
                        )
                    else:
                        params[config["key"]] = st.slider(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                            help=config["help"],
                        )

        return params

    def _render_advanced_params(self) -> dict[str, Any]:
        """Render advanced parameters UI

        Returns:
            Dictionary of advanced parameter values
        """
        with st.expander("🔧 高级参数"):
            advanced_params_data = [
                {
                    "type": "slider",
                    "label": "风险因子",
                    "min_value": 0.1,
                    "max_value": 2.0,
                    "value": 1.0,
                    "step": 0.1,
                    "help": "控制策略风险水平的因子",
                    "key": "risk_factor",
                },
                {
                    "type": "number_input",
                    "label": "最大持仓比例",
                    "min_value": 0.01,
                    "max_value": 1.0,
                    "value": 0.1,
                    "step": 0.01,
                    "help": "单次交易的最大资金比例",
                    "key": "max_position_size",
                },
                {
                    "type": "number_input",
                    "label": "止损比例",
                    "min_value": 0.01,
                    "max_value": 0.5,
                    "value": 0.05,
                    "step": 0.01,
                    "help": "触发止损的亏损比例",
                    "key": "stop_loss",
                },
                {
                    "type": "number_input",
                    "label": "止盈比例",
                    "min_value": 0.01,
                    "max_value": 0.5,
                    "value": 0.1,
                    "step": 0.01,
                    "help": "触发止盈的盈利比例",
                    "key": "take_profit",
                },
            ]

            params = {}
            cols = st.columns(2)

            for idx, config in enumerate(advanced_params_data):
                with cols[idx % 2]:
                    if config["type"] == "slider":
                        params[config["key"]] = st.slider(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                            step=config["step"],
                            help=config["help"],
                        )
                    elif config["type"] == "number_input":
                        params[config["key"]] = st.number_input(
                            config["label"],
                            min_value=config["min_value"],
                            max_value=config["max_value"],
                            value=config["value"],
                            step=config["step"],
                            help=config["help"],
                        )

        return params
