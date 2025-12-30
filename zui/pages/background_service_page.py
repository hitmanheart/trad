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
from zservices.services.background_service_manager import get_service_manager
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

        tab_status, tab_ops, tab_system, tab_logs = st.tabs(
            ["🔍 状态", "🧰 操作", "🖥️ 系统资源", "📄 日志"],
        )

        with tab_status:
            self._render_status_tab()

        with tab_ops:
            self._render_ops_tab()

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

    def _render_ops_tab(self) -> None:
        st.subheader("🧰 服务操作")

        try:
            sm = get_service_manager()
        except Exception as e:
            st.error(f"后台服务管理器不可用：{e!s}")
            st.caption("该页不会提供任何演示/模拟操作结果。")
            return

        rows = get_background_services_status()
        service_ids = [r.get("service_id", "") for r in rows if r.get("service_id")]
        service_ids = sorted(set(service_ids))

        if not service_ids:
            st.info("当前没有可操作的已注册服务。")
            return

        selected = st.selectbox("选择服务（service_id）", service_ids)

        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("▶️ 启动"):
                ok = bool(sm.start_service(selected))
                (st.success if ok else st.error)("启动成功" if ok else "启动失败")
        with col2:
            if st.button("⏹️ 停止"):
                ok = bool(sm.stop_service(selected))
                (st.success if ok else st.error)("停止成功" if ok else "停止失败")
        with col3:
            if st.button("🔄 重启"):
                ok = bool(sm.restart_service(selected))
                (st.success if ok else st.error)("重启成功" if ok else "重启失败")

        st.divider()
        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("🚀 启动所有 auto_start 服务"):
                results = sm.start_all_auto_services()
                ok_count = sum(1 for v in results.values() if v)
                st.success(f"已尝试启动 auto_start 服务：成功 {ok_count}/{len(results)}")
        with col_b:
            if st.button("🛑 停止所有服务"):
                results = sm.stop_all_services()
                ok_count = sum(1 for v in results.values() if v)
                st.success(f"已尝试停止全部服务：成功 {ok_count}/{len(results)}")

        st.caption("说明：按钮只调用真实服务管理器接口；不会产生伪成功提示。")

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
