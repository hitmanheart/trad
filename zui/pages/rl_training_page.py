"""
文件路径：zui/pages/rl_training_page.py
文件名：rl_training_page.py
文件职责：
- 在 UI 中集中展示 RL 训练主线的正式事实；
- 帮助人类和 AI 用一页看清“当前正式冠军、最近训练、正式赚钱证据、RL归因、训练后云端复盘”。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.rl_training_data_service import build_rl_training_workspace_view_model


class RlTrainingPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="rl_training_workspace", title="🧠 RL训练总览")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "系统概览看全局，这页专门看 RL。人话：先确认当前正式冠军和最近训练，再看正式赚钱证据、RL归因、训练后云端复盘。"
        )
        view = build_rl_training_workspace_view_model()
        st.write(f"- **状态**：`{str(view.get('status') or '')}`")
        st.write(f"- **正式冠军注册表**：`{str(view.get('incumbent_registry_path') or '')}`")
        st.write(f"- **注册表更新时间**：`{str(view.get('incumbent_registry_updated_at') or '-')}`")

        incumbent_rows = list(view.get("incumbent_rows") or [])
        st.markdown("### 当前正式冠军（生产主链正在使用）")
        st.caption("这块回答：当前 4 个 trader 的正式 RL 冠军是谁，生产现在到底在吃哪版模型。")
        if incumbent_rows:
            st.dataframe(pd.DataFrame(incumbent_rows), use_container_width=True, hide_index=True)
        else:
            st.warning("当前还没有可展示的 RL 正式冠军注册表。")

        st.markdown("### 最近训练记录（按 trader）")
        st.caption("这块回答：最近一次正式 RL 训练有没有成功、用的是哪版 observation。")
        latest_training_rows = list(view.get("latest_training_rows") or [])
        if latest_training_rows:
            st.dataframe(pd.DataFrame(latest_training_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有训练历史可读。")

        st.markdown("### 三窗口结果（730天 / 120天 / 20交易日）")
        st.caption("这块最适合直接看训练结果。人话：730天看长期赚钱能力，120天看近期适应性，20交易日看近月表现。")
        training_window_rows = list(view.get("training_window_rows") or [])
        if training_window_rows:
            st.dataframe(pd.DataFrame(training_window_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的三窗口训练结果。")

        st.markdown("### 高预算长训 / 当前运行中训练")
        st.caption("这块回答：最近一次高预算训练结果如何，当前有没有还在跑的 RL 任务。")
        high_budget = view.get("high_budget") if isinstance(view.get("high_budget"), dict) else {}
        hb1, hb2, hb3, hb4 = st.columns(4)
        with hb1:
            st.metric("高预算状态", str(high_budget.get("status") or "missing"))
        with hb2:
            st.metric("进度", str(high_budget.get("progress_pct") or "-"))
        with hb3:
            st.metric("ETA", str(high_budget.get("eta") or "-"))
        with hb4:
            st.metric("晋升交易员数", len(list(high_budget.get("promoted_traders") or [])))
        st.write(f"- **报告路径**：`{str(high_budget.get('report_path') or '')}`")
        st.write(f"- **开始时间**：`{str(high_budget.get('started_at') or '-')}`")
        st.write(f"- **结束时间**：`{str(high_budget.get('finished_at') or '-')}`")
        st.write(
            f"- **完成交易员**：`{','.join(str(item) for item in list(high_budget.get('completed_traders') or [])) or '-'}`"
        )
        st.write(
            f"- **过质量门**：`{','.join(str(item) for item in list(high_budget.get('quality_gate_passed_traders') or [])) or '-'}`"
        )
        st.write(
            f"- **最近晋升**：`{','.join(str(item) for item in list(high_budget.get('promoted_traders') or [])) or '-'}`"
        )
        st.write(f"- **换手成本比均值**：`{str(high_budget.get('turnover_cost_ratio_mean') or '-')}`")

        active_training_rows = list(view.get("active_training_rows") or [])
        if active_training_rows:
            st.markdown("#### 当前运行中训练")
            st.dataframe(pd.DataFrame(active_training_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有活跃中的 RL 训练任务。")

        st.markdown("### 正式赚钱证据（只读）")
        st.caption("这块最贴近赚钱。人话：先看这里，判断当前 RL 建议到底有没有在正式离线评估里体现成更值钱的结果。")
        st.write(f"- **offline_eval 文件**：`{str(view.get('offline_eval_path') or '')}`")
        offline_eval_rows = list(view.get("offline_eval_rows") or [])
        if offline_eval_rows:
            st.dataframe(pd.DataFrame(offline_eval_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的 offline_eval trader 摘要。")
        promotion_summary = view.get("promotion_summary") if isinstance(view.get("promotion_summary"), dict) else {}
        st.write(f"- **promotion_evidence 文件**：`{str(promotion_summary.get('path') or '')}`")
        st.write(f"- **当前建议**：`{str(promotion_summary.get('decision') or '-')}`")
        st.write(f"- **当前状态**：`{str(promotion_summary.get('status') or '-')}`")
        st.write(f"- **原因**：`{str(promotion_summary.get('reason') or '-')}`")
        blockers = list(promotion_summary.get("blockers") or [])
        if blockers:
            st.warning("当前阻塞项： " + "、".join(str(item) for item in blockers if str(item).strip()))

        st.markdown("### RL归因（本地只读，不是云端意见）")
        st.caption("这块回答：当前更像哪里在拖后腿。人话：它只决定先查哪里，不替代正式赚钱结论。")
        rl_attr = view.get("rl_attribution") if isinstance(view.get("rl_attribution"), dict) else {}
        st.write(f"- **归因文件**：`{str(rl_attr.get('path') or '')}`")
        st.write(f"- **状态**：`{str(rl_attr.get('status') or '-')}`")
        if str(rl_attr.get("headline") or "").strip():
            st.write(f"- **当前判断**：{str(rl_attr.get('headline') or '')}")
        if str(rl_attr.get("claim_boundary") or "").strip():
            st.write(f"- **结论边界**：{str(rl_attr.get('claim_boundary') or '')}")
        if str(rl_attr.get("next_focus") or "").strip():
            st.write(f"- **下一步**：{str(rl_attr.get('next_focus') or '')}")
        root_cause_rows = list(rl_attr.get("root_cause_rows") or [])
        trader_hint_rows = list(rl_attr.get("trader_hint_rows") or [])
        if root_cause_rows:
            st.markdown("#### 根因优先级")
            st.dataframe(pd.DataFrame(root_cause_rows), use_container_width=True, hide_index=True)
        if trader_hint_rows:
            st.markdown("#### 按 trader 提示")
            st.dataframe(pd.DataFrame(trader_hint_rows), use_container_width=True, hide_index=True)

        st.markdown("### 训练后云端复盘（training_post_eval）")
        st.caption("这块是云端补充解释。人话：它帮你补一句‘为什么这轮训练看起来强/弱’，但不替代本地正式证据。")
        training_post_eval = (
            view.get("training_post_eval_cloud_review")
            if isinstance(view.get("training_post_eval_cloud_review"), dict)
            else {}
        )
        st.write(f"- **结果文件**：`{str(training_post_eval.get('path') or '')}`")
        st.write(f"- **状态**：`{str(training_post_eval.get('status') or '-')}`")
        st.write(f"- **归因日期**：`{str(training_post_eval.get('as_of_date') or '-')}`")
        st.write(f"- **窗口终点**：`{str(training_post_eval.get('window_end') or '-')}`")
        st.write(f"- **生成时间**：`{str(training_post_eval.get('generated_at') or '-')}`")
        if str(training_post_eval.get("primary_cause") or "").strip():
            st.write(f"- **主因**：{str(training_post_eval.get('primary_cause') or '')}")
        recommendations = list(training_post_eval.get("recommendations") or [])
        if recommendations:
            st.markdown("#### 云端建议（最多展示 3 条）")
            for item in recommendations:
                st.write(f"- {str(item)}")
        elif str(training_post_eval.get("status") or "") == "missing":
            st.info("当前还没有训练后云端复盘结果。需要时可去 `云端归因设置` 页触发或查看场景工作台。")


def render_rl_training_page() -> None:
    page = RlTrainingPage()
    page.render()


__all__ = ["RlTrainingPage", "render_rl_training_page"]
