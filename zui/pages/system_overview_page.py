from typing import TYPE_CHECKING, Any, TypedDict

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
        # 不提供任何演示/模拟系统状态数据：仅保留最小占位类型，避免 UI 启动失败。
        class ServiceOrchestrator:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def get_orchestration_status(self) -> dict[str, object]:
                return {}

        class BackgroundServiceManager:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def get_all_services_status(self) -> dict[str, object]:
                return {}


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
                # 未接入真实 service_factory 时不提供演示/模拟 orchestrator
                self.service_orchestrator = None
            else:
                self.service_orchestrator = ServiceOrchestrator(
                    service_factory=get_service_factory(),
                )

            try:
                self.service_manager = BackgroundServiceManager()
            except Exception:
                self.service_manager = None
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
        status_text = "未知"
        uptime = "N/A"
        active_connections = "N/A"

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
        """渲染资源监控标签页

        注意：已移除演示/模拟资源曲线与硬编码指标。
        """
        st.subheader("📈 资源监控")
        st.info("当前未接入真实资源监控采集链路（已移除演示/模拟数据）。")
        return
    def _render_scheduled_tasks(self) -> None:
        """渲染定时任务标签页

        注意：已移除演示/模拟调度器状态与伪保存按钮。
        """
        st.subheader("⏰ 定时任务")
        st.info("定时任务配置未接入真实调度器/配置SSOT（已移除演示/模拟数据）。")
        st.caption("如需管理定时任务，请通过后台服务管理页或真实调度器接口接入。")
        return
    def _render_service_management(self) -> None:
        """渲染服务管理标签页（真实状态优先）

        注意：已移除演示/模拟服务列表。
        """
        st.subheader("🔧 服务管理")

        sm = getattr(self, "service_manager", None)
        if sm is None or not hasattr(sm, "get_all_services_status"):
            st.info("后台服务管理器不可用，暂无可展示的服务状态。")
            return

        try:
            status_map = sm.get_all_services_status()
        except Exception as e:
            st.error(f"获取服务状态失败: {e!s}")
            return

        if not isinstance(status_map, dict) or not status_map:
            st.info("暂无服务状态数据。")
            return

        rows = []
        for service_id, info in status_map.items():
            if isinstance(info, dict):
                rows.append({
                    "service_id": service_id,
                    "display_name": info.get("display_name") or service_id,
                    "status": info.get("status") or "unknown",
                    "restart_count": info.get("restart_count"),
                    "error_message": info.get("error_message"),
                })
        if not rows:
            st.info("暂无可展示的服务条目。")
            return

        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True)
        return



    def _render_system_config(self) -> None:
        """渲染系统配置标签页（只读，不提供伪配置/伪保存）。"""
        st.subheader("⚙️ 系统配置（只读）")
        st.info("该页面不提供伪配置项/伪保存按钮。关键配置以 SSOT 模块与运行环境为准。")
        st.markdown(
            """
- Mongo：`zinfra.config.mongo_settings`
- Redis：`zinfra.config.redis_settings`
- 路径（data_dir 等）：`zinfra.config.path_settings`
- 组合根（DI 装配）：`bootstrap_app_services.py`
"""
        )
        st.caption("如需修改环境变量，请编辑 `.env` 或部署环境的环境变量；本页不在 UI 层直接写配置。")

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
                if not isinstance(metric, dict):
                    self.logger.warning("metrics_data entry is not a dict: %r", metric)
                    st.error("指标数据格式错误：期望 dict。")
                    continue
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
