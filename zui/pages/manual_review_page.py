"""
文件路径: zui/pages/manual_review_page.py
文件名: manual_review_page.py
主要功能/职责: 人工审核中心(提示聚合页): 只提示"是否有需要人工审核的新事件/新报告", 并链接到详情页.
"""

from __future__ import annotations

import streamlit as st

from zui.base import ZBasePage
from zui.services.manual_review_data_service import (
    ManualReviewItem,
    format_ack_status_caption,
    get_ack_info,
    is_acknowledged,
    list_optional_review_snapshots,
    list_pending_manual_reviews,
)


class ManualReviewPage(ZBasePage):
    """人工审核中心(提示聚合页)。"""

    def __init__(self) -> None:
        super().__init__(page_name="manual_review", title="✅ 人工审核中心")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.info(
            "本页只做提示与跳转，不在这里自动切换版本或自动执行拦截；"
            "所有行为影响都应先有离线对照证据，再走发布级版本演进。"
        )

        show_ack = st.checkbox("显示已确认项（仅表示已阅 / 已知悉）", value=False)

        pending = list_pending_manual_reviews()
        visible: list[tuple[ManualReviewItem, bool]] = []
        for it in pending:
            acked = is_acknowledged(item_id=it.item_id)
            if acked and not show_ack:
                continue
            visible.append((it, acked))

        st.subheader("待人工审核（需要人介入）")
        if not visible:
            st.success("当前没有待人工审核的新事件/新报告。")
        else:
            for it, acked in visible:
                header = f"{it.title}｜状态：{it.status}"
                if acked:
                    ack_info = get_ack_info(item_id=it.item_id) or {}
                    ack_at = str(ack_info.get("ack_at") or "").strip()
                    header += "｜" + format_ack_status_caption(acked=True, ack_at=ack_at)

                if it.severity == "error":
                    st.error(header)
                elif it.severity == "warning":
                    st.warning(header)
                else:
                    st.info(header)

                cols = st.columns([3, 2, 2])
                with cols[0]:
                    st.write(it.summary)
                    if it.action_hint:
                        st.write(f"建议：{it.action_hint}")
                    if it.updated_at_utc:
                        st.caption(f"更新时间（UTC）：{it.updated_at_utc}")
                    if it.detail_hint:
                        st.caption(f"来源文件：{it.detail_hint}")
                with cols[1]:
                    if st.button("查看详情", key=f"mr_open_{it.item_id}", use_container_width=True):
                        st.session_state["manual_review_selected_item_id"] = it.item_id
                        st.session_state["manual_review_selected_page_key"] = it.page_key
                        st.session_state.current_page = it.page_key
                        st.rerun()
                with cols[2]:
                    st.write("请在详情页完成确认或记录；确认仅表示人已查看或知悉，不代表系统自动切换。")

                st.divider()

        st.subheader("自动治理快照（建议复核，可选）")
        st.write("这些条目通常不需要人工批准，但建议定期复核其结论与原因。")
        opt = list_optional_review_snapshots()
        if not opt:
            st.info("暂无可复核快照（或尚未生成）。")
        else:
            for it in opt:
                st.info(f"{it.title}")
                st.write(it.summary)
                if it.updated_at_utc:
                    st.caption(f"更新时间（UTC）：{it.updated_at_utc}")
                if it.detail_hint:
                    st.caption(f"快照文件：{it.detail_hint}")
                btn_label = "打开（系统内省）" if it.page_key == "system_introspection" else "查看详情"
                if st.button(btn_label, key=f"mr_jump_{it.item_id}"):
                    st.session_state.current_page = it.page_key
                    st.rerun()
                st.divider()
