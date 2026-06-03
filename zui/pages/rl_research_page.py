"""
文件路径：zui/pages/rl_research_page.py
文件名：rl_research_page.py
文件职责：
- 提供独立 `RL研究专项` 页面；
- 只展示研究链 / shadow / system-review 只读信息；
- 不展示正式生产计划、正式赚钱证据或正式晋级结论。
"""

from __future__ import annotations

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
        phase5_cards = list(view.get("distribution_phase5_cards") or [])
        phase5_card = phase5_cards[0] if phase5_cards else {}
        s_card = _track_card(phase5_card, "s_track")
        r_result_cards = list(view.get("distribution_r_track_isolated_training_result_cards") or [])
        r_result_card = r_result_cards[0] if r_result_cards else {}
        r_compare_cards = list(view.get("distribution_r_track_baseline_compare_cards") or [])
        r_compare_card = r_compare_cards[0] if r_compare_cards else {}
        t_track_cards = list(view.get("distribution_t_track_pre_review_cards") or [])
        t_track_card = t_track_cards[0] if t_track_cards else {}
        d_track_cards = list(view.get("distribution_d_track_formal_pre_review_cards") or [])
        d_track_card = d_track_cards[0] if d_track_cards else {}

        st.markdown("### 一页读懂")
        c1, c2, c3, c4 = st.columns(4)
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
            s_track_headline = _s_track_headline(s_card)
            st.metric(
                "S轨结论",
                s_track_headline,
            )
            if s_card:
                st.caption(str(s_card.get("summary_line") or ""))
        with c3:
            st.metric(
                "R轨结论",
                "4个交易员真实训练后均 keep_incumbent",
            )
            if r_result_card:
                st.caption(str(r_result_card.get("summary_line") or ""))
        with c4:
            st.metric(
                "D轨结论",
                "只做解释，不直接改仓位",
            )
            if d_track_card:
                st.caption(str(d_track_card.get("summary_line") or ""))

        if r_result_card:
            st.info(
                "R轨当前结论：4 个 trader 修复后真实隔离训练都没有证成可上线收益，当前应冻结在 research-only。"
            )
        if t_track_card:
            st.info(
                "T轨当前结论：09:00 自动正式修订已在生产链固定运行；如果手动补跑预检或边界护栏不满足，执行端会自动降级，不会误切 default。"
            )
        if s_card and str(s_card.get("promotion_view") or "") == "negative_or_no_gain":
            st.info(
                "S轨当前结论：120窗 soft downweight 长窗结果没有证实整体候选质量改善，现阶段不建议推进 formal_candidate。"
            )

    def render_content(self) -> None:
        st.warning("这里只看研究链 / shadow / system-review，只读展示，不代表当天正式交易结论。")
        st.info(
            "主页面只突出当前还值得关心的四轨主结论。"
            "这里的“研究态”意思是只看证据、不自动影响正式交易；"
            "“正式”才表示真的会进入生产链发挥作用。"
            "L2 已归档，当前不在主页面展示。"
        )
        view = build_rl_research_view_model()
        case_meta = view.get("case_meta") if isinstance(view.get("case_meta"), dict) else {}

        self._render_one_page_summary(view)

        overview_rows = _build_distribution_track_overview_rows(view)
        st.markdown("### 当前主线结论（先看这个）")
        st.caption(
            "当前主页面只强调四件事：T轨已正式使用；S轨暂不推进；R轨已冻结；D轨只做解释。"
        )
        if overview_rows:
            st.dataframe(pd.DataFrame(overview_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的四轨总结表。")

        st.write(f"- **状态**：`{str(view.get('status') or '-')}`")
        st.write(f"- **生成时间**：`{str(view.get('generated_at') or '-')}`")
        st.write(f"- **案例日期**：`{str(case_meta.get('as_of_date') or '-')}`")
        st.write(f"- **来源车道**：`{str(case_meta.get('source_lane') or '-')}`")
        st.write(f"- **facts_only**：`{str(bool(case_meta.get('facts_only'))).lower()}`")

        with st.expander("当前重点之外的研究上下文（需要时再看）", expanded=False):
            st.caption("下面这些是研究来源、影子上下文和历史排查入口，不是当前主页面要你先做决策的内容。")

            st.markdown("#### offline compare 只读对照")
            offline_compare_cards = list(view.get("offline_compare_cards") or [])
            if offline_compare_cards:
                for card in offline_compare_cards:
                    st.markdown(f"#### {str(card.get('label') or '-')}")
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("状态", str(card.get("status") or "-"))
                    with c2:
                        st.metric("scope", str(card.get("scope") or "-"))
                    with c3:
                        st.metric(
                            "formal_apply_candidate_allowed",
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
                    st.write(f"- **warning_flags**：{str(card.get('warning_flags') or '-')}")
                    st.write(f"- **dominant_loss_layers**：{str(card.get('dominant_loss_layers') or '-')}")
                    st.write(f"- **允许消费者**：{str(card.get('allowed_consumers') or '-')}")
                    st.write(f"- **禁止消费者**：{str(card.get('forbidden_consumers') or '-')}")
                    st.caption(
                        f"next_stage={str(card.get('next_stage') or '-')}｜source={str(card.get('source_path') or '-')}"
                    )
            else:
                st.info("当前没有接入研究页的 offline compare 只读对照。")

        with st.expander("历史 / 冻结研究明细（仅排查时看）", expanded=False):
            st.caption(
                "下面开始是原始研究卡和技术字段。S轨、R轨、L2 这类当前不准备接生产或已冻结的内容，"
                "保留在这里主要是为了历史追溯和后续排查。"
            )

            st.markdown("#### Phase 5 分轨门槛读板（只读）")
            phase5_cards = list(view.get("distribution_phase5_cards") or [])
            if phase5_cards:
                for card in phase5_cards:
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
                    for track_card in list(card.get("track_cards") or []):
                        st.write(
                            f"- **{str(track_card.get('track_id') or '-')}**"
                            f"｜状态=`{str(track_card.get('status') or '-')}`"
                            f"｜表现=`{str(track_card.get('promotion_view') or '-')}`"
                        )
                        if str(track_card.get("summary_line") or "").strip():
                            st.caption(str(track_card.get("summary_line") or ""))
                        if str(track_card.get("metrics_text") or "").strip() and str(track_card.get("metrics_text") or "-") != "-":
                            st.caption(f"指标: {str(track_card.get('metrics_text') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 Phase 5 分轨门槛读板。")

            st.markdown("#### R轨 isolated ablation pre-review（只读）")
            r_pre_review_cards = list(view.get("distribution_r_track_pre_review_cards") or [])
            if r_pre_review_cards:
                for card in r_pre_review_cards:
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.metric("复核状态", str(card.get("review_status") or "-"))
                    with c2:
                        st.metric(
                            "可进入隔离设计",
                            str(card.get("ready_for_isolated_ablation_design") or False).lower(),
                        )
                    with c3:
                        st.metric("状态", str(card.get("status") or "-"))
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    st.write(
                        f"- **推荐特征包**：{str(card.get('recommended_feature_pack') or '-')}"
                    )
                    st.write(f"- **延后特征**：{str(card.get('deferred_features') or '-')}")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("feature_rows_text") or "-") != "-":
                        st.caption(f"特征状态: {str(card.get('feature_rows_text') or '')}")
                    if str(card.get("thresholds_text") or "-") != "-":
                        st.caption(f"阈值: {str(card.get('thresholds_text') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 R轨 isolated ablation pre-review。")

            st.markdown("#### R轨 no-write ablation 代理读板（只读）")
            r_no_write_cards = list(view.get("distribution_r_track_no_write_ablation_cards") or [])
            if r_no_write_cards:
                for card in r_no_write_cards:
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.metric("结论", str(card.get("verdict_status") or "-"))
                    with c2:
                        st.metric(
                            "值得隔离训练",
                            str(card.get("worth_isolated_training_experiment") or False).lower(),
                        )
                    with c3:
                        st.metric(
                            "正式消融结果",
                            str(card.get("readout_is_formal_ablation_result") or False).lower(),
                        )
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    st.write(
                        f"- **推荐特征包**：{str(card.get('recommended_feature_pack') or '-')}"
                    )
                    st.write(f"- **延后特征**：{str(card.get('deferred_features') or '-')}")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    st.write(
                        f"- **训练已启动**：`{str(card.get('training_started') or False).lower()}`"
                        f"｜**运行画像已注册**：`{str(card.get('runtime_profile_registered') or False).lower()}`"
                        f"｜**正式观测已变化**：`{str(card.get('formal_observation_changed') or False).lower()}`"
                    )
                    if str(card.get("metrics_text") or "-") != "-":
                        st.caption(f"指标: {str(card.get('metrics_text') or '')}")
                    if str(card.get("must_not_read_as") or "-") != "-":
                        st.caption(f"不能解读为: {str(card.get('must_not_read_as') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 R轨 no-write ablation 代理读板。")

            st.markdown("#### R轨 isolated training spec review（只读）")
            r_spec_cards = list(view.get("distribution_r_track_isolated_training_spec_cards") or [])
            if r_spec_cards:
                for card in r_spec_cards:
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.metric("status", str(card.get("status") or "-"))
                    with c2:
                        st.metric("preflight_status", str(card.get("preflight_status") or "-"))
                    with c3:
                        st.metric(
                            "ready_for_training_run",
                            str(card.get("ready_for_training_run") or False).lower(),
                        )
                    st.write(
                        f"- **ready_for_isolated_training_spec**：`{str(card.get('ready_for_isolated_training_spec') or False).lower()}`"
                        f"｜**candidate_implementation_ready**：`{str(card.get('candidate_implementation_ready') or False).lower()}`"
                    )
                    st.write(f"- **candidate_contract_name**：{str(card.get('candidate_contract_name') or '-')}")
                    st.write(
                        f"- **candidate_observation_schema_version_draft**："
                        f"`{str(card.get('candidate_observation_schema_version_draft') or '-')}`"
                    )
                    st.write(f"- **added_feature_names**：{str(card.get('added_feature_names') or '-')}")
                    st.write(
                        f"- **first_pass_traders**：{str(card.get('first_pass_traders') or '-')}"
                        f"｜**expansion_traders**：{str(card.get('expansion_traders') or '-')}"
                    )
                    if str(card.get("budget_text") or "-") != "-":
                        st.caption(f"budget: {str(card.get('budget_text') or '')}")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("candidate_implementation_blocking_reason") or "-") != "-":
                        st.write(
                            f"- **candidate_implementation_blocking_reason**："
                            f"{str(card.get('candidate_implementation_blocking_reason') or '-')}"
                        )
                    if str(card.get("recommended_next_step") or "").strip():
                        st.write(f"- **recommended_next_step**：{str(card.get('recommended_next_step') or '')}")
            else:
                st.info("当前没有接入研究页的 R轨 isolated training spec review。")

            st.markdown("#### R轨 isolated training result readout（只读）")
            r_result_cards = list(view.get("distribution_r_track_isolated_training_result_cards") or [])
            if r_result_cards:
                for card in r_result_cards:
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("状态", str(card.get("status") or "-"))
                    with c2:
                        st.metric(
                            "可人工复核",
                            str(card.get("ready_for_manual_result_review") or False).lower(),
                        )
                    with c3:
                        st.metric(
                            "可讨论扩圈",
                            str(card.get("ready_for_expansion_discussion") or False).lower(),
                        )
                    with c4:
                        st.metric("允许正式使用", str(card.get("formal_use_allowed") or False).lower())
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    st.write(
                        f"- **使用边界**：`{str(card.get('usage_boundary') or '-')}`"
                        f"｜**声明边界**：`{str(card.get('claim_boundary') or '-')}`"
                        f"｜**复核状态**：`{str(card.get('review_status') or '-')}`"
                    )
                    st.write(
                        f"- **请求交易员**：{str(card.get('requested_traders') or '-')}"
                        f"｜**已完成交易员**：{str(card.get('completed_traders') or '-')}"
                        f"｜**失败交易员**：{str(card.get('failed_traders') or '-')}"
                    )
                    st.write(
                        f"- **最低通过交易员**：{str(card.get('minimum_pass_traders') or '-')}"
                        f"｜**隔离破坏交易员**：{str(card.get('isolation_breach_traders') or '-')}"
                    )
                    st.caption(
                        f"completed={str(card.get('completed_trader_count') or '0')}"
                        f"｜failed={str(card.get('failed_trader_count') or '0')}"
                        f"｜minimum_pass={str(card.get('minimum_pass_trader_count') or '0')}"
                    )
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    trader_rows = list(card.get("trader_rows") or [])
                    if trader_rows:
                        st.dataframe(pd.DataFrame(trader_rows), use_container_width=True, hide_index=True)
                    if str(card.get("must_not_read_as") or "-") != "-":
                        st.caption(f"不能解读为: {str(card.get('must_not_read_as') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 R轨 isolated training result readout。")

            st.markdown("#### R轨 baseline vs candidate 同窗对比（只读）")
            r_compare_cards = list(view.get("distribution_r_track_baseline_compare_cards") or [])
            if r_compare_cards:
                for card in r_compare_cards:
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("复核状态", str(card.get("review_status") or "-"))
                    with c2:
                        st.metric(
                            "可人工复核",
                            str(card.get("ready_for_manual_review") or False).lower(),
                        )
                    with c3:
                        st.metric("候选更好数", str(card.get("candidate_better_count") or "0"))
                    with c4:
                        st.metric("候选更差数", str(card.get("candidate_worse_count") or "0"))
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    st.write(f"- **一句话结论**：{_r_compare_summary_text(card)}")
                    st.write(
                        f"- **对比对象**：{_cn_or_na(card.get('traders_compared'))}"
                        f"｜**baseline可比数**：{_cn_or_na(card.get('baseline_available_trader_count'))}"
                        f"｜**baseline缺失数**：{_cn_or_na(card.get('baseline_missing_trader_count'))}"
                    )
                    st.write(
                        f"- **候选总数**：`{str(card.get('candidate_trader_count') or '0')}`"
                        f"｜**更好 / 更差 / 混合**："
                        f"`{str(card.get('candidate_better_count') or '0')} / {str(card.get('candidate_worse_count') or '0')} / {str(card.get('candidate_mixed_count') or '0')}`"
                    )
                    st.write(f"- **所有交易员都有基线**：`{str(card.get('all_baseline_available') or '-')}`")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("candidate_readout_path") or "").strip():
                        st.caption(f"候选读板路径: {str(card.get('candidate_readout_path') or '')}")
                    if str(card.get("baseline_registry_path") or "").strip():
                        st.caption(f"基线注册表: {str(card.get('baseline_registry_path') or '')}")
                    if str(card.get("bootstrap_registry_path") or "").strip():
                        st.caption(f"启动注册表: {str(card.get('bootstrap_registry_path') or '')}")
                    compare_rows = list(card.get("compare_rows") or [])
                    if compare_rows:
                        st.dataframe(_build_r_compare_dataframe(compare_rows), use_container_width=True, hide_index=True)
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 R轨 baseline vs candidate 同窗对比。")

            st.markdown("#### D轨人工解释复核边界（只读）")
            d_pre_review_cards = list(view.get("distribution_d_track_formal_pre_review_cards") or [])
            if d_pre_review_cards:
                for card in d_pre_review_cards:
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("复核状态", str(card.get("review_status") or "-"))
                    with c2:
                        st.metric(
                            "可人工正式复核",
                            str(card.get("ready_for_manual_formal_review") or False).lower(),
                        )
                    with c3:
                        st.metric(
                            "本次需要人工签出",
                            str(card.get("manual_signoff_required") or False).lower(),
                        )
                    with c4:
                        st.metric("推荐边界", _humanize_usage_boundary(card.get("recommended_usage_boundary")))
                    if str(card.get("summary_line") or "").strip():
                        st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("thresholds_text") or "-") != "-":
                        st.caption(f"阈值: {str(card.get('thresholds_text') or '')}")
                    if str(card.get("latest_compare_text") or "-") != "-":
                        st.caption(f"最新对比: {str(card.get('latest_compare_text') or '')}")
                    if str(card.get("medium_hint_text") or "-") != "-":
                        st.caption(f"中等窗口提示: {str(card.get('medium_hint_text') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 D轨 人工解释复核边界读板。")

            st.markdown("#### T轨手动入口边界说明（只读）")
            pre_review_cards = list(view.get("distribution_t_track_pre_review_cards") or [])
            if pre_review_cards:
                for card in pre_review_cards:
                    c1, c2, c3, c4 = st.columns(4)
                    with c1:
                        st.metric("复核状态", str(card.get("review_status") or "-"))
                    with c2:
                        st.metric("推荐边界", _humanize_usage_boundary(card.get("recommended_usage_boundary")))
                    with c3:
                        st.metric(
                            "正式候选可用",
                            str(card.get("formal_candidate_ready") or False).lower(),
                        )
                    with c4:
                        st.metric(
                            "本次手动入口需要签出",
                            str(card.get("manual_signoff_required") or False).lower(),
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
                        f"- **自动入口护栏满足**：`{str(card.get('formal_active_ready') or False).lower()}`"
                        f"｜**候选预览状态**：`{str(card.get('candidate_preview_status') or '-')}`"
                        f"｜**候选预览调整状态**：`{str(card.get('candidate_preview_adjustment_status') or '-')}`"
                    )
                    st.write(
                        f"- **候选预览默认仍保 baseline**：`{str(card.get('candidate_preview_default_boundary') or '-')}`"
                        f"｜**正式生效预览状态**：`{str(card.get('active_preview_status') or '-')}`"
                        f"｜**正式生效调整状态**：`{str(card.get('active_preview_adjustment_status') or '-')}`"
                    )
                    if str(card.get("candidate_preview_fact_path") or "").strip():
                        st.write(f"- **候选预览 fact 路径**：`{str(card.get('candidate_preview_fact_path') or '')}`")
                    if str(card.get("candidate_preview_fact_snapshot_path") or "").strip():
                        st.write(f"- **候选预览快照路径**：`{str(card.get('candidate_preview_fact_snapshot_path') or '')}`")
                    if str(card.get("active_preview_fact_path") or "").strip():
                        st.write(f"- **正式生效 fact 路径**：`{str(card.get('active_preview_fact_path') or '')}`")
                    if str(card.get("active_preview_fact_snapshot_path") or "").strip():
                        st.write(f"- **正式生效快照路径**：`{str(card.get('active_preview_fact_snapshot_path') or '')}`")
                    if str(card.get("blocking_reasons") or "-") != "-":
                        st.write(f"- **阻塞原因**：{str(card.get('blocking_reasons') or '-')}")
                    if str(card.get("thresholds_text") or "-") != "-":
                        st.caption(f"阈值: {str(card.get('thresholds_text') or '')}")
                    next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                    if next_actions:
                        st.write("**下一步建议**")
                        for item in next_actions:
                            st.write(f"- {item}")
            else:
                st.info("当前没有接入研究页的 T轨 手动入口边界说明读板。")

            st.markdown("#### RL 输入边界（只读）")
            rl_input_boundary = view.get("rl_input_boundary") if isinstance(view.get("rl_input_boundary"), dict) else {}
            removed_now = [str(item) for item in list(rl_input_boundary.get("removed_now") or []) if str(item).strip()]
            retained_now = [str(item) for item in list(rl_input_boundary.get("retained_now") or []) if str(item).strip()]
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
            whitelist_rows = list(view.get("whitelist_rows") or [])
            if whitelist_rows:
                st.dataframe(pd.DataFrame(whitelist_rows), use_container_width=True, hide_index=True)
            else:
                st.info("当前没有可展示的白名单研究源。")

            st.markdown("#### 当前不纳入研究页主指标区的 formal-only 来源")
            formal_only_rows = list(view.get("formal_only_rows") or [])
            if formal_only_rows:
                st.dataframe(pd.DataFrame(formal_only_rows), use_container_width=True, hide_index=True)

            st.markdown("#### S3 稳定环境影子摘要")
            stable_shadow = view.get("stable_env_shadow") if isinstance(view.get("stable_env_shadow"), dict) else {}
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("影子状态", str(stable_shadow.get("status") or "-"))
            with s2:
                st.metric("影子提示", str(stable_shadow.get("hint") or "-"))
            with s3:
                st.metric("no_behavior_change", _bool_text(stable_shadow.get("no_behavior_change")))
            st.write(
                f"- **facts_only**：`{_bool_text(stable_shadow.get('facts_only'))}`"
                f"｜**formal_consumers_changed**：`{_bool_text(stable_shadow.get('formal_consumers_changed'))}`"
            )
            st.write(f"- **使用边界**：{str(stable_shadow.get('usage_boundary') or '-')}")

            st.markdown("#### Step C 下一步候选")
            next_apply = (
                view.get("step_c_next_apply_candidate")
                if isinstance(view.get("step_c_next_apply_candidate"), dict)
                else {}
            )
            n1, n2, n3, n4 = st.columns(4)
            with n1:
                st.metric("候选项", str(next_apply.get("field") or "-"))
            with n2:
                st.metric("状态", str(next_apply.get("status") or "-"))
            with n3:
                st.metric("应用路径", str(next_apply.get("apply_path") or "-"))
            with n4:
                st.metric("路径状态", str(next_apply.get("apply_path_status") or "-"))
            if str(next_apply.get("headline") or "").strip():
                st.write(f"- **摘要**：{str(next_apply.get('headline') or '')}")
            if str(next_apply.get("path_human_read") or "").strip():
                st.write(f"- **边界说明**：{str(next_apply.get('path_human_read') or '')}")
            if str(next_apply.get("source_of_truth") or "").strip():
                st.caption(f"原始来源: {str(next_apply.get('source_of_truth') or '')}")

            st.markdown("#### Step C 局部 shadow / system review 摘要")
            step_c_rows = list(view.get("step_c_review_rows") or [])
            if step_c_rows:
                st.dataframe(pd.DataFrame(step_c_rows), use_container_width=True, hide_index=True)
            else:
                st.info("当前没有 Step C system review 可读。")


