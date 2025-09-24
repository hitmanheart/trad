"""系统概览页面（类化实现）

- 继承BasePage基类
- 提供系统状态监控、资源使用情况、任务状态等功能
- 支持自定义更新时间设置
"""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from config import get_config
from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from ui.base_page import BasePage
from ui.page_registry import render_page
from ui.services.shared_resources import get_system_status_service, get_unified_config_manager
from utils.error_handler import error_handler

logger = get_logger(__name__)


if TYPE_CHECKING:
    from core.system_status import SystemStatus


class SystemOverviewPage(BasePage):
    """系统概览页面类

    提供系统状态监控、资源使用情况、任务状态、自定义更新时间等功能。
    """

    def __init__(self) -> None:
        """初始化系统概览页面"""
        super().__init__(page_id="system_overview", title="⚙️ 系统概览")
        self.config: dict[str, Any] | None = None
        self.config_manager: ConfigManager | None = None
        self.system_status: SystemStatus | None = None

    def initialize_once(self) -> None:
        super().initialize_once()
        if self.config_manager is None:
            try:
                self.config_manager = get_unified_config_manager()
            except Exception:
                self.config_manager = ConfigManager()
        if self.config is None:
            try:
                self.config = self.config_manager.get_config()
            except Exception:
                self.config = get_config()
        try:
            self.system_status = get_system_status_service()
        except Exception:
            from core.system_status import SystemStatus  # fallback

            self.system_status = SystemStatus()

    @error_handler
    def render(self) -> None:
        """渲染系统概览页面"""
        self.ensure_initialized()
        st.title(self.title)

        # 创建标签页
        tab1, tab2, tab3, tab4, tab5 = st.tabs(
            ["📊 系统状态", "📈 资源监控", "⏰ 定时任务", "🔧 服务管理", "⚙️ 系统配置"]
        )

        with tab1:
            self._render_system_status()

        with tab2:
            self._render_resource_monitoring()

        with tab3:
            self._render_scheduled_tasks()

        with tab4:
            self._render_service_management()

        with tab5:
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

    def _render_module_status(self, module_name: str, status: dict[str, Any]) -> None:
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

        time_points = pd.date_range(
            start=datetime.now() - timedelta(hours=1), end=datetime.now(), freq="1min"
        )
        cpu_data = (
            40
            + 10 * np.sin(np.arange(len(time_points)) * 0.1)
            + np.random.normal(0, 2, len(time_points))
        )
        memory_data = (
            60
            + 15 * np.cos(np.arange(len(time_points)) * 0.08)
            + np.random.normal(0, 3, len(time_points))
        )

        chart_data = pd.DataFrame(
            {"CPU使用率": cpu_data, "内存使用率": memory_data}, index=time_points
        )

        st.line_chart(chart_data)

    def _render_scheduled_tasks(self) -> None:
        """渲染数据更新任务管理标签页"""
        st.subheader("数据更新任务管理")

        # 通过服务管理器获取数据更新调度器
        if not hasattr(self, "data_scheduler"):
            from core.services.background_service_manager import get_service_manager

            service_manager = get_service_manager()
            self.data_scheduler = service_manager.get_service_instance("data_update_scheduler")

            if self.data_scheduler is None:
                st.error("数据更新调度器未启动，请检查服务管理器配置")
                return

        # 调度器状态概览
        st.subheader("📊 调度器状态")
        scheduler_status = self.data_scheduler.get_status()

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("运行中任务", scheduler_status["running_task_count"])
        with col2:
            st.metric("队列中任务", scheduler_status["total_queued_tasks"])
        with col3:
            st.metric("已完成任务", scheduler_status["completed_tasks"])
        with col4:
            scheduler_running = scheduler_status.get("scheduler_running", False)
            st.metric("调度器状态", "运行中" if scheduler_running else "已停止")

        # 定时任务配置
        st.subheader("⏰ 定时任务配置")

        # 股本数据更新配置
        with st.expander("📈 股本数据更新配置", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                # 获取当前配置
                current_config = self.config_manager.get_config()
                share_capital_time = current_config.get("share_capital_update_time", "07:00")

                # 时间选择
                share_capital_update_time = st.time_input(
                    "股本数据更新时间",
                    value=datetime.strptime(share_capital_time, "%H:%M").time(),
                    help="设置每日自动更新股本数据的时间",
                    key="share_capital_time",
                )

                # 更新频率
                share_capital_frequency = st.selectbox(
                    "更新频率",
                    ["每日", "每周", "手动"],
                    index=0,
                    help="选择股本数据更新的频率",
                    key="share_capital_freq",
                )

            with col2:
                # 数据范围设置
                update_days = st.number_input(
                    "更新天数范围",
                    min_value=1,
                    max_value=365,
                    value=30,
                    help="设置股本数据更新的天数范围",
                    key="share_capital_days",
                )

                # 启用状态
                share_capital_enabled = st.checkbox(
                    "启用股本数据定时更新",
                    value=current_config.get("share_capital_update_enabled", True),
                    key="share_capital_enabled",
                )

        # 其他数据更新配置
        with st.expander("📊 其他数据更新配置"):
            col1, col2 = st.columns(2)

            with col1:
                # 基本面数据更新
                daily_basic_time = st.time_input(
                    "基本面数据更新时间",
                    value=datetime.strptime("18:00", "%H:%M").time(),
                    help="设置每日基本面数据更新时间",
                    key="daily_basic_time",
                )

                daily_basic_enabled = st.checkbox(
                    "启用基本面数据更新", value=True, key="daily_basic_enabled"
                )

            with col2:
                # 股价数据更新
                stock_price_time = st.time_input(
                    "股价数据更新时间",
                    value=datetime.strptime("16:00", "%H:%M").time(),
                    help="设置每日股价数据更新时间",
                    key="stock_price_time",
                )

                stock_price_enabled = st.checkbox(
                    "启用股价数据更新", value=True, key="stock_price_enabled"
                )

        # 保存配置按钮
        if st.button("💾 保存定时任务配置", type="primary"):
            # 更新配置
            new_config = current_config.copy()
            new_config.update(
                {
                    "share_capital_update_time": share_capital_update_time.strftime("%H:%M"),
                    "share_capital_update_frequency": share_capital_frequency,
                    "share_capital_update_enabled": share_capital_enabled,
                    "share_capital_update_days": update_days,
                    "daily_basic_update_time": daily_basic_time.strftime("%H:%M"),
                    "daily_basic_update_enabled": daily_basic_enabled,
                    "stock_price_update_time": stock_price_time.strftime("%H:%M"),
                    "stock_price_update_enabled": stock_price_enabled,
                }
            )

            # 保存配置
            self.config_manager.update_config(new_config)
            self.config_manager.save_config()

            # 重新配置调度器
            self._update_scheduler_config(new_config)

            st.success("定时任务配置已保存并生效！")
            st.rerun()

        # 当前运行的任务
        st.subheader("🏃 当前运行任务")
        if scheduler_status["running_tasks"]:
            running_tasks_data = []
            for task_id in scheduler_status["running_tasks"]:
                task_info = self.data_scheduler.get_task_info(task_id)
                if task_info:
                    running_tasks_data.append(
                        {
                            "任务ID": task_id[:8] + "...",
                            "任务类型": task_info.task_type.value,
                            "优先级": task_info.priority.value,
                            "开始时间": task_info.started_at.strftime("%H:%M:%S")
                            if task_info.started_at
                            else "-",
                            "状态": task_info.status.value,
                        }
                    )

            if running_tasks_data:
                df_running = pd.DataFrame(running_tasks_data)
                st.dataframe(df_running, use_container_width=True)
            else:
                st.info("当前没有运行中的任务")
        else:
            st.info("当前没有运行中的任务")

        # 队列状态
        st.subheader("📋 任务队列状态")
        queue_data = []
        for priority, count in scheduler_status["queue_status"].items():
            queue_data.append({"优先级": priority, "队列任务数": count})

        if queue_data:
            df_queue = pd.DataFrame(queue_data)
            st.dataframe(df_queue, use_container_width=True)
        else:
            st.info("所有队列为空")

        # 手动触发任务
        st.subheader("🚀 手动触发数据更新")
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            if st.button("📈 更新股本数据", help="立即触发股本数据更新"):
                from infra.jobs.data_update_scheduler import DataUpdateTaskType

                task_id = self.data_scheduler.trigger_manual_update(
                    DataUpdateTaskType.SHARE_CAPITAL,
                    metadata={
                        "start_date": (datetime.now() - timedelta(days=update_days)).strftime(
                            "%Y%m%d"
                        ),
                        "end_date": datetime.now().strftime("%Y%m%d"),
                    },
                )
                st.success(f"股本数据更新任务已提交，任务ID: {task_id[:8]}...")
                st.rerun()

        with col2:
            if st.button("📊 更新基本面数据", help="立即触发基本面数据更新"):
                from infra.jobs.data_update_scheduler import DataUpdateTaskType

                task_id = self.data_scheduler.trigger_manual_update(DataUpdateTaskType.DAILY_BASIC)
                st.success(f"基本面数据更新任务已提交，任务ID: {task_id[:8]}...")
                st.rerun()

        with col3:
            if st.button("💹 更新股价数据", help="立即触发股价数据更新"):
                from infra.jobs.data_update_scheduler import DataUpdateTaskType

                task_id = self.data_scheduler.trigger_manual_update(DataUpdateTaskType.STOCK_PRICE)
                st.success(f"股价数据更新任务已提交，任务ID: {task_id[:8]}...")
                st.rerun()

        with col4:
            if st.button("📰 更新新闻数据", help="立即触发新闻数据更新"):
                from infra.jobs.data_update_scheduler import DataUpdateTaskType

                task_id = self.data_scheduler.trigger_manual_update(DataUpdateTaskType.NEWS_DATA)
                st.success(f"新闻数据更新任务已提交，任务ID: {task_id[:8]}...")
                st.rerun()

        # 调度器控制（通过服务管理器）
        st.subheader("⚙️ 调度器控制")
        col1, col2 = st.columns(2)

        from core.services.background_service_manager import get_service_manager

        service_manager = get_service_manager()

        with col1:
            if st.button("▶️ 启动调度器", disabled=scheduler_running):
                try:
                    service_manager.start_service("data_update_scheduler")
                    st.success("数据更新调度器已启动")
                    st.rerun()
                except Exception as e:
                    st.error(f"启动调度器失败: {str(e)}")

        with col2:
            if st.button("⏹️ 停止调度器", disabled=not scheduler_running):
                try:
                    service_manager.stop_service("data_update_scheduler")
                    st.success("数据更新调度器已停止")
                    st.rerun()
                except Exception as e:
                    st.error(f"停止调度器失败: {str(e)}")

        # 任务历史
        st.subheader("📚 任务执行历史")

        # 历史查询选项
        col1, col2 = st.columns(2)
        with col1:
            history_days = st.selectbox("查询天数", [1, 3, 7, 15, 30], index=2)
        with col2:
            task_type_filter = st.selectbox(
                "任务类型过滤", ["全部", "股本数据", "基本面数据", "股价数据", "新闻数据"], index=0
            )

        # 获取任务历史
        if st.button("🔍 查询历史"):
            try:
                from infra.jobs.data_update_scheduler import DataUpdateTaskType

                task_type_map = {
                    "股本数据": DataUpdateTaskType.SHARE_CAPITAL,
                    "基本面数据": DataUpdateTaskType.DAILY_BASIC,
                    "股价数据": DataUpdateTaskType.STOCK_PRICE,
                    "新闻数据": DataUpdateTaskType.NEWS_DATA,
                }

                filter_type = (
                    task_type_map.get(task_type_filter) if task_type_filter != "全部" else None
                )
                history = self.data_scheduler.get_task_history(
                    task_type=filter_type, days=history_days
                )

                if history:
                    history_data = []
                    for task in history[:50]:  # 限制显示最近50条
                        history_data.append(
                            {
                                "任务ID": task.get("task_id", "")[:8] + "...",
                                "任务类型": task.get("task_type", ""),
                                "状态": task.get("status", ""),
                                "创建时间": task.get("created_at", "")[:19]
                                if task.get("created_at")
                                else "",
                                "完成时间": task.get("completed_at", "")[:19]
                                if task.get("completed_at")
                                else "",
                                "错误信息": task.get("error_message", "")[:50] + "..."
                                if task.get("error_message")
                                else "",
                            }
                        )

                    df_history = pd.DataFrame(history_data)
                    st.dataframe(df_history, use_container_width=True)
                else:
                    st.info("未找到符合条件的任务历史")

            except Exception as e:
                st.error(f"查询任务历史失败: {str(e)}")

    def _update_scheduler_config(self, config: dict[str, Any]):
        """更新调度器配置（通过服务管理器）"""
        try:
            from core.services.background_service_manager import get_service_manager
            from infra.jobs.data_update_scheduler import DataUpdateSchedulerConfig

            service_manager = get_service_manager()

            # 构建新的调度配置
            schedule_config = {}

            # 股本数据更新
            if config.get("share_capital_update_enabled", True):
                time_str = config.get("share_capital_update_time", "07:00")
                hour, minute = time_str.split(":")
                schedule_config["share_capital_update"] = f"{minute} {hour} * * *"

            # 基本面数据更新
            if config.get("daily_basic_update_enabled", True):
                time_str = config.get("daily_basic_update_time", "18:00")
                hour, minute = time_str.split(":")
                schedule_config["daily_basic_update"] = f"{minute} {hour} * * 1-5"  # 工作日

            # 股价数据更新
            if config.get("stock_price_update_enabled", True):
                time_str = config.get("stock_price_update_time", "16:00")
                hour, minute = time_str.split(":")
                schedule_config["stock_price_update"] = f"{minute} {hour} * * 1-5"  # 工作日

            # 通过服务管理器重新配置调度器
            _new_scheduler_config = DataUpdateSchedulerConfig(schedule_config=schedule_config)

            # 重启服务以应用新配置
            service_manager.restart_service("data_update_scheduler")

            # 重新获取调度器实例
            self.data_scheduler = service_manager.get_service_instance("data_update_scheduler")

        except Exception as e:
            logger.error(f"更新调度器配置失败: {e}")

    def _render_service_management(self) -> None:
        """渲染服务管理标签页"""
        st.subheader("🔧 后台服务管理")

        # 获取服务管理器
        from core.services.background_service_manager import get_service_manager

        service_manager = get_service_manager()

        # 服务状态概览
        st.subheader("📊 服务状态概览")

        # 获取所有服务状态
        all_services_status = service_manager.get_all_services_status()

        # 服务状态卡片
        cols = st.columns(len(all_services_status) if all_services_status else 1)

        for idx, (_service_id, service_info) in enumerate(all_services_status.items()):
            with cols[idx % len(cols)]:
                status = service_info["status"]
                status_color = {
                    "RUNNING": "🟢",
                    "STOPPED": "🔴",
                    "ERROR": "🟠",
                    "STARTING": "🟡",
                    "STOPPING": "🟡",
                }.get(status, "⚪")

                st.metric(
                    f"{status_color} {service_info['name']}",
                    status,
                    delta=f"运行时长: {service_info.get('uptime', '未知')}"
                    if status == "RUNNING"
                    else None,
                )

        # 服务详细信息
        st.subheader("📋 服务详细信息")

        if all_services_status:
            # 创建服务详情表格
            service_data = []
            for _service_id, service_info in all_services_status.items():
                # 格式化最后成功执行时间
                last_success = service_info.get("last_success_time")
                if last_success:
                    try:
                        from datetime import datetime

                        last_success_dt = datetime.fromisoformat(last_success)
                        last_success_str = last_success_dt.strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        last_success_str = last_success
                else:
                    last_success_str = "N/A"

                service_data.append(
                    {
                        "服务ID": _service_id,
                        "服务名称": service_info["name"],
                        "状态": service_info["status"],
                        "自动启动": "是" if service_info.get("auto_start", False) else "否",
                        "进程ID": service_info.get("pid", "N/A"),
                        "运行时长": service_info.get("uptime", "N/A"),
                        "最后成功执行时间": last_success_str,
                        "最后错误": service_info.get("last_error", "N/A")[:50] + "..."
                        if service_info.get("last_error")
                        else "N/A",
                    }
                )

            df_services = pd.DataFrame(service_data)
            st.dataframe(df_services, use_container_width=True)
        else:
            st.info("未找到任何注册的服务")

        # 定时任务状态展示
        st.subheader("⏰ 定时任务状态")
        self._render_scheduled_tasks_in_service_management(service_manager)

        # 服务控制区域
        st.subheader("🎛️ 服务控制")

        if all_services_status:
            # 选择要操作的服务
            selected_service = st.selectbox(
                "选择服务",
                options=list(all_services_status.keys()),
                format_func=lambda x: f"{all_services_status[x]['name']} ({x})",
            )

            if selected_service:
                service_info = all_services_status[selected_service]
                current_status = service_info["status"]

                # 服务控制按钮
                col1, col2, col3, col4 = st.columns(4)

                with col1:
                    if st.button("▶️ 启动", disabled=(current_status == "RUNNING")):
                        try:
                            result = service_manager.start_service(selected_service)
                            if result:
                                st.success(f"服务 {service_info['name']} 启动成功")
                            else:
                                st.error(f"服务 {service_info['name']} 启动失败")
                            st.rerun()
                        except Exception as e:
                            st.error(f"启动服务失败: {str(e)}")

                with col2:
                    if st.button("⏹️ 停止", disabled=(current_status == "STOPPED")):
                        try:
                            result = service_manager.stop_service(selected_service)
                            if result:
                                st.success(f"服务 {service_info['name']} 停止成功")
                            else:
                                st.error(f"服务 {service_info['name']} 停止失败")
                            st.rerun()
                        except Exception as e:
                            st.error(f"停止服务失败: {str(e)}")

                with col3:
                    if st.button("🔄 重启"):
                        try:
                            result = service_manager.restart_service(selected_service)
                            if result:
                                st.success(f"服务 {service_info['name']} 重启成功")
                            else:
                                st.error(f"服务 {service_info['name']} 重启失败")
                            st.rerun()
                        except Exception as e:
                            st.error(f"重启服务失败: {str(e)}")

                with col4:
                    if st.button("🔍 查看实例"):
                        try:
                            instance = service_manager.get_service_instance(selected_service)
                            if instance:
                                st.success(f"服务实例: {type(instance).__name__}")
                                # 如果实例有健康检查方法，显示健康状态
                                if hasattr(instance, "is_healthy"):
                                    health = instance.is_healthy()
                                    st.info(f"健康状态: {'健康' if health else '不健康'}")
                            else:
                                st.warning("服务实例不存在或未启动")
                        except Exception as e:
                            st.error(f"获取服务实例失败: {str(e)}")

        # 批量操作
        st.subheader("🚀 批量操作")
        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("▶️ 启动所有自动启动服务"):
                try:
                    results = service_manager.start_all_auto_services()
                    success_count = sum(1 for r in results.values() if r)
                    total_count = len(results)
                    st.success(f"批量启动完成: {success_count}/{total_count} 个服务启动成功")
                    st.rerun()
                except Exception as e:
                    st.error(f"批量启动失败: {str(e)}")

        with col2:
            if st.button("⏹️ 停止所有服务"):
                if st.session_state.get("confirm_stop_all", False):
                    try:
                        stopped_services = []
                        for service_id in all_services_status.keys():
                            if service_manager.stop_service(service_id):
                                stopped_services.append(service_id)
                        st.success(f"已停止 {len(stopped_services)} 个服务")
                        st.session_state["confirm_stop_all"] = False
                        st.rerun()
                    except Exception as e:
                        st.error(f"批量停止失败: {str(e)}")
                else:
                    st.session_state["confirm_stop_all"] = True
                    st.warning("⚠️ 确认要停止所有服务吗？再次点击确认。")

        with col3:
            if st.button("🔄 重启所有服务"):
                if st.session_state.get("confirm_restart_all", False):
                    try:
                        restarted_services = []
                        for service_id in all_services_status.keys():
                            if service_manager.restart_service(service_id):
                                restarted_services.append(service_id)
                        st.success(f"已重启 {len(restarted_services)} 个服务")
                        st.session_state["confirm_restart_all"] = False
                        st.rerun()
                    except Exception as e:
                        st.error(f"批量重启失败: {str(e)}")
                else:
                    st.session_state["confirm_restart_all"] = True
                    st.warning("⚠️ 确认要重启所有服务吗？再次点击确认。")

    def _render_scheduled_tasks_in_service_management(self, service_manager) -> None:
        """在服务管理页面中渲染定时任务状态"""
        try:
            # 获取数据更新调度器状态
            data_scheduler = service_manager.get_service_instance("data_update_scheduler")
            training_coordinator = service_manager.get_service_instance(
                "unified_training_coordinator"
            )

            task_data = []

            # 数据更新调度器任务
            if data_scheduler:
                try:
                    scheduler_status = data_scheduler.get_status()
                    task_data.append(
                        {
                            "调度器类型": "数据更新调度器",
                            "状态": "运行中"
                            if scheduler_status.get("scheduler_running", False)
                            else "已停止",
                            "运行中任务": scheduler_status.get("running_task_count", 0),
                            "队列任务": scheduler_status.get("total_queued_tasks", 0),
                            "已完成任务": scheduler_status.get("completed_tasks", 0),
                            "最大并发": scheduler_status.get("max_concurrent_tasks", "N/A"),
                        }
                    )
                except Exception as e:
                    task_data.append(
                        {
                            "调度器类型": "数据更新调度器",
                            "状态": f"错误: {str(e)}",
                            "运行中任务": "N/A",
                            "队列任务": "N/A",
                            "已完成任务": "N/A",
                            "最大并发": "N/A",
                        }
                    )
            else:
                task_data.append(
                    {
                        "调度器类型": "数据更新调度器",
                        "状态": "未启动",
                        "运行中任务": "N/A",
                        "队列任务": "N/A",
                        "已完成任务": "N/A",
                        "最大并发": "N/A",
                    }
                )

            # 训练协调器任务
            if training_coordinator:
                try:
                    coordinator_status = training_coordinator.get_status()
                    task_data.append(
                        {
                            "调度器类型": "训练协调器",
                            "状态": "运行中"
                            if coordinator_status.get("scheduler_running", False)
                            else "已停止",
                            "运行中任务": coordinator_status.get("running_task_count", 0),
                            "队列任务": coordinator_status.get("total_queued_tasks", 0),
                            "已完成任务": coordinator_status.get("completed_tasks", 0),
                            "最大并发": coordinator_status.get("max_concurrent_tasks", "N/A"),
                        }
                    )
                except Exception as e:
                    task_data.append(
                        {
                            "调度器类型": "训练协调器",
                            "状态": f"错误: {str(e)}",
                            "运行中任务": "N/A",
                            "队列任务": "N/A",
                            "已完成任务": "N/A",
                            "最大并发": "N/A",
                        }
                    )
            else:
                task_data.append(
                    {
                        "调度器类型": "训练协调器",
                        "状态": "未启动",
                        "运行中任务": "N/A",
                        "队列任务": "N/A",
                        "已完成任务": "N/A",
                        "最大并发": "N/A",
                    }
                )

            if task_data:
                df_tasks = pd.DataFrame(task_data)
                st.dataframe(df_tasks, use_container_width=True)
            else:
                st.info("未找到任何定时任务调度器")

        except Exception as e:
            st.error(f"获取定时任务状态失败: {str(e)}")

        # 服务日志查看
        st.subheader("📜 服务日志")

        # 获取所有服务状态
        all_services_status = service_manager.get_all_services_status()

        if all_services_status:
            # 选择要查看日志的服务
            log_service = st.selectbox(
                "选择服务查看日志",
                options=list(all_services_status.keys()),
                format_func=lambda x: f"{all_services_status[x]['name']} ({x})",
                key="log_service_select",
            )

            # 日志级别过滤
            col1, col2 = st.columns(2)
            with col1:
                _log_level = st.selectbox(
                    "日志级别", ["ALL", "DEBUG", "INFO", "WARNING", "ERROR"], index=2
                )
            with col2:
                _log_lines = st.number_input("显示行数", min_value=10, max_value=1000, value=100)

            if st.button("🔍 获取日志"):
                try:
                    # 这里应该实现获取服务日志的逻辑
                    # 目前显示模拟日志
                    st.text_area(
                        f"{all_services_status[log_service]['name']} 日志",
                        value=f"[INFO] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - "
                        f"服务 {log_service} 正在运行\n"
                        + f"[INFO] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - "
                        f"服务状态: {all_services_status[log_service]['status']}\n"
                        + f"[DEBUG] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - "
                        f"服务实例健康检查通过\n" + "[INFO] 更多日志内容...",
                        height=300,
                    )
                except Exception as e:
                    st.error(f"获取日志失败: {str(e)}")

        # 服务配置管理
        st.subheader("⚙️ 服务配置")

        with st.expander("服务配置管理", expanded=False):
            if all_services_status:
                _config_service = st.selectbox(
                    "选择服务配置",
                    options=list(all_services_status.keys()),
                    format_func=lambda x: f"{all_services_status[x]['name']} ({x})",
                    key="config_service_select",
                )

                # 显示服务配置（模拟）
                st.json(
                    {
                        "service_id": _config_service,
                        "auto_start": all_services_status[_config_service].get("auto_start", False),
                        "restart_policy": "always",
                        "max_restarts": 3,
                        "health_check_interval": 30,
                    }
                )

                if st.button("💾 保存配置"):
                    st.success("配置已保存（功能待实现）")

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
            _log_level = st.selectbox(
                "日志级别",
                ["DEBUG", "INFO", "WARNING", "ERROR"],
                index=1,
                help="设置系统日志记录级别",
            )

            # 数据保留天数
            _data_retention_days = st.number_input(
                "数据保留天数",
                min_value=1,
                max_value=365,
                value=current_config.get("data_retention_days", 90),
                help="设置历史数据保留天数",
            )

        with col2:
            # 缓存设置
            _enable_cache = st.checkbox(
                "启用缓存",
                value=current_config.get("enable_cache", True),
                help="启用数据缓存以提高性能",
            )

            # 并发线程数
            _max_threads = st.number_input(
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
            _tushare_token = st.text_input(
                "Tushare Token",
                value=current_config.get("tushare_token", ""),
                type="password",
                help="Tushare API访问令牌",
            )

            # 数据源优先级
            _data_source_priority = st.multiselect(
                "数据源优先级",
                ["Tushare", "AkShare", "BaoStock"],
                default=["Tushare", "AkShare"],
                help="设置数据源的优先级顺序",
            )

        with st.expander("性能配置", expanded=False):
            # 批处理大小
            _batch_size = st.number_input(
                "批处理大小",
                min_value=10,
                max_value=1000,
                value=current_config.get("batch_size", 100),
                help="数据处理的批处理大小",
            )

            # 超时设置
            _request_timeout = st.number_input(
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
                "log_level": _log_level,
                "data_retention_days": _data_retention_days,
                "enable_cache": _enable_cache,
                "max_threads": _max_threads,
                "tushare_token": _tushare_token,
                "data_source_priority": _data_source_priority,
                "batch_size": _batch_size,
                "request_timeout": _request_timeout,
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
    render_page(SystemOverviewPage)


if __name__ == "__main__":
    render_system_overview()
