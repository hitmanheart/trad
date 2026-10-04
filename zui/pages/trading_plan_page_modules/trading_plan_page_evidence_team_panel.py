"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_evidence_team_panel.py
文件名：trading_plan_page_evidence_team_panel.py
文件职责：交易计划页面的团队协作、仲裁贡献与诊断汇总只读渲染。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol, cast

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _StreamlitContext(Protocol):
    def __enter__(self) -> object: ...

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> object: ...


class _StreamlitLike(Protocol):
    def caption(self, *args: object, **kwargs: object) -> object: ...

    def checkbox(self, *args: object, **kwargs: object) -> bool: ...

    def columns(self, *args: object, **kwargs: object) -> Sequence[_StreamlitContext]: ...

    def expander(self, *args: object, **kwargs: object) -> _StreamlitContext: ...

    def info(self, *args: object, **kwargs: object) -> object: ...

    def json(self, *args: object, **kwargs: object) -> object: ...

    def markdown(self, *args: object, **kwargs: object) -> object: ...

    def metric(self, *args: object, **kwargs: object) -> object: ...

    def success(self, *args: object, **kwargs: object) -> object: ...

    def table(self, *args: object, **kwargs: object) -> object: ...

    def warning(self, *args: object, **kwargs: object) -> object: ...

    def write(self, *args: object, **kwargs: object) -> object: ...


def as_streamlit_like(value: object) -> _StreamlitLike:
    return cast(_StreamlitLike, value)


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _dict_child(payload: Mapping[str, object] | None, key: str) -> JsonDict:
    return _as_dict(payload.get(key) if isinstance(payload, Mapping) else None)


