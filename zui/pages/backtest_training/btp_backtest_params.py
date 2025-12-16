"""Backtest Parameters Component

Handles backtest parameter configuration UI including date range,
frequency, initial capital, and trading costs.
"""

import logging

import pandas as pd
import streamlit as st

logger = logging.getLogger(__name__)


class BacktestParamsRenderer:
    """Backtest parameters UI renderer"""

    def __init__(self, logger_instance: logging.Logger | None = None):
        self.logger = logger_instance or logger

    def render(
        self,
        start_backtest_callback: callable,
        pause_backtest_callback: callable,
        stop_backtest_callback: callable,
    ) -> None:
        """Render backtest parameters UI

        Args:
            start_backtest_callback: Callback to start backtest
            pause_backtest_callback: Callback to pause backtest
            stop_backtest_callback: Callback to stop backtest
        """
        st.subheader("📈 回测参数")

        # Date range
        self._render_date_range()

        # Frequency
        _ = st.selectbox(
            "回测频率",
            ["日线", "小时线", "分钟线", "实时"],
            help="回测执行的时间频率",
        )

        # Initial capital
        _ = st.number_input(
            "初始资金",
            min_value=1000,
            max_value=1000000,
            value=100000,
            step=1000,
            help="回测初始资金金额",
        )

        # Trading costs
        self._render_trading_costs()

        # Execution controls
        st.subheader("🚀 回测执行")
        self._render_execution_controls(
            start_backtest_callback,
            pause_backtest_callback,
            stop_backtest_callback,
        )

    def _render_date_range(self) -> None:
        """Render date range selection"""
        date_range_config = {
            "num_columns": 2,
            "components": [
                {
                    "type": "date_input",
                    "label": "开始日期",
                    "value": pd.to_datetime("2023-01-01"),
                    "help": "回测开始日期",
                },
                {
                    "type": "date_input",
                    "label": "结束日期",
                    "value": pd.to_datetime("2023-12-31"),
                    "help": "回测结束日期",
                },
            ],
        }

        date_cols = st.columns(date_range_config["num_columns"])
        for idx, component in enumerate(date_range_config["components"]):
            with date_cols[idx]:
                _ = st.date_input(
                    component["label"],
                    value=component["value"],
                    help=component["help"],
                )

    def _render_trading_costs(self) -> None:
        """Render trading costs configuration"""
        with st.expander("💰 交易成本设置"):
            cost_config = {
                "num_columns": 2,
                "components": [
                    {
                        "type": "number_input",
                        "label": "佣金费率",
                        "min_value": 0.0,
                        "max_value": 0.1,
                        "value": 0.001,
                        "step": 0.0001,
                        "help": "交易佣金费率",
                    },
                    {
                        "type": "number_input",
                        "label": "滑点",
                        "min_value": 0.0,
                        "max_value": 0.1,
                        "value": 0.002,
                        "step": 0.0001,
                        "help": "交易滑点比例",
                    },
                    {
                        "type": "number_input",
                        "label": "税率",
                        "min_value": 0.0,
                        "max_value": 0.1,
                        "value": 0.001,
                        "step": 0.0001,
                        "help": "交易税率",
                    },
                ],
            }

            cost_cols = st.columns(cost_config["num_columns"])
            for idx, component in enumerate(cost_config["components"]):
                col = cost_cols[idx % cost_config["num_columns"]]
                with col:
                    _ = st.number_input(
                        component["label"],
                        min_value=component["min_value"],
                        max_value=component["max_value"],
                        value=component["value"],
                        step=component["step"],
                        help=component["help"],
                    )

    def _render_execution_controls(
        self,
        start_callback: callable,
        pause_callback: callable,
        stop_callback: callable,
    ) -> None:
        """Render backtest execution controls"""
        backtest_control_config = {
            "num_columns": 3,
            "buttons": [
                {
                    "label": "▶️ 开始回测",
                    "type": "primary",
                    "action": start_callback,
                },
                {
                    "label": "⏸️ 暂停回测",
                    "type": "secondary",
                    "action": pause_callback,
                },
                {
                    "label": "⏹️ 停止回测",
                    "type": "secondary",
                    "action": stop_callback,
                },
            ],
        }

        control_cols = st.columns(backtest_control_config["num_columns"])
        for idx, button_config in enumerate(backtest_control_config["buttons"]):
            with control_cols[idx]:
                button_type = button_config.get("type")
                if button_type == "primary":
                    if st.button(button_config["label"], type="primary"):
                        button_config["action"]()
                else:
                    if st.button(button_config["label"]):
                        button_config["action"]()
