"""
文件路径：zui/pages/tools_catalog_page.py
文件名：tools_catalog_page.py
文件职责：
- 在 UI 中展示 `tools/readme-tools.md` 的正式工具目录；
- 帮助新人和 AI 直接查看项目工具入口，避免重复造脚本。
"""

from __future__ import annotations

import streamlit as st

from zui.base import ZBasePage
from zui.services.system_tools_data_service import (
    build_production_aligned_replay_view_model,
    get_tools_readme_snapshot,
)

_STATUS_LABELS: dict[str, str] = {
    "missing": "缺失",
    "ready": "就绪",
    "completed": "已完成",
    "success": "成功",
    "error": "错误",
    "failed": "失败",
    "unknown": "未知",
}

_REPLAY_MODE_LABELS: dict[str, str] = {
    "historical_artifacts_only": "历史原始工件直读",
    "rebuild_missing_artifacts": "只补缺失工件后重放",
    "rebuild_all_with_current_incumbents": "按当前正式主链整段重放",
}

_WINDOW_SAMPLING_LABELS: dict[str, str] = {
    "latest_only": "每段只取最新窗口",
    "weekly": "按周抽样窗口",
}
JsonDict = dict[str, object]


def _compact_value(value: object, *, default: str = "未知") -> str:
    text = str(value or "").strip()
    return text or default


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "未知"
    return _STATUS_LABELS.get(key, str(value))


def _humanize_replay_mode(value: object) -> str:
    key = str(value or "").strip()
    if not key:
        return "未知"
    return _REPLAY_MODE_LABELS.get(key, key)


def _humanize_window_sampling(value: object) -> str:
    key = str(value or "").strip()
    if not key:
        return "未知"
    return _WINDOW_SAMPLING_LABELS.get(key, key)


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if not isinstance(value, (float, str, bytes, bytearray)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


class ToolsCatalogPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="tools_catalog", title="🧰 工具总览")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def _render_latest_production_replay_summary(self) -> None:
        view = build_production_aligned_replay_view_model()
        last_payload = _dict_or_empty(view.get("last"))
        request = _dict_or_empty(last_payload.get("request"))
        artifacts = _dict_or_empty(last_payload.get("artifacts"))
        replay = _dict_or_empty(_dict_or_empty(last_payload.get("results")).get("offline_eval_replay"))
        status = str(last_payload.get("status") or view.get("status") or "missing")

        st.markdown("### 最近一次生产对齐回放")
        st.caption("这是研究/诊断回放快照，不是正式账户账本，也不会改正式账户余额或持仓。")
        if not last_payload:
            st.info("当前还没有生产对齐回放结果。需要时可直接去侧边栏 `生产对齐回放` 页面启动。")
            st.markdown("---")
            return

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(status))
        with c2:
            st.metric("窗口采样", _humanize_window_sampling(request.get("window_sampling")))
        with c3:
            st.metric("耗时（秒）", _compact_value(last_payload.get("duration_seconds")))
        with c4:
            st.metric("断点续跑命中", str(_int_or_zero(replay.get("resume_hits"))))

        replay_mode = _humanize_replay_mode(request.get("replay_mode"))
        start_date = _compact_value(request.get("start_date"))
        end_date = _compact_value(request.get("end_date"))
        st.caption(f"回放模式：`{replay_mode}`；时间范围：`{start_date}` → `{end_date}`")
        st.write("这块是快捷读板：不用进入回放页，也能先看最近一次生产对齐回放是不是成功、跑了多长、是不是命中过断点续跑。")
        st.caption("如果你要处理正式钱包，请去 `交易计划` 页；不要把这里当成正式账户重置或正式账本修复入口。")

        result_path = str(artifacts.get("history") or view.get("last_path") or "").strip()
        if result_path:
            with st.expander("查看最近结果文件路径", expanded=False):
                st.code(result_path)
        st.markdown("---")

    def render_content(self) -> None:
        st.info(
            "这里集中放系统工具入口和正式工具目录。"
            "人话：先看这里，再决定去后台服务、系统内省，还是直接查工具说明。"
        )
        quick1, quick2 = st.columns(2)
        with quick1:
            if st.button("打开系统内省", use_container_width=True, key="tools_jump_system_introspection"):
                st.session_state.current_page = "system_introspection"
                st.rerun()
        with quick2:
            if st.button("打开后台服务", use_container_width=True, key="tools_jump_background_service"):
                st.session_state.current_page = "background_service"
                st.rerun()
        st.write("工具页职责：集中查看系统工具入口和 `tools/readme-tools.md` 正式目录，避免工具入口分散。")
        self._render_latest_production_replay_summary()
        snapshot = get_tools_readme_snapshot()
        status = str(snapshot.get("status") or "")
        m1, m2, m3 = st.columns(3)
        with m1:
            st.metric("工具目录状态", _humanize_status(status))
        with m2:
            st.metric("来源文件", "tools/readme-tools.md" if snapshot.get("path") else "未知")
        with m3:
            st.metric("最近修改时间（UTC）", _compact_value(snapshot.get("last_modified_utc")))

        source_path = str(snapshot.get("path") or "").strip()
        if source_path:
            with st.expander("查看工具目录来源路径", expanded=False):
                st.code(source_path)

        if status == "missing":
            st.error("未找到 `tools/readme-tools.md`，当前无法展示工具总目录。")
            return
        if status == "error":
            st.error(f"读取失败：{str(snapshot.get('error') or 'unknown_error')}")
            return

        content = str(snapshot.get("content") or "").strip()
        if not content:
            st.info("工具总目录当前为空。")
            return

        st.markdown("---")
        st.markdown(content)


def render_tools_catalog_page() -> None:
    page = ToolsCatalogPage()
    page.render()


__all__ = ["ToolsCatalogPage", "render_tools_catalog_page"]
