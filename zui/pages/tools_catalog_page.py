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
from zui.services.system_tools_data_service import get_tools_readme_snapshot


class ToolsCatalogPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="tools_catalog", title="🧰 工具总览")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "这里展示项目工具总目录的正式说明。人话：先看这里，再决定用哪条命令，避免同一问题写出第二套脚本。"
        )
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
