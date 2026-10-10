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
    load_ai_trading_retro_review,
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
        selected_id = st.session_state.get("manual_review_selected_item_id")
        selected = next((item for item in pending if item.item_id == selected_id), None)
        if selected is not None and selected.item_id.startswith("ai_trading_retro:"):
            self._render_ai_trading_retro_detail(selected)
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
                    if st.button("查看详情", key=f"mr_open_{it.item_id}", width="stretch"):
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

    def _render_ai_trading_retro_detail(self, item: ManualReviewItem) -> None:
        loaded = load_ai_trading_retro_review(item)
        if loaded is None:
            st.error("AI 候选详情不可用：报告缺失或冻结证据身份不匹配。")
            return
        review, evidence = loaded
        st.subheader("AI 交易候选详情")
        st.caption("只读复核；提案的建议状态不代表规则已生效。采纳或拒绝意见请反馈给 AI，另行审核发布。")
        st.write(str(review.get("summary") or ""))
        st.caption(format_ack_status_caption(acked=is_acknowledged(item_id=item.item_id), ack_at=None))
        for section, title in (("findings", "分析结论"), ("proposals", "修订提案")):
            rows = review.get(section)
            if not isinstance(rows, list):
                continue
            st.write(title)
            for row in rows:
                if not isinstance(row, dict):
                    continue
                heading = row.get("scope") if section == "findings" else row.get("proposal_id")
                with st.container(border=True):
                    st.write(str(heading or title))
                    for key, label in (
                        ("conclusion", "结论"), ("target", "修订对象"), ("proposal_status", "建议状态"),
                        ("traders", "适用席位"), ("market_regimes", "适用市场"),
                        ("observed_trigger", "触发依据"), ("allowed_action", "允许动作"),
                        ("prohibited_action", "禁止动作"), ("trade_off", "收益与代价"),
                        ("counterexamples", "反例"), ("caveats", "不确定性"),
                        ("invalidation", "失效条件"), ("rollback", "回滚方法"),
                        ("smallest_change", "最小修改"), ("acceptance_test", "验收方法"),
                    ):
                        value = row.get(key)
                        if isinstance(value, str) and value:
                            st.write(f"{label}：{value}")
                        elif isinstance(value, list) and value:
                            st.write(f"{label}：" + "；".join(str(part) for part in value))
                    refs = row.get("evidence_refs")
                    if not isinstance(refs, list):
                        continue
                    with st.expander("查看对应冻结证据"):
                        for ref in refs:
                            if not isinstance(ref, str) or not ref.startswith("/forward_evaluation"):
                                continue
                            value_at_ref: object = evidence
                            try:
                                for token in ref.split("/")[1:]:
                                    token = token.replace("~1", "/").replace("~0", "~")
                                    if isinstance(value_at_ref, dict):
                                        value_at_ref = value_at_ref[token]
                                    elif isinstance(value_at_ref, list):
                                        value_at_ref = value_at_ref[int(token)]
                                    else:
                                        raise KeyError(token)
                            except (KeyError, ValueError, IndexError):
                                st.warning(f"冻结证据中未找到引用：{ref}")
                                continue
                            st.caption(ref)
                            st.json(value_at_ref)
