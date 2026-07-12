"""
文件路径：zui/pages/profit_path_diagnostics_page.py
文件名：profit_path_diagnostics_page.py
文件职责：
- 在 UI 中展示赚钱链条诊断只读快照；
- 帮助用户快速判断团队协作 / 仓位 / 执行 / 席位容量哪层在吃利润。
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.system_tools_data_service import build_profit_path_diagnostics_view_model

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_STATUS_LABELS: dict[str, str] = {
    "missing": "缺失",
    "ready": "就绪",
    "ok": "正常",
    "success": "成功",
    "failed": "失败",
    "error": "错误",
    "unknown": "未知",
}

_SCENE_LABELS: dict[str, str] = {
    "official_offline_eval_latest": "正式离线评估",
    "production_aligned_replay": "生产对齐回放",
    "team_gate_long_window_compare": "团队协作长窗对照",
}

_HISTORY_COLUMN_LABELS: dict[str, str] = {
    "generated_at": "生成时间",
    "scene_type": "场景",
    "window_end": "窗口终点",
    "status": "状态",
    "headline": "摘要",
    "path": "来源文件",
}

_ROLE_ROWS_COLUMN_LABELS: dict[str, str] = {
    "role": "角色",
    "horizon": "持有窗口（交易日）",
    "total_return": "最终收益",
    "max_drawdown": "最大回撤",
    "sharpe_ratio": "夏普",
    "trade_count": "交易次数",
    "win_rate": "胜率",
    "profit_factor": "盈亏比",
    "avg_invested_ratio": "平均仓位利用率",
}

_STYLE_ROWS_COLUMN_LABELS: dict[str, str] = {
    "trader_type": "Trader",
    "buy_count": "买入数",
    "hold_count": "持有数",
    "sell_count": "卖出数",
    "reduce_count": "减仓数",
    "seat_blocked_count": "席位受阻次数",
    "sell_signal_symbol_count": "卖出信号标的数",
    "cash_reserve_ratio_avg": "平均留现金比例",
    "cash_reserve_ratio_max": "最大留现金比例",
    "avg_target_position": "平均目标仓位",
    "avg_urgency": "平均紧迫度",
    "trader_intent_source_counts": "目标仓位来源分布",
    "local_urgency_source_counts": "紧迫度来源分布",
    "learning_intent_successor_source_count": "学习意图来源数",
    "avg_raw_strength": "平均原始强度",
    "active_symbol_count": "活跃标的数",
    "total_action_count": "动作总数",
    "dominant_mode": "主导动作模式",
    "seat_action_mode_counts": "动作模式分布",
    "style_fit_status": "风格匹配状态",
    "style_fit_score_0_1": "风格匹配分数",
    "style_fit_bucket": "风格匹配分层",
    "feature_scope_by_trader_ref": "特征范围版本",
    "role_contract_version": "角色契约版本",
}

_OVERLAP_ROWS_COLUMN_LABELS: dict[str, str] = {
    "left_trader": "左侧 Trader",
    "right_trader": "右侧 Trader",
    "overlap_ratio": "标的重叠率",
    "overlap_symbol_count": "重叠标的数",
    "same_dominant_mode": "主导动作是否相同",
}

_DILUTION_SUMMARY_COLUMN_LABELS: dict[str, str] = {
    "trader_type": "Trader",
    "symbol_count": "标的数",
    "team_or_upstream_gap_abs_sum": "上游/团队稀释绝对值总和",
    "sizing_gap_abs_sum": "仓位排程稀释绝对值总和",
    "execution_missing_count": "缺少真实执行事实数",
}

_DILUTION_ROWS_COLUMN_LABELS: dict[str, str] = {
    "symbol": "标的",
    "owner_trader": "归属席位",
    "seat_action_mode": "席位动作模式",
    "current_position": "当前仓位",
    "local_intended_target_position_before_position_sizing": "原始意图目标仓位",
    "local_intended_target_position_source": "原始意图来源",
    "legacy_learning_intent_fallback_policy": "旧兼容策略",
    "learning_intent_behavior_source": "行为来源",
    "final_target_position": "团队目标仓位",
    "desired_delta_position": "期望变动仓位",
    "scheduled_target_today": "当日排程目标仓位",
    "team_dilution": "上游/团队稀释值",
    "schedule_dilution": "仓位排程稀释值",
    "execution_gap": "执行事实状态",
    "execution_fact_count": "执行事实数",
    "execution_fact_source": "执行事实来源",
    "execution_fact_sample": "执行事实样本",
    "target_position_source": "最终目标仓位来源",
    "local_urgency_source": "紧迫度来源",
}

_SEAT_ROWS_COLUMN_LABELS: dict[str, str] = {
    "trader_type": "Trader",
    "status": "席位状态",
    "approved_buying_power": "批准买入力",
    "deployable_cash": "可动用现金",
    "committed_capital": "已占用资金",
    "held_symbol_count": "当前账本持仓标的数",
    "projected_symbol_count": "预测目标标的数",
    "new_candidate_slot_count": "新增机会占用槽位",
    "new_candidate_slots_available": "剩余新机会槽位",
    "symbol_count": "当前容量持仓标的数",
    "sellable_symbol_count": "可卖标的数",
    "locked_symbol_count": "锁定标的数",
    "pressure_score": "容量压力分",
    "projection_loss_status": "容量压力原因",
    "dropped_ranked_symbol_count": "被挤掉候选数",
    "dropped_ranked_symbols_sample": "被挤掉候选示例",
    "dropped_ranked_score_sum": "被挤掉候选分数和",
    "constraints_applied": "生效约束",
}

_DECISION_LABELS: dict[str, str] = {
    "observe_more": "继续观察",
}

_REASON_LABELS: dict[str, str] = {
    "profitability_gate_failed": "赚钱能力门禁未通过",
}

_BLOCKER_LABELS: dict[str, str] = {
    "delta_vs_equal_weight_negative": "相对等权基线收益为负",
}

_STYLE_BUCKET_LABELS: dict[str, str] = {
    "fit": "匹配",
    "mismatch": "不匹配",
}

_ACTION_MODE_LABELS: dict[str, str] = {
    "active_buy": "主动买入",
    "held_reduce": "老仓减仓",
    "held_exit": "老仓退出",
}

_SEAT_STATUS_LABELS: dict[str, str] = {
    "active": "活跃",
    "limited": "受限",
    "frozen": "冻结",
    "projection_only": "仅有预测快照",
}

_EXECUTION_GAP_LABELS: dict[str, str] = {
    "execution_fact_found": "已找到真实执行事实",
    "missing_execution_fact": "缺少真实执行事实",
}

_PROJECTION_LOSS_STATUS_LABELS: dict[str, str] = {
    "seat_blocking_new_candidates": "老仓或席位占用，导致新机会进不来",
    "held_symbols_exceed_seat_capacity": "当前持仓数已超过席位容量",
}

_SOURCE_LABELS: dict[str, str] = {
    "learning_intent_successor_v1": "候选学习意图v1（仅隔离对照）",
    "learning_intent_successor_candidate_outputs": "候选学习意图输出（只读）",
    "learning_intent_independent_producer_shadow_v1": "独立学习意图影子源v1（当前正式读口）",
    "learning_intent_successor_v1_fallback": "历史候选学习意图v1来源（历史旧名兼容，仅隔离对照，不代表当前回退）",
    "upstream_final_target_position": "上游最终目标仓位",
    "upstream_final_target_position_fallback": "上游最终目标仓位（历史旧名兼容，不代表当前回退）",
    "static_urgency_v1_baseline": "正式静态紧迫度基线",
    "static_urgency_v1_fallback": "正式静态推进v1基线（历史旧名兼容，不代表当前回退）",
    "paper_trading_last.trade_history": "模拟交易最新成交记录",
    "local_fields_required_legacy_fields_readonly_compat_only": "本地字段必填，旧字段只做只读兼容",
}

_CONSTRAINT_LABELS: dict[str, str] = {
    "industry_crowding": "行业拥挤",
}


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    return _STATUS_LABELS.get(key, str(value))


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "-"


def _yes_no_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    key = str(value or "").strip().lower()
    if key in {"true", "1", "yes", "y", "是"}:
        return "是"
    if key in {"false", "0", "no", "n", "否", "-", ""}:
        return "否"
    return "是" if bool(value) else "否"


def _humanize_scene(value: object) -> str:
    key = str(value or "").strip()
    return _SCENE_LABELS.get(key, key or "-")


def _humanize_code(value: object, mapping: dict[str, str]) -> str:
    key = str(value or "").strip()
    if not key:
        return "-"
    return mapping.get(key, key)


def _humanize_code_list(value: object, mapping: dict[str, str]) -> str:
    if not isinstance(value, (list, tuple, set)):
        return "-"
    items = [mapping.get(str(item).strip(), str(item).strip()) for item in value if str(item).strip()]
    return "，".join(items) if items else "-"


def _format_count_mapping(value: object, mapping: dict[str, str] | None = None) -> str:
    if not isinstance(value, dict) or not value:
        return "-"
    parts: list[str] = []
    label_map = mapping or {}
    for key, raw in value.items():
        label = label_map.get(str(key).strip(), str(key).strip())
        parts.append(f"{label}={raw}")
    return "；".join(parts) if parts else "-"


def _format_list_text(value: object) -> str:
    if not isinstance(value, list):
        return _text_or_dash(value)
    items = [str(item).strip() for item in value if str(item).strip()]
    return "，".join(items) if items else "-"


def _as_json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_json_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_as_json_dict(item) for item in value if isinstance(item, dict)]


def _as_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _build_display_df(
    rows: JsonRows,
    *,
    rename_map: dict[str, str],
    value_humanizers: dict[str, Callable[[object], object]] | None = None,
) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    display_df = df.copy()
    for column, humanizer in dict(value_humanizers or {}).items():
        if column in display_df.columns:
            display_df[column] = display_df[column].map(humanizer)
    return display_df.rename(columns=rename_map)


class ProfitPathDiagnosticsPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="profit_path_diagnostics", title="💰 赚钱诊断")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.info("这页回答的是：到底是谁在赚钱、谁在吃利润。先看这里，能更快决定该改团队协作、仓位排程、执行约束还是席位容量。")
        selected_scene = st.selectbox(
            "场景",
            options=list(_SCENE_LABELS.keys()),
            index=0,
            format_func=_humanize_scene,
            key="profit_path_diagnostics_scene_type",
        )
        view = build_profit_path_diagnostics_view_model(scene_type=str(selected_scene))
        st.write(f"- **状态**：`{_humanize_status(view.get('status') or '')}`")
        st.write(f"- **主快照文件**：`{_text_or_dash(view.get('path'))}`")
        st.write(f"- **当前场景最新文件**：`{_text_or_dash(view.get('scene_path'))}`")
        st.write(f"- **历史快照目录**：`{_text_or_dash(view.get('history_dir'))}`")
        if str(view.get("status") or "") == "missing":
            st.warning("当前还没有赚钱诊断快照。先运行 `tools/diagnostics/build_profit_path_diagnostics.py`。")
            return

        summary = _as_json_dict(view.get("summary"))
        st.write(f"- **场景**：`{_humanize_scene(view.get('scene_type'))}`")
        st.write(f"- **窗口终点**：`{_text_or_dash(view.get('window_end'))}`")
        st.write(f"- **快照时间**：`{_text_or_dash(view.get('generated_at'))}`")
        st.write("阅读顺序：先看“快照时间”判断文件是不是刚生成，再看“窗口终点”判断它评估的是哪段交易窗口。窗口终点较早，通常表示上游正式离线评估或计划历史还没推进到更近日期，不代表 UI 读错了旧文件。")
        source_refs = _as_json_dict(view.get("source_refs"))
        if source_refs:
            st.write(f"- **上游场景快照**：`{_text_or_dash(source_refs.get('scene_ref'))}`")
            st.write(f"- **上游正式团队计划**：`{_text_or_dash(source_refs.get('formal_team_plan'))}`")
            promotion_ref = str(source_refs.get("promotion_evidence") or "")
            if promotion_ref:
                st.write(f"- **上游晋级证据**：`{promotion_ref}`")
        st.info(_text_or_dash(summary.get("headline")))

        missing_inputs = _as_string_list(view.get("missing_inputs"))
        if missing_inputs:
            st.warning(f"当前仍有缺口输入：`{', '.join(str(x) for x in missing_inputs)}`")

        team_value_add = _as_json_dict(view.get("team_value_add"))
        if team_value_add:
            st.markdown("### 团队协作增益")
            st.caption("人话：这里看团队组合，相比最强单个 Trader 和等权对照，到底有没有真正多赚。")
            aggregate = _as_json_dict(team_value_add.get("aggregate"))
            if aggregate:
                st.write(f"- **团队相对最强单 Trader 收益差**：`{aggregate.get('team_minus_best_single_total_return')}`")
                st.write(f"- **团队相对等权对照收益差**：`{aggregate.get('team_minus_equal_weight_total_return')}`")
                st.write(f"- **团队扣费后净收益**：`{aggregate.get('team_fee_after_net_return')}`")
                st.write(f"- **最强单 Trader 扣费后净收益**：`{aggregate.get('best_single_fee_after_net_return')}`")
                st.write(f"- **团队换手**：`{aggregate.get('team_turnover')}`")
                st.write(f"- **最强单 Trader 换手**：`{aggregate.get('best_single_turnover')}`")
            role_rows = _as_json_rows(team_value_add.get("role_rows"))
            if role_rows:
                st.dataframe(
                    _build_display_df(role_rows, rename_map=_ROLE_ROWS_COLUMN_LABELS),
                    use_container_width=True,
                    hide_index=True,
                )
            best_single = _as_json_dict(team_value_add.get("best_single_trader"))
            equal_weight = _as_json_dict(team_value_add.get("equal_weight"))
            st.write(f"- **最强单 Trader**：`{_text_or_dash(best_single.get('role') or best_single.get('status'))}`")
            st.write(f"- **相对最强单 Trader 差值**：`{best_single.get('delta_vs_default')}`")
            st.write(f"- **相对等权对照差值**：`{equal_weight.get('delta_vs_default')}`")
            st.write("相对最强单 Trader 只作机会成本观察：提示可能错过当期强势 Trader，不是团队门禁硬失败门槛；正式判断优先看正式基线、等权对照、回撤、换手、费用和稳定性。")
            eq_committee = _as_json_dict(team_value_add.get("equal_weight_committee"))
            if str(eq_committee.get("status") or "") == "missing_research_comparator":
                st.write("等权对照（equal_weight_committee）当前仍是研究占位，不是正式可直接比较的资产。")

        style = _as_json_dict(view.get("trader_style_authenticity"))
        style_rows = _as_json_rows(style.get("rows"))
        if style_rows:
            st.markdown("### Trader 风格真实性")
            st.caption("人话：这里看 4 个 Trader 有没有做出各自风格，还是越来越像，最后只剩一套信号。")
            aggregate = _as_json_dict(style.get("aggregate"))
            st.write(f"- **是否疑似风格塌缩**：`{_yes_no_text(style.get('is_collapsed'))}`")
            st.write(f"- **平均标的重叠率**：`{aggregate.get('avg_overlap_ratio')}`")
            st.write(f"- **疑似塌缩配对数**：`{aggregate.get('collapse_pair_count')}`")
            st.dataframe(
                _build_display_df(
                    style_rows,
                    rename_map=_STYLE_ROWS_COLUMN_LABELS,
                    value_humanizers={
                        "dominant_mode": lambda value: _humanize_code(value, _ACTION_MODE_LABELS),
                        "style_fit_status": _humanize_status,
                        "style_fit_bucket": lambda value: _humanize_code(value, _STYLE_BUCKET_LABELS),
                        "trader_intent_source_counts": lambda value: _format_count_mapping(value, _SOURCE_LABELS),
                        "local_urgency_source_counts": lambda value: _format_count_mapping(value, _SOURCE_LABELS),
                        "seat_action_mode_counts": lambda value: _format_count_mapping(value, _ACTION_MODE_LABELS),
                        "feature_scope_by_trader_ref": _text_or_dash,
                        "role_contract_version": _text_or_dash,
                    },
                ),
                use_container_width=True,
                hide_index=True,
            )
            overlap_rows = _as_json_rows(style.get("overlap_rows"))
            if overlap_rows:
                st.markdown("#### Trader 重叠度")
                st.dataframe(
                    _build_display_df(
                        overlap_rows,
                        rename_map=_OVERLAP_ROWS_COLUMN_LABELS,
                        value_humanizers={"same_dominant_mode": _yes_no_text},
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

        dilution = _as_json_dict(view.get("buy_path_dilution"))
        dilution_rows = _as_json_rows(dilution.get("rows"))
        if dilution_rows:
            st.markdown("### 买入路径稀释")
            st.caption("人话：从原始意图到团队目标、再到排程执行，看看利润是不是在一层层被削薄。")
            aggregate = _as_json_dict(dilution.get("aggregate"))
            st.write(f"- **总标的数**：`{aggregate.get('symbol_count')}`")
            st.write(f"- **上游/团队稀释绝对值总和**：`{aggregate.get('team_or_upstream_gap_abs_sum')}`")
            st.write(f"- **仓位排程稀释绝对值总和**：`{aggregate.get('sizing_gap_abs_sum')}`")
            st.write(f"- **缺真实执行事实数**：`{aggregate.get('execution_missing_count')}`")
            by_trader = _as_json_dict(dilution.get("by_trader"))
            if by_trader:
                st.markdown("#### 按 Trader 汇总")
                st.dataframe(
                    _build_display_df(
                        [
                            {"trader_type": key, **_as_json_dict(value)}
                            for key, value in by_trader.items()
                        ],
                        rename_map=_DILUTION_SUMMARY_COLUMN_LABELS,
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            st.dataframe(
                _build_display_df(
                    dilution_rows,
                    rename_map=_DILUTION_ROWS_COLUMN_LABELS,
                    value_humanizers={
                        "seat_action_mode": lambda value: _humanize_code(value, _ACTION_MODE_LABELS),
                        "local_intended_target_position_source": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "legacy_learning_intent_fallback_policy": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "learning_intent_behavior_source": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "execution_gap": lambda value: _humanize_code(value, _EXECUTION_GAP_LABELS),
                        "execution_fact_source": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "target_position_source": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "local_urgency_source": lambda value: _humanize_code(value, _SOURCE_LABELS),
                        "execution_fact_sample": _format_list_text,
                    },
                ),
                use_container_width=True,
                hide_index=True,
            )

        seat = _as_json_dict(view.get("seat_capacity_pressure"))
        seat_rows = _as_json_rows(seat.get("rows"))
        if seat_rows:
            st.markdown("### 席位容量压力")
            st.caption("人话：这里看是不是老仓占住位置、现金受限，导致新机会进不来。")
            aggregate = _as_json_dict(seat.get("aggregate"))
            st.write(f"- **总已持仓位数**：`{aggregate.get('total_held_symbol_count')}`")
            st.write(f"- **总预测目标位数**：`{aggregate.get('total_projected_symbol_count')}`")
            st.write(f"- **总新增机会槽位数**：`{aggregate.get('total_new_candidate_slot_count')}`")
            focus = _as_string_list(aggregate.get("focus_traders_under_pressure"))
            if focus:
                st.warning(f"重点关注受挤压 Trader：`{', '.join(str(x) for x in focus)}`")
            st.dataframe(
                _build_display_df(
                    seat_rows,
                    rename_map=_SEAT_ROWS_COLUMN_LABELS,
                    value_humanizers={
                        "status": lambda value: _humanize_code(value, _SEAT_STATUS_LABELS),
                        "projection_loss_status": lambda value: _humanize_code(value, _PROJECTION_LOSS_STATUS_LABELS),
                        "constraints_applied": lambda value: _humanize_code_list(value, _CONSTRAINT_LABELS),
                        "dropped_ranked_symbols_sample": _format_list_text,
                    },
                ),
                use_container_width=True,
                hide_index=True,
            )

        behavior = _as_json_dict(view.get("behavior_quality_watch"))
        if behavior:
            st.markdown("### 行为质量只读提醒")
            st.write(
                f"- **建议动作**：`{_humanize_code(behavior.get('recommendation_decision'), _DECISION_LABELS)}`"
            )
            st.write(
                f"- **原因**：`{_humanize_code(behavior.get('recommendation_reason') or behavior.get('headline'), _REASON_LABELS)}`"
            )
            blockers = _as_string_list(behavior.get("blockers"))
            if blockers:
                st.write(f"- **阻塞项**：`{', '.join(_BLOCKER_LABELS.get(str(x), str(x)) for x in blockers)}`")

        history_rows = _as_json_rows(view.get("history_rows"))
        if history_rows:
            st.markdown("### 最近历史")
            history_df = pd.DataFrame(history_rows).rename(columns=_HISTORY_COLUMN_LABELS)
            if "状态" in history_df.columns:
                history_df["状态"] = history_df["状态"].map(_humanize_status)
            if "场景" in history_df.columns:
                history_df["场景"] = history_df["场景"].map(_humanize_scene)
            st.dataframe(history_df, use_container_width=True, hide_index=True)

        with st.expander("查看原始快照（只读 JSON）", expanded=False):
            st.json(view.get("raw") or {})