def _int_or_default(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _float_or_default(value: object, default: float = 0.0) -> float:
    parsed = _float_or_none(value)
    return parsed if parsed is not None else default


def _fmt_pct_metric(value: object) -> str:
    parsed = _float_or_none(value)
    return f"{parsed:.1%}" if parsed is not None else "-"


def _render_diagnostics_summary(
    *,
    st: _StreamlitLike,
    diagnostics: Mapping[str, object],
    humanize_executable_orders_reason: Callable[[str | None], str | None],
) -> None:
    """Render the facts-only diagnostics summary."""
    st.markdown("**诊断摘要（只读事实，不改变交易行为）**")
    diagnostic_keys = (
        "universe_exclusions", "candidate_pool_exclusions", "generation_limits", "missing_inputs", "arbitration_weights",
        "executable_orders", "team_contributions", "signal_homogeneity", "position_budget", "position_sizing_preview",
        "data_freshness", "market_env", "market_env_trader_suggestion", "fallback_mode", "evolution_monitor",
    )
    labels = {
        "universe_exclusions": "选股快照剔除（停牌/不可交易/陈旧）", "candidate_pool_exclusions": "候选池剔除（短历史等）",
        "generation_limits": "生成上限（计划目标仓位/订单数/现金比例）", "missing_inputs": "缺失输入",
        "arbitration_weights": "仲裁权重（离线评估证据）", "executable_orders": "可执行订单转换（缺价/成本/资金利用率）",
        "team_contributions": "贡献占比（按今日入选标的）", "signal_homogeneity": "同质化（重合度/共识）",
        "position_budget": "仓位预算分配（是否有大量闲置）", "position_sizing_preview": "仓位/波动率证据预览",
        "data_freshness": "本地数据新鲜度/覆盖证据", "market_env": "市场环境证据",
        "market_env_trader_suggestion": "市场环境对 Trader 建议", "fallback_mode": "回退模式",
        "evolution_monitor": "进化监控（monitoring-only）",
    }
    highlights = [(key, diagnostics[key]) for key in diagnostic_keys if diagnostics.get(key) is not None]
    if highlights:
        rows: JsonRows = []
        for key, value in highlights:
            payload = _as_dict(value)
            if not payload and not isinstance(value, dict):
                rows.append({"模块": labels.get(key, key), "摘要": str(value), "数量": None})
                continue
            extra_bits: list[str] = []
            if key == "executable_orders":
                summary = _dict_child(payload, "summary")
                reason = humanize_executable_orders_reason(str(summary.get("reason_code") or ""))
                if reason:
                    extra_bits.append(f"执行口径={reason}")
                buy_ratio = _float_or_none(summary.get("buy_value_ratio_of_decision_value"))
                turnover_ratio = _float_or_none(summary.get("gross_turnover_ratio_of_decision_value"))
                if buy_ratio is not None:
                    extra_bits.append(f"买入金额占比={buy_ratio:.2%}")
                if turnover_ratio is not None:
                    extra_bits.append(f"换手占比={turnover_ratio:.2%}")
            count = next((payload[count_key] for count_key in ("count", "excluded_total", "excluded_symbols_count", "issue_count", "symbol_count", "order_count") if count_key in payload), None)
            brief = ", ".join([item for item in [str(payload.get("status") or ""), str(payload.get("reason") or ""), *extra_bits] if item]) or "（无摘要字段）"
            rows.append({"模块": labels.get(key, key), "摘要": brief, "数量": count})
        st.table(rows)
    else:
        st.write("（无额外诊断字段）")

    if diagnostics:
        with st.expander("查看诊断详情（按模块）", expanded=False):
            for key, value in highlights:
                payload = _as_dict(value)
                if payload:
                    st.markdown(f"**{key}**")
                    st.json(payload)


def _render_raw_json_details(
    *,
    st: _StreamlitLike,
    full_plan: Mapping[str, object],
    src: Mapping[str, object],
    signals: Sequence[Mapping[str, object]],
    diagnostics: Mapping[str, object],
    plan_path: str,
) -> None:
    raw_key = f"tp_show_raw_json::{full_plan.get('date', '')}::{plan_path}"
    if st.checkbox("显示原始 JSON（不建议日常查看）", value=False, key=raw_key):
        raw_payloads: tuple[tuple[str, object], ...] = (
            ("原始：计划来源", src),
            ("原始：信号", signals),
            ("原始：诊断", diagnostics),
        )
        for label, raw_payload in raw_payloads:
            if raw_payload:
                with st.expander(label, expanded=False):
                    st.json(raw_payload)


def render_team_and_diagnostics_panel(
    *,
    st: _StreamlitLike,
    full_plan: Mapping[str, object],
    src: Mapping[str, object],
    diagnostics: Mapping[str, object],
    signals: Sequence[Mapping[str, object]],
    trader_evidence: Mapping[str, object],
    plan_path: str,
    expected_trader_types: Sequence[str],
    build_team_seat_risk_readout: Callable[[Mapping[str, object]], JsonDict | None],
    build_trader_team_seat_feedback_rows: Callable[[Mapping[str, object]], JsonRows],
    build_single_trader_seat_state_action_readout: Callable[[str, Mapping[str, object] | None], JsonDict | None],
    build_seat_state_snapshot_readout: Callable[[Mapping[str, object] | None], JsonDict | None],
    humanize_executable_orders_reason: Callable[[str | None], str | None],
) -> None:
    """渲染团队协作与诊断汇总；只消费调用方已准备的事实。"""
    team_readout = build_team_seat_risk_readout(diagnostics)
    if isinstance(team_readout, dict) and team_readout:
        st.markdown("**团队协作与仓位风险（人话）**")
        st.caption("这块回答三个问题：今天是不是太拥挤、哪些席位受限制、主要限制来自哪里。")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("同票拥挤", _int_or_default(team_readout.get("same_symbol_count")))
        with c2:
            st.metric("拥挤行业", _int_or_default(team_readout.get("crowded_industry_count")))
        with c3:
            st.metric("拥挤主题", _int_or_default(team_readout.get("crowded_theme_count")))
        with c4:
            st.metric(
                "受限/冻结席位",
                _int_or_default(team_readout.get("limited_count")) + _int_or_default(team_readout.get("frozen_count")),
            )

        if any(_int_or_default(team_readout.get(key)) > 0 for key in ("same_symbol_count", "limited_count", "frozen_count")):
            st.warning("今天团队层已经看到一定拥挤或席位限制；这不代表不能交易，但说明总账户要更注意分散和节奏。")
        else:
            st.success("今天团队层没有看到明显的总账户拥挤或席位冻结信号。")

        previews = (
            ("同票拥挤预览", "same_symbol_preview"),
            ("拥挤行业预览", "crowded_industry_preview"),
            ("拥挤主题预览", "crowded_theme_preview"),
        )
        for label, key in previews:
            values = _as_list(team_readout.get(key))
            if values:
                st.write(f"- {label}：" + "、".join(str(value) for value in values))
        limited_preview = [str(value) for value in _as_list(team_readout.get("limited_preview"))[:3]]
        frozen_preview = [str(value) for value in _as_list(team_readout.get("frozen_preview"))[:3]]
        if limited_preview or frozen_preview:
            st.write("- 受影响席位：" + "、".join(limited_preview + frozen_preview))
        top_constraints = _as_list(team_readout.get("top_constraints"))
        if top_constraints:
            st.write(
                "- 主要限制原因："
                + "；".join(
                    f"{str(value.get('reason') or '未知')}（{_int_or_default(value.get('seat_count'))}席位）"
                    for value in top_constraints[:3]
                    if isinstance(value, dict)
                )
            )
        evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
        if evidence_status_line:
            st.caption("证据来源：" + evidence_status_line)
        unassigned_count = _int_or_default(team_readout.get("legacy_unassigned_symbol_count"))
        if unassigned_count > 0:
            st.info(f"仍有 {unassigned_count} 只历史持仓还没有稳定归属到具体席位；这会影响团队归因判断，当前应把它看成过渡期事实。")

        with st.expander("查看团队席位管理原始证据（只读）", expanded=False):
            raw_exposure = _as_dict(team_readout.get("raw_exposure"))
            if raw_exposure:
                st.markdown("**团队账户暴露原始快照(team_account_exposure)**")
                st.json(raw_exposure)
            raw_budget = _as_dict(team_readout.get("raw_budget"))
            if raw_budget:
                st.markdown("**团队席位预算原始快照(team_seat_budget)**")
                st.json(raw_budget)

    arbitration_weights = _as_dict(diagnostics.get("arbitration_weights"))
    if arbitration_weights:
        st.markdown("**团队观点采用权重（只解释信号来源，不等于最终仓位）**")
        artifacts = _dict_child(arbitration_weights, "artifacts")
        carry = _dict_child(arbitration_weights, "carry_forward")
        generated_at = str(artifacts.get("generated_at") or carry.get("last_generated_at") or "").strip()
        summary_values = (
            ("采用模式", arbitration_weights.get("mode")),
            ("原因", arbitration_weights.get("reason")),
            ("窗口终点", arbitration_weights.get("window_end")),
            ("生成时间", generated_at),
            ("距今交易日", arbitration_weights.get("staleness_trading_days")),
            ("报告文件", arbitration_weights.get("report_path")),
        )
        summary_rows = [{"字段": label, "值": str(value)} for label, value in summary_values if value is not None and str(value).strip()]
        if summary_rows:
            st.table(summary_rows)
        weights = _dict_child(arbitration_weights, "weights")
        if weights:
            ordered = [trader for trader in expected_trader_types if trader in weights]
            ordered.extend(sorted(key for key in weights if key not in ordered))
            st.table([{"Trader": trader, "采用权重": _float_or_default(weights.get(trader))} for trader in ordered])

    contributions = _as_dict(diagnostics.get("team_contributions"))
    if contributions:
        st.markdown("**各 Trader 观点贡献（只解释来源，不等于最终预算）**")
        contribution_rows = _as_list(contributions.get("by_trader"))
    else:
        contribution_rows = []
    if contribution_rows:
        st.table(
            [
                {
                    "Trader": str(row.get("trader") or ""),
                    "采用权重": _float_or_default(row.get("weight_used")),
                    "贡献占比": _fmt_pct_metric(row.get("contribution_pct")),
                    "入选标的数": _int_or_default(row.get("symbol_count")),
                }
                for row in contribution_rows
                if isinstance(row, dict)
            ]
        )

    trader_feedback_rows = build_trader_team_seat_feedback_rows(diagnostics)
    if trader_feedback_rows:
        st.markdown("**各 Trader 今日席位反馈（只读，不等于最终自动调仓）**")
        st.table(
            [
                {
                    "Trader": str(row.get("trader") or ""),
                    "今日状态": str(row.get("status") or ""),
                    "限制原因": str(row.get("constraints") or ""),
                    "可动现金": str(row.get("deployable_cash") or ""),
                    "持仓数": _int_or_default(row.get("positions")),
                    "表现证据": str(row.get("performance") or ""),
                }
                for row in trader_feedback_rows
            ]
        )
        briefs = [f"{str(row.get('trader') or '')}：{str(row.get('evidence') or '')}" for row in trader_feedback_rows[:4]]
        st.caption("证据来源以团队席位预算快照为准：" + " | ".join(briefs))

    current_trader_type = str(_dict_child(full_plan, "plan_metadata").get("trader_type") or _dict_child(src, "plan_metadata").get("trader_type") or "").strip()
    trader_diag = _dict_child(diagnostics, "trader")
    action_readout = build_single_trader_seat_state_action_readout(
        current_trader_type,
        _dict_child(trader_diag, "seat_state_action_summary") or None,
    )
    if isinstance(action_readout, dict) and action_readout:
        st.markdown("**当前 Trader 席位动作摘要（只读，不等于完整交易能力）**")
        st.write(str(action_readout.get("headline") or ""))
        summary_line = str(action_readout.get("summary_line") or "").strip()
        if summary_line:
            st.caption("动作摘要：" + summary_line)
        note = str(action_readout.get("note") or "").strip()
        if note:
            st.caption("非买入主因：" + note)
        held_rows = _as_list(action_readout.get("held_reasoning_rows"))
        if held_rows:
            st.caption("结构化 held 证据（人话表格）：")
            st.table(held_rows)

    seat_state_readout = build_seat_state_snapshot_readout(trader_evidence)
    if isinstance(seat_state_readout, dict):
        warning = str(seat_state_readout.get("warning") or "").strip()
        if warning:
            st.warning(warning)
    if isinstance(seat_state_readout, dict) and _as_list(seat_state_readout.get("rows")):
        st.markdown("**团队批准后席位状态摘要（只读，不等于各 Trader 已真正消费）**")
        st.table(
            [
                {
                    "Trader": str(row.get("trader") or ""),
                    "今日状态": str(row.get("status") or ""),
                    "今日可批新增": str(row.get("approved_buying_power") or ""),
                    "可动现金": str(row.get("deployable_cash") or ""),
                    "已占用资本": str(row.get("committed_capital") or ""),
                    "持仓摘要": str(row.get("positions") or ""),
                    "限制原因": str(row.get("constraints") or ""),
                }
                for row in _as_list(seat_state_readout.get("rows"))
                if isinstance(row, dict)
            ]
        )
        summary_line = str(seat_state_readout.get("summary_line") or "").strip()
        if summary_line:
            st.caption("快照口径：" + summary_line)

    homogeneity = _as_dict(diagnostics.get("signal_homogeneity"))
    if homogeneity:
        st.markdown('**同质化指标（越高越像"大家都在做同一件事"）**')
        max_pair = _dict_child(homogeneity, "max_pairwise_jaccard")
        consensus = _dict_child(homogeneity, "consensus_count_stats")
        c1, c2, c3 = st.columns(3)
        with c1:
            average = _float_or_none(homogeneity.get("avg_pairwise_jaccard"))
            st.metric("平均重合度(Jaccard)", f"{average:.3f}" if average is not None else "未知")
        with c2:
            maximum = _float_or_none(max_pair.get("jaccard"))
            st.metric("最大重合度", f"{maximum:.3f}" if maximum is not None else "未知")
        with c3:
            average_consensus = _float_or_none(consensus.get("avg"))
            st.metric("平均共识（参与 Trader 数）", f"{average_consensus:.2f}" if average_consensus is not None else "未知")
        if max_pair.get("a") and max_pair.get("b"):
            st.write(f"最大重合对：{max_pair.get('a')} vs {max_pair.get('b')}")
        pairs = _as_list(homogeneity.get("pairwise_jaccard"))
        if pairs:
            st.table(
                [
                    {
                        "Trader A": str(pair.get("a") or ""),
                        "Trader B": str(pair.get("b") or ""),
                        "重合数": _int_or_default(pair.get("intersection")),
                        "并集数": _int_or_default(pair.get("union")),
                        "重合度(Jaccard)": f"{_float_or_default(pair.get('jaccard')):.3f}" if pair.get("jaccard") is not None else "未知",
                    }
                    for pair in pairs
                    if isinstance(pair, dict)
                ]
            )

    _render_diagnostics_summary(
        st=st,
        diagnostics=diagnostics,
        humanize_executable_orders_reason=humanize_executable_orders_reason,
    )
    _render_raw_json_details(
        st=st,
        full_plan=full_plan,
        src=src,
        signals=signals,
        diagnostics=diagnostics,
        plan_path=plan_path,
    )
