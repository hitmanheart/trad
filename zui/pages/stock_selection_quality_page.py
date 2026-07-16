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
from zui.pages.structure_intent_display import render_structure_intent_summary
from zui.services.system_tools_data_service import build_stock_selection_quality_view_model

DISPLAY_COLUMN_MAP = {
    "rank": "排名",
    "weighted_total_score": "综合得分",
    "weighted_top10_avg_return": "加权Top10平均收益",
    "weighted_status": "收益层状态",
    "breadth_status": "广度状态",
    "pool_status": "股票池状态",
    "weighted_money_layer_status": "收益层状态",
    "pool_health_layer_status": "股票池状态",
    "scope_id": "范围方案",
    "excluded_group_count": "排除特征组数",
    "excluded_feature_count": "排除特征数",
    "fit_reason": "适配原因",
    "expected_money_improvement": "预期收益改善",
    "risk_guardrail": "风险护栏",
    "cache_key": "缓存键",
    "size_gb": "缓存大小GB",
    "size_bytes": "缓存大小字节",
    "horizon": "持有窗口",
    "rank_ic_mean": "排序IC均值",
    "ic_ir": "IC稳定度",
    "positive_rate": "正向占比",
    "coverage": "覆盖率",
    "sample_days": "样本天数",
    "candidate_pool_avg_return": "候选池平均收益",
    "top_decile_avg_return": "Top10%平均收益",
    "top_decile_positive_rate": "Top10%正收益率",
    "top_decile_avg_max_drawdown": "Top10%平均最大回撤",
    "top_decile_excess_vs_candidate_pool": "Top10%相对候选池超额",
    "top_decile_turnover_rate": "Top10%换手率",
    "decile_spread": "十档收益差",
    "topk_avg_return": "TopK平均收益",
    "topk_positive_rate": "TopK正收益率",
    "topk_avg_max_drawdown": "TopK平均最大回撤",
    "topk_excess_vs_candidate_pool": "TopK相对候选池超额",
    "topk_turnover_rate": "TopK换手率",
    "topk_q10_return": "TopK较差分位收益",
    "topk_max_loss": "TopK最大亏损",
    "group_name": "特征组",
    "feature_count": "特征数",
    "lane_label": "样本通道",
    "weeks_requested": "请求周数",
    "weeks_used": "实际使用周数",
    "avg_rank_ic_mean": "平均排序IC(avg_rank_ic_mean)",
    "avg_ic_ir": "平均IC稳定度(avg_ic_ir)",
    "avg_decile_spread": "平均十档收益差(avg_decile_spread)",
    "avg_topk_avg_return": "平均TopK收益(avg_topk_avg_return)",
    "avg_topk_q10_return": "平均较差分位收益(avg_topk_q10_return)",
    "worst_topk_max_loss": "最差TopK最大亏损(worst_topk_max_loss)",
    "total_sample_days": "总样本天数",
    "latest_week_end": "最近周结束日",
    "week_key": "周标识",
    "snapshot_count": "快照数",
    "sample_days_total": "样本天数合计",
    "latest_as_of_date": "最近快照日期",
    "slice_kind_label": "切片维度",
    "slice_value_count": "切片取值数",
    "row_count": "行数",
    "slice_values": "切片取值",
    "slice_value": "切片取值",
    "detail_row_count": "明细行数",
    "avg_latest_rank_ic_mean": "最近排序IC均值(avg_latest_rank_ic_mean)",
    "registry_feature_count_total": "登记特征总数",
    "registry_enabled_by_default_count": "默认启用特征数",
    "readonly_governance_code": "治理代码",
    "readonly_governance_advice": "治理建议",
}


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "-"


def _bool_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    key = str(value or "").strip().lower()
    if key in {"true", "1", "yes", "y", "是"}:
        return "是"
    if key in {"false", "0", "no", "n", "否", "-", ""}:
        return "否"
    return "是" if bool(value) else "否"


