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
        st.info(
            "先看正式冠军和最近训练里的滚动20日真钱能力，再看正式赚钱证据；"
            "RL归因、云端复盘只负责解释，不替代正式结论。"
        )
        view = build_rl_training_workspace_view_model()
        st.write(f"- **状态**：`{str(view.get('status') or '')}`")
        st.write(f"- **正式冠军注册表**：`{str(view.get('incumbent_registry_path') or '')}`")
        st.write(f"- **注册表更新时间**：`{str(view.get('incumbent_registry_updated_at') or '-')}`")
        st.caption(
            "读法：`滚动20日真钱能力（中位）` 更像普通一个月通常能赚多少；"
            "`滚动20日真钱能力（均值）` 更像长期平均赚钱能力；"
            "`实际持仓中位数/均值` 用来看训练行为和 trader 风格是否贴近；"
            "`训练晋级综合分` 是训练晋级时的内部综合分，只适合同一 trader 的候选模型横向比较，"
            "分数更高只代表这次候选更适合替换该 trader 自己的当前冠军，不代表跨 trader 更强。"
        )

        incumbent_rows = list(view.get("incumbent_rows") or [])
        st.markdown("### 当前正式冠军（生产主链正在使用）")
        if incumbent_rows:
            st.dataframe(pd.DataFrame(incumbent_rows), use_container_width=True, hide_index=True)
        else:
            st.warning("当前还没有可展示的 RL 正式冠军注册表。")

        st.markdown("### 最近训练记录（按 trader）")
        latest_training_rows = list(view.get("latest_training_rows") or [])
        if latest_training_rows:
            st.dataframe(pd.DataFrame(latest_training_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有训练历史可读。")

        st.markdown("### 训练结果窗口（主结果 / 最近20交易日正式离线收益）")
        st.write(
            "主结果先看滚动20日真钱能力；"
            "右侧的最近20交易日正式离线收益，是正式 offline_eval 在最近一个20交易日窗口上跑出来的单段结果；"
            "它更像最近这一段市场里的实战成绩，不等于长期平均水平。"
        )
        training_window_rows = list(view.get("training_window_rows") or [])
        if training_window_rows:
            st.dataframe(pd.DataFrame(training_window_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的训练结果窗口摘要。")

        st.markdown("### 手工正式训练 / 当前运行中训练")
        manual_training = view.get("manual_training") if isinstance(view.get("manual_training"), dict) else {}
        hb1, hb2, hb3, hb4 = st.columns(4)
        with hb1:
            st.metric("手工训练状态", str(manual_training.get("status") or "missing"))
        with hb2:
            st.metric("进度", str(manual_training.get("progress_pct") or "-"))
        with hb3:
            st.metric("ETA", str(manual_training.get("eta") or "-"))
        with hb4:
            st.metric("晋升交易员数", len(list(manual_training.get("promoted_traders") or [])))
        report_exists = bool(manual_training.get("report_exists"))
        st.write(
            f"- **训练批次报告路径**：`{str(manual_training.get('report_path') or '')}`"
            + ("（已存在）" if report_exists else "（当前未发现真实文件）")
        )
        st.write(f"- **开始时间**：`{str(manual_training.get('started_at') or '-')}`")
        st.write(f"- **结束时间**：`{str(manual_training.get('finished_at') or '-')}`")
        st.write(
            f"- **完成交易员**：`{','.join(str(item) for item in list(manual_training.get('completed_traders') or [])) or '-'}`"
        )
        st.write(
            f"- **过质量门**：`{','.join(str(item) for item in list(manual_training.get('quality_gate_passed_traders') or [])) or '-'}`"
        )
        st.write(
            f"- **最近晋升**：`{','.join(str(item) for item in list(manual_training.get('promoted_traders') or [])) or '-'}`"
        )
        st.write(f"- **换手成本比均值**：`{str(manual_training.get('turnover_cost_ratio_mean') or '-')}`")

        active_training_rows = list(view.get("active_training_rows") or [])
        if active_training_rows:
            st.markdown("#### 当前运行中训练")
            st.dataframe(pd.DataFrame(active_training_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有活跃中的 RL 训练任务。")

        st.markdown("### 正式赚钱证据（只读）")
        st.write("这块最贴近赚钱：看 RL 建议有没有在正式离线评估里体现成更值钱的结果。")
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
        st.write("这里只决定先查哪里，不替代正式赚钱结论。")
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

        st.markdown("### 正式训练批次云端复盘（training_post_eval）")
        st.write("这是云端补充解释，默认复盘 `runtime_data/tmp/rl_training_batch_last.json`；research-only 训练不会自动并入本结论。")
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
        if str(training_post_eval.get("training_source_boundary") or "").strip():
            st.write(f"- **复盘对象边界**：`{str(training_post_eval.get('training_source_boundary') or '-')}`")
        if str(training_post_eval.get("training_report_path") or "").strip():
            st.write(f"- **复盘对象文件**：`{str(training_post_eval.get('training_report_path') or '')}`")
        if list(training_post_eval.get("completed_traders") or []):
            st.write("- **复盘覆盖 trader**：" + "、".join(str(item) for item in list(training_post_eval.get("completed_traders") or [])))
        research_hint = (
            training_post_eval.get("latest_research_training_hint")
            if isinstance(training_post_eval.get("latest_research_training_hint"), dict)
            else {}
        )
        if bool(research_hint.get("is_newer_than_reviewed_training")):
            completed = "、".join(str(item) for item in list(research_hint.get("completed_traders") or []) if str(item).strip())
            st.warning(
                "发现更新的 research-only 训练结果未纳入本次正式训练复盘："
                f"traders={completed or '-'}；"
                f"generated_at={str(research_hint.get('generated_at') or '-') }；"
                f"path=`{str(research_hint.get('source_path') or '')}`。"
            )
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
