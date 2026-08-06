"""\
文件路径：zui/pages/background_service_page.py
文件名：background_service_page.py
主要功能/职责：后台服务管理页（只展示可追溯的真实状态；不可用时空态/只读；禁止演示/模拟/硬编码数据）。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import BasePage
from zui.services.system_tools_data_service import (
    get_background_services_status,
    get_system_resource_snapshot,
)

logger = get_logger(__name__)

_STATUS_LABELS: dict[str, str] = {
    "running": "运行中",
    "reload_required": "需要受控重启",
    "ready": "就绪",
    "ok": "正常",
    "healthy": "健康",
    "stopped": "已停止",
    "error": "错误",
    "failed": "失败",
    "missing": "缺失",
    "unknown": "未知",
}

_SERVICE_COLUMN_LABELS: dict[str, str] = {
    "service_id": "服务标识",
    "display_name": "服务名称",
    "status": "状态",
    "service_type": "服务类型",
    "restart_count": "重启次数",
    "last_start_time": "最近启动时间",
    "last_stop_time": "最近停止时间",
    "auto_start": "是否自动启动",
    "restart_policy": "重启策略",
    "error_message": "错误信息",
}
JsonDict = dict[str, object]


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    return _STATUS_LABELS.get(key, str(value))


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def resolve_background_service_manager():
    """UI 侧仅做“可用性探测/只读展示”的入口。

    测试会 monkeypatch 该函数来模拟 manager 不可用场景。
    """
    from zui.services.background_service_operations import get_service_manager as _get

    return _get()


class BackgroundServicePage(BasePage):
    """后台服务管理页面（真实状态优先）。"""

    def __init__(self, metadata: JsonDict | None = None) -> None:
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
        # 避免对容器和调度进程产生“可控幻觉”。
        tab_status, tab_system, tab_logs = st.tabs(["🔍 状态", "💾 磁盘占用（/app）", "📄 日志"])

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
            st.info("暂无后台服务状态数据（可能还没读取到正式后台服务配置，或服务状态读取器当前不可用）。")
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
        display_df = df[cols].copy()
        if "status" in display_df.columns:
            display_df["status"] = display_df["status"].map(_humanize_status)
        if "auto_start" in display_df.columns:
            display_df["auto_start"] = display_df["auto_start"].map(_yes_no_text)
        st.dataframe(display_df.rename(columns=_SERVICE_COLUMN_LABELS), use_container_width=True)

        if st.button("🔄 刷新状态", help="重新读取最新后台服务状态。"):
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
            disk_value = "暂时不可用"

        st.metric("磁盘占用（/app）", str(disk_value))

        st.info("说明：这里只展示可从系统实时采集到的指标；不展示任何随机/模拟曲线。")

    def _render_ops_tab(self) -> None:
        """运维操作（只读）。

        语义：不提供“启动/停止/重启”按钮，避免产生可控幻觉；仅做依赖可用性提示。
        """
        st.subheader("🛠️ 运维操作（只读）")
        try:
            _ = resolve_background_service_manager()
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError) as e:
            st.error(f"后台服务管理器当前不可用：{e!s}")
            st.caption("提示：请先确认调度进程和容器服务已启动，再检查依赖注入和注册流程。")
            return

        st.info("说明：本页不提供启停按钮；如需真正启动、停止或重启，请到调度进程或容器侧处理。")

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

        if st.button("🔄 刷新日志", help="重新读取当前日志文件尾部内容。"):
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
