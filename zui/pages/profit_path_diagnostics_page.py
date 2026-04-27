"""
文件路径：zui/pages/profit_path_diagnostics_page.py
文件名：profit_path_diagnostics_page.py
文件职责：
- 在 UI 中展示赚钱链条诊断只读快照；
- 帮助用户快速判断 team / 仓位 / 执行 / seat 哪层在吃利润。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.system_tools_data_service import build_profit_path_diagnostics_view_model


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
        st.caption("这页回答的是：到底是谁在赚钱、谁在吃利润。人话：先看这里，能更快决定该改 team、仓位、执行还是 seat。")
        scene_options = {
            "official_offline_eval_latest": "正式离线评估",
            "production_aligned_replay": "生产对齐回放",
            "team_gate_long_window_compare": "Team Gate 长窗对照",
        }
        selected_scene = st.selectbox(
            "场景",
            options=list(scene_options.keys()),
            index=0,
            format_func=lambda key: scene_options.get(str(key), str(key)),
            key="profit_path_diagnostics_scene_type",
        )
        view = build_profit_path_diagnostics_view_model(scene_type=str(selected_scene))
        st.write(f"- **状态**：`{str(view.get('status') or '')}`")
        st.write(f"- **来源文件**：`{str(view.get('path') or '')}`")
        st.write(f"- **场景 latest**：`{str(view.get('scene_path') or '')}`")
        st.write(f"- **历史目录**：`{str(view.get('history_dir') or '')}`")
        if str(view.get("status") or "") == "missing":
            st.warning("当前还没有赚钱诊断快照。先运行 `tools/diagnostics/build_profit_path_diagnostics.py`。")
            return

        summary = dict(view.get("summary") or {})
        st.write(f"- **场景**：`{str(view.get('scene_type') or '')}`")
        st.write(f"- **窗口终点**：`{str(view.get('window_end') or '')}`")
        st.write(f"- **快照时间**：`{str(view.get('generated_at') or '')}`")
        st.caption("阅读顺序：先看“快照时间”判断文件是不是刚生成，再看“窗口终点”判断它评估的是哪段交易窗口。窗口终点较早，通常表示上游正式离线评估或计划历史还没推进到更近日期，不代表 UI 读错了旧文件。")
        source_refs = dict(view.get("source_refs") or {})
        if source_refs:
            st.write(f"- **上游离线评估**：`{str(source_refs.get('scene_ref') or '')}`")
            st.write(f"- **上游默认计划**：`{str(source_refs.get('trading_plan_default') or '')}`")
            promotion_ref = str(source_refs.get("promotion_evidence") or "")
            if promotion_ref:
                st.write(f"- **上游晋级证据**：`{promotion_ref}`")
        st.info(str(summary.get("headline") or ""))

        missing_inputs = list(view.get("missing_inputs") or [])
        if missing_inputs:
            st.warning(f"当前仍有缺口输入：`{', '.join(str(x) for x in missing_inputs)}`")

        team_value_add = dict(view.get("team_value_add") or {})
        if team_value_add:
            st.markdown("### Team 增益")
            aggregate = dict(team_value_add.get("aggregate") or {})
            if aggregate:
                st.write(f"- **Team 相对最强单 Trader 收益差**：`{aggregate.get('team_minus_best_single_total_return')}`")
                st.write(f"- **Team 相对 EqualWeight 收益差**：`{aggregate.get('team_minus_equal_weight_total_return')}`")
                st.write(f"- **Team 扣费后净收益**：`{aggregate.get('team_fee_after_net_return')}`")
                st.write(f"- **最强单 Trader 扣费后净收益**：`{aggregate.get('best_single_fee_after_net_return')}`")
                st.write(f"- **Team 换手**：`{aggregate.get('team_turnover')}`")
                st.write(f"- **最强单 Trader 换手**：`{aggregate.get('best_single_turnover')}`")
            role_rows = list(team_value_add.get("role_rows") or [])
            if role_rows:
                st.dataframe(pd.DataFrame(role_rows), use_container_width=True, hide_index=True)
            best_single = dict(team_value_add.get("best_single_trader") or {})
            equal_weight = dict(team_value_add.get("equal_weight") or {})
            st.write(f"- **最强单 Trader**：`{str(best_single.get('role') or best_single.get('status') or '')}`")
            st.write(f"- **相对最强单 Trader 差值**：`{best_single.get('delta_vs_default')}`")
            st.write(f"- **相对 EqualWeight 差值**：`{equal_weight.get('delta_vs_default')}`")
            st.caption("相对最强单 Trader 只作机会成本观察：提示可能错过当期强势 trader，不是 Team Gate 硬失败门槛；正式判断优先看 baseline / EqualWeight、回撤、换手、费用和稳定性。")
            eq_committee = dict(team_value_add.get("equal_weight_committee") or {})
            if str(eq_committee.get("status") or "") == "missing_research_comparator":
                st.caption("equal_weight_committee 当前仍是研究占位，不是正式现成资产。")

        style = dict(view.get("trader_style_authenticity") or {})
        if list(style.get("rows") or []):
            st.markdown("### Trader 风格真实性")
            aggregate = dict(style.get("aggregate") or {})
            st.write(f"- **是否疑似风格塌缩**：`{bool(style.get('is_collapsed'))}`")
            st.write(f"- **平均 symbol 重叠率**：`{aggregate.get('avg_overlap_ratio')}`")
            st.write(f"- **塌缩 pair 数**：`{aggregate.get('collapse_pair_count')}`")
            st.dataframe(pd.DataFrame(list(style.get("rows") or [])), use_container_width=True, hide_index=True)
            overlap_rows = list(style.get("overlap_rows") or [])
            if overlap_rows:
                st.markdown("#### Trader 重叠度")
                st.dataframe(pd.DataFrame(overlap_rows), use_container_width=True, hide_index=True)

        dilution = dict(view.get("buy_path_dilution") or {})
        if list(dilution.get("rows") or []):
            st.markdown("### 买入路径稀释")
            aggregate = dict(dilution.get("aggregate") or {})
            st.write(f"- **总 symbol 数**：`{aggregate.get('symbol_count')}`")
            st.write(f"- **team/upstream 稀释绝对值总和**：`{aggregate.get('team_or_upstream_gap_abs_sum')}`")
            st.write(f"- **sizing 稀释绝对值总和**：`{aggregate.get('sizing_gap_abs_sum')}`")
            st.write(f"- **缺真实执行事实数**：`{aggregate.get('execution_missing_count')}`")
            by_trader = dict(dilution.get("by_trader") or {})
            if by_trader:
                st.markdown("#### 按 Trader 汇总")
                st.dataframe(
                    pd.DataFrame(
                        [{"trader_type": key, **dict(value)} for key, value in by_trader.items()]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            st.dataframe(pd.DataFrame(list(dilution.get("rows") or [])), use_container_width=True, hide_index=True)

        seat = dict(view.get("seat_capacity_pressure") or {})
        if list(seat.get("rows") or []):
            st.markdown("### Seat 容量压力")
            aggregate = dict(seat.get("aggregate") or {})
            st.write(f"- **总已持仓位数**：`{aggregate.get('total_held_symbol_count')}`")
            st.write(f"- **总预测目标位数**：`{aggregate.get('total_projected_symbol_count')}`")
            st.write(f"- **总新增机会槽位数**：`{aggregate.get('total_new_candidate_slot_count')}`")
            focus = list(aggregate.get("focus_traders_under_pressure") or [])
            if focus:
                st.warning(f"重点关注受挤压 Trader：`{', '.join(str(x) for x in focus)}`")
            st.dataframe(pd.DataFrame(list(seat.get("rows") or [])), use_container_width=True, hide_index=True)

        behavior = dict(view.get("behavior_quality_watch") or {})
        if behavior:
            st.markdown("### 行为质量只读提醒")
            st.write(f"- **决策**：`{str(behavior.get('recommendation_decision') or '')}`")
            st.write(f"- **原因**：`{str(behavior.get('recommendation_reason') or behavior.get('headline') or '')}`")
            blockers = list(behavior.get("blockers") or [])
            if blockers:
                st.write(f"- **阻塞项**：`{', '.join(str(x) for x in blockers)}`")

        history_rows = list(view.get("history_rows") or [])
        if history_rows:
            st.markdown("### 最近历史")
            st.dataframe(pd.DataFrame(history_rows), use_container_width=True, hide_index=True)
