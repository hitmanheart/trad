"""
This module provides the MarketEnv rollback manual-approval review page.
It renders SSOT artifacts under runtime_data and records a separate ack marker.
No automatic approval / no production switching is executed here.

CN Header:
文件路径: zui/pages/market_env_review_page.py
文件名: market_env_review_page.py
主要功能/职责: MarketEnv 自动回滚事件的人工审批详情页(从人工审核中心跳转)。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from zui.base import ZBasePage
from zui.services.manual_review_data_service import (
    MARKET_ENV_ROLLBACK_APPROVAL_LAST,
    acknowledge,
)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


class MarketEnvReviewPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="market_env_review", title="MarketEnv 回滚审批详情")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "说明: 本页展示 MarketEnv 自动回滚的人工审批请求事实; "
            "不在此处执行'批准/拒绝'的生产切换(该能力需另行设计并纳入治理流程)。"
        )

        if st.button("返回人工审核中心", use_container_width=True):
            st.session_state.current_page = "manual_review"
            st.rerun()

        payload = _read_json(MARKET_ENV_ROLLBACK_APPROVAL_LAST)
        if payload is None:
            st.info("暂无 MarketEnv 人工审批请求(或尚未落盘)。")
            st.caption("期望路径: " + MARKET_ENV_ROLLBACK_APPROVAL_LAST.as_posix())
            return

        approval_status = str(payload.get("approval_status") or "").strip()
        st.subheader("摘要")
        cols = st.columns(3)
        cols[0].metric("event_id", str(payload.get("event_id") or ""))
        cols[1].metric("approval_status", approval_status or "N/A")
        cols[2].metric("requested_at(UTC)", str(payload.get("requested_at") or ""))

        st.subheader("事件正文(只读)")
        st.json(payload)

        event_id = str(payload.get("event_id") or "last").strip() or "last"
        item_id = f"market_env_rollback_approval:{event_id}"

        st.subheader("人工确认(ack)")
        note = st.text_input("备注(可选)", value="", key="market_env_ack_note")
        if st.button("标记为已知悉", type="primary", use_container_width=True):
            ok = acknowledge(item_id=item_id, note=note)
            if ok:
                st.success("已记录确认。")
            else:
                st.error("写入确认失败(请检查 runtime_data 是否可写)。")
