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

import streamlit as st

from zui.base import ZBasePage
from zui.services.manual_review_data_service import (
    MARKET_ENV_ROLLBACK_APPROVAL_LAST,
    acknowledge,
)

_STATUS_LABELS: dict[str, str] = {
    "pending": "待处理",
    "approved": "已批准",
    "rejected": "已拒绝",
    "missing": "缺失",
    "unknown": "未知",
}

JsonDict = dict[str, object]


def _as_json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return _as_json_dict(obj) if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "暂缺"
    return _STATUS_LABELS.get(key, str(value))


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


class MarketEnvReviewPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="market_env_review", title="MarketEnv 市场环境回滚审批详情")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "这页只读展示 MarketEnv 自动回滚的人工审批事实。"
            "人话：这里用来看清楚发生了什么，以及是否已经人工知悉；不在这里执行正式生产切换。"
        )

        if st.button("返回人工审核中心", use_container_width=True):
            st.session_state.current_page = "manual_review"
            st.rerun()

        payload = _read_json(MARKET_ENV_ROLLBACK_APPROVAL_LAST)
        if payload is None:
            st.info("暂无 MarketEnv 人工审批请求（或尚未落盘）。")
            st.caption("期望文件：" + MARKET_ENV_ROLLBACK_APPROVAL_LAST.as_posix())
            return

        approval_status = str(payload.get("approval_status") or "").strip()
        st.subheader("摘要")
        cols = st.columns(3)
        cols[0].metric("事件编号", _text_or_dash(payload.get("event_id")))
        cols[1].metric("审批状态", _humanize_status(approval_status))
        cols[2].metric("请求时间（UTC）", _text_or_dash(payload.get("requested_at")))

        st.subheader("事件正文（只读原文）")
        st.json(payload)

        event_id = str(payload.get("event_id") or "last").strip() or "last"
        item_id = f"market_env_rollback_approval:{event_id}"

        st.subheader("人工确认（ack，已知悉）")
        note = st.text_input("备注（可选）", value="", key="market_env_ack_note")
        if st.button("标记为已知悉", type="primary", use_container_width=True):
            ok = acknowledge(item_id=item_id, note=note)
            if ok:
                st.success("已记录确认。")
            else:
                st.error("写入确认失败（请检查 runtime_data 是否可写）。")
