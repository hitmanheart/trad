"""
文件路径：zui/pages/rl_training_page.py
文件名：rl_training_page.py
文件职责：
- 在 UI 中集中展示 RL 训练主线的正式事实；
- 帮助人类和 AI 用一页看清“当前正式冠军、最近训练、正式赚钱证据和 RL归因”。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.rl_training_data_service import build_rl_training_workspace_view_model

_STATUS_LABELS = {
    "ok": "正常",
    "success": "成功",
    "completed": "已完成",
    "running": "运行中",
    "pending": "等待中",
    "missing": "暂缺",
    "unknown": "未知",
    "error": "错误",
    "failed": "失败",
    "blocked": "被阻止",
    "skipped": "已跳过",
}


def _status_text(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "暂缺"
    return _STATUS_LABELS.get(key, str(value))


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


def _path_text(value: object) -> str:
    text = str(value or "").strip()
    return text or "暂缺"


def _dict_or_empty(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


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
            "先看四席当前冠军在同一 fair25d 窗口的费后能力，再看最近训练；"
            "RL归因只负责解释，不替代正式结论。"
        )
        view = build_rl_training_workspace_view_model()
        st.write(f"- **当前页面状态**：`{_status_text(view.get('status'))}`")
        st.write(f"- **正式冠军注册表文件**：`{_path_text(view.get('incumbent_registry_path'))}`")
        st.write(f"- **注册表更新时间**：`{_text_or_dash(view.get('incumbent_registry_updated_at'))}`")
        st.caption(
            "读法：冠军身份只认 registry；收益、回撤和夏普只认下方同一 current-incumbents fair25d 报告，"
            "四席必须具有相同窗口起止、selector 快照、账户种子、费用和执行语义；"
            "`训练晋级综合分` 是训练晋级时的内部综合分，只适合同一 Trader 的候选模型横向比较，"
            "分数更高只代表这次候选更适合替换该 Trader 自己的当前冠军，不代表跨 Trader 更强。"
        )

        incumbent_rows = _list_or_empty(view.get("incumbent_rows"))
        st.markdown("### 当前正式冠军身份与同窗 fair25d 能力")
        if incumbent_rows:
            st.dataframe(pd.DataFrame(incumbent_rows), width="stretch", hide_index=True)
        else:
            st.warning("当前还没有可展示的 RL 正式冠军注册表。")

        st.markdown("### 最近训练记录（按 Trader）")
        latest_training_rows = _list_or_empty(view.get("latest_training_rows"))
        if latest_training_rows:
            st.dataframe(pd.DataFrame(latest_training_rows), width="stretch", hide_index=True)
        else:
            st.info("当前没有训练历史可读。")

        st.markdown("### 手工正式训练 / 当前运行中训练")
        manual_training = _dict_or_empty(view.get("manual_training"))
        hb1, hb2, hb3, hb4 = st.columns(4)
        with hb1:
            st.metric("手工训练运行状态", _status_text(manual_training.get("status")))
        with hb2:
            st.metric("进度", _text_or_dash(manual_training.get("progress_pct")))
        with hb3:
            st.metric("ETA", _text_or_dash(manual_training.get("eta")))
        with hb4:
            st.metric("晋升 Trader 数", len(_list_or_empty(manual_training.get("promoted_traders"))))
        report_exists = bool(manual_training.get("report_exists"))
        st.write(
            f"- **训练批次报告路径**：`{_path_text(manual_training.get('report_path'))}`"
            + ("（已存在）" if report_exists else "（当前未发现真实文件）")
        )
        st.write(f"- **开始时间**：`{_text_or_dash(manual_training.get('started_at'))}`")
        st.write(f"- **结束时间**：`{_text_or_dash(manual_training.get('finished_at'))}`")
        st.write(
            f"- **完成 Trader**：`{','.join(str(item) for item in _list_or_empty(manual_training.get('completed_traders'))) or '-'}`"
        )
        st.write(
            f"- **过质量门**：`{','.join(str(item) for item in _list_or_empty(manual_training.get('quality_gate_passed_traders'))) or '-'}`"
        )
        st.write(
            f"- **最近晋升**：`{','.join(str(item) for item in _list_or_empty(manual_training.get('promoted_traders'))) or '-'}`"
        )
        st.write(f"- **换手成本比均值**：`{str(manual_training.get('turnover_cost_ratio_mean') or '-')}`")

        active_training_rows = _list_or_empty(view.get("active_training_rows"))
        if active_training_rows:
            st.markdown("#### 当前运行中训练")
            st.dataframe(pd.DataFrame(active_training_rows), width="stretch", hide_index=True)
        else:
            st.info("当前没有活跃中的 RL 训练任务。")

        st.markdown("### 当前冠军同窗 fair25d 明细（只读）")
        st.write("这块只展示当前四席冠军在同一 25 个交易日窗口的 policy RAW 费后结果，不读取各席历史晋级窗口。")
        st.write(f"- **同窗 fair25d 文件**：`{_path_text(view.get('offline_eval_path'))}`")
        offline_eval_rows = _list_or_empty(view.get("offline_eval_rows"))
        if offline_eval_rows:
            st.dataframe(pd.DataFrame(offline_eval_rows), width="stretch", hide_index=True)
        else:
            st.info("当前没有可展示的 offline_eval Trader 摘要。")
        promotion_summary = _dict_or_empty(view.get("promotion_summary"))
        st.write(f"- **晋升证据文件**：`{_path_text(promotion_summary.get('path'))}`")
        promotion_window_end = str(promotion_summary.get("window_end") or "").strip()
        current_fair25d_window_end = str(promotion_summary.get("current_fair25d_window_end") or "").strip()
        if promotion_window_end and current_fair25d_window_end and promotion_window_end != current_fair25d_window_end:
            st.warning(
                "当前晋升证据属于历史窗口，不能当作当前 F25D 晋级结论："
                f"证据窗口终点={promotion_window_end}；当前 F25D 终点={current_fair25d_window_end}。"
                "请等待正式晋升证据按当前窗口刷新后再作晋级判断。"
            )
        elif promotion_window_end and current_fair25d_window_end:
            st.caption(f"晋升证据窗口终点：`{promotion_window_end}`（与当前 F25D 终点一致）")
        elif promotion_window_end:
            st.caption(f"晋升证据窗口终点：`{promotion_window_end}`（当前 F25D 窗口不可用，尚未确认对齐）")
        st.write(f"- **当前晋升建议**：`{_text_or_dash(promotion_summary.get('decision'))}`")
        st.write(f"- **当前建议状态**：`{_status_text(promotion_summary.get('status'))}`")
        st.write(f"- **建议原因**：`{_text_or_dash(promotion_summary.get('reason'))}`")
        blockers = _list_or_empty(promotion_summary.get("blockers"))
        if blockers:
            st.warning("当前阻塞项： " + "、".join(str(item) for item in blockers if str(item).strip()))

        st.markdown("### RL归因（本地只读，不是云端意见）")
        st.write("这里只决定先查哪里，不替代正式赚钱结论。")
        rl_attr = _dict_or_empty(view.get("rl_attribution"))
        st.write(f"- **RL归因文件**：`{_path_text(rl_attr.get('path'))}`")
        st.write(f"- **归因状态**：`{_status_text(rl_attr.get('status'))}`")
        if str(rl_attr.get("headline") or "").strip():
            st.write(f"- **当前判断**：{str(rl_attr.get('headline') or '')}")
        if str(rl_attr.get("claim_boundary") or "").strip():
            st.write(f"- **结论边界**：{str(rl_attr.get('claim_boundary') or '')}")
        if str(rl_attr.get("next_focus") or "").strip():
            st.write(f"- **下一步**：{str(rl_attr.get('next_focus') or '')}")
        root_cause_rows = _list_or_empty(rl_attr.get("root_cause_rows"))
        trader_hint_rows = _list_or_empty(rl_attr.get("trader_hint_rows"))
        if root_cause_rows:
            st.markdown("#### 根因优先级")
            st.dataframe(pd.DataFrame(root_cause_rows), width="stretch", hide_index=True)
        if trader_hint_rows:
            st.markdown("#### 按 Trader 提示")
            st.dataframe(pd.DataFrame(trader_hint_rows), width="stretch", hide_index=True)

def render_rl_training_page() -> None:
    page = RlTrainingPage()
    page.render()


__all__ = ["RlTrainingPage", "render_rl_training_page"]
