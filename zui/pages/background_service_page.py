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


def get_service_manager():
    """UI 侧仅做“可用性探测/只读展示”的入口。

    测试会 monkeypatch 该函数来模拟 manager 不可用场景。
    """
    from zservices.services.background_service_manager import get_service_manager as _get

    return _get()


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
        tab_status, tab_system, tab_logs = st.tabs(["🔍 状态", "💾 磁盘(/app)", "📄 日志"])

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
            st.info("暂无后台服务状态数据（可能尚未读取到正式 background_services 配置，或服务管理器不可用）。")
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
        st.subheader("💾 磁盘(/app)（实时快照）")

        snap = get_system_resource_snapshot(disk_path="/app")
        st.caption(f"采集时间（UTC）：{snap.collected_at.replace(microsecond=0).isoformat()}")

        if snap.disk_total_bytes is not None and snap.disk_used_bytes is not None:
            used_gb = snap.disk_used_bytes / (1024**3)
            total_gb = snap.disk_total_bytes / (1024**3)
            disk_value = f"{used_gb:.2f}GB / {total_gb:.2f}GB"
        else:
            disk_value = "N/A"

        st.metric("磁盘(/app)", str(disk_value))

        st.info("说明：这里只展示可从系统实时采集到的指标；不展示任何随机/模拟曲线。")

    def _render_ops_tab(self) -> None:
        """运维操作（只读）。

        语义：不提供“启动/停止/重启”按钮，避免产生可控幻觉；仅做依赖可用性提示。
        """
        st.subheader("🛠️ 运维操作（只读）")
        try:
            _ = get_service_manager()
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError) as e:
            st.error(f"服务管理器不可用: {e!s}")
            st.caption("提示：请先确认 scheduler / docker 服务已启动，或检查 DI/注册流程。")
            return

        st.info("说明：本页不提供启停按钮，请使用 scheduler 或 docker compose 管理进程。")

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
    except OSError as e:
        return f"读取失败：{e!s}"

    lines = content.splitlines()
    tail = lines[-max_lines:] if len(lines) > max_lines else lines
    return "\n".join(tail) + ("\n" if tail else "")


def render_background_service() -> None:
    page = BackgroundServicePage()
    page.render()


__all__ = ["BackgroundServicePage", "render_background_service"]
