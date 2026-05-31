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

    def render_content(self) -> None:
        st.warning("这里只看研究链 / shadow / system-review，只读展示，不代表当天正式交易结论。")
        view = build_rl_research_view_model()
        case_meta = view.get("case_meta") if isinstance(view.get("case_meta"), dict) else {}

        st.write(f"- **状态**：`{str(view.get('status') or '-')}`")
        st.write(f"- **生成时间**：`{str(view.get('generated_at') or '-')}`")
        st.write(f"- **案例日期**：`{str(case_meta.get('as_of_date') or '-')}`")
        st.write(f"- **来源车道**：`{str(case_meta.get('source_lane') or '-')}`")
        st.write(f"- **facts_only**：`{str(bool(case_meta.get('facts_only'))).lower()}`")

        st.markdown("### 显式白名单来源")
        whitelist_rows = list(view.get("whitelist_rows") or [])
        if whitelist_rows:
            st.dataframe(pd.DataFrame(whitelist_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的白名单研究源。")

        st.markdown("### 当前不纳入研究页主指标区的 formal-only 来源")
        formal_only_rows = list(view.get("formal_only_rows") or [])
        if formal_only_rows:
            st.dataframe(pd.DataFrame(formal_only_rows), use_container_width=True, hide_index=True)

        st.markdown("### S3 稳定环境影子摘要")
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

        st.markdown("### Step C 下一步候选")
        next_apply = (
            view.get("step_c_next_apply_candidate")
            if isinstance(view.get("step_c_next_apply_candidate"), dict)
            else {}
        )
        n1, n2, n3, n4 = st.columns(4)
        with n1:
            st.metric("候选字段", str(next_apply.get("field") or "-"))
        with n2:
            st.metric("状态", str(next_apply.get("status") or "-"))
        with n3:
            st.metric("apply_path", str(next_apply.get("apply_path") or "-"))
        with n4:
            st.metric("路径状态", str(next_apply.get("apply_path_status") or "-"))
        if str(next_apply.get("headline") or "").strip():
            st.write(f"- **摘要**：{str(next_apply.get('headline') or '')}")
        if str(next_apply.get("path_human_read") or "").strip():
            st.write(f"- **边界说明**：{str(next_apply.get('path_human_read') or '')}")
        if str(next_apply.get("source_of_truth") or "").strip():
            st.caption(f"source_of_truth: {str(next_apply.get('source_of_truth') or '')}")

        st.markdown("### Step C 局部 shadow / system review 摘要")
        step_c_rows = list(view.get("step_c_review_rows") or [])
        if step_c_rows:
            st.dataframe(pd.DataFrame(step_c_rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前没有 Step C system review 可读。")

        st.markdown("### offline compare 只读对照")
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

        st.markdown("### Phase 5 分轨门槛读板（只读）")
        phase5_cards = list(view.get("distribution_phase5_cards") or [])
        if phase5_cards:
            for card in phase5_cards:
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
                    f"- **formal_promotion_allowed**：`{_bool_text(card.get('formal_promotion_allowed'))}`"
                    f"｜**decision_hint**：`{str(card.get('decision_hint') or '-')}`"
                )
                if str(card.get("caution_tracks") or "-") != "-":
                    st.write(f"- **caution_tracks**：{str(card.get('caution_tracks') or '-')}")
                if str(card.get("ready_for_manual_review_tracks") or "-") != "-":
                    st.write(
                        f"- **ready_for_manual_review_tracks**："
                        f"{str(card.get('ready_for_manual_review_tracks') or '-')}"
                    )
                for track_card in list(card.get("track_cards") or []):
                    st.write(
                        f"- **{str(track_card.get('track_id') or '-')}**"
                        f"｜status=`{str(track_card.get('status') or '-')}`"
                        f"｜promotion_view=`{str(track_card.get('promotion_view') or '-')}`"
                    )
                    if str(track_card.get("summary_line") or "").strip():
                        st.caption(str(track_card.get("summary_line") or ""))
                    if str(track_card.get("metrics_text") or "").strip() and str(track_card.get("metrics_text") or "-") != "-":
                        st.caption(f"metrics: {str(track_card.get('metrics_text') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 Phase 5 分轨门槛读板。")

        st.markdown("### R轨 isolated ablation pre-review（只读）")
        r_pre_review_cards = list(view.get("distribution_r_track_pre_review_cards") or [])
        if r_pre_review_cards:
            for card in r_pre_review_cards:
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("review_status", str(card.get("review_status") or "-"))
                with c2:
                    st.metric(
                        "ready_for_isolated_ablation_design",
                        str(card.get("ready_for_isolated_ablation_design") or False).lower(),
                    )
                with c3:
                    st.metric("status", str(card.get("status") or "-"))
                if str(card.get("summary_line") or "").strip():
                    st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                st.write(f"- **recommended_feature_pack**：{str(card.get('recommended_feature_pack') or '-')}")
                st.write(f"- **deferred_features**：{str(card.get('deferred_features') or '-')}")
                if str(card.get("blocking_reasons") or "-") != "-":
                    st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                if str(card.get("feature_rows_text") or "-") != "-":
                    st.caption(f"feature_rows: {str(card.get('feature_rows_text') or '')}")
                if str(card.get("thresholds_text") or "-") != "-":
                    st.caption(f"thresholds: {str(card.get('thresholds_text') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 R轨 isolated ablation pre-review。")

        st.markdown("### R轨 no-write ablation 代理读板（只读）")
        r_no_write_cards = list(view.get("distribution_r_track_no_write_ablation_cards") or [])
        if r_no_write_cards:
            for card in r_no_write_cards:
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("verdict", str(card.get("verdict_status") or "-"))
                with c2:
                    st.metric(
                        "worth_isolated_training_experiment",
                        str(card.get("worth_isolated_training_experiment") or False).lower(),
                    )
                with c3:
                    st.metric(
                        "formal_ablation_result",
                        str(card.get("readout_is_formal_ablation_result") or False).lower(),
                    )
                if str(card.get("summary_line") or "").strip():
                    st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                st.write(f"- **recommended_feature_pack**：{str(card.get('recommended_feature_pack') or '-')}")
                st.write(f"- **deferred_features**：{str(card.get('deferred_features') or '-')}")
                if str(card.get("blocking_reasons") or "-") != "-":
                    st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                st.write(
                    f"- **training_started**：`{str(card.get('training_started') or False).lower()}`"
                    f"｜**runtime_profile_registered**：`{str(card.get('runtime_profile_registered') or False).lower()}`"
                    f"｜**formal_observation_changed**：`{str(card.get('formal_observation_changed') or False).lower()}`"
                )
                if str(card.get("metrics_text") or "-") != "-":
                    st.caption(f"metrics: {str(card.get('metrics_text') or '')}")
                if str(card.get("must_not_read_as") or "-") != "-":
                    st.caption(f"must_not_read_as: {str(card.get('must_not_read_as') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 R轨 no-write ablation 代理读板。")

        st.markdown("### R轨 isolated training spec review（只读）")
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

        st.markdown("### R轨 isolated training result readout（只读）")
        r_result_cards = list(view.get("distribution_r_track_isolated_training_result_cards") or [])
        if r_result_cards:
            for card in r_result_cards:
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    st.metric("status", str(card.get("status") or "-"))
                with c2:
                    st.metric(
                        "ready_for_manual_result_review",
                        str(card.get("ready_for_manual_result_review") or False).lower(),
                    )
                with c3:
                    st.metric(
                        "ready_for_expansion_discussion",
                        str(card.get("ready_for_expansion_discussion") or False).lower(),
                    )
                with c4:
                    st.metric("formal_use_allowed", str(card.get("formal_use_allowed") or False).lower())
                if str(card.get("summary_line") or "").strip():
                    st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                st.write(
                    f"- **usage_boundary**：`{str(card.get('usage_boundary') or '-')}`"
                    f"｜**claim_boundary**：`{str(card.get('claim_boundary') or '-')}`"
                    f"｜**review_status**：`{str(card.get('review_status') or '-')}`"
                )
                st.write(
                    f"- **requested_traders**：{str(card.get('requested_traders') or '-')}"
                    f"｜**completed_traders**：{str(card.get('completed_traders') or '-')}"
                    f"｜**failed_traders**：{str(card.get('failed_traders') or '-')}"
                )
                st.write(
                    f"- **minimum_pass_traders**：{str(card.get('minimum_pass_traders') or '-')}"
                    f"｜**isolation_breach_traders**：{str(card.get('isolation_breach_traders') or '-')}"
                )
                st.caption(
                    f"completed={str(card.get('completed_trader_count') or '0')}"
                    f"｜failed={str(card.get('failed_trader_count') or '0')}"
                    f"｜minimum_pass={str(card.get('minimum_pass_trader_count') or '0')}"
                )
                if str(card.get("blocking_reasons") or "-") != "-":
                    st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                trader_rows = list(card.get("trader_rows") or [])
                if trader_rows:
                    st.dataframe(pd.DataFrame(trader_rows), use_container_width=True, hide_index=True)
                if str(card.get("must_not_read_as") or "-") != "-":
                    st.caption(f"must_not_read_as: {str(card.get('must_not_read_as') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 R轨 isolated training result readout。")

        st.markdown("### D轨 formal pre-review（只读）")
        d_pre_review_cards = list(view.get("distribution_d_track_formal_pre_review_cards") or [])
        if d_pre_review_cards:
            for card in d_pre_review_cards:
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    st.metric("review_status", str(card.get("review_status") or "-"))
                with c2:
                    st.metric(
                        "ready_for_manual_formal_review",
                        str(card.get("ready_for_manual_formal_review") or False).lower(),
                    )
                with c3:
                    st.metric(
                        "manual_signoff_required",
                        str(card.get("manual_signoff_required") or False).lower(),
                    )
                with c4:
                    st.metric("推荐边界", str(card.get("recommended_usage_boundary") or "-"))
                if str(card.get("summary_line") or "").strip():
                    st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                if str(card.get("blocking_reasons") or "-") != "-":
                    st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                if str(card.get("thresholds_text") or "-") != "-":
                    st.caption(f"thresholds: {str(card.get('thresholds_text') or '')}")
                if str(card.get("latest_compare_text") or "-") != "-":
                    st.caption(f"latest_compare: {str(card.get('latest_compare_text') or '')}")
                if str(card.get("medium_hint_text") or "-") != "-":
                    st.caption(f"medium_hint: {str(card.get('medium_hint_text') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 D轨 formal pre-review。")

        st.markdown("### T轨 正式化前复核（只读）")
        pre_review_cards = list(view.get("distribution_t_track_pre_review_cards") or [])
        if pre_review_cards:
            for card in pre_review_cards:
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    st.metric("review_status", str(card.get("review_status") or "-"))
                with c2:
                    st.metric("推荐边界", str(card.get("recommended_usage_boundary") or "-"))
                with c3:
                    st.metric("formal_candidate_ready", str(card.get("formal_candidate_ready") or False).lower())
                with c4:
                    st.metric("manual_signoff_required", str(card.get("manual_signoff_required") or False).lower())
                if str(card.get("summary_line") or "").strip():
                    st.write(f"- **摘要**：{str(card.get('summary_line') or '')}")
                st.write(
                    f"- **formal_active_ready**：`{str(card.get('formal_active_ready') or False).lower()}`"
                    f"｜**candidate_preview_status**：`{str(card.get('candidate_preview_status') or '-')}`"
                    f"｜**candidate_preview_adjustment_status**：`{str(card.get('candidate_preview_adjustment_status') or '-')}`"
                )
                st.write(
                    f"- **candidate_preview_default_boundary**：`{str(card.get('candidate_preview_default_boundary') or '-')}`"
                    f"｜**active_preview_status**：`{str(card.get('active_preview_status') or '-')}`"
                    f"｜**active_preview_adjustment_status**：`{str(card.get('active_preview_adjustment_status') or '-')}`"
                )
                if str(card.get("candidate_preview_fact_path") or "").strip():
                    st.write(f"- **candidate_preview_fact_path**：`{str(card.get('candidate_preview_fact_path') or '')}`")
                if str(card.get("candidate_preview_fact_snapshot_path") or "").strip():
                    st.write(
                        f"- **candidate_preview_fact_snapshot_path**：`{str(card.get('candidate_preview_fact_snapshot_path') or '')}`"
                    )
                if str(card.get("active_preview_fact_path") or "").strip():
                    st.write(f"- **active_preview_fact_path**：`{str(card.get('active_preview_fact_path') or '')}`")
                if str(card.get("active_preview_fact_snapshot_path") or "").strip():
                    st.write(
                        f"- **active_preview_fact_snapshot_path**：`{str(card.get('active_preview_fact_snapshot_path') or '')}`"
                    )
                if str(card.get("blocking_reasons") or "-") != "-":
                    st.write(f"- **blocking_reasons**：{str(card.get('blocking_reasons') or '-')}")
                if str(card.get("thresholds_text") or "-") != "-":
                    st.caption(f"thresholds: {str(card.get('thresholds_text') or '')}")
                next_actions = [str(item) for item in list(card.get("next_actions") or []) if str(item).strip()]
                if next_actions:
                    st.write("**下一步建议**")
                    for item in next_actions:
                        st.write(f"- {item}")
        else:
            st.info("当前没有接入研究页的 T轨 正式化前复核读板。")

        st.markdown("### RL 输入边界（只读）")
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


def _bool_text(value: object) -> str:
    return "true" if bool(value) else "false"


def render_rl_research_page() -> None:
    page = RlResearchPage()
    page.render()


__all__ = ["RlResearchPage", "render_rl_research_page"]