def _status_text(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "ready": "就绪",
        "ok": "正常",
        "missing": "缺失",
        "unknown": "未知",
        "review_required": "需复核",
        "weighted_money_ready": "加权收益层已就绪",
        "history_only": "仅历史回放",
    }
    return mapping.get(key, _text_or_dash(value))


def _as_json_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            return {}
        result[key] = item
    return result


def _as_json_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_or_zero(value: object) -> int:
    if not isinstance(value, int | float | str):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _float_or_zero(value: object) -> float:
    if not isinstance(value, int | float | str):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _pct_or_dash(value: object) -> str:
    if not isinstance(value, int | float):
        return "未产出"
    return f"{float(value):.2%}"


def _json_group_names(rows: list[object]) -> str:
    names: list[str] = []
    for item in rows:
        name = str(_as_json_dict(item).get("group_name") or "").strip()
        if name:
            names.append(name)
    return "、".join(names)


def _rename_trader_column(df: pd.DataFrame) -> pd.DataFrame:
    if "trader_type" in df.columns:
        return df.rename(columns={"trader_type": "Trader"})
    return df


def _display_df(df: pd.DataFrame) -> pd.DataFrame:
    renamed = _rename_trader_column(df)
    mapping = {col: DISPLAY_COLUMN_MAP[col] for col in renamed.columns if col in DISPLAY_COLUMN_MAP}
    return renamed.rename(columns=mapping)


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
        st.info(
            "这页回答的是：候选股排序本身有没有信息含量。先看这里，能更快判断是上游选股弱，还是下游执行弱。"
        )
        view = build_stock_selection_quality_view_model()
        status = str(view.get("status") or "")
        st.write(f"- **状态**：`{_status_text(status)}`")
        st.write(f"- **来源文件**：`{_text_or_dash(view.get('path'))}`")
        st.write(f"- **周度汇总文件**：`{_text_or_dash(view.get('weekly_rollup_path'))}`")
        st.write(f"- **市场环境切片文件**：`{_text_or_dash(view.get('regime_slice_path'))}`")
        st.write(f"- **因子治理文件**：`{_text_or_dash(view.get('factor_governance_path'))}`")
        st.write(f"- **选股修复报告文件**：`{_text_or_dash(view.get('selector_quality_repair_path'))}`")

        if status != "ready":
            st.warning("当前还没有可展示的 `ICIR` 结果快照。先完成一次正式 LGBM 训练后，再回来看这里。")
            return

        st.write(f"- **快照日期**：`{_text_or_dash(view.get('as_of_date'))}`")
        st.write(f"- **窗口范围**：`{_text_or_dash(view.get('window_start'))}` → `{_text_or_dash(view.get('window_end'))}`")
        st.write(f"- **训练档案**：`{_text_or_dash(view.get('training_profile_id'))}`")
        st.write(f"- **特征版本**：`{_text_or_dash(view.get('feature_set_version'))}`")
        st.write(
            f"- **特征版本属性**：`{_status_text(view.get('feature_set_lifecycle') or 'unknown')}`"
            f"（仅历史回放专用 history_only={_bool_text(view.get('feature_set_history_only'))}）"
        )
        st.write(f"- **标签版本**：`{_text_or_dash(view.get('label_family_version'))}`")
        st.write(f"- **快照来源**：`{_text_or_dash(view.get('source'))}`")
        st.write(f"- **执行方式**：`{_text_or_dash(view.get('execution_mode'))}`")
        source_human_summary = _as_json_dict(view.get("source_human_summary"))
        canonical_horizons = _as_json_list(view.get("canonical_horizons"))
        available_horizons = _as_json_list(view.get("available_horizons"))
        missing_horizons = _as_json_list(view.get("missing_horizons"))
        metadata = _as_json_dict(view.get("metadata"))
        if source_human_summary:
            st.info(
                "这份快照怎么读："
                f"\n- 来源类型：`{str(source_human_summary.get('source_label') or '')}`"
                f"\n- 它主要回答：{str(source_human_summary.get('primary_question') or '')}"
                f"\n- 使用建议：{str(source_human_summary.get('usage_hint') or '')}"
                f"\n- 特征组说明：{str(source_human_summary.get('feature_group_hint') or '')}"
                f"\n- Horizon 边界：{str(source_human_summary.get('horizon_hint') or '')}"
            )
        if str(view.get("source") or "") == "candidate_history_live_scores":
            st.markdown("### 当前模型近期成熟后验")
            lineage_status = str(metadata.get("lineage_status") or "mixed_or_unqualified")
            selected_versions = [str(item) for item in _as_json_list(metadata.get("selector_version_ids_observed")) if str(item)]
            recent_windows = _as_json_dict(metadata.get("recent_mature_window_by_trader"))
            if lineage_status != "qualified_current_selector":
                st.warning(
                    "近期候选历史缺少完整模型血缘或混入多个版本，不能把这份结果当作当前模型近期表现。"
                    "等待同版本候选快照积累后再读。"
                )
            else:
                st.write(
                    "- **模型版本**：`"
                    + ", ".join(selected_versions)
                    + "`；近期窗口只统计标签已成熟的同版本候选信号。"
                )
                recent_rows: list[dict[str, object]] = []
                for trader_type, raw_window in recent_windows.items():
                    window = _as_json_dict(raw_window)
                    recent_rows.append(
                        {
                            "Trader": str(trader_type),
                            "标签持有期": f"{_int_or_zero(window.get('horizon_days'))}d",
                            "成熟信号日": _int_or_zero(window.get("mature_signal_days")),
                            "窗口开始": str(window.get("window_start") or "等待成熟"),
                            "窗口结束": str(window.get("window_end") or "等待成熟"),
                        }
                    )
                if recent_rows:
                    st.dataframe(pd.DataFrame(recent_rows), use_container_width=True, hide_index=True)
                else:
                    st.info("当前尚无足够同版本、已成熟的候选信号；这不是零收益。")
                short_readout = _as_json_dict(metadata.get("short_mature_readout"))
                short_windows = _as_json_dict(short_readout.get("window_by_trader"))
                short_by_trader = _as_json_dict(short_readout.get("by_trader"))
                short_rows: list[dict[str, object]] = []
                for trader_type, raw_window in short_windows.items():
                    window = _as_json_dict(raw_window)
                    trader_payload = _as_json_dict(short_by_trader.get(trader_type))
                    horizon_key = f"{_int_or_zero(window.get('horizon_days'))}d"
                    decile = _as_json_dict(_as_json_dict(trader_payload.get("decile_spread_by_horizon")).get(horizon_key))
                    topk = _as_json_dict(_as_json_dict(trader_payload.get("topk_quality_by_horizon")).get(horizon_key))
                    short_rows.append(
                        {
                            "Trader": str(trader_type),
                            "短窗成熟信号日": _int_or_zero(window.get("mature_signal_days")),
                            "窗口结束": str(window.get("window_end") or "等待成熟"),
                            "Top10%收益": _pct_or_dash(decile.get("top_decile_avg_return")),
                            "Top10%超额": _pct_or_dash(decile.get("top_decile_excess_vs_candidate_pool")),
                            "TopK收益": _pct_or_dash(topk.get("avg_return")),
                            "TopK超额": _pct_or_dash(topk.get("excess_vs_candidate_pool")),
                        }
                    )
                if short_rows:
                    st.caption("短窗预警（最近 12 个成熟信号日，样本更少、波动更大）")
                    st.dataframe(pd.DataFrame(short_rows), use_container_width=True, hide_index=True)
        if canonical_horizons:
            st.write(f"- **正式持有窗口**：`{', '.join(str(x) for x in canonical_horizons)}`")
        if available_horizons:
            st.write(f"- **本次实际有样本的持有窗口**：`{', '.join(str(x) for x in available_horizons)}`")
        if missing_horizons:
            st.warning(
                "本次 latest 暂缺部分 horizon："
                f"`{', '.join(str(x) for x in missing_horizons)}`。"
                "人话：通常是未来收益窗口还没走满、sample_days 不够，不表示这些 horizon 已下线。"
            )

        traders = _as_json_list(view.get("traders"))
        horizons = _as_json_list(view.get("horizons"))
        feature_groups = _as_json_list(view.get("feature_groups"))
        weekly_rollup_rows = _as_json_list(view.get("weekly_rollup_rows"))
        weekly_rollup_windows = _as_json_list(view.get("weekly_rollup_windows"))
        weekly_rollup_summary = _as_json_dict(view.get("weekly_rollup_summary"))
        regime_slice_rows = _as_json_list(view.get("regime_slice_rows"))
        regime_slice_kinds = _as_json_list(view.get("regime_slice_kinds"))
        regime_slice_summary = _as_json_dict(view.get("regime_slice_summary"))
        factor_governance_groups = _as_json_list(view.get("factor_governance_groups"))
        factor_governance_details = _as_json_list(view.get("factor_governance_details"))
        factor_governance_summary = _as_json_dict(view.get("factor_governance_summary"))
        factor_governance_human_summary = _as_json_dict(view.get("factor_governance_human_summary"))
        structure_intent_summary = _as_json_dict(view.get("structure_intent_summary"))
        selector_acceptance_protocol = _as_json_dict(view.get("selector_acceptance_protocol"))
        selector_acceptance_summary = _as_json_dict(view.get("selector_acceptance_summary"))
        selector_acceptance_rows = _as_json_list(view.get("selector_acceptance_rows"))
        selector_scope_summary = _as_json_dict(view.get("selector_scope_summary"))
        selector_scope_rows = _as_json_list(view.get("selector_scope_rows"))
        selector_cache_summary = _as_json_dict(view.get("selector_cache_summary"))
        intervention_summary = _as_json_dict(view.get("intervention_summary"))
        homogeneity_summary = _as_json_dict(view.get("homogeneity_summary"))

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
            for item in _as_json_list(intervention_summary.get("reasons")):
                if str(item or "").strip():
                    st.write(f"- {str(item)}")
            next_actions = [str(item) for item in _as_json_list(intervention_summary.get("next_actions")) if str(item or "").strip()]
            if next_actions:
                st.info("建议下一步：\n- " + "\n- ".join(next_actions))

        if selector_acceptance_summary:
            st.markdown("### Selector 风格加权验收")
            st.write(f"- **验收状态**：`{str(selector_acceptance_summary.get('status') or '')}`")
            st.write(f"- **验收摘要**：{str(selector_acceptance_summary.get('summary_line') or '')}")
            if selector_acceptance_protocol:
                st.write(
                    "这块回答的是：这轮 selector 改动对哪个 Trader 真有帮助。"
                    f" 当前协议：`{str(selector_acceptance_protocol.get('version') or '')}`"
                )
            final_score_layer = _as_json_dict(selector_acceptance_summary.get("final_score_layer"))
            if final_score_layer:
                st.write(f"- **综合总分摘要**：{str(final_score_layer.get('summary_line') or '')}")
                overall_mean_score = final_score_layer.get("overall_mean_score")
                if overall_mean_score is not None:
                    st.write(f"- **4类 Trader 综合均分**：`{_float_or_zero(overall_mean_score):+.4f}`")
                final_score_rows = _as_json_list(final_score_layer.get("by_trader"))
                if final_score_rows:
                    final_score_df = pd.DataFrame(final_score_rows)
                    preferred_cols = [
                        "rank",
                        "trader_type",
                        "weighted_total_score",
                        "weighted_top10_avg_return",
                        "weighted_status",
                        "breadth_status",
                        "pool_status",
                    ]
                    cols = [c for c in preferred_cols if c in final_score_df.columns]
                    st.dataframe(_display_df(final_score_df[cols]), use_container_width=True, hide_index=True)
            if selector_acceptance_rows:
                acceptance_df = pd.DataFrame(selector_acceptance_rows)
                if not acceptance_df.empty:
                    for field, target in (
                        ("weighted_money_layer", "weighted_money_layer"),
                        ("breadth_layer", "breadth_layer"),
                        ("pool_health_layer", "pool_health_layer"),
                    ):
                        if field in acceptance_df.columns:
                            acceptance_df[f"{target}_status"] = acceptance_df[field].apply(
                                lambda node: str(node.get("status") or "") if isinstance(node, dict) else ""
                            )
                    if "weighted_money_layer" in acceptance_df.columns:
                        acceptance_df["weighted_top10_avg_return"] = acceptance_df["weighted_money_layer"].apply(
                            lambda node: float(node.get("weighted_top10_avg_return") or 0.0)
                            if isinstance(node, dict)
                            else 0.0
                        )
                    preferred_cols = [
                        "trader_type",
                        "weighted_top10_avg_return",
                        "weighted_total_score",
                        "weighted_money_layer_status",
                        "breadth_layer_status",
                        "pool_health_layer_status",
                    ]
                    cols = [c for c in preferred_cols if c in acceptance_df.columns]
                    st.dataframe(_display_df(acceptance_df[cols]), use_container_width=True, hide_index=True)

        if selector_scope_summary or selector_scope_rows:
            st.markdown("### Selector 范围 / 配对实验")
            st.write(f"- **参考类型**：`{str(selector_scope_summary.get('reference_kind') or '')}`")
            st.write(f"- **配对角色**：`{str(selector_scope_summary.get('paired_control_role') or '')}`")
            st.write(f"- **配对批次**：`{str(selector_scope_summary.get('paired_control_run_id') or '')}`")
            target_trader = str(selector_scope_summary.get("target_trader") or "").strip()
            target_traders = [str(item) for item in _as_json_list(selector_scope_summary.get("target_traders")) if str(item).strip()]
            if target_trader:
                st.write(f"- **目标 Trader**：`{target_trader}`")
            elif target_traders:
                st.write(f"- **目标 Trader 列表**：`{', '.join(target_traders)}`")
            scope_decision_note = str(selector_scope_summary.get("scope_decision_note") or "").strip()
            if scope_decision_note:
                st.write(f"- **Scope 决策说明**：{scope_decision_note}")
            scope_evidence_run_ids = [str(item) for item in _as_json_list(selector_scope_summary.get("scope_evidence_run_ids")) if str(item).strip()]
            if scope_evidence_run_ids:
                st.write(f"- **Scope 证据批次**：`{', '.join(scope_evidence_run_ids)}`")
            if selector_scope_rows:
                scope_df = pd.DataFrame(selector_scope_rows)
                preferred_cols = [
                    "trader_type",
                    "scope_id",
                    "excluded_group_count",
                    "excluded_feature_count",
                    "fit_reason",
                    "expected_money_improvement",
                    "risk_guardrail",
                ]
                cols = [c for c in preferred_cols if c in scope_df.columns]
                st.dataframe(_display_df(scope_df[cols]), use_container_width=True, hide_index=True)
        if selector_cache_summary:
            st.markdown("### 共享构建缓存")
            st.write(f"- **缓存根目录**：`{str(selector_cache_summary.get('cache_root') or '')}`")
            st.write(f"- **默认保留组数**：`{_int_or_zero(selector_cache_summary.get('keep_run_count'))}`")
            st.write(f"- **当前缓存目录数**：`{_int_or_zero(selector_cache_summary.get('cache_dir_count'))}`")
            total_size_bytes = _float_or_zero(selector_cache_summary.get("total_size_bytes"))
            total_size_gb = total_size_bytes / (1024.0 ** 3) if total_size_bytes > 0 else 0.0
            st.write(f"- **当前总占盘**：`{total_size_gb:.2f}GB`")
            kept_run_ids = [str(item) for item in _as_json_list(selector_cache_summary.get("kept_paired_control_run_ids")) if str(item).strip()]
            if kept_run_ids:
                st.write(f"- **当前保留批次**：`{', '.join(kept_run_ids)}`")
            pruned_dirs = [str(item) for item in _as_json_list(selector_cache_summary.get("pruned_shared_dataset_cache_dirs")) if str(item).strip()]
            if pruned_dirs:
                st.write(f"- **本次已清理目录**：`{', '.join(pruned_dirs)}`")
            cache_rows = _as_json_list(selector_cache_summary.get("rows"))
            if cache_rows:
                cache_df = pd.DataFrame(cache_rows)
                if "size_bytes" in cache_df.columns:
                    cache_df["size_gb"] = cache_df["size_bytes"].apply(
                        lambda value: float(value or 0.0) / (1024.0 ** 3)
                    )
                preferred_cols = ["cache_key", "size_gb", "size_bytes"]
                cols = [c for c in preferred_cols if c in cache_df.columns]
                st.dataframe(_display_df(cache_df[cols]), use_container_width=True, hide_index=True)

        if homogeneity_summary:
            st.markdown("### Trader 风格差异收口")
            st.write(
                "这块回答的是：4 个 Trader 到正式计划层是否还保留了差异。"
                "这里只要确认“有一定差异”即可，不追求把重合度压到极低。"
            )
            st.write(f"- **根因读板文件**：`{str(homogeneity_summary.get('path') or '')}`")
            st.write(f"- **收口状态**：`{str(homogeneity_summary.get('review_readiness_status') or '')}`")
            summary_line = str(homogeneity_summary.get("summary_line") or "").strip()
            if summary_line:
                st.write(f"- **当前结论**：{summary_line}")
            st.write(f"- **Selector 层差异状态**：`{str(homogeneity_summary.get('selector_divergence_status') or '')}`")
            st.write(f"- **Official 层差异状态**：`{str(homogeneity_summary.get('official_divergence_status') or '')}`")
            st.write(
                f"- **latest official 可比较股票数**：`{_int_or_zero(homogeneity_summary.get('official_latest_symbol_count_total'))}`"
            )
            informative_day = str(homogeneity_summary.get("latest_informative_sample_as_of_date") or "").strip()
            informative_count = _int_or_zero(homogeneity_summary.get("latest_informative_sample_total_symbol_count"))
            if informative_day:
                st.write(f"- **最近一次有票样本**：`{informative_day}`（symbol_total=`{informative_count}`）")
            avg_pairwise_jaccard = _float_or_zero(homogeneity_summary.get("avg_pairwise_jaccard"))
            trader_count = _int_or_zero(homogeneity_summary.get("trader_count"))
            if trader_count > 0:
                st.write(
                    f"- **最近样本平均重合度**：`{avg_pairwise_jaccard:.4f}`（Trader 数=`{trader_count}`）"
                )
            next_focus = str(homogeneity_summary.get("next_focus") or "").strip()
            if next_focus:
                st.info(f"下一步建议：{next_focus}")

        if structure_intent_summary:
            st.markdown("### 结构意图（Structure Intent，研究态）")
            render_structure_intent_summary(
                structure_intent_summary,
                source_label="structure_intent_report",
                source_path_key="path",
            )

        if traders:
            st.markdown("### 各 Trader 摘要")
            st.dataframe(_display_df(pd.DataFrame(traders)), use_container_width=True, hide_index=True)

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
                "candidate_pool_avg_return",
                "top_decile_avg_return",
                "top_decile_positive_rate",
                "top_decile_avg_max_drawdown",
                "top_decile_excess_vs_candidate_pool",
                "top_decile_turnover_rate",
                "decile_spread",
                "topk_avg_return",
                "topk_positive_rate",
                "topk_avg_max_drawdown",
                "topk_excess_vs_candidate_pool",
                "topk_turnover_rate",
                "topk_q10_return",
                "topk_max_loss",
            ]
            cols = [c for c in preferred_cols if c in horizon_df.columns]
            st.dataframe(_display_df(horizon_df[cols]), use_container_width=True, hide_index=True)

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
            st.dataframe(_display_df(group_df[cols]), use_container_width=True, hide_index=True)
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
            lane_counts = _as_json_dict(weekly_rollup_summary.get("lane_snapshot_counts"))
            st.write(f"- **纳入快照数**：`{_int_or_zero(weekly_rollup_summary.get('included_snapshot_count'))}`")
            st.write(f"- **真实周度快照数**：`{_int_or_zero(lane_counts.get('real_weekly'))}`")
            st.write(f"- **回放周度快照数**：`{_int_or_zero(lane_counts.get('replay_weekly'))}`")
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
            st.dataframe(_display_df(window_df[cols]), use_container_width=True, hide_index=True)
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
            st.dataframe(_display_df(weekly_df[cols]), use_container_width=True, hide_index=True)

        st.markdown("### 市场环境切片")
        st.write(f"- **切片状态**：`{str(view.get('regime_slice_status') or 'missing')}`")
        if regime_slice_summary:
            st.write(f"- **纳入快照数**：`{_int_or_zero(regime_slice_summary.get('included_snapshot_count'))}`")
            st.write(f"- **去重后快照数**：`{_int_or_zero(regime_slice_summary.get('deduped_snapshot_count'))}`")
            st.write(f"- **切片行数**：`{_int_or_zero(regime_slice_summary.get('slice_row_count'))}`")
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
            st.dataframe(_display_df(kind_df[cols]), use_container_width=True, hide_index=True)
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
            st.dataframe(_display_df(regime_df[cols]), use_container_width=True, hide_index=True)

        st.markdown("### 因子治理只读")
        st.write(f"- **治理状态**：`{str(view.get('factor_governance_status') or 'missing')}`")
        if factor_governance_summary:
            st.write(f"- **特征组观测快照数**：`{_int_or_zero(factor_governance_summary.get('feature_group_snapshot_count'))}`")
            st.write(f"- **治理汇总组数**：`{_int_or_zero(factor_governance_summary.get('group_rollup_count'))}`")
            st.write(f"- **边界说明**：{str(factor_governance_summary.get('claim_boundary') or '')}")
        if factor_governance_human_summary:
            st.markdown("#### 人话速览")
            headline = str(factor_governance_human_summary.get("headline") or "").strip()
            if headline:
                st.write(f"- **摘要**：{headline}")
            for item in _as_json_list(factor_governance_human_summary.get("quick_takeaways")):
                if str(item or "").strip():
                    st.write(f"- {str(item)}")
            keep_groups = _as_json_list(factor_governance_human_summary.get("keep_observe_groups"))
            data_groups = _as_json_list(factor_governance_human_summary.get("data_attention_groups"))
            risk_groups = _as_json_list(factor_governance_human_summary.get("risk_groups"))
            if keep_groups:
                keep_names = _json_group_names(keep_groups)
                if keep_names:
                    st.success(f"继续观察优先：{keep_names}")
            if data_groups:
                data_names = _json_group_names(data_groups)
                if data_names:
                    st.info(f"先补数据优先：{data_names}")
            if risk_groups:
                risk_names = _json_group_names(risk_groups)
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
            st.dataframe(_display_df(group_df[cols]), use_container_width=True, hide_index=True)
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
            st.dataframe(_display_df(detail_df[cols]), use_container_width=True, hide_index=True)

        with st.expander("查看原始快照（只读 JSON）", expanded=False):
            st.json(view.get("raw") or {})


def render_stock_selection_quality_page() -> None:
    page = StockSelectionQualityPage()
    page.render()


__all__ = ["StockSelectionQualityPage", "render_stock_selection_quality_page"]
