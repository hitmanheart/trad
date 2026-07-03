"""
文件路径：zui/pages/rl_research_page.py
文件名：rl_research_page.py
文件职责：
- 提供独立 `RL研究专项` 页面；
- 只展示研究链 / shadow / system-review 只读信息；
- 不展示正式生产计划、正式赚钱证据或正式晋级结论。
"""

from __future__ import annotations

from typing import TypeGuard

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.rl_research_data_service import build_rl_research_view_model


class RlResearchPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="rl_research", title="🧪 RL研究专项")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def _render_one_page_summary(self, view: dict[str, object]) -> None:
        t_track_card = _first_dict(_list_value(view, "distribution_t_track_pre_review_cards"))

        st.markdown("### 一页读懂")
        c1, c2 = st.columns(2)
        with c1:
            t_track_headline = "已接09:00自动正式修订"
            if str(t_track_card.get("formal_active_scheduler_status") or "") != "wired_scheduler_only_formal_active":
                t_track_headline = "已到正式候选，自动正式接线待确认"
            st.metric(
                "T轨结论",
                t_track_headline,
            )
            if t_track_card:
                st.caption(str(t_track_card.get("summary_line") or ""))
        with c2:
            st.metric(
                "D/R轨结论",
                "已降为退役历史证据",
            )
            st.caption("D/R轨不再进入当前主页面、Phase 5 活跃门槛或人工待办。")
        if t_track_card:
            st.info(
                "T轨当前结论：09:00 自动正式修订已在生产链固定运行；如果手动补跑预检或边界护栏不满足，执行端会自动降级，不会误切 default。"
            )

    def render_content(self) -> None:
        st.warning("这里只看研究链 / shadow / system-review，只读展示，不代表当天正式交易结论。")
        st.info(
            "主页面只突出当前仍活跃的 T轨 结论。"
            "这里的“研究态”意思是只看证据、不自动影响正式交易；"
            "“正式”才表示真的会进入生产链发挥作用。"
            "L2 已归档，当前不在主页面展示。"
        )
        view = build_rl_research_view_model()
        case_meta = _dict_value(view, "case_meta")

        self._render_one_page_summary(view)

        overview_rows = _build_distribution_track_overview_rows(view)
        st.markdown("### 当前主线结论（先看这个）")
        st.caption(
            "当前主页面只强调一件事：T轨已正式使用；S/R/D轨已退役或冻结为历史追溯标记。"
        )
        if overview_rows:
            st.dataframe(pd.DataFrame(overview_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的四轨总结表。")

        st.write(f"- **页面状态**：`{str(view.get('status') or '-')}`")
        st.write(f"- **页面生成时间**：`{str(view.get('generated_at') or '-')}`")
        st.write(f"- **案例日期**：`{str(case_meta.get('as_of_date') or '-')}`")
        st.write(f"- **来源车道**：`{str(case_meta.get('source_lane') or '-')}`")
        st.write(f"- **只读事实模式(facts_only)**：`{_bool_text(case_meta.get('facts_only'))}`")

        with st.expander("当前重点之外的研究上下文（需要时再看）", expanded=False):
            st.caption("下面这些是研究来源、影子上下文和历史排查入口，不是当前主页面要你先做决策的内容。")

            st.markdown("#### 历史同窗对照（offline compare，只读）")
            offline_compare_cards = _list_value(view, "offline_compare_cards")
            if offline_compare_cards:
                for raw_card in offline_compare_cards:
                    card = _object_dict(raw_card)
                    st.markdown(f"#### {str(card.get('label') or '-')}")
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("读板状态", str(card.get("status") or "-"))
                    with c2:
                        st.metric("适用范围", str(card.get("scope") or "-"))
                    with c3:
                        st.metric(
                            "可进入正式候选",
                            _bool_text(card.get("formal_apply_candidate_allowed")),
                        )
                    with c4:
                        st.metric("当前阶段", str(card.get("current_stage") or "-"))
                    if str(card.get("headline") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('headline') or '')}")
                    st.write(
                        f"- **结构契约**：`{_bool_text(card.get('structural_contract_ok'))}`"
                        f"｜**主线语义**：`{_bool_text(card.get('mainline_semantics_ok'))}`"
                        f"｜**归因可解释**：`{_bool_text(card.get('attribution_explained'))}`"
                    )
                    st.write(
                        f"- **新增执行失败**：`{_bool_text(card.get('new_execution_failures'))}`"
                        f"｜**新增回撤回归**：`{_bool_text(card.get('new_drawdown_regression'))}`"
                        f"｜**新增换手成本回归**：`{_bool_text(card.get('new_turnover_cost_regression'))}`"
                    )
                    st.write(f"- **风险提示(warning_flags)**：{str(card.get('warning_flags') or '-')}")
                    st.write(f"- **主要亏损层**：{str(card.get('dominant_loss_layers') or '-')}")
                    st.write(f"- **允许使用方**：{str(card.get('allowed_consumers') or '-')}")
                    st.write(f"- **禁止使用方**：{str(card.get('forbidden_consumers') or '-')}")
                    st.caption(
                        f"下一阶段(next_stage)={str(card.get('next_stage') or '-')}｜来源文件(source)={str(card.get('source_path') or '-')}"
                    )
            else:
                st.info("当前没有接入研究页的 offline compare 只读对照。")

        with st.expander("历史 / 冻结研究明细（仅排查时看）", expanded=False):
            st.caption(
                "下面开始是原始研究卡和技术字段。S/R/D轨、L2 这类当前不准备接生产或已冻结的内容，"
                "保留在这里主要是为了历史追溯和后续排查。"
            )

            st.markdown("#### Phase 5 分轨门槛读板（只读）")
            phase5_cards = _list_value(view, "distribution_phase5_cards")
            if phase5_cards:
                for raw_card in phase5_cards:
                    card = _object_dict(raw_card)
                    st.write(f"- **一页结论**：{_phase5_summary_text(card)}")
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("状态", str(card.get("status") or "-"))
                    with c2:
                        st.metric("正向轨", str(card.get("positive_tracks") or "-"))
                    with c3:
                        st.metric("证据不足轨", str(card.get("insufficient_tracks") or "-"))
                    with c4:
                        st.metric("阻断轨", str(card.get("blocker_tracks") or "-"))
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    st.write(
                        f"- **正式放行**：`{_bool_text(card.get('formal_promotion_allowed'))}`"
                        f"｜**决策提示**：`{str(card.get('decision_hint') or '-')}`"
                    )
                    if str(card.get("caution_tracks") or "-") != "-":
                        st.write(f"- **谨慎轨**：{str(card.get('caution_tracks') or '-')}")
                    if str(card.get("ready_for_manual_review_tracks") or "-") != "-":
                        st.write(
                            f"- **可人工复核轨**："
                            f"{str(card.get('ready_for_manual_review_tracks') or '-')}"
                        )
                    for raw_track_card in _list_value(card, "track_cards"):
                        track_card = _object_dict(raw_track_card)
                        st.write(
                            f"- **{str(track_card.get('track_id') or '-')}**"
                            f"｜状态=`{str(track_card.get('status') or '-')}`"
                            f"｜表现=`{str(track_card.get('promotion_view') or '-')}`"
                        )
                        if str(track_card.get("summary_line") or "").strip():
                            st.caption(str(track_card.get("summary_line") or ""))
                        if str(track_card.get("metrics_text") or "").strip() and str(track_card.get("metrics_text") or "-") != "-":
                            st.caption(f"指标: {str(track_card.get('metrics_text') or '')}")
                    next_actions = [str(item) for item in _list_value(card, "next_actions") if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 Phase 5 分轨门槛读板。")

            st.markdown("#### T轨手动入口边界说明（只读）")
            pre_review_cards = _list_value(view, "distribution_t_track_pre_review_cards")
            if pre_review_cards:
                for raw_card in pre_review_cards:
                    card = _object_dict(raw_card)
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("复核状态", str(card.get("review_status") or "-"))
                    with c2:
                        st.metric("推荐边界", _humanize_usage_boundary(card.get("recommended_usage_boundary")))
                    with c3:
                        st.metric(
                            "正式候选可用",
                            _bool_text(card.get("formal_candidate_ready")),
                        )
                    with c4:
                        st.metric(
                            "本次手动入口需要签出",
                            _bool_text(card.get("manual_signoff_required")),
                        )
                    if str(card.get("human_read_focus") or "").strip():
                        st.write(f"- **当前定位**：{str(card.get('human_read_focus') or '')}")
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    auto_entry_text = _humanize_t_track_auto_entry_text(card)
                    if auto_entry_text:
                        st.write(f"- **09:00自动入口**：{auto_entry_text}")
                    if str(card.get("human_read_boundary") or "").strip():
                        st.write(f"- **边界说明**：{str(card.get('human_read_boundary') or '')}")
                    st.write(
                        f"- **自动入口护栏满足**：`{_bool_text(card.get('formal_active_ready'))}`"
                        f"｜**候选预览状态**：`{str(card.get('candidate_preview_status') or '-')}`"
                        f"｜**候选预览调整状态**：`{str(card.get('candidate_preview_adjustment_status') or '-')}`"
                    )
                    st.write(
                        f"- **候选预览仍保 baseline**：`{str(card.get('candidate_preview_baseline_boundary') or '-')}`"
                        f"｜**正式生效预览状态**：`{str(card.get('active_preview_status') or '-')}`"
                        f"｜**正式生效调整状态**：`{str(card.get('active_preview_adjustment_status') or '-')}`"
                    )
                    if str(card.get("candidate_preview_fact_path") or "").strip():
                        st.write(f"- **候选预览事实文件**：`{str(card.get('candidate_preview_fact_path') or '')}`")
                    if str(card.get("candidate_preview_fact_snapshot_path") or "").strip():
                        st.write(f"- **候选预览快照文件**：`{str(card.get('candidate_preview_fact_snapshot_path') or '')}`")
                    if str(card.get("active_preview_fact_path") or "").strip():
                        st.write(f"- **正式生效事实文件**：`{str(card.get('active_preview_fact_path') or '')}`")
                    if str(card.get("active_preview_fact_snapshot_path") or "").strip():
                        st.write(f"- **正式生效快照文件**：`{str(card.get('active_preview_fact_snapshot_path') or '')}`")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("thresholds_text") or "-") != "-":
                        st.caption(f"阈值: {str(card.get('thresholds_text') or '')}")
                    next_actions = [str(item) for item in _list_value(card, "next_actions") if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 T轨 手动入口边界说明读板。")

            st.markdown("#### RL 输入边界（只读）")
            rl_input_boundary = _dict_value(view, "rl_input_boundary")
            removed_now = [str(item) for item in _list_value(rl_input_boundary, "removed_now") if str(item).strip()]
            retained_now = [str(item) for item in _list_value(rl_input_boundary, "retained_now") if str(item).strip()]
            b1, b2 = st.columns(2)
            with b1:
                st.write("**当前已移出**")
                if removed_now:
                    for item in removed_now:
                        st.write(f"- `{item}`")
                else:
                    st.write("- 无")
            with b2:
                st.write("**当前保留**")
                if retained_now:
                    for item in retained_now:
                        st.write(f"- `{item}`")
                else:
                    st.write("- 无")

        with st.expander("研究来源与辅助上下文（只读）", expanded=False):
            st.markdown("#### 显式白名单来源")
            whitelist_rows = _list_value(view, "whitelist_rows")
            if whitelist_rows:
                st.dataframe(pd.DataFrame(whitelist_rows), use_container_width=True, hide_index=True)
            else:
                st.info("当前没有可展示的白名单研究源。")

            st.markdown("#### 当前不纳入研究页主指标区的 formal-only 来源")
            formal_only_rows = _list_value(view, "formal_only_rows")
            if formal_only_rows:
                st.dataframe(pd.DataFrame(formal_only_rows), use_container_width=True, hide_index=True)

            st.markdown("#### S3 稳定环境影子摘要")
            stable_shadow = _dict_value(view, "stable_env_shadow")
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("影子状态", str(stable_shadow.get("status") or "-"))
            with s2:
                st.metric("影子提示", str(stable_shadow.get("hint") or "-"))
            with s3:
                st.metric("不改变行为", _bool_text(stable_shadow.get("no_behavior_change")))
            st.write(
                f"- **只读事实模式(facts_only)**：`{_bool_text(stable_shadow.get('facts_only'))}`"
                f"｜**正式消费者已变化**：`{_bool_text(stable_shadow.get('formal_consumers_changed'))}`"
            )
            st.write(f"- **当前使用边界**：{str(stable_shadow.get('usage_boundary') or '-')}")

            st.markdown("#### Step C 下一步候选")
            next_apply = _dict_value(view, "step_c_next_apply_candidate")
            n1, n2, n3, n4 = st.columns(4)
            with n1:
                st.metric("候选项", str(next_apply.get("field") or "-"))
            with n2:
                st.metric("状态", str(next_apply.get("status") or "-"))
            with n3:
                st.metric("建议接入路径", str(next_apply.get("apply_path") or "-"))
            with n4:
                st.metric("接入状态", str(next_apply.get("apply_path_status") or "-"))
            if str(next_apply.get("headline") or "").strip():
                st.write(f"- **摘要**：{str(next_apply.get('headline') or '')}")
            if str(next_apply.get("path_human_read") or "").strip():
                st.write(f"- **边界说明**：{str(next_apply.get('path_human_read') or '')}")
            if str(next_apply.get("source_of_truth") or "").strip():
                st.caption(f"来源文件: {str(next_apply.get('source_of_truth') or '')}")

            st.markdown("#### Step C 局部影子/系统复核摘要")
            step_c_rows = _list_value(view, "step_c_review_rows")
            if step_c_rows:
                st.dataframe(pd.DataFrame(step_c_rows), use_container_width=True, hide_index=True)
            else:
                st.info("当前没有 Step C 局部影子/系统复核结果。")


def _bool_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    key = str(value or "").strip().lower()
    if key in {"true", "1", "yes", "y", "是"}:
        return "是"
    if key in {"false", "0", "no", "n", "否", "-", ""}:
        return "否"
    return "是" if bool(value) else "否"


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def _cn_or_na(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "未回填"


def _is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _object_dict(value: object) -> dict[str, object]:
    if _is_object_dict(value):
        return value
    return {}


def _dict_value(data: dict[str, object], key: str) -> dict[str, object]:
    return _object_dict(data.get(key))


def _list_value(data: dict[str, object], key: str) -> list[object]:
    value = data.get(key)
    if isinstance(value, list):
        return value
    return []


def _first_dict(values: list[object]) -> dict[str, object]:
    if not values:
        return {}
    return _object_dict(values[0])


def _track_card(phase5_card: dict[str, object], track_id: str) -> dict[str, object]:
    for track_card in _list_value(phase5_card, "track_cards"):
        track_dict = _object_dict(track_card)
        if str(track_dict.get("track_id") or "") == track_id:
            return track_dict
    return {}


def _compact_track_summary(prefix: str, detail: str) -> str:
    text = str(detail or "").strip()
    return f"{prefix}｜{text}" if text else prefix


def _extract_metric(metrics: object, key: str) -> str:
    metric_dict = _object_dict(metrics)
    value = metric_dict.get(key)
    return _cn_or_na(value)


def _phase5_summary_text(card: dict[str, object]) -> str:
    positive_tracks = str(card.get("positive_tracks") or "-")
    decision_hint = str(card.get("decision_hint") or "-")
    if "t_track" in positive_tracks and "still_research_only" in decision_hint:
        return "T轨有正向证据；09:00 自动正式修订已在生产链运行，但这张读板仍只负责说明手动入口边界。"
    return str(card.get("summary_line") or "当前仅提供只读研究结论。")


def _humanize_usage_boundary(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "research_only": "只做研究对照（research_only）",
        "formal_candidate": "手动候选入口（formal_candidate，仍需复核）",
        "formal_active": "正式入口（formal_active，仍需签出与执行端检查）",
        "research_only_explanation_input": "只做解释层输入（research_only_explanation_input）",
        "manual_formal_review_only": "只允许人工正式复核（manual_formal_review_only）",
    }
    return mapping.get(key, str(value or "-"))


def _humanize_t_track_auto_entry_text(card: dict[str, object]) -> str:
    if str(card.get("formal_active_scheduler_status") or "") == "wired_scheduler_only_formal_active":
        return "09:00 自动正式修订已固定走生产入口；若手动补跑预检或边界护栏不满足，执行端仍会自动降级。"
    return str(card.get("formal_active_scheduler_human_read") or "").strip()


def _fixed_result_text(primary_label: str, primary_text: object, secondary_label: str, secondary_text: object) -> str:
    primary = str(primary_text or "").strip() or "未回填"
    secondary = str(secondary_text or "").strip() or "未回填"
    return f"{primary_label}：{primary}｜{secondary_label}：{secondary}"


def _build_distribution_track_overview_rows(view: dict[str, object]) -> list[dict[str, str]]:
    t_track_card = _first_dict(_list_value(view, "distribution_t_track_pre_review_cards"))

    return [
        {
            "轨道": "T轨",
            "一句话说明": "盘前用出货风险事实修订当天正式计划。",
            "当前结论": _t_track_conclusion(t_track_card),
            "现在是否进正式": _t_track_production_status(t_track_card),
            "关键结果": _t_track_result_text(t_track_card),
            "推荐动作": "保持正式生产使用；后续只继续收口 UI 文案和读板。",
        },
        {
            "轨道": "R轨",
            "一句话说明": "研究出货风险特征值不值得喂给RL。",
            "当前结论": "已退役归档。",
            "现在是否进正式": "否",
            "关键结果": "不再进入当前主页面、Phase 5 活跃门槛或人工待办。",
            "推荐动作": "实现已删除；仅保留历史产物追溯，未来重开必须重新立题。",
        },
        {
            "轨道": "D轨",
            "一句话说明": "研究出货风险能否帮助解释减仓与退出。",
            "当前结论": "已退役归档。",
            "现在是否进正式": "否",
            "关键结果": "不再进入当前主页面、Phase 5 活跃门槛或人工待办。",
            "推荐动作": "实现已删除；仅保留历史产物追溯，未来重开必须重新立题。",
        },
    ]


def _t_track_conclusion(card: dict[str, object]) -> str:
    if str(card.get("formal_active_scheduler_status") or "") == "wired_scheduler_only_formal_active":
        return "已在 09:00 自动正式修订中生效。"
    if card:
        return "已有正向证据，但自动正式接线状态待确认。"
    return "当前未读到最新 T轨 卡。"


def _t_track_production_status(card: dict[str, object]) -> str:
    if str(card.get("formal_active_scheduler_status") or "") == "wired_scheduler_only_formal_active":
        return "是，已在生产链生效"
    if card:
        return "部分进入，自动正式状态待确认"
    return "未回填"


def _t_track_result_text(card: dict[str, object]) -> str:
    if not card:
        return "未读到最新结果。"
    summary = str(card.get("summary_line") or "").strip()
    scheduler = _humanize_t_track_auto_entry_text(card)
    return _fixed_result_text("复核摘要", summary or "已读到 T轨 卡，但没有摘要。", "自动入口状态", scheduler)


def render_rl_research_page() -> None:
    page = RlResearchPage()
    page.render()


__all__ = ["RlResearchPage", "render_rl_research_page"]
