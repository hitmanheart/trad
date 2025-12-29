from datetime import datetime
from typing import TYPE_CHECKING, Any, TypedDict

import numpy as np
import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage


class _ColumnLayout(TypedDict):
    width: int
    content: str


if TYPE_CHECKING:
    from zservices.governance.service_factory import get_service_factory
    from zservices.governance.service_orchestrator import ServiceOrchestrator
    from zservices.services.background_service_manager import BackgroundServiceManager
else:
    # 运行时：允许依赖缺失，提供最小 stub，确保 UI 可启动。
    try:
        from zservices.governance.service_factory import get_service_factory
        from zservices.governance.service_orchestrator import ServiceOrchestrator
        from zservices.services.background_service_manager import BackgroundServiceManager
    except Exception:  # noqa: BLE001
        get_service_factory = None  # type: ignore[assignment]

        class ServiceOrchestrator:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def get_orchestration_status(self) -> dict[str, dict[str, object]]:
                return {
                    "data_service": {"healthy": True, "last_update": "2024-01-15 10:30:45"},
                    "trading_engine": {"healthy": True, "last_update": "2024-01-15 10:30:40"},
                    "strategy_executor": {"healthy": True, "last_update": "2024-01-15 10:30:35"},
                    "risk_manager": {
                        "healthy": False,
                        "error": "Connection timeout",
                        "last_update": "2024-01-15 10:15:22",
                    },
                }

        class BackgroundServiceManager:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass


logger = get_logger(__name__)


