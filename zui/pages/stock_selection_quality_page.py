"""
文件路径：zui/pages/stock_selection_quality_page.py
文件名：stock_selection_quality_page.py
文件职责：
- 在 UI 中展示 ICIR / 选股质量快照；
- 让用户直接看到“今天候选池为什么强/弱”的关键信号，而不是只看最终收益。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.system_tools_data_service import build_stock_selection_quality_view_model


class StockSelectionQualityPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="stock_selection_quality", title="🧪 ICIR 选股质量")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "这页回答的是：候选股排序本身有没有信息含量。人话：先看这里，能更快判断是上游选股弱，还是下游执行弱。"
        )
        view = build_stock_selection_quality_view_model()
        status = str(view.get("status") or "")
        st.write(f"- **状态**：`{status}`")
        st.write(f"- **来源文件**：`{str(view.get('path') or '')}`")
        st.write(f"- **周度汇总文件**：`{str(view.get('weekly_rollup_path') or '')}`")
        st.write(f"- **市场环境切片文件**：`{str(view.get('regime_slice_path') or '')}`")
        st.write(f"- **因子治理文件**：`{str(view.get('factor_governance_path') or '')}`")
        st.write(f"- **选股修复报告文件**：`{str(view.get('selector_quality_repair_path') or '')}`")

        if status != "ready":
            st.warning("当前还没有可展示的 `ICIR` 结果快照。先完成一次正式 LGBM 训练后，再回来看这里。")
            return

        st.write(f"- **快照日期**：`{str(view.get('as_of_date') or '')}`")
        st.write(f"- **窗口范围**：`{str(view.get('window_start') or '')}` → `{str(view.get('window_end') or '')}`")
        st.write(f"- **训练 profile**：`{str(view.get('training_profile_id') or '')}`")
        st.write(f"- **特征版本**：`{str(view.get('feature_set_version') or '')}`")
        st.write(
            f"- **特征版本属性**：`{str(view.get('feature_set_lifecycle') or 'unknown')}`"
            f"（history_only={bool(view.get('feature_set_history_only'))}）"
        )
        st.write(f"- **标签版本**：`{str(view.get('label_family_version') or '')}`")
        st.write(f"- **快照来源**：`{str(view.get('source') or '')}`")
        st.write(f"- **执行方式**：`{str(view.get('execution_mode') or '')}`")
        source_human_summary = dict(view.get("source_human_summary") or {})
        canonical_horizons = list(view.get("canonical_horizons") or [])
        available_horizons = list(view.get("available_horizons") or [])
        missing_horizons = list(view.get("missing_horizons") or [])
        if source_human_summary:
            st.info(
                "这份快照怎么读："
                f"\n- 来源类型：`{str(source_human_summary.get('source_label') or '')}`"
                f"\n- 它主要回答：{str(source_human_summary.get('primary_question') or '')}"
                f"\n- 使用建议：{str(source_human_summary.get('usage_hint') or '')}"
                f"\n- 特征组说明：{str(source_human_summary.get('feature_group_hint') or '')}"
                f"\n- Horizon 边界：{str(source_human_summary.get('horizon_hint') or '')}"
            )
        if canonical_horizons:
            st.write(f"- **正式 horizon**：`{', '.join(str(x) for x in canonical_horizons)}`")
        if available_horizons:
            st.write(f"- **本次实际有样本的 horizon**：`{', '.join(str(x) for x in available_horizons)}`")
        if missing_horizons:
            st.warning(
                "本次 latest 暂缺部分 horizon："
                f"`{', '.join(str(x) for x in missing_horizons)}`。"
                "人话：通常是未来收益窗口还没走满、sample_days 不够，不表示这些 horizon 已下线。"
            )

        traders = list(view.get("traders") or [])
        horizons = list(view.get("horizons") or [])
        feature_groups = list(view.get("feature_groups") or [])
        weekly_rollup_rows = list(view.get("weekly_rollup_rows") or [])
        weekly_rollup_windows = list(view.get("weekly_rollup_windows") or [])
        weekly_rollup_summary = dict(view.get("weekly_rollup_summary") or {})
        regime_slice_rows = list(view.get("regime_slice_rows") or [])
        regime_slice_kinds = list(view.get("regime_slice_kinds") or [])
        regime_slice_summary = dict(view.get("regime_slice_summary") or {})
        factor_governance_groups = list(view.get("factor_governance_groups") or [])
        factor_governance_details = list(view.get("factor_governance_details") or [])
        factor_governance_summary = dict(view.get("factor_governance_summary") or {})
        factor_governance_human_summary = dict(view.get("factor_governance_human_summary") or {})
        intervention_summary = dict(view.get("intervention_summary") or {})
        metadata = dict(view.get("metadata") or {})

        if intervention_summary:
            st.markdown("### 人工介入提示")
            severity = str(intervention_summary.get("severity") or "info").strip().lower()
            title = str(intervention_summary.get("title") or "").strip()
            summary = str(intervention_summary.get("summary") or "").strip()
            body = "\n".join([part for part in [title, summary] if part])
            if severity == "error":
                st.error(body or "当前建议人工介入修 selector。")
            elif severity == "warning":
                st.warning(body or "当前建议尽快人工介入排查 selector。")
            else:
                st.success(body or "当前没有看到明显的 selector 介入信号。")
            for item in list(intervention_summary.get("reasons") or []):
                if str(item or "").strip():
                    st.write(f"- {str(item)}")
            next_actions = [str(item) for item in list(intervention_summary.get("next_actions") or []) if str(item or "").strip()]
            if next_actions:
                st.info("建议下一步：\n- " + "\n- ".join(next_actions))

        if traders:
            st.markdown("### Trader 摘要")
            st.dataframe(pd.DataFrame(traders), use_container_width=True, hide_index=True)

        if horizons:
            st.markdown("### Horizon 摘要")
            horizon_df = pd.DataFrame(horizons)
            preferred_cols = [
                "trader_type",
                "horizon",
                "rank_ic_mean",
                "ic_ir",
                "positive_rate",
                "coverage",
                "sample_days",
                "decile_spread",
                "topk_avg_return",
                "topk_q10_return",
                "topk_max_loss",
            ]
            cols = [c for c in preferred_cols if c in horizon_df.columns]
            st.dataframe(horizon_df[cols], use_container_width=True, hide_index=True)

        if feature_groups:
            st.markdown("### 特征组 IC")
            group_df = pd.DataFrame(feature_groups)
            preferred_cols = [
                "trader_type",
                "horizon",
                "group_name",
                "feature_count",
                "rank_ic_mean",
                "ic_ir",
                "positive_rate",
            ]
            cols = [c for c in preferred_cols if c in group_df.columns]
            st.dataframe(group_df[cols], use_container_width=True, hide_index=True)
        else:
            reason = str(metadata.get("feature_group_ic_unavailable_reason") or "").strip()
            if reason:
                st.info(
                    "当前快照没有“特征组 IC”表。"
                    f"原因：`{reason}`。人话：这次结果能回答“排序有没有用”，但还不能拆到“哪组特征贡献最大”。"
                )

        st.markdown("### 周度汇总")
        st.write(f"- **周度汇总状态**：`{str(view.get('weekly_rollup_status') or 'missing')}`")
        if weekly_rollup_summary:
            lane_counts = dict(weekly_rollup_summary.get("lane_snapshot_counts") or {})
            st.write(f"- **纳入快照数**：`{int(weekly_rollup_summary.get('included_snapshot_count') or 0)}`")
            st.write(f"- **真实周度快照数**：`{int(lane_counts.get('real_weekly') or 0)}`")
            st.write(f"- **回放周度快照数**：`{int(lane_counts.get('replay_weekly') or 0)}`")
        if weekly_rollup_windows:
            st.markdown("#### 4/12/24 周窗口汇总")
            window_df = pd.DataFrame(weekly_rollup_windows)
            preferred_cols = [
                "lane_label",
                "trader_type",
                "horizon",
                "weeks_requested",
                "weeks_used",
                "avg_rank_ic_mean",
                "avg_ic_ir",
                "avg_decile_spread",
                "avg_topk_avg_return",
                "avg_topk_q10_return",
                "worst_topk_max_loss",
                "total_sample_days",
                "latest_week_end",
            ]
            cols = [c for c in preferred_cols if c in window_df.columns]
            st.dataframe(window_df[cols], use_container_width=True, hide_index=True)
        if weekly_rollup_rows:
            st.markdown("#### 周度明细")
            weekly_df = pd.DataFrame(weekly_rollup_rows)
            preferred_cols = [
                "lane_label",
                "week_key",
                "trader_type",
                "horizon",
                "snapshot_count",
                "sample_days_total",
                "rank_ic_mean",
                "ic_ir",
                "decile_spread",
                "topk_avg_return",
                "worst_topk_max_loss",
                "latest_as_of_date",
            ]
            cols = [c for c in preferred_cols if c in weekly_df.columns]
            st.dataframe(weekly_df[cols], use_container_width=True, hide_index=True)

        st.markdown("### 市场环境切片")
        st.write(f"- **切片状态**：`{str(view.get('regime_slice_status') or 'missing')}`")
        if regime_slice_summary:
            st.write(f"- **纳入快照数**：`{int(regime_slice_summary.get('included_snapshot_count') or 0)}`")
            st.write(f"- **去重后快照数**：`{int(regime_slice_summary.get('deduped_snapshot_count') or 0)}`")
            st.write(f"- **切片行数**：`{int(regime_slice_summary.get('slice_row_count') or 0)}`")
        if regime_slice_kinds:
            st.markdown("#### 切片维度摘要")
            kind_df = pd.DataFrame(regime_slice_kinds)
            preferred_cols = [
                "slice_kind_label",
                "slice_value_count",
                "row_count",
                "avg_rank_ic_mean",
                "avg_ic_ir",
                "slice_values",
            ]
            cols = [c for c in preferred_cols if c in kind_df.columns]
            st.dataframe(kind_df[cols], use_container_width=True, hide_index=True)
        if regime_slice_rows:
            st.markdown("#### 切片明细")
            regime_df = pd.DataFrame(regime_slice_rows)
            preferred_cols = [
                "slice_kind_label",
                "slice_value",
                "trader_type",
                "horizon",
                "snapshot_count",
                "sample_days_total",
                "rank_ic_mean",
                "ic_ir",
                "decile_spread",
                "topk_avg_return",
                "topk_q10_return",
                "worst_topk_max_loss",
                "latest_as_of_date",
            ]
            cols = [c for c in preferred_cols if c in regime_df.columns]
            st.dataframe(regime_df[cols], use_container_width=True, hide_index=True)

        st.markdown("### 因子治理只读")
        st.write(f"- **治理状态**：`{str(view.get('factor_governance_status') or 'missing')}`")
        if factor_governance_summary:
            st.write(f"- **特征组观测快照数**：`{int(factor_governance_summary.get('feature_group_snapshot_count') or 0)}`")
            st.write(f"- **治理汇总组数**：`{int(factor_governance_summary.get('group_rollup_count') or 0)}`")
            st.write(f"- **边界说明**：{str(factor_governance_summary.get('claim_boundary') or '')}")
        if factor_governance_human_summary:
            st.markdown("#### 人话速览")
            headline = str(factor_governance_human_summary.get("headline") or "").strip()
            if headline:
                st.write(f"- **摘要**：{headline}")
            for item in list(factor_governance_human_summary.get("quick_takeaways") or []):
                if str(item or "").strip():
                    st.write(f"- {str(item)}")
            keep_groups = list(factor_governance_human_summary.get("keep_observe_groups") or [])
            data_groups = list(factor_governance_human_summary.get("data_attention_groups") or [])
            risk_groups = list(factor_governance_human_summary.get("risk_groups") or [])
            if keep_groups:
                keep_names = "、".join(str(item.get("group_name") or "") for item in keep_groups if str(item.get("group_name") or ""))
                if keep_names:
                    st.success(f"继续观察优先：{keep_names}")
            if data_groups:
                data_names = "、".join(str(item.get("group_name") or "") for item in data_groups if str(item.get("group_name") or ""))
                if data_names:
                    st.info(f"先补数据优先：{data_names}")
            if risk_groups:
                risk_names = "、".join(str(item.get("group_name") or "") for item in risk_groups if str(item.get("group_name") or ""))
                if risk_names:
                    st.warning(f"优先排查：{risk_names}")
        if factor_governance_groups:
            st.markdown("#### 特征组治理汇总")
            group_df = pd.DataFrame(factor_governance_groups)
            preferred_cols = [
                "group_name",
                "detail_row_count",
                "avg_rank_ic_mean",
                "avg_ic_ir",
                "avg_latest_rank_ic_mean",
                "registry_feature_count_total",
                "registry_enabled_by_default_count",
                "readonly_governance_code",
                "latest_as_of_date",
            ]
            cols = [c for c in preferred_cols if c in group_df.columns]
            st.dataframe(group_df[cols], use_container_width=True, hide_index=True)
        if factor_governance_details:
            st.markdown("#### 特征组治理明细")
            detail_df = pd.DataFrame(factor_governance_details)
            preferred_cols = [
                "group_name",
                "trader_type",
                "horizon",
                "snapshot_count",
                "avg_rank_ic_mean",
                "avg_ic_ir",
                "latest_rank_ic_mean",
                "registry_feature_count_total",
                "readonly_governance_code",
                "readonly_governance_advice",
                "latest_as_of_date",
            ]
            cols = [c for c in preferred_cols if c in detail_df.columns]
            st.dataframe(detail_df[cols], use_container_width=True, hide_index=True)

        with st.expander("查看原始快照 JSON", expanded=False):
            st.json(view.get("raw") or {})


def render_stock_selection_quality_page() -> None:
    page = StockSelectionQualityPage()
    page.render()


__all__ = ["StockSelectionQualityPage", "render_stock_selection_quality_page"]
