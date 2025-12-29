"""后台服务管理页面

提供后台服务的监控、管理和配置功能。
支持服务启停、状态监控、日志查看等功能。
"""

from datetime import datetime, timedelta
from typing import Any, cast

import pandas as pd
import plotly.express as px
import streamlit as st

from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zinfra.web_performance.optimization_engine.unified_optimization_engine import (
    get_unified_optimization_engine,
)
from zui.base import BasePage


class BackgroundServicePage(BasePage):
    """后台服务管理页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化后台服务页面"""
        super().__init__(page_name="background_service", title="后台服务管理")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

        # 模拟服务管理器
        self.service_manager = self._get_mock_service_manager()

        if hasattr(self, "logger"):
            self.logger.info("后台服务页面初始化完成")

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "page_name": "background_service",
            "page_title": "后台服务管理",
            "description": "管理和监控系统后台服务",
            "version": "1.0.0",
            "refresh_interval": 30,
        }

    def _initialize(self, **kwargs) -> None:
        """执行页面特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, Any]:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "services_status": "running"}

    def _get_services(self) -> list[dict[str, Any]]:
        """获取服务列表（测试可打桩，生产默认返回示例数据）"""
        try:
            if hasattr(self, "service_manager") and hasattr(self.service_manager, "get_services"):
                services = self.service_manager.get_services()
                if isinstance(services, list):
                    return services
        except Exception as e:
            if hasattr(self, "logger"):
                self.logger.warning(f"获取服务列表失败: {e}")

        # 默认示例服务列表（保持与 UI 栏位契约一致）
        return [
            {"name": "数据下载服务", "status": "running"},
            {"name": "策略执行服务", "status": "running"},
            {"name": "风险监控服务", "status": "error"},
            {"name": "报告生成服务", "status": "stopped"},
        ]

    def _render_service_overview(self) -> None:
        """渲染服务概览指标（数据驱动，供测试/页面复用）"""
        services = self._get_services()
        status_counts = {"running": 0, "stopped": 0, "error": 0}

        for svc in services:
            status = str(svc.get("status", "")).lower()
            if status in status_counts:
                status_counts[status] += 1

        total = len(services)
        metrics_data = [
            {
                "label": "运行中服务",
                "value": str(status_counts["running"]),
                "delta": "→",
                "help": "当前运行中的后台服务数量",
            },
            {
                "label": "停止服务",
                "value": str(status_counts["stopped"]),
                "delta": "→",
                "help": "当前已停止的服务数量",
            },
            {
                "label": "异常服务",
                "value": str(status_counts["error"]),
                "delta": "→",
                "help": "当前异常状态的服务数量",
            },
            {"label": "总服务数", "value": str(total), "delta": "", "help": "后台服务总数"},
        ]

        self._render_metrics_grid(title=None, metrics_data=metrics_data, num_columns=4)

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
        """渲染后台服务管理主界面"""
        try:
            # 创建标签页
            tab1, tab2, tab3, tab4 = st.tabs(
                [
                    "🔍 服务监控",
                    "⚙️ 服务管理",
                    "📊 性能监控",
                    "📋 日志管理",
                ]
            )

            with tab1:
                self._render_service_monitoring()

            with tab2:
                self._render_service_management()

            with tab3:
                self._render_performance_monitoring()

            with tab4:
                self._render_log_management()

        except Exception as e:
            self.logger.error(f"渲染后台服务管理页面失败: {e}")
            st.error(f"页面渲染失败: {e!s}")

    def _render_service_monitoring(self) -> None:
        """渲染服务监控标签页"""
        try:
            st.subheader("🔍 服务状态监控")

            # 使用数据驱动的指标网格渲染
            self._render_service_overview()

            # 服务列表
            st.subheader("📋 服务详情")

            # 直接定义服务详情数据（移除无法哈希的函数参数）
            services_data = [
                {
                    "服务名称": "数据下载服务",
                    "状态": "运行中",
                    "CPU使用率": "15%",
                    "内存使用": "256MB",
                    "启动时间": "2024-01-15 08:00:00",
                    "运行时长": "6小时30分钟",
                },
                {
                    "服务名称": "策略执行服务",
                    "状态": "运行中",
                    "CPU使用率": "25%",
                    "内存使用": "512MB",
                    "启动时间": "2024-01-15 08:00:00",
                    "运行时长": "6小时30分钟",
                },
                {
                    "服务名称": "风险监控服务",
                    "状态": "运行中",
                    "CPU使用率": "8%",
                    "内存使用": "128MB",
                    "启动时间": "2024-01-15 08:00:00",
                    "运行时长": "6小时30分钟",
                },
                {
                    "服务名称": "报告生成服务",
                    "状态": "停止",
                    "CPU使用率": "0%",
                    "内存使用": "0MB",
                    "启动时间": "-",
                    "运行时长": "-",
                },
                {
                    "服务名称": "邮件通知服务",
                    "状态": "异常",
                    "CPU使用率": "2%",
                    "内存使用": "64MB",
                    "启动时间": "2024-01-15 08:00:00",
                    "运行时长": "6小时30分钟",
                },
            ]

            # 添加状态颜色
            def get_status_color(status):
                if status == "运行中":
                    return "🟢"
                if status == "停止":
                    return "🔴"
                if status == "异常":
                    return "🟡"
                return "⚪"

            # 服务详情表格配置
            def format_service_name(s):
                return f"{get_status_color(s['状态'])} **{s['服务名称']}**"

            service_table_config: list[dict[str, Any]] = [
                {"key": "服务名称", "width": 3, "format": format_service_name},
                {"key": "状态", "width": 1, "format": lambda s: s["状态"]},
                {"key": "CPU使用率", "width": 1, "format": lambda s: s["CPU使用率"]},
                {"key": "内存使用", "width": 1, "format": lambda s: s["内存使用"]},
                {"key": "运行时长", "width": 2, "format": lambda s: s["运行时长"]},
            ]

            # 显示服务表格
            for service in services_data:
                with st.container():
                    cols = st.columns([config["width"] for config in service_table_config])

                    for i, config in enumerate(service_table_config):
                        with cols[i]:
                            st.write(config["format"](service))

                    st.divider()

            # 自动刷新
            if st.button("🔄 刷新状态"):
                st.rerun()

        except Exception as e:
            self.logger.error(f"渲染服务监控失败: {e}")
            st.error(f"服务监控显示失败: {e!s}")

    def _render_service_management(self) -> None:
        """渲染服务管理标签页"""
        try:
            st.subheader("⚙️ 服务管理控制")

            # 服务控制面板配置
            service_control_config = [
                {"width": 2, "content": "service_selection"},
                {"width": 1, "content": "quick_actions"},
            ]

            service_control_widths: list[int] = [
                cast(int, cfg["width"]) for cfg in service_control_config
            ]
            cols = st.columns(service_control_widths)

            with cols[0]:
                # 服务选择
                service_options = [
                    "数据下载服务",
                    "策略执行服务",
                    "风险监控服务",
                    "报告生成服务",
                    "邮件通知服务",
                    "数据清理服务",
                    "备份服务",
                    "监控服务",
                ]

                selected_service = st.selectbox("选择服务", service_options)

                # 服务操作按钮配置
                service_action_config: list[dict[str, Any]] = [
                    {
                        "label": "▶️ 启动服务",
                        "type": "primary",
                        "action": lambda: self._start_service(selected_service),
                    },
                    {
                        "label": "⏹️ 停止服务",
                        "type": "secondary",
                        "action": lambda: self._stop_service(selected_service),
                    },
                    {
                        "label": "🔄 重启服务",
                        "type": "secondary",  # 修改为 "secondary"
                        "action": lambda: self._restart_service(selected_service),
                    },
                ]

                action_cols = st.columns(len(service_action_config))
                for i, config in enumerate(service_action_config):
                    with action_cols[i]:
                        if st.button(config["label"], type=config["type"]):
                            config["action"]()

                # 批量操作
                st.subheader("📦 批量操作")

                batch_services = st.multiselect(
                    "选择多个服务",
                    service_options,
                    default=[],
                )

                if batch_services:
                    # 批量操作按钮配置
                    batch_action_config: list[dict[str, Any]] = [
                        {
                            "label": "▶️ 批量启动",
                            "action": lambda: self._batch_start_services(batch_services),
                        },
                        {
                            "label": "⏹️ 批量停止",
                            "action": lambda: self._batch_stop_services(batch_services),
                        },
                    ]

                    batch_cols = st.columns(len(batch_action_config))
                    for i, config in enumerate(batch_action_config):
                        with batch_cols[i]:
                            if st.button(config["label"]):
                                config["action"]()

            with cols[1]:
                # 快速操作
                st.subheader("⚡ 快速操作")

                if st.button("🚀 启动所有服务"):
                    self._start_all_services()

                if st.button("🛑 停止所有服务"):
                    self._stop_all_services()

                if st.button("🔄 重启所有服务"):
                    self._restart_all_services()

                # 服务配置
                st.subheader("⚙️ 服务配置")

                _ = st.checkbox("开机自启动", value=True)
                _ = st.checkbox("异常自动重启", value=True)
                _ = st.slider("最大内存限制 (MB)", 128, 2048, 512)

                if st.button("💾 保存配置"):
                    st.success("配置已保存")

            # 服务依赖关系
            st.subheader("🔗 服务依赖关系")

            dependencies = {
                "策略执行服务": ["数据下载服务", "风险监控服务"],
                "报告生成服务": ["策略执行服务", "数据下载服务"],
                "邮件通知服务": ["报告生成服务"],
                "备份服务": ["数据下载服务"],
            }

            for service, deps in dependencies.items():
                st.write(f"**{service}** 依赖于: {', '.join(deps)}")

        except Exception as e:
            self.logger.error(f"渲染服务管理失败: {e}")
            st.error(f"服务管理显示失败: {e!s}")

    def _render_performance_monitoring(self) -> None:
        """渲染性能监控标签页"""
        try:
            st.subheader("📊 系统性能监控")

            # 直接定义系统指标数据（移除无法哈希的函数参数）
            system_metrics = {
                "cpu_usage": 45,
                "memory_usage": 68,
                "disk_usage": 32,
                "network_traffic": 125,
            }

            # 系统资源使用情况配置
            system_metrics_config = [
                {"label": "CPU使用率", "value": f"{system_metrics['cpu_usage']}%", "delta": "↗️ 5%"},
                {
                    "label": "内存使用率",
                    "value": f"{system_metrics['memory_usage']}%",
                    "delta": "↗️ 8%",
                },
                {
                    "label": "磁盘使用率",
                    "value": f"{system_metrics['disk_usage']}%",
                    "delta": "↗️ 2%",
                },
                {
                    "label": "网络流量",
                    "value": f"{system_metrics['network_traffic']}MB/s",
                    "delta": "↗️ 15MB/s",
                },
            ]

            cols = st.columns(len(system_metrics_config))
            for i, config in enumerate(system_metrics_config):
                with cols[i]:
                    st.metric(config["label"], config["value"], config["delta"])

            # 性能图表配置
            performance_charts_config = [
                {"width": 1, "content": "cpu_chart"},
                {"width": 1, "content": "memory_chart"},
            ]

            chart_widths: list[int] = [cast(int, cfg["width"]) for cfg in performance_charts_config]
            chart_cols = st.columns(chart_widths)

            with chart_cols[0]:
                # CPU使用率趋势
                times = pd.date_range(
                    start=datetime.now() - timedelta(hours=1),
                    end=datetime.now(),
                    freq="5min",
                )
                cpu_usage = [30, 35, 42, 38, 45, 48, 52, 47, 45, 50, 48, 45, 42]

                fig_cpu = px.line(
                    x=times[: len(cpu_usage)],
                    y=cpu_usage,
                    title="CPU使用率趋势",
                    labels={"x": "时间", "y": "CPU使用率 (%)"},
                )
                fig_cpu.add_hline(
                    y=80,
                    line_dash="dash",
                    line_color="red",
                    annotation_text="警告线",
                )
                st.plotly_chart(fig_cpu, use_container_width=True)

            with chart_cols[1]:
                # 内存使用率趋势
                memory_usage = [60, 62, 65, 68, 70, 72, 68, 65, 68, 70, 72, 68, 65]

                fig_memory = px.line(
                    x=times[: len(memory_usage)],
                    y=memory_usage,
                    title="内存使用率趋势",
                    labels={"x": "时间", "y": "内存使用率 (%)"},
                )
                fig_memory.add_hline(
                    y=85,
                    line_dash="dash",
                    line_color="red",
                    annotation_text="警告线",
                )
                st.plotly_chart(fig_memory, use_container_width=True)

            # 服务性能详情
            st.subheader("🔍 服务性能详情")

            performance_data = [
                {
                    "服务名称": "数据下载服务",
                    "CPU": "15%",
                    "内存": "256MB",
                    "网络": "25MB/s",
                    "磁盘IO": "12MB/s",
                    "响应时间": "120ms",
                },
                {
                    "服务名称": "策略执行服务",
                    "CPU": "25%",
                    "内存": "512MB",
                    "网络": "5MB/s",
                    "磁盘IO": "8MB/s",
                    "响应时间": "85ms",
                },
                {
                    "服务名称": "风险监控服务",
                    "CPU": "8%",
                    "内存": "128MB",
                    "网络": "2MB/s",
                    "磁盘IO": "3MB/s",
                    "响应时间": "45ms",
                },
            ]

            df_performance = pd.DataFrame(performance_data)
            st.dataframe(df_performance, use_container_width=True)

            # 性能警报
            st.subheader("⚠️ 性能警报")

            alerts = [
                {
                    "时间": "14:25",
                    "服务": "策略执行服务",
                    "类型": "CPU高使用率",
                    "详情": "CPU使用率超过80%",
                },
                {
                    "时间": "14:20",
                    "服务": "数据下载服务",
                    "类型": "内存泄漏",
                    "详情": "内存使用持续增长",
                },
                {
                    "时间": "14:15",
                    "服务": "邮件通知服务",
                    "类型": "响应超时",
                    "详情": "响应时间超过5秒",
                },
            ]

            for alert in alerts:
                st.warning(f"🚨 {alert['时间']} - {alert['服务']}: {alert['详情']}")

        except Exception as e:
            self.logger.error(f"渲染性能监控失败: {e}")
            st.error(f"性能监控显示失败: {e!s}")

    def _render_log_management(self) -> None:
        """渲染日志管理标签页"""
        try:
            st.subheader("📋 日志管理")

            # 日志过滤器配置
            log_filter_config: list[dict[str, Any]] = [
                {
                    "label": "选择服务",
                    "options": [
                        "全部",
                        "数据下载服务",
                        "策略执行服务",
                        "风险监控服务",
                        "报告生成服务",
                    ],
                },
                {
                    "label": "日志级别",
                    "options": ["全部", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                },
                {"label": "日期", "type": "date"},
            ]

            filter_cols = st.columns(len(log_filter_config))

            with filter_cols[0]:
                log_service = st.selectbox(
                    log_filter_config[0]["label"],
                    log_filter_config[0]["options"],
                )

            with filter_cols[1]:
                log_level = st.selectbox(
                    log_filter_config[1]["label"],
                    log_filter_config[1]["options"],
                )

            with filter_cols[2]:
                _ = st.date_input("日期", datetime.now())
            # 日志搜索
            search_keyword = st.text_input("搜索关键词", placeholder="输入关键词搜索日志...")

            # 日志显示
            st.subheader("📄 日志内容")

            # 模拟日志数据
            log_entries = [
                {
                    "时间": "2024-01-15 14:30:15",
                    "服务": "数据下载服务",
                    "级别": "INFO",
                    "消息": "成功下载股票数据: 000001.SZ",
                },
                {
                    "时间": "2024-01-15 14:30:10",
                    "服务": "策略执行服务",
                    "级别": "INFO",
                    "消息": "策略执行完成，生成信号3个",
                },
                {
                    "时间": "2024-01-15 14:30:05",
                    "服务": "风险监控服务",
                    "级别": "WARNING",
                    "消息": "检测到高风险交易，已发送警报",
                },
                {
                    "时间": "2024-01-15 14:30:00",
                    "服务": "邮件通知服务",
                    "级别": "ERROR",
                    "消息": "邮件发送失败: SMTP连接超时",
                },
                {
                    "时间": "2024-01-15 14:29:55",
                    "服务": "数据下载服务",
                    "级别": "DEBUG",
                    "消息": "开始下载财务数据",
                },
            ]

            # 过滤日志
            filtered_logs = log_entries
            if log_service != "全部":
                filtered_logs = [log for log in filtered_logs if log["服务"] == log_service]
            if log_level != "全部":
                filtered_logs = [log for log in filtered_logs if log["级别"] == log_level]
            if search_keyword:
                filtered_logs = [
                    log for log in filtered_logs if search_keyword.lower() in log["消息"].lower()
                ]

            # 显示日志
            for log in filtered_logs:
                level_color = {
                    "DEBUG": "🔍",
                    "INFO": "ℹ️",
                    "WARNING": "⚠️",
                    "ERROR": "❌",
                    "CRITICAL": "🚨",
                }.get(log["级别"], "📝")

                st.write(f"{level_color} **{log['时间']}** [{log['服务']}] {log['消息']}")

            # 日志操作配置
            log_operation_config: list[dict[str, Any]] = [
                {"label": "📥 导出日志", "action": lambda: st.success("日志已导出到本地文件")},
                {"label": "🧹 清理旧日志", "action": lambda: st.success("7天前的日志已清理")},
                {"label": "🔄 刷新日志", "action": lambda: st.rerun()},
            ]

            operation_cols = st.columns(len(log_operation_config))
            for i, config in enumerate(log_operation_config):
                with operation_cols[i]:
                    if st.button(config["label"]):
                        config["action"]()

        except Exception as e:
            self.logger.error(f"渲染日志管理失败: {e}")
            st.error(f"日志管理显示失败: {e!s}")

    def _start_service(self, service_name: str) -> None:
        """启动服务"""
        try:
            # 立即显示启动成功，无需阻塞等待
            st.success(f"✅ {service_name} 启动成功")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("start_service", RefreshTrigger.USER_ACTION)
            self.logger.info(f"服务启动: {service_name}")

        except Exception as e:
            self.logger.error(f"启动服务失败: {e}")
            st.error(f"启动 {service_name} 失败: {e!s}")

    def _stop_service(self, service_name: str) -> None:
        """停止服务"""
        try:
            # 立即显示停止成功，无需阻塞等待
            st.success(f"⏹️ {service_name} 已停止")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("stop_service", RefreshTrigger.USER_ACTION)
            self.logger.info(f"服务停止: {service_name}")

        except Exception as e:
            self.logger.error(f"停止服务失败: {e}")
            st.error(f"停止 {service_name} 失败: {e!s}")

    def _restart_service(self, service_name: str) -> None:
        """重启服务"""
        try:
            # 立即显示重启成功，无需阻塞等待
            st.success(f"🔄 {service_name} 重启成功")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("restart_service", RefreshTrigger.USER_ACTION)
            self.logger.info(f"服务重启: {service_name}")

        except Exception as e:
            self.logger.error(f"重启服务失败: {e}")
            st.error(f"重启 {service_name} 失败: {e!s}")

    def _batch_start_services(self, service_names: list[str]) -> None:
        """批量启动服务"""
        try:
            # 立即显示批量启动成功，无需阻塞等待
            st.success(f"✅ 批量启动完成: {', '.join(service_names)}")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component(
                "batch_start_services",
                RefreshTrigger.USER_ACTION,
            )
            self.logger.info(f"批量启动服务: {service_names}")

        except Exception as e:
            self.logger.error(f"批量启动服务失败: {e}")
            st.error(f"批量启动失败: {e!s}")

    def _batch_stop_services(self, service_names: list[str]) -> None:
        """批量停止服务"""
        try:
            # 立即显示批量停止成功，无需阻塞等待
            st.success(f"⏹️ 批量停止完成: {', '.join(service_names)}")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component(
                "batch_stop_services",
                RefreshTrigger.USER_ACTION,
            )
            self.logger.info(f"批量停止服务: {service_names}")

        except Exception as e:
            self.logger.error(f"批量停止服务失败: {e}")
            st.error(f"批量停止失败: {e!s}")

    def _start_all_services(self) -> None:
        """启动所有服务"""
        try:
            # 立即显示启动成功，无需阻塞等待
            st.success("🚀 所有服务启动完成")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("start_all_services", RefreshTrigger.USER_ACTION)
            self.logger.info("启动所有服务")

        except Exception as e:
            self.logger.error(f"启动所有服务失败: {e}")
            st.error(f"启动所有服务失败: {e!s}")

    def _stop_all_services(self) -> None:
        """停止所有服务"""
        try:
            # 立即显示停止成功，无需阻塞等待
            st.success("🛑 所有服务已停止")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("stop_all_services", RefreshTrigger.USER_ACTION)
            self.logger.info("停止所有服务")

        except Exception as e:
            self.logger.error(f"停止所有服务失败: {e}")
            st.error(f"停止所有服务失败: {e!s}")

    def _restart_all_services(self) -> None:
        """重启所有服务"""
        try:
            # 立即显示重启成功，无需阻塞等待
            st.success("🔄 所有服务重启完成")
            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component(
                "restart_all_services",
                RefreshTrigger.USER_ACTION,
            )
            self.logger.info("重启所有服务")

        except Exception as e:
            self.logger.error(f"重启所有服务失败: {e}")
            st.error(f"重启所有服务失败: {e!s}")

    def _show_batch_operation_results(self, operation_type: str, results: dict[str, bool]) -> None:
        """显示批量操作结果

        Args:
            operation_type: 操作类型（如 'maintenance'）
            results: 操作结果字典，键为服务名，值为操作是否成功

        """
        try:
            # 统计结果
            success_count = sum(1 for success in results.values() if success)
            total_count = len(results)
            failed_services = [name for name, success in results.items() if not success]

            # 根据结果显示不同类型的消息
            if success_count == total_count:
                # 全部成功
                st.success(f"✅ {operation_type}操作全部完成，共处理 {total_count} 个服务")
            elif success_count > 0:
                # 部分成功
                st.warning(
                    f"⚠️ {operation_type}操作部分完成，{success_count}/{total_count} 个服务成功",
                )
                if failed_services:
                    with st.expander("查看失败的服务"):
                        for service in failed_services:
                            st.write(f"❌ {service}")
            else:
                # 全部失败
                st.error(f"❌ {operation_type}操作失败，{total_count} 个服务均未成功")
                with st.expander("查看失败的服务"):
                    for service in failed_services:
                        st.write(f"❌ {service}")

            self.logger.info(
                f"批量操作结果显示完成: {operation_type}, 成功率: {success_count}/{total_count}",
            )

        except Exception as e:
            self.logger.error(f"显示批量操作结果失败: {e}")
            st.error(f"显示操作结果失败: {e!s}")

    def _format_uptime(self, seconds: int) -> str:
        """格式化运行时间

        Args:
            seconds: 运行时间（秒）

        Returns:
            格式化的时间字符串

        """
        if seconds < 60:
            return f"{seconds}秒"
        if seconds < 3600:
            minutes = seconds // 60
            remaining_seconds = seconds % 60
            return f"{minutes}分{remaining_seconds}秒"
        if seconds < 86400:
            hours = seconds // 3600
            remaining_minutes = (seconds % 3600) // 60
            return f"{hours}小时{remaining_minutes}分钟"
        days = seconds // 86400
        remaining_hours = (seconds % 86400) // 3600
        return f"{days}天{remaining_hours}小时"

    def _generate_sample_logs(self, count: int) -> list[str]:
        """生成示例日志

        Args:
            count: 生成日志条数

        Returns:
            日志列表

        """
        import random

        log_levels = ["INFO", "WARN", "ERROR", "DEBUG"]
        services = ["DataService", "StrategyService", "RiskService", "ReportService"]
        messages = [
            "服务启动成功",
            "数据处理完成",
            "策略执行中",
            "风险检查通过",
            "报告生成完成",
            "连接数据库成功",
            "缓存更新完成",
        ]

        logs = []
        for _i in range(count):
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            level = random.choice(log_levels)
            service = random.choice(services)
            message = random.choice(messages)
            logs.append(f"[{timestamp}] {level} {service}: {message}")

        return logs

    def _generate_performance_chart_data(self) -> dict[str, pd.DataFrame]:
        """生成性能图表数据

        Returns:
            包含CPU和内存使用率数据的字典

        """
        import random

        # 生成24小时的数据
        hours = list(range(24))

        # 生成CPU使用率数据（0-100%）
        cpu_data = [random.randint(10, 90) for _ in hours]

        # 生成内存使用率数据（0-100%）
        memory_data = [random.randint(20, 80) for _ in hours]

        cpu_df = pd.DataFrame(
            {
                "hour": hours,
                "cpu_usage": cpu_data,
            }
        ).set_index("hour")

        memory_df = pd.DataFrame(
            {
                "hour": hours,
                "memory_usage": memory_data,
            }
        ).set_index("hour")

        return {
            "cpu_usage": cpu_df,
            "memory_usage": memory_df,
        }

    def _get_mock_service_manager(self):
        """获取模拟服务管理器"""

        class MockServiceManager:
            def get_service_status(self):
                return {
                    "running": 8,
                    "stopped": 2,
                    "error": 1,
                    "total": 11,
                }

            def get_performance_metrics(self):
                return {
                    "cpu_usage": 45,
                    "memory_usage": 68,
                    "disk_usage": 32,
                    "network_traffic": 125,
                }

            def get_services(self):
                return [
                    {"name": "数据下载服务", "status": "running"},
                    {"name": "策略执行服务", "status": "running"},
                    {"name": "风险监控服务", "status": "error"},
                    {"name": "报告生成服务", "status": "stopped"},
                ]

        return MockServiceManager()


# 兼容旧入口的后台服务渲染函数
def render_background_service() -> None:
    """兼容旧入口的后台服务渲染函数"""
    page = BackgroundServicePage()
    page.render()


# 导出
__all__ = ["BackgroundServicePage", "render_background_service"]