def _bool_text(value: object) -> str:
    return "true" if bool(value) else "false"


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def _cn_or_na(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "未回填"


def _track_card(phase5_card: dict[str, object], track_id: str) -> dict[str, object]:
    for track_card in list(phase5_card.get("track_cards") or []):
        track_dict = track_card if isinstance(track_card, dict) else {}
        if str(track_dict.get("track_id") or "") == track_id:
            return track_dict
    return {}


def _compact_track_summary(prefix: str, detail: str) -> str:
    text = str(detail or "").strip()
    return f"{prefix}｜{text}" if text else prefix


def _extract_metric(metrics: object, key: str) -> str:
    metric_dict = metrics if isinstance(metrics, dict) else {}
    value = metric_dict.get(key)
    return _cn_or_na(value)


def _phase5_summary_text(card: dict[str, object]) -> str:
    positive_tracks = str(card.get("positive_tracks") or "-")
    decision_hint = str(card.get("decision_hint") or "-")
    if "t_track" in positive_tracks and "still_research_only" in decision_hint:
        return "T轨有正向证据；09:00 自动正式修订已在生产链运行，但这张读板仍只负责说明手动入口边界。"
    if "s_track" in positive_tracks and "r_track" in positive_tracks:
        return "S轨和R轨都有正向研究信号，但还都在研究范围内。"
    return str(card.get("summary_line") or "当前仅提供只读研究结论。")


def _s_track_headline(card: dict[str, object]) -> str:
    promotion_view = str(card.get("promotion_view") or "")
    if promotion_view == "negative_or_no_gain":
        return "长窗未证实收益改善"
    if promotion_view == "positive_research_signal_with_long_window_support":
        return "长窗方向为正，仍属研究态"
    if promotion_view == "positive_research_signal_but_sample_thin":
        return "方向偏正，但样本仍薄"
    if promotion_view == "insufficient_evidence":
        return "证据不足，暂不判断"
    return "研究结论待刷新"


def _d_track_summary_text(card: dict[str, object]) -> str:
    if not card:
        return "当前无 D 轨读板"
    return "只做解释，不直接改仓位。"


def _r_compare_summary_text(card: dict[str, object]) -> str:
    better = _cn_or_na(card.get("candidate_better_count"))
    worse = _cn_or_na(card.get("candidate_worse_count"))
    mixed = _cn_or_na(card.get("candidate_mixed_count"))
    return f"4个交易员里，候选 {better} 个更好、{worse} 个更差、{mixed} 个混合。"


def _build_r_compare_dataframe(compare_rows: list[dict[str, object]]) -> pd.DataFrame:
    rows: list[dict[str, str]] = []
    for row in compare_rows:
        row_dict = row if isinstance(row, dict) else {}
        rows.append(
            {
                "交易员": str(row_dict.get("trader_type") or "-"),
                "基线可用": str(row_dict.get("baseline_available") or "-"),
                "结论": str(row_dict.get("verdict") or "-"),
                "候选收益(含费)": _pretty_metric(
                    row_dict.get("candidate_profitability_after_fee")
                ),
                "基线收益(含费)": _pretty_metric(
                    row_dict.get("baseline_profitability_after_fee")
                ),
                "收益差": _pretty_metric(row_dict.get("delta_profitability_after_fee")),
                "候选风险调整收益": _pretty_metric(
                    row_dict.get("candidate_risk_adjusted_return_mean")
                ),
                "基线风险调整收益": _pretty_metric(
                    row_dict.get("baseline_risk_adjusted_return_mean")
                ),
                "风险调整收益差": _pretty_metric(
                    row_dict.get("delta_risk_adjusted_return_mean")
                ),
                "候选最大回撤": _pretty_metric(row_dict.get("candidate_max_drawdown_mean")),
                "基线最大回撤": _pretty_metric(row_dict.get("baseline_max_drawdown_mean")),
                "回撤差": _pretty_metric(row_dict.get("delta_max_drawdown_mean")),
                "候选胜率": _pretty_metric(row_dict.get("candidate_win_rate_mean")),
                "基线胜率": _pretty_metric(row_dict.get("baseline_win_rate_mean")),
                "胜率差": _pretty_metric(row_dict.get("delta_win_rate_mean")),
                "候选换手成本": _pretty_metric(
                    row_dict.get("candidate_turnover_cost_ratio")
                ),
                "基线换手成本": _pretty_metric(
                    row_dict.get("baseline_turnover_cost_ratio")
                ),
                "换手成本差": _pretty_metric(row_dict.get("delta_turnover_cost_ratio")),
            }
        )
    return pd.DataFrame(rows)


def _pretty_metric(value: object) -> str:
    text = str(value or "").strip()
    if not text or text == "-":
        return "未回填"
    return text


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
    phase5_cards = list(view.get("distribution_phase5_cards") or [])
    phase5_card = phase5_cards[0] if phase5_cards else {}
    s_card = _track_card(phase5_card, "s_track")
    r_result_cards = list(view.get("distribution_r_track_isolated_training_result_cards") or [])
    r_result_card = r_result_cards[0] if r_result_cards else {}
    r_compare_cards = list(view.get("distribution_r_track_baseline_compare_cards") or [])
    r_compare_card = r_compare_cards[0] if r_compare_cards else {}
    t_track_cards = list(view.get("distribution_t_track_pre_review_cards") or [])
    t_track_card = t_track_cards[0] if t_track_cards else {}
    d_track_cards = list(view.get("distribution_d_track_formal_pre_review_cards") or [])
    d_track_card = d_track_cards[0] if d_track_cards else {}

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
            "轨道": "S轨",
            "一句话说明": "研究高风险票该剔除还是降权。",
            "当前结论": _s_track_conclusion(s_card),
            "现在是否进正式": "否，保持研究态",
            "关键结果": _s_track_result_text(s_card),
            "推荐动作": "当前不建议接正式；除非批准新一轮更窄、更严的扩样研究。",
        },
        {
            "轨道": "R轨",
            "一句话说明": "研究出货风险特征值不值得喂给RL。",
            "当前结论": _r_track_conclusion(r_result_card),
            "现在是否进正式": "否，冻结在研究态",
            "关键结果": _r_track_result_text(r_result_card, r_compare_card),
            "推荐动作": "当前冻结，不推进 formal candidate，也不推进 stable-only 路线。",
        },
        {
            "轨道": "D轨",
            "一句话说明": "研究出货风险能否帮助解释减仓与退出。",
            "当前结论": "解释价值成立，但只保留解释层。",
            "现在是否进正式": "否，不直接改仓位",
            "关键结果": _d_track_result_text(d_track_card),
            "推荐动作": "继续只读解释，不接正式 held / exit 执行链。",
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


def _s_track_conclusion(card: dict[str, object]) -> str:
    promotion_view = str(card.get("promotion_view") or "")
    if promotion_view == "negative_or_no_gain":
        return "长窗没有证实整体收益改善。"
    if promotion_view == "positive_research_signal_with_long_window_support":
        return "方向偏正，但仍停留在研究态。"
    if promotion_view == "positive_research_signal_but_sample_thin":
        return "方向偏正，但样本还不厚。"
    if card:
        return "当前只读到研究信号，暂不建议下正式结论。"
    return "当前未读到最新 S轨 卡。"


def _s_track_result_text(card: dict[str, object]) -> str:
    if not card:
        return "未读到最新结果。"
    summary = str(card.get("summary_line") or "").strip()
    metrics = str(card.get("metrics_text") or "").strip()
    return _fixed_result_text(
        "研究结果",
        summary or "已读到 S轨 卡，但没有摘要。",
        "长窗指标",
        metrics if metrics and metrics != "-" else "未回填",
    )


def _r_track_conclusion(card: dict[str, object]) -> str:
    if not card:
        return "当前未读到最新 R轨 结果卡。"
    if str(card.get("formal_use_allowed") or "").lower() == "true":
        return "结果允许正式使用。"
    return "真实训练没有证成可上线价值。"


def _r_track_result_text(result_card: dict[str, object], compare_card: dict[str, object]) -> str:
    summary = str(result_card.get("summary_line") or "").strip()
    compare_text = "未回填"
    if compare_card:
        better = str(compare_card.get("candidate_better_count") or "0")
        worse = str(compare_card.get("candidate_worse_count") or "0")
        mixed = str(compare_card.get("candidate_mixed_count") or "0")
        compared = str(compare_card.get("traders_compared") or "-")
        compare_text = f"{compared}个交易员里，更好{better}个、更差{worse}个、混合{mixed}个。"
    if not result_card and not compare_card:
        return "未读到最新结果。"
    return _fixed_result_text("训练结论", summary or "已读到 R轨 卡，但没有摘要。", "同窗对比", compare_text)


def _d_track_result_text(card: dict[str, object]) -> str:
    if not card:
        return "未读到最新结果。"
    summary = str(card.get("summary_line") or "").strip()
    latest_compare = str(card.get("latest_compare_text") or "").strip()
    medium_hint = str(card.get("medium_hint_text") or "").strip()
    supplement = latest_compare if latest_compare and latest_compare != "-" else medium_hint if medium_hint and medium_hint != "-" else "未回填"
    return _fixed_result_text("解释结果", summary or "已读到 D轨 卡，但没有摘要。", "对比补充", supplement)


def render_rl_research_page() -> None:
    page = RlResearchPage()
    page.render()


__all__ = ["RlResearchPage", "render_rl_research_page"]
