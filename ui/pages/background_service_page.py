"""后台服务管理页面

提供后台服务的统一管理界面，包括：
- 服务状态监控和控制
- 服务配置管理
- 日志查看和分析
- 服务性能指标
- 自动启动配置
"""

import json
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from core.logging.log_config import get_logger
from core.services.background_service_manager import (
    RestartPolicy,
    ServiceStatus,
    get_service_manager,
)
from ui.base.ui_base import BasePage
from ui.utils.smart_refresh_manager import RefreshTrigger, get_smart_refresh_manager
from utils.error_handler import error_handler

logger = get_logger(__name__)


class BackgroundServicePage(BasePage):
    """后台服务管理页面类

    提供完整的后台服务管理功能，包括服务控制、配置管理、
    日志查看、性能监控等。
    """

    def __init__(self) -> None:
        """初始化后台服务管理页面"""
        super().__init__(page_id="background_service", title="🔧 后台服务管理")
        self.service_manager = get_service_manager()
        self.refresh_manager = get_smart_refresh_manager()

        # 初始化会话状态
        if "service_auto_refresh" not in st.session_state:
            st.session_state.service_auto_refresh = True
        if "service_refresh_interval" not in st.session_state:
            st.session_state.service_refresh_interval = 5
        if "selected_service" not in st.session_state:
            st.session_state.selected_service = None

    @error_handler
    def render(self) -> None:
        """渲染后台服务管理页面"""
        st.title(self.title)
        st.caption("统一管理和监控所有后台服务的运行状态")

        # 创建标签页
        tab1, tab2, tab3, tab4, tab5 = st.tabs(
            ["📊 服务概览", "⚙️ 服务控制", "🔧 服务配置", "📋 日志查看", "📈 性能监控"]
        )

        with tab1:
            self._render_service_overview()

        with tab2:
            self._render_service_control()

        with tab3:
            self._render_service_configuration()

        with tab4:
            self._render_service_logs()

        with tab5:
            self._render_service_metrics()

    def _render_service_overview(self) -> None:
        """渲染服务概览标签页"""
        st.subheader("📊 服务概览")

        # 全局控制区域
        col1, col2, col3, col4 = st.columns([2, 2, 2, 2])

        with col1:
            if st.button("🚀 启动所有自动服务", use_container_width=True):
                with st.spinner("正在启动服务..."):
                    results = self.service_manager.start_all_auto_services()
                    self._show_batch_operation_results("启动", results)
                    st.rerun()

        with col2:
            if st.button("⏹️ 停止所有服务", use_container_width=True, type="secondary"):
                if st.session_state.get("confirm_stop_all", False):
                    with st.spinner("正在停止服务..."):
                        results = self.service_manager.stop_all_services()
                        self._show_batch_operation_results("停止", results)
                        st.session_state.confirm_stop_all = False
                        st.rerun()
                else:
                    st.session_state.confirm_stop_all = True
                    st.warning("⚠️ 确认要停止所有服务吗？再次点击确认。")

        with col3:
            auto_refresh = st.checkbox(
                "🔄 自动刷新",
                value=st.session_state.service_auto_refresh,
                help="启用后页面将自动刷新服务状态",
            )
            st.session_state.service_auto_refresh = auto_refresh

        with col4:
            if auto_refresh:
                refresh_interval = st.selectbox(
                    "刷新间隔(秒)",
                    options=[3, 5, 10, 15, 30],
                    index=1,
                    key="refresh_interval_select",
                )
                st.session_state.service_refresh_interval = refresh_interval

        # 服务状态统计
        st.subheader("📈 服务状态统计")
        services_status = self.service_manager.get_all_services_status()

        if services_status:
            status_counts = {}
            for service_info in services_status.values():
                status = service_info["status"]
                status_counts[status] = status_counts.get(status, 0) + 1

            # 状态统计卡片
            cols = st.columns(len(ServiceStatus))
            status_colors = {
                ServiceStatus.RUNNING.value: "🟢",
                ServiceStatus.STOPPED.value: "🔴",
                ServiceStatus.STARTING.value: "🟡",
                ServiceStatus.STOPPING.value: "🟠",
                ServiceStatus.ERROR.value: "❌",
                ServiceStatus.UNKNOWN.value: "⚪",
            }

            for i, status in enumerate(ServiceStatus):
                with cols[i]:
                    count = status_counts.get(status.value, 0)
                    color = status_colors.get(status.value, "⚪")
                    st.metric(label=f"{color} {status.value.title()}", value=count)

        # 服务列表
        st.subheader("📋 服务列表")
        self._render_services_table(services_status)

        # 自动刷新逻辑
        if st.session_state.service_auto_refresh:
            self.refresh_manager.request_refresh(
                trigger=RefreshTrigger.PERIODIC,
                current_state={"source": "service_overview"},
                delay=st.session_state.service_refresh_interval,
            )
            return

    def _render_service_control(self) -> None:
        """渲染服务控制标签页"""
        st.subheader("⚙️ 服务控制")

        services_status = self.service_manager.get_all_services_status()

        if not services_status:
            st.info("暂无注册的服务")
            return

        # 服务选择
        service_options = {
            f"{info['display_name']} ({service_id})": service_id
            for service_id, info in services_status.items()
        }

        selected_display = st.selectbox(
            "选择要控制的服务", options=list(service_options.keys()), key="service_control_select"
        )

        if selected_display:
            selected_service_id = service_options[selected_display]
            service_info = services_status[selected_service_id]

            # 服务详细信息
            col1, col2 = st.columns([1, 1])

            with col1:
                st.info(f"**服务名称:** {service_info['display_name']}")
                st.info(f"**服务ID:** {service_info['service_id']}")
                st.info(f"**服务类型:** {service_info['service_type']}")
                st.info(f"**当前状态:** {service_info['status']}")

            with col2:
                if service_info["started_at"]:
                    st.info(f"**启动时间:** {service_info['started_at'][:19]}")
                if service_info["uptime"]:
                    uptime_str = self._format_uptime(service_info["uptime"])
                    st.info(f"**运行时长:** {uptime_str}")
                st.info(f"**重启次数:** {service_info['restart_count']}")
                st.info(f"**健康状态:** {service_info['health_status']}")

            # 服务描述
            if service_info["description"]:
                st.markdown(f"**描述:** {service_info['description']}")

            # 控制按钮
            st.subheader("🎮 服务控制")
            col1, col2, col3, col4 = st.columns(4)

            current_status = service_info["status"]

            with col1:
                start_disabled = current_status in [
                    ServiceStatus.RUNNING.value,
                    ServiceStatus.STARTING.value,
                ]
                if st.button(
                    "▶️ 启动服务",
                    disabled=start_disabled,
                    use_container_width=True,
                    type="primary" if not start_disabled else "secondary",
                ):
                    with st.spinner("正在启动服务..."):
                        success = self.service_manager.start_service(selected_service_id)
                        if success:
                            st.success(f"服务 {service_info['display_name']} 启动成功")
                        else:
                            st.error(f"服务 {service_info['display_name']} 启动失败")
                        self.refresh_manager.refresh_on_user_action("service_control")
                        return
                        st.rerun()

            with col2:
                stop_disabled = current_status in [
                    ServiceStatus.STOPPED.value,
                    ServiceStatus.STOPPING.value,
                ]
                if st.button("⏹️ 停止服务", disabled=stop_disabled, use_container_width=True):
                    with st.spinner("正在停止服务..."):
                        success = self.service_manager.stop_service(selected_service_id)
                        if success:
                            st.success(f"服务 {service_info['display_name']} 停止成功")
                        else:
                            st.error(f"服务 {service_info['display_name']} 停止失败")
                        self.refresh_manager.refresh_on_user_action("service_logs")
                        return
                        st.rerun()

            with col3:
                restart_disabled = current_status in [
                    ServiceStatus.STARTING.value,
                    ServiceStatus.STOPPING.value,
                ]
                if st.button("🔄 重启服务", disabled=restart_disabled, use_container_width=True):
                    with st.spinner("正在重启服务..."):
                        success = self.service_manager.restart_service(selected_service_id)
                        if success:
                            st.success(f"服务 {service_info['display_name']} 重启成功")
                        else:
                            st.error(f"服务 {service_info['display_name']} 重启失败")
                        self.refresh_manager.refresh_on_user_action("service_metrics")
                        return
                        st.rerun()

            with col4:
                if st.button("🔍 查看详情", use_container_width=True):
                    st.session_state.selected_service = selected_service_id
                    st.info("已选择服务，可在其他标签页查看详细信息")

            # 错误信息显示
            if service_info["last_error"]:
                st.error(f"**最后错误:** {service_info['last_error']}")

            # 服务指标
            if service_info["metrics"]:
                st.subheader("📊 服务指标")
                metrics_df = pd.DataFrame(
                    [{"指标名称": k, "指标值": str(v)} for k, v in service_info["metrics"].items()]
                )
                st.dataframe(metrics_df, use_container_width=True)

    def _render_service_configuration(self) -> None:
        """渲染服务配置标签页"""
        st.subheader("🔧 服务配置")

        services_status = self.service_manager.get_all_services_status()

        if not services_status:
            st.info("暂无注册的服务")
            return

        # 全局配置
        st.subheader("🌐 全局配置")

        col1, col2 = st.columns(2)

        with col1:
            _enable_auto_start = st.checkbox(
                "启用随PC启动", value=True, help="启用后，系统启动时将自动启动配置为自动启动的服务"
            )

        with col2:
            _global_restart_policy = st.selectbox(
                "默认重启策略",
                options=[policy.value for policy in RestartPolicy],
                index=2,  # UNLESS_STOPPED
                help="新注册服务的默认重启策略",
            )

        # 服务配置
        st.subheader("⚙️ 服务配置")

        for _service_id, service_info in services_status.items():
            with st.expander(f"🔧 {service_info['display_name']} 配置", expanded=False):
                col1, col2, col3 = st.columns(3)

                with col1:
                    _auto_start = st.checkbox(
                        "自动启动",
                        value=service_info["auto_start"],
                        key=f"auto_start_{_service_id}",
                        help="系统启动时是否自动启动此服务",
                    )

                with col2:
                    _restart_policy = st.selectbox(
                        "重启策略",
                        options=[policy.value for policy in RestartPolicy],
                        index=list(RestartPolicy).index(
                            RestartPolicy(service_info["restart_policy"])
                        ),
                        key=f"restart_policy_{_service_id}",
                        help="服务失败时的重启策略",
                    )

                with col3:
                    if st.button("💾 保存配置", key=f"save_config_{_service_id}"):
                        try:
                            # 获取后台服务管理器
                            from core.services.background_service_manager import (
                                BackgroundServiceManager,
                            )

                            service_manager = BackgroundServiceManager()

                            # 收集配置更新
                            config_updates = {}

                            # 自动启动配置
                            auto_start_key = f"auto_start_{_service_id}"
                            if auto_start_key in st.session_state:
                                config_updates["auto_start"] = st.session_state[auto_start_key]

                            # 重启策略配置
                            restart_policy_key = f"restart_policy_{_service_id}"
                            if restart_policy_key in st.session_state:
                                config_updates["restart_policy"] = st.session_state[
                                    restart_policy_key
                                ]

                            # 保存服务配置
                            if config_updates:
                                if service_manager.save_service_config(_service_id, config_updates):
                                    st.success(f"服务 {service_info['display_name']} 配置已保存")
                                else:
                                    st.error(f"保存服务 {service_info['display_name']} 配置失败")
                            else:
                                st.success(f"服务 {service_info['display_name']} 配置已保存")

                        except Exception as e:
                            st.error(f"保存配置时发生错误: {str(e)}")
                            logger.error(f"保存配置失败: {e}", exc_info=True)

        # 配置导入导出
        st.subheader("📤 配置管理")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("📥 导出配置", use_container_width=True):
                config_data = {
                    "services": services_status,
                    "exported_at": datetime.now().isoformat(),
                    "version": "1.0",
                }

                config_json = json.dumps(config_data, indent=2, ensure_ascii=False)
                st.download_button(
                    label="💾 下载配置文件",
                    data=config_json,
                    file_name=f"service_config_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                    mime="application/json",
                    use_container_width=True,
                )

        with col2:
            uploaded_file = st.file_uploader(
                "📤 导入配置", type=["json"], help="上传之前导出的配置文件"
            )

            if uploaded_file is not None:
                try:
                    config_data = json.load(uploaded_file)
                    st.success("配置文件解析成功")
                    st.json(config_data)

                    if st.button("✅ 应用配置"):
                        try:
                            # 获取后台服务管理器
                            from core.services.background_service_manager import (
                                BackgroundServiceManager,
                            )

                            service_manager = BackgroundServiceManager()

                            # 应用配置数据
                            results = service_manager.apply_config_from_data(config_data)

                            # 统计应用结果
                            success_count = sum(1 for success in results.values() if success)
                            total_count = len(results)

                            if success_count == total_count:
                                st.success(
                                    f"配置应用成功！已应用 {success_count}/{total_count} 个服务配置"
                                )
                            else:
                                st.warning(
                                    f"部分配置应用失败：{success_count}/{total_count} "
                                    f"个服务配置应用成功"
                                )

                                # 显示失败的服务
                                failed_services = [
                                    service_id
                                    for service_id, success in results.items()
                                    if not success
                                ]
                                if failed_services:
                                    failed_services_str = ", ".join(failed_services)
                                    st.error(f"应用失败的服务: {failed_services_str}")

                            # 刷新页面以显示新配置
                            st.rerun()

                        except Exception as e:
                            st.error(f"应用配置时发生错误: {str(e)}")
                            logger.error(f"应用配置失败: {e}", exc_info=True)

                except Exception as e:
                    st.error(f"配置文件解析失败: {e}")

    def _render_service_logs(self) -> None:
        """渲染服务日志标签页"""
        st.subheader("📋 服务日志")

        # 日志查看选项
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            _log_level = st.selectbox(
                "日志级别", options=["ALL", "DEBUG", "INFO", "WARNING", "ERROR"], index=2
            )

        with col2:
            log_lines = st.selectbox("显示行数", options=[50, 100, 200, 500, 1000], index=1)

        with col3:
            _time_range = st.selectbox(
                "时间范围",
                options=["最近1小时", "最近6小时", "最近24小时", "最近3天", "最近7天"],
                index=2,
            )

        with col4:
            if st.button("🔄 刷新日志"):
                st.rerun()

        # 服务选择
        services_status = self.service_manager.get_all_services_status()
        if services_status:
            service_options = ["全部服务"] + [
                f"{info['display_name']} ({service_id})"
                for service_id, info in services_status.items()
            ]

            _selected_service = st.selectbox(
                "选择服务", options=service_options, key="log_service_select"
            )

        # 日志内容区域
        st.subheader("📄 日志内容")

        # 模拟日志内容（实际应该从日志文件或日志系统读取）
        sample_logs = self._generate_sample_logs(log_lines)

        # 日志搜索
        search_term = st.text_input("🔍 搜索日志", placeholder="输入关键词搜索日志...")

        if search_term:
            filtered_logs = [log for log in sample_logs if search_term.lower() in log.lower()]
            st.info(f"找到 {len(filtered_logs)} 条匹配的日志")
        else:
            filtered_logs = sample_logs

        # 显示日志
        if filtered_logs:
            log_container = st.container()
            with log_container:
                for log_line in filtered_logs[-log_lines:]:
                    # 根据日志级别设置颜色
                    if "ERROR" in log_line:
                        st.error(log_line)
                    elif "WARNING" in log_line:
                        st.warning(log_line)
                    elif "INFO" in log_line:
                        st.info(log_line)
                    else:
                        st.text(log_line)
        else:
            st.info("暂无日志数据")

        # 日志下载
        if st.button("💾 下载日志"):
            log_content = "\n".join(filtered_logs)
            st.download_button(
                label="📥 下载日志文件",
                data=log_content,
                file_name=f"service_logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log",
                mime="text/plain",
            )

    def _render_service_metrics(self) -> None:
        """渲染服务性能监控标签页"""
        st.subheader("📈 服务性能监控")

        services_status = self.service_manager.get_all_services_status()

        if not services_status:
            st.info("暂无注册的服务")
            return

        # 性能概览
        st.subheader("📊 性能概览")

        # 计算总体指标
        total_services = len(services_status)
        running_services = sum(
            1 for info in services_status.values() if info["status"] == ServiceStatus.RUNNING.value
        )
        total_restarts = sum(info["restart_count"] for info in services_status.values())
        avg_uptime = sum(
            info["uptime"] or 0 for info in services_status.values() if info["uptime"]
        ) / max(running_services, 1)

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("总服务数", total_services)

        with col2:
            st.metric(
                "运行中服务",
                running_services,
                delta=running_services - (total_services - running_services),
            )

        with col3:
            st.metric("总重启次数", total_restarts)

        with col4:
            avg_uptime_str = self._format_uptime(avg_uptime) if avg_uptime > 0 else "0秒"
            st.metric("平均运行时长", avg_uptime_str)

        # 服务详细指标
        st.subheader("🔍 服务详细指标")

        for _service_id, service_info in services_status.items():
            with st.expander(f"📊 {service_info['display_name']} 指标", expanded=False):
                col1, col2 = st.columns(2)

                with col1:
                    st.metric("当前状态", service_info["status"])
                    st.metric("重启次数", service_info["restart_count"])
                    if service_info["uptime"]:
                        uptime_str = self._format_uptime(service_info["uptime"])
                        st.metric("运行时长", uptime_str)

                with col2:
                    st.metric("健康状态", service_info["health_status"])
                    if service_info["started_at"]:
                        st.metric("启动时间", service_info["started_at"][:19])
                    if service_info["pid"]:
                        st.metric("进程ID", service_info["pid"])

                # 自定义指标
                if service_info["metrics"]:
                    st.subheader("📈 自定义指标")
                    metrics_data = []
                    for key, value in service_info["metrics"].items():
                        if key not in ["uptime", "restart_count", "last_check"]:
                            metrics_data.append({"指标名称": key, "指标값": str(value)})

                    if metrics_data:
                        metrics_df = pd.DataFrame(metrics_data)
                        st.dataframe(metrics_df, use_container_width=True)

        # 性能图表（模拟数据）
        st.subheader("📈 性能趋势")

        # 生成模拟的性能数据
        chart_data = self._generate_performance_chart_data()

        col1, col2 = st.columns(2)

        with col1:
            st.line_chart(chart_data["cpu_usage"], use_container_width=True)
            st.caption("CPU使用率趋势")

        with col2:
            st.line_chart(chart_data["memory_usage"], use_container_width=True)
            st.caption("内存使用率趋势")

    def _render_services_table(self, services_status: dict[str, dict[str, Any]]) -> None:
        """渲染服务状态表格

        Args:
            services_status: 服务状态字典
        """
        if not services_status:
            st.info("暂无注册的服务")
            return

        # 准备表格数据
        table_data = []
        for service_id, info in services_status.items():
            uptime_str = self._format_uptime(info["uptime"]) if info["uptime"] else "-"

            table_data.append(
                {
                    "服务名称": info["display_name"],
                    "服务ID": service_id,
                    "状态": info["status"],
                    "类型": info["service_type"],
                    "运行时长": uptime_str,
                    "重启次数": info["restart_count"],
                    "健康状态": info["health_status"],
                    "自动启动": "✅" if info["auto_start"] else "❌",
                    "最后错误": info["last_error"][:30] + "..." if info["last_error"] else "-",
                }
            )

        # 显示表格
        df = pd.DataFrame(table_data)

        # 状态列着色
        def highlight_status(val):
            if val == ServiceStatus.RUNNING.value:
                return "background-color: #d4edda; color: #155724"
            elif val == ServiceStatus.ERROR.value:
                return "background-color: #f8d7da; color: #721c24"
            elif val == ServiceStatus.STOPPED.value:
                return "background-color: #f1f3f4; color: #5f6368"
            else:
                return "background-color: #fff3cd; color: #856404"

        styled_df = df.style.applymap(highlight_status, subset=["状态"])
        st.dataframe(styled_df, use_container_width=True)

    def _show_batch_operation_results(self, operation: str, results: dict[str, bool]) -> None:
        """显示批量操作结果

        Args:
            operation: 操作名称
            results: 操作结果字典
        """
        success_count = sum(1 for success in results.values() if success)
        total_count = len(results)

        if success_count == total_count:
            st.success(f"✅ 所有服务{operation}成功 ({success_count}/{total_count})")
        elif success_count > 0:
            st.warning(f"⚠️ 部分服务{operation}成功 ({success_count}/{total_count})")
        else:
            st.error(f"❌ 所有服务{operation}失败 ({success_count}/{total_count})")

        # 显示详细结果
        with st.expander("查看详细结果"):
            for service_id, success in results.items():
                status_icon = "✅" if success else "❌"
                st.write(f"{status_icon} {service_id}: {'成功' if success else '失败'}")

    def _format_uptime(self, uptime_seconds: float) -> str:
        """格式化运行时长

        Args:
            uptime_seconds: 运行时长（秒）

        Returns:
            str: 格式化的运行时长
        """
        if uptime_seconds < 60:
            return f"{int(uptime_seconds)}秒"
        elif uptime_seconds < 3600:
            minutes = int(uptime_seconds // 60)
            seconds = int(uptime_seconds % 60)
            return f"{minutes}分{seconds}秒"
        elif uptime_seconds < 86400:
            hours = int(uptime_seconds // 3600)
            minutes = int((uptime_seconds % 3600) // 60)
            return f"{hours}小时{minutes}分钟"
        else:
            days = int(uptime_seconds // 86400)
            hours = int((uptime_seconds % 86400) // 3600)
            return f"{days}天{hours}小时"

    def _generate_sample_logs(self, count: int) -> list[str]:
        """生成示例日志数据

        Args:
            count: 日志条数

        Returns:
            List[str]: 日志列表
        """
        import random

        log_levels = ["INFO", "WARNING", "ERROR", "DEBUG"]
        services = ["data_update_scheduler", "training_scheduler", "system_monitor"]
        messages = [
            "服务启动成功",
            "执行定时任务",
            "数据更新完成",
            "健康检查通过",
            "连接数据库成功",
            "处理任务队列",
            "配置加载完成",
            "服务状态正常",
            "内存使用率: 45%",
            "CPU使用率: 23%",
        ]

        logs = []
        base_time = datetime.now() - timedelta(hours=24)

        for i in range(count):
            timestamp = base_time + timedelta(minutes=i * 2)
            level = random.choice(log_levels)
            service = random.choice(services)
            message = random.choice(messages)

            log_line = f"[{timestamp.strftime('%Y-%m-%d %H:%M:%S')}] {level} [{service}] {message}"
            logs.append(log_line)

        return logs

    def _generate_performance_chart_data(self) -> dict[str, pd.DataFrame]:
        """生成性能图表数据

        Returns:
            Dict[str, pd.DataFrame]: 图表数据
        """
        import numpy as np

        # 生成24小时的模拟数据
        hours = list(range(24))

        # CPU使用率数据
        cpu_base = 20
        cpu_noise = np.random.normal(0, 5, 24)
        cpu_trend = np.sin(np.array(hours) * np.pi / 12) * 10
        cpu_usage = cpu_base + cpu_trend + cpu_noise
        cpu_usage = np.clip(cpu_usage, 0, 100)

        # 内存使用率数据
        memory_base = 40
        memory_noise = np.random.normal(0, 3, 24)
        memory_trend = np.array(hours) * 0.5
        memory_usage = memory_base + memory_trend + memory_noise
        memory_usage = np.clip(memory_usage, 0, 100)

        return {
            "cpu_usage": pd.DataFrame({"CPU使用率": cpu_usage}, index=hours),
            "memory_usage": pd.DataFrame({"内存使用率": memory_usage}, index=hours),
        }


def render_background_service_page() -> None:
    """渲染后台服务管理页面（兼容函数）"""
    page = BackgroundServicePage()
    page.render()
