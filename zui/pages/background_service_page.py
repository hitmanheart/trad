"""\
文件路径：zui/pages/background_service_page.py
文件名：background_service_page.py
主要功能/职责：后台服务管理页（只展示可追溯的真实状态；不可用时空态/只读；禁止演示/模拟/硬编码数据）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import BasePage
from zui.services.system_tools_data_service import (
    get_background_services_status,
    get_system_resource_snapshot,
)

logger = get_logger(__name__)


class BackgroundServicePage(BasePage):
    """后台服务管理页面（真实状态优先）。"""

    def __init__(self, metadata: dict[str, Any] | None = None) -> None:
        super().__init__(page_name="background_service", title="⚙️ 后台服务")
        self.metadata = metadata or {}

    # UnifiedBaseManager 抽象方法实现
    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.title(self.title)
        st.markdown("---")

        # 约束：本页只展示真实状态（SSOT/探活）；不提供“启动/停止/重启”等操作按钮，
        # 避免对 docker 容器/调度器产生“可控幻觉”。
        tab_status, tab_system, tab_logs = st.tabs(
            ["🔍 状态", "🖥️ 系统资源", "📄 日志"],
        )

        with tab_status:
            self._render_status_tab()

        with tab_system:
            self._render_system_tab()

        with tab_logs:
            self._render_logs_tab()

    def _render_status_tab(self) -> None:
        st.subheader("🔍 服务状态")

        rows = get_background_services_status()
        if not rows:
            st.info("暂无后台服务状态数据（可能未注册 default_services，或服务管理器不可用）。")
            return

        df = pd.DataFrame(rows)
        preferred_cols = [
            "service_id",
            "display_name",
            "status",
            "service_type",
            "restart_count",
            "last_start_time",
            "last_stop_time",
            "auto_start",
            "restart_policy",
            "error_message",
        ]
        cols = [c for c in preferred_cols if c in df.columns]
        st.dataframe(df[cols], use_container_width=True)

        if st.button("🔄 刷新状态"):
            st.rerun()

    def _render_system_tab(self) -> None:
        st.subheader("🖥️ 系统资源（实时快照）")

        snap = get_system_resource_snapshot(disk_path="/app")
        st.caption(f"采集时间（UTC）：{snap.collected_at.replace(microsecond=0).isoformat()}")

        metrics = []
        metrics.append({"label": "CPU(%)", "value": snap.cpu_percent if snap.cpu_percent is not None else "N/A"})
        metrics.append({"label": "内存(%)", "value": snap.memory_percent if snap.memory_percent is not None else "N/A"})
        metrics.append({"label": "LoadAvg(1/5/15)", "value": "N/A" if snap.loadavg_1 is None else f"{snap.loadavg_1:.2f}/{snap.loadavg_5:.2f}/{snap.loadavg_15:.2f}"})
        if snap.disk_total_bytes is not None and snap.disk_used_bytes is not None:
            used_gb = snap.disk_used_bytes / (1024**3)
            total_gb = snap.disk_total_bytes / (1024**3)
            metrics.append({"label": "磁盘(/app)", "value": f"{used_gb:.2f}GB / {total_gb:.2f}GB"})
        else:
            metrics.append({"label": "磁盘(/app)", "value": "N/A"})

        cols = st.columns(4)
        for i, m in enumerate(metrics):
            with cols[i % 4]:
                st.metric(m["label"], str(m["value"]))

        st.info("说明：这里只展示可从系统实时采集到的指标；不展示任何随机/模拟曲线。")

    def _render_logs_tab(self) -> None:
        st.subheader("📄 日志（只读）")

        logs_dir = Path("/app/logs")
        if not logs_dir.exists() or not logs_dir.is_dir():
            st.info("日志目录不存在：/app/logs")
            return

        log_files = sorted([p for p in logs_dir.glob("**/*") if p.is_file()])
        if not log_files:
            st.info("暂无日志文件。")
            return

        def _rel(p: Path) -> str:
            return str(p.relative_to(logs_dir))

        selected = st.selectbox("选择日志文件", [_rel(p) for p in log_files])
        path = logs_dir / selected

        max_lines = st.slider(
            "显示尾部行数",
            min_value=50,
            max_value=500,
            value=200,
            step=50,
        )
        text = _tail_text(path, max_lines=max_lines)
        st.code(text, language="text")

        if st.button("🔄 刷新日志"):
            st.rerun()



def _tail_text(path: Path, *, max_lines: int) -> str:
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return f"读取失败：{e!s}"

    lines = content.splitlines()
    tail = lines[-max_lines:] if len(lines) > max_lines else lines
    return "\n".join(tail) + ("\n" if tail else "")


def render_background_service() -> None:
    page = BackgroundServicePage()
    page.render()


__all__ = ["BackgroundServicePage", "render_background_service"]
