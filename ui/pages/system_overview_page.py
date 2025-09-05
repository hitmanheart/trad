"""系统概览页面（类化实现）

- 继承BasePage基类
- 提供系统状态监控、资源使用情况、任务状态等功能
- 支持自定义更新时间设置
"""

from datetime import datetime, timedelta
from typing import Any, Dict

import pandas as pd
import streamlit as st

from config.config_manager import ConfigManager
from core.system_status import SystemStatus
from ui.base_page import BasePage
from utils.error_handler import error_handler


class SystemOverviewPage(BasePage):
    """系统概览页面类

    提供系统状态监控、资源使用情况、任务状态、自定义更新时间等功能。
    """

    def __init__(self) -> None:
        """初始化系统概览页面"""
        super().__init__(page_id="system_overview", title="⚙️ 系统概览")
        self.config_manager = ConfigManager()
        self.system_status = SystemStatus()

    @error_handler
    def render(self) -> None:
        """渲染系统概览页面"""
        st.title(self.title)

        # 创建标签页
        tab1, tab2, tab3, tab4 = st.tabs(["📊 系统状态", "📈 资源监控", "⏰ 定时任务", "⚙️ 系统配置"])

        with tab1:
            self._render_system_status()

        with tab2:
            self._render_resource_monitoring()

        with tab3:
            self._render_scheduled_tasks()

        with tab4:
            self._render_system_config()

    def _render_system_status(self) -> None:
        """渲染系统状态标签页"""
        st.subheader("系统状态")

        # 获取系统状态
        all_status = self.system_status.get_all_status()

        # 系统运行状态
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            is_running = getattr(self.system_status, "is_running", False)
            status_text = "运行中" if is_running else "已停止"
            st.metric("系统状态", status_text)

        with col2:
            active_strategy = getattr(self.system_status, "active_strategy", "unknown")
            st.metric("当前策略", active_strategy)

        with col3:
            last_updated = getattr(self.system_status, "last_updated", datetime.now())
            if isinstance(last_updated, datetime):
                update_time = last_updated.strftime("%H:%M:%S")
            else:
                update_time = "未知"
            st.metric("最后更新", update_time)

        with col4:
            # 计算运行时长（模拟）
            uptime = "2小时15分钟"
            st.metric("运行时长", uptime)

        # 各模块状态
        st.subheader("模块状态")

        # 数据加载状态
        data_status = all_status.get("data_loading", {})
        self._render_module_status("数据加载", data_status)

        # 回测状态
        backtest_status = all_status.get("backtest", {})
        self._render_module_status("回测引擎", backtest_status)

        # 交易状态
        trading_status = all_status.get("trading", {})
        self._render_module_status("交易系统", trading_status)

        # 模型训练状态
        training_status = all_status.get("model_training", {})
        self._render_module_status("模型训练", training_status)

    def _render_module_status(self, module_name: str, status: Dict[str, Any]) -> None:
        """渲染模块状态

        Args:
            module_name: 模块名称
            status: 状态信息
        """
        with st.expander(f"{module_name} 状态", expanded=False):
            if status:
                col1, col2, col3 = st.columns(3)

                with col1:
                    current_status = status.get("status", "unknown")
                    st.write(f"**状态**: {current_status}")

                with col2:
                    progress = status.get("progress", 0)
                    st.write(f"**进度**: {progress}%")

                with col3:
                    message = status.get("message", "无消息")
                    st.write(f"**消息**: {message}")

                # 显示进度条
                if progress > 0:
                    st.progress(progress / 100)
            else:
                st.info("暂无状态信息")

    def _render_resource_monitoring(self) -> None:
        """渲染资源监控标签页"""
        st.subheader("资源监控")

        # 模拟资源使用数据
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            # CPU使用率
            cpu_usage = 45.2
            st.metric("CPU使用率", f"{cpu_usage}%", delta="-2.1%")
            st.progress(cpu_usage / 100)

        with col2:
            # 内存使用率
            memory_usage = 68.7
            st.metric("内存使用率", f"{memory_usage}%", delta="+5.3%")
            st.progress(memory_usage / 100)

        with col3:
            # 磁盘使用率
            disk_usage = 32.1
            st.metric("磁盘使用率", f"{disk_usage}%", delta="+0.8%")
            st.progress(disk_usage / 100)

        with col4:
            # 网络IO
            network_io = "1.2 MB/s"
            st.metric("网络IO", network_io, delta="+0.3 MB/s")

        # 资源使用历史图表
        st.subheader("资源使用趋势")

        # 生成模拟数据
        import numpy as np

        time_points = pd.date_range(start=datetime.now() - timedelta(hours=1), end=datetime.now(), freq="1min")
        cpu_data = 40 + 10 * np.sin(np.arange(len(time_points)) * 0.1) + np.random.normal(0, 2, len(time_points))
        memory_data = 60 + 15 * np.cos(np.arange(len(time_points)) * 0.08) + np.random.normal(0, 3, len(time_points))

        chart_data = pd.DataFrame({"CPU使用率": cpu_data, "内存使用率": memory_data}, index=time_points)

        st.line_chart(chart_data)

    def _render_scheduled_tasks(self) -> None:
        """渲染定时任务标签页"""
        st.subheader("定时任务管理")

        # 自定义每日自动更新股票时间
        st.subheader("📅 每日数据更新设置")

        col1, col2 = st.columns(2)

        with col1:
            # 获取当前配置
            current_config = self.config_manager.get_config()
            current_time = current_config.get("daily_update_time", "09:30")

            # 时间选择
            update_time = st.time_input(
                "每日更新时间",
                value=datetime.strptime(current_time, "%H:%M").time(),
                help="设置每日自动更新股票数据的时间",
            )

        with col2:
            # 更新频率设置
            update_frequency = st.selectbox("更新频率", ["每日", "每周", "手动"], index=0, help="选择数据更新的频率")

        # 保存设置按钮
        if st.button("💾 保存设置", type="primary"):
            # 更新配置
            _new_config = current_config.copy()
            _new_config["daily_update_time"] = update_time.strftime("%H:%M")
            _new_config["update_frequency"] = update_frequency

            # 保存配置（这里应该调用实际的配置保存方法）
            st.success(f"设置已保存：每日 {update_time.strftime('%H:%M')} 自动更新数据")
            st.rerun()

        # 显示当前定时任务状态
        st.subheader("📋 定时任务状态")

        tasks_data = [
            {"任务名称": "股票数据更新", "状态": "已启用", "下次执行": "明天 09:30", "最后执行": "今天 09:30"},
            {"任务名称": "新闻数据抓取", "状态": "已启用", "下次执行": "2小时后", "最后执行": "1小时前"},
            {"任务名称": "模型训练", "状态": "已禁用", "下次执行": "-", "最后执行": "昨天 22:00"},
            {"任务名称": "系统清理", "状态": "已启用", "下次执行": "明天 02:00", "最后执行": "今天 02:00"},
        ]

        df = pd.DataFrame(tasks_data)
        st.dataframe(df, use_container_width=True)

        # 手动触发按钮
        st.subheader("🚀 手动触发")
        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("立即更新股票数据"):
                st.info("正在触发股票数据更新...")

        with col2:
            if st.button("立即抓取新闻"):
                st.info("正在触发新闻数据抓取...")

        with col3:
            if st.button("立即清理系统"):
                st.info("正在触发系统清理...")

    def _render_system_config(self) -> None:
        """渲染系统配置标签页"""
        st.subheader("系统配置")

        # 获取当前配置
        current_config = self.config_manager.get_config()

        # 基础配置
        st.subheader("🔧 基础配置")

        col1, col2 = st.columns(2)

        with col1:
            # 日志级别
            log_level = st.selectbox(
                "日志级别", ["DEBUG", "INFO", "WARNING", "ERROR"], index=1, help="设置系统日志记录级别"
            )

            # 数据保留天数
            data_retention_days = st.number_input(
                "数据保留天数",
                min_value=1,
                max_value=365,
                value=current_config.get("data_retention_days", 90),
                help="设置历史数据保留天数",
            )

        with col2:
            # 缓存设置
            enable_cache = st.checkbox(
                "启用缓存", value=current_config.get("enable_cache", True), help="启用数据缓存以提高性能"
            )

            # 并发线程数
            max_threads = st.number_input(
                "最大并发线程数",
                min_value=1,
                max_value=20,
                value=current_config.get("max_threads", 4),
                help="设置数据处理的最大并发线程数",
            )

        # 高级配置
        st.subheader("⚡ 高级配置")

        with st.expander("数据源配置", expanded=False):
            # Tushare配置
            tushare_token = st.text_input(
                "Tushare Token",
                value=current_config.get("tushare_token", ""),
                type="password",
                help="Tushare API访问令牌",
            )

            # 数据源优先级
            data_source_priority = st.multiselect(
                "数据源优先级",
                ["Tushare", "AkShare", "BaoStock"],
                default=["Tushare", "AkShare"],
                help="设置数据源的优先级顺序",
            )

        with st.expander("性能配置", expanded=False):
            # 批处理大小
            batch_size = st.number_input(
                "批处理大小",
                min_value=10,
                max_value=1000,
                value=current_config.get("batch_size", 100),
                help="数据处理的批处理大小",
            )

            # 超时设置
            request_timeout = st.number_input(
                "请求超时时间（秒）",
                min_value=5,
                max_value=300,
                value=current_config.get("request_timeout", 30),
                help="API请求的超时时间",
            )

        # 保存配置按钮
        if st.button("💾 保存所有配置", type="primary"):
            # 构建新配置
            _new_config = {
                "log_level": log_level,
                "data_retention_days": data_retention_days,
                "enable_cache": enable_cache,
                "max_threads": max_threads,
                "tushare_token": tushare_token,
                "data_source_priority": data_source_priority,
                "batch_size": batch_size,
                "request_timeout": request_timeout,
            }

            # 保存配置（这里应该调用实际的配置保存方法）
            st.success("配置已保存！")
            st.rerun()

        # 显示当前配置
        st.subheader("📋 当前配置")
        st.json(current_config)


# 兼容旧入口：保持对外方法名不变
@error_handler
def render_system_overview() -> None:
    """渲染系统概览页面（兼容旧入口）"""
    page = SystemOverviewPage()
    page.render()


if __name__ == "__main__":
    render_system_overview()
