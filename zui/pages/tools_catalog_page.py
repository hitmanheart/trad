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
        last_payload = view.get("last") if isinstance(view.get("last"), dict) else {}
        request = last_payload.get("request") if isinstance(last_payload.get("request"), dict) else {}
        artifacts = last_payload.get("artifacts") if isinstance(last_payload.get("artifacts"), dict) else {}
        replay = (
            ((last_payload.get("results") or {}).get("offline_eval_replay") or {})
            if isinstance(last_payload.get("results"), dict)
            else {}
        )
        status = str(last_payload.get("status") or view.get("status") or "missing")

        st.markdown("### 最近一次生产对齐回放")
        st.write(f"- **状态**：`{status}`")
        st.write(f"- **模式**：`{str(request.get('replay_mode') or '未知')}`")
        st.write(f"- **窗口采样**：`{str(request.get('window_sampling') or '未知')}`")
        st.write(
            f"- **时间范围**：`{str(request.get('start_date') or '未知')}`"
            f" → `{str(request.get('end_date') or '未知')}`"
        )
        st.write(f"- **耗时秒数**：`{str(last_payload.get('duration_seconds') or '未知')}`")
        st.write(f"- **Resume命中**：`{int(replay.get('resume_hits') or 0)}`")
        st.write(f"- **最近结果文件**：`{str(artifacts.get('history') or view.get('last_path') or '')}`")
        if not last_payload:
            st.info("当前还没有生产对齐回放结果。需要时可直接去侧边栏 `生产对齐回放` 页面启动。")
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
        st.write(f"- **状态**：`{status}`")
        st.write(f"- **来源文件**：`{str(snapshot.get('path') or '')}`")
        st.write(f"- **最近修改时间**：`{str(snapshot.get('last_modified_utc') or '未知')}`")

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
