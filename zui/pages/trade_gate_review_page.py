"""
This module provides the TradeGate review detail page for Streamlit Web UI.
It is intentionally read-mostly: it renders SSOT artifacts from runtime_data and
records a separate "ack" marker so operators can avoid forgetting manual review.
No production behavior changes are triggered from this page.

CN Header:
文件路径: zui/pages/trade_gate_review_page.py
文件名: trade_gate_review_page.py
主要功能/职责: TradeGate 离线对照报告审核详情页(从人工审核中心跳转)。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from zservices.trading.trade_gate_offline_compare_service import (
    generate_trade_gate_offline_compare_report,
)
from zui.base import ZBasePage
from zui.services.manual_review_data_service import TRADE_GATE_OFFLINE_COMPARE_LAST, acknowledge


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


class TradeGateReviewPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="trade_gate_review", title="TradeGate 审核详情")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "说明: 本页展示 TradeGate 离线对照报告的落盘事实, 以及审核确认(ack); "
            "不在此处自动切换 gate_version_id/不自动启用 enforce。"
        )

        st.subheader("操作")
        col_a, col_b, col_c = st.columns([2, 2, 3])
        with col_a:
            window_mode = st.selectbox(
                "证据窗口模式",
                options=["上一个自然月(完整月)", "最近N个交易日(滚动)"],
                index=0,
            )
        with col_b:
            window_days = st.number_input("N(仅滚动模式生效)", min_value=1, max_value=365, value=45, step=1)
        with col_c:
            if st.button("生成/刷新离线对照报告", type="secondary", use_container_width=True):
                try:
                    mode = "calendar_month_last_full" if window_mode.startswith("上一个自然月") else "trading_days"
                    generate_trade_gate_offline_compare_report(
                        window_days=int(window_days),
                        window_mode=mode,
                        write=True,
                    )
                    st.success("已生成离线对照报告(写入 runtime_data)。")
                    st.rerun()
                except Exception as exc:
                    st.error(f"生成失败: {exc}")

        if st.button("返回人工审核中心", use_container_width=True):
            st.session_state.current_page = "manual_review"
            st.rerun()

        payload = _read_json(TRADE_GATE_OFFLINE_COMPARE_LAST)
        if payload is None:
            st.info("尚未生成 TradeGate 离线对照报告。")
            expected_path = str(TRADE_GATE_OFFLINE_COMPARE_LAST).replace("\\", "/")
            st.caption(
                f"期望路径: {expected_path}"
            )
            return

        run_id = (
            str(payload.get('run_id') or '').strip()
            or str(payload.get('generated_at') or '').strip()
            or "last"
        )
        item_id = f"trade_gate_offline_compare:{run_id}"

        st.subheader("摘要")
        cols = st.columns(3)
        cols[0].metric("gate_version_id", str(payload.get("gate_version_id") or ""))
        cols[1].metric(
            "窗口",
            f"{payload.get('window_start','')} -> {payload.get('window_end','')}",
        )
        cols[2].metric("生成时间(UTC)", str(payload.get("generated_at") or ""))

        summary = str(payload.get("summary") or "").strip()
        if summary:
            st.write(summary)

        st.subheader("报告正文(只读)")
        st.json(payload)

        st.subheader("人工确认(ack)")
        note = st.text_input("备注(可选)", value="")
        if st.button("标记为已审核", type="primary", use_container_width=True):
            ok = acknowledge(item_id=item_id, note=note)
            if ok:
                st.success("已记录审核确认。")
            else:
                st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")