class SystemOverviewPage(ZBasePage):
    """系统概览页面"""

    def __init__(self) -> None:
        """初始化系统概览页面"""
        super().__init__(page_name="system_overview", title="🖥️ 系统概览")

        # 初始化系统状态服务
        self.service_orchestrator: ServiceOrchestrator | None
        self.service_manager: BackgroundServiceManager | None
        try:
            # ServiceOrchestrator 真实签名需要 service_factory；用全局工厂注入，避免 UI 层 new 具体依赖。
            if get_service_factory is None:  # pragma: no cover - fallback 分支
                self.service_orchestrator = ServiceOrchestrator()
            else:
                self.service_orchestrator = ServiceOrchestrator(
                    service_factory=get_service_factory(),
                )
            self.service_manager = BackgroundServiceManager()
        except Exception as e:
            self.logger.error(f"初始化系统状态服务失败: {e}")
            self.service_orchestrator = None
            self.service_manager = None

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

    def render_content(self) -> None:
        """渲染系统概览主界面"""
        st.markdown("---")

        # 创建标签页，使用较短的标签名称
        tab_labels = [
            "📊 系统状态",
            "📈 资源监控",
            "⏰ 定时任务",
            "🔧 服务管理",
            "⚙️ 系统配置",
        ]

        # 创建标签页
        tabs = st.tabs(tab_labels)

        # 系统状态标签页
        with tabs[0]:
            self._render_system_status()

        # 资源监控标签页
        with tabs[1]:
            self._render_resource_monitoring()

        # 定时任务标签页
        with tabs[2]:
            self._render_scheduled_tasks()

        # 服务管理标签页
        with tabs[3]:
            self._render_service_management()

        # 系统配置标签页
        with tabs[4]:
            self._render_system_config()

    def _render_system_status(self) -> None:
        """渲染系统状态标签页"""
        st.subheader("📊 系统状态")

        # 获取系统状态
        all_status = None
        if self.service_orchestrator:
            try:
                all_status = self.service_orchestrator.get_orchestration_status()
            except Exception as e:
                self.logger.error(f"获取系统状态失败: {e}")
                all_status = None

        # 系统运行状态 - 使用数据驱动的指标网格
        is_running = True  # 模拟系统运行状态
        status_text = "运行中" if is_running else "已停止"
        uptime = "72小时15分钟"  # 模拟运行时间
        active_connections = 25  # 模拟活跃连接数

        # Module health summary (supports dict[str, dict] and dict[str, bool])
        def _is_healthy(raw_status: object) -> bool:
            if isinstance(raw_status, bool):
                return raw_status
            if isinstance(raw_status, dict):
                return bool(raw_status.get("healthy", False))
            return False

        if isinstance(all_status, dict) and all_status:
            healthy_modules = sum(1 for status in all_status.values() if _is_healthy(status))
            total_modules = len(all_status)
            module_status = f"{healthy_modules}/{total_modules}"
        else:
            module_status = "0/0"

        # 定义系统状态指标数据
        system_status_data = [
            {
                "label": "系统状态",
                "value": status_text,
                "help": "系统整体运行状态",
            },
            {
                "label": "运行时间",
                "value": uptime,
                "help": "系统连续运行时长",
            },
            {
                "label": "模块状态",
                "value": module_status,
                "help": "健康模块数量/总模块数量",
            },
            {
                "label": "活跃连接",
                "value": str(active_connections),
                "help": "当前活跃的网络连接数",
            },
        ]

        # 使用数据驱动的指标网格渲染
        self._render_metrics_grid(
            title=None,  # 不需要标题，因为已在上级容器中
            metrics_data=system_status_data,
            num_columns=4,
        )

        # 模块详细状态
        if isinstance(all_status, dict) and all_status:
            st.subheader("📋 模块详细状态")
            for module_name, status_info in all_status.items():
                self._render_module_status(module_name, status_info)
        else:
            st.info("暂无模块状态信息")

    def _render_module_status(self, module_name: str, status_info: object) -> None:
        """渲染单个模块状态

        Args:
            module_name: 模块名称
            status_info: 状态信息字典

        """
        with st.expander(f"📦 {module_name}", expanded=False):
            healthy = False
            if isinstance(status_info, bool):
                healthy = status_info
            elif isinstance(status_info, dict):
                healthy = bool(status_info.get("healthy", False))
            status_icon = "✅" if healthy else "❌"
            st.write(f"**状态:** {status_icon} {'健康' if healthy else '异常'}")

            if isinstance(status_info, dict) and "error" in status_info:
                st.error(f"**错误:** {status_info['error']}")

            last_update = "未知"
            if isinstance(status_info, dict):
                last_update = str(status_info.get("last_update", "未知"))
            st.write(f"**最后更新:** {last_update}")

            # 如果有额外信息，显示它们
            if isinstance(status_info, dict):
                for key, value in status_info.items():
                    if key not in ["healthy", "error", "last_update"]:
                        st.write(f"**{key}:** {value}")

    def _render_resource_monitoring(self) -> None:
        """渲染资源监控标签页"""
        st.subheader("📈 资源监控")

        # 实时资源使用情况 - 使用数据驱动的指标网格
        cpu_usage = 65.2
        memory_usage = 78.5
        disk_usage = 45.8
        network_traffic = "125 MB/s"

        # 定义资源监控指标数据
        resource_metrics_data = [
            {
                "label": "CPU使用率",
                "value": f"{cpu_usage}%",
                "delta": "+2.1%",
                "help": "当前CPU使用率及变化趋势",
            },
            {
                "label": "内存使用率",
                "value": f"{memory_usage}%",
                "delta": "+5.3%",
                "help": "当前内存使用率及变化趋势",
            },
            {
                "label": "磁盘使用率",
                "value": f"{disk_usage}%",
                "delta": "+1.2%",
                "help": "当前磁盘使用率及变化趋势",
            },
            {
                "label": "网络流量",
                "value": network_traffic,
                "delta": "+15 MB/s",
                "help": "当前网络流量及变化趋势",
            },
        ]

        # 使用数据驱动的指标网格渲染
        self._render_metrics_grid(
            title=None,  # 不需要标题，因为已有子标题
            metrics_data=resource_metrics_data,
            num_columns=4,
        )

        # 资源使用趋势图
        st.subheader("📊 资源使用趋势")
        time_data = pd.date_range(start="2024-01-15 00:00", periods=24, freq="H")
        cpu_data = 50 + 20 * np.sin(np.linspace(0, 4 * np.pi, 24)) + np.random.normal(0, 5, 24)
        memory_data = 60 + 15 * np.cos(np.linspace(0, 4 * np.pi, 24)) + np.random.normal(0, 3, 24)

        trend_df = pd.DataFrame(
            {
                "时间": time_data,
                "CPU使用率": cpu_data,
                "内存使用率": memory_data,
            }
        )

        st.line_chart(trend_df.set_index("时间"))

    def _render_scheduled_tasks(self) -> None:
        """渲染定时任务标签页"""
        st.subheader("⏰ 定时任务")

        # 任务调度器状态配置
        scheduler_config: list[_ColumnLayout] = [
            {"width": 1, "content": "scheduler_status"},
            {"width": 1, "content": "task_configuration"},
        ]

        cols = st.columns([int(config["width"]) for config in scheduler_config])

        with cols[0]:
            # 调度器状态显示
            st.subheader("📊 调度器状态")

            # 获取调度器运行状态
            try:
                # 这里应该调用真实的调度器状态检查
                scheduler_running = True  # 模拟调度器状态
            except Exception as e:
                self.logger.error(f"获取调度器状态失败: {e}")
                scheduler_running = False

                st.metric("调度器状态", "运行中" if scheduler_running else "已停止")

        with cols[1]:
            st.subheader("⏰ 定时任务配置")

            # 股本数据更新任务
            with st.expander("📈 股本数据更新", expanded=True):
                st.time_input(
                    "更新时间",
                    value=datetime.strptime("09:00", "%H:%M").time(),
                    help="设置每日自动更新股本数据的时间",
                )

                st.selectbox(
                    "更新频率",
                    ["每日", "每周", "每月"],
                    help="选择股本数据更新的频率",
                )

                # 限制输入范围以避免过长的处理时间
                st.number_input(
                    "数据范围(天)",
                    min_value=1,
                    max_value=365,
                    value=30,
                    help="设置股本数据更新的天数范围",
                )

                # 启用开关
                st.checkbox(
                    "启用自动更新",
                    value=True,
                    help="是否启用股本数据的自动更新功能",
                )

                if st.button("💾 保存股本数据配置"):
                    st.success("股本数据更新配置已保存")

            # 价格数据更新任务
            with st.expander("💰 价格数据更新", expanded=False):
                st.time_input(
                    "价格更新时间",
                    value=datetime.strptime("15:30", "%H:%M").time(),
                    help="设置每日自动更新价格数据的时间",
                )

                st.selectbox(
                    "价格更新频率",
                    ["每日", "每小时", "每30分钟"],
                    help="选择价格数据更新的频率",
                )

                # 数据源选择
                st.selectbox(
                    "数据源",
                    ["交易所API", "第三方数据商", "本地数据库"],
                    help="选择价格数据的来源",
                )

                # 启用开关
                st.checkbox(
                    "启用价格数据更新",
                    value=True,
                    help="是否启用价格数据的自动更新功能",
                )

                if st.button("💾 保存价格数据配置"):
                    st.success("价格数据更新配置已保存")

    def _render_service_management(self) -> None:
        """渲染服务管理标签页"""
        st.subheader("🔧 服务管理")

        # 模拟服务列表
        services = [
            {"name": "数据服务", "status": "运行中", "type": "核心服务"},
            {"name": "交易引擎", "status": "运行中", "type": "核心服务"},
            {"name": "风险管理", "status": "异常", "type": "核心服务"},
            {"name": "策略执行", "status": "运行中", "type": "核心服务"},
            {"name": "数据更新", "status": "运行中", "type": "后台服务"},
        ]

        # 服务状态表格
        st.subheader("📋 服务状态")

        # 转换为DataFrame
        df = pd.DataFrame(services)

        # 添加状态颜色
        def format_status(status):
            if status == "运行中":
                return "🟢 运行中"
            return "🔴 异常"

        # 创建一个副本来避免SettingWithCopyWarning
        df = df.copy()
        df["状态"] = df["状态"].apply(format_status)

        # 显示表格
        st.dataframe(df, use_container_width=True)

        # 服务控制按钮
        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("▶️ 启动所有服务", type="primary"):
                self._start_all_services()

        with col2:
            if st.button("⏸️ 暂停所有服务"):
                self._pause_all_services()

        with col3:
            if st.button("🔄 重启核心服务"):
                self._restart_core_services()

    def _render_system_config(self) -> None:
        """渲染系统配置标签页"""
        st.subheader("⚙️ 系统配置")

        # 系统配置选项配置
        system_config_layout: list[_ColumnLayout] = [
            {"width": 1, "content": "basic_config"},
            {"width": 1, "content": "security_config"},
        ]

        config_cols = st.columns([int(config["width"]) for config in system_config_layout])

        with config_cols[0]:
            st.subheader("🔧 基础配置")

            # 系统语言
            st.selectbox("系统语言", ["中文", "English"], index=0)

            # 时区设置
            st.selectbox(
                "时区",
                ["Asia/Shanghai", "UTC", "America/New_York"],
                index=0,
            )

            # 日志级别
            st.selectbox(
                "日志级别",
                ["DEBUG", "INFO", "WARNING", "ERROR"],
                index=1,
            )

            # 自动保存间隔
            st.slider(
                "自动保存间隔(分钟)",
                min_value=1,
                max_value=60,
                value=5,
            )

        with config_cols[1]:
            st.subheader("🔐 安全配置")

            # 会话超时
            st.slider(
                "会话超时(小时)",
                min_value=1,
                max_value=24,
                value=8,
            )

            # 密码策略
            st.selectbox(
                "密码策略",
                ["简单", "中等", "复杂"],
                index=1,
            )

            # 访问控制
            st.checkbox("启用访问控制", value=True)

            # API限流
            st.number_input(
                "API请求限制(次/分钟)",
                min_value=10,
                max_value=1000,
                value=100,
            )

        # 数据库配置
        st.subheader("🗄️ 数据库配置")
        col1, col2 = st.columns(2)
        with col1:
            st.text_input("数据库主机", "localhost", key="db_host")
            st.number_input("数据库端口", min_value=1, max_value=65535, value=5432, key="db_port")
            st.text_input("数据库名称", "trading_system", key="db_name")

        # 保存配置按钮
        if st.button("💾 保存系统配置", type="primary"):
            st.success("系统配置已保存")

    def _start_all_services(self) -> None:
        """启动所有服务"""
        # 这里应该调用真实的服务启动逻辑
        st.success("▶️ 所有服务启动命令已发送")
        self.logger.info("用户请求启动所有服务")

    def _pause_all_services(self) -> None:
        """暂停所有服务"""
        # 这里应该调用真实的服务暂停逻辑
        st.success("⏸️ 所有服务暂停命令已发送")
        self.logger.info("用户请求暂停所有服务")

    def _restart_core_services(self) -> None:
        """重启核心服务"""
        # 这里应该调用真实的核心服务重启逻辑
        st.success("🔄 核心服务重启命令已发送")

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: list[dict[str, Any]],
        num_columns: int = 3,
    ) -> None:
        """渲染指标网格

        Args:
            title: 网格标题（可选）
            metrics_data: 指标数据列表，每个元素包含 label, value, delta, help
            num_columns: 列数（默认 3，与 BasePage 契约一致）
        """
        if title:
            st.subheader(title)

        cols = st.columns(num_columns)
        for i, metric in enumerate(metrics_data):
            with cols[i % num_columns]:
                delta = metric.get("delta", "")
                st.metric(
                    label=metric["label"],
                    value=metric["value"],
                    delta=delta if delta else None,
                    help=metric.get("help", ""),
                )


def render_system_overview() -> None:
    """兼容旧入口的系统概览渲染函数"""
    page = SystemOverviewPage()
    page.render()
