"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_readonly_panels.py
文件名：trading_plan_page_readonly_panels.py
文件职责：承接 TradingPlan 页面中 TradeGate / StockSelection 两块只读摘要渲染，减少主页面文件体积。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd


def render_trade_gate_pre_execution_summary(
    *,
    st: Any,
    snapshot: dict[str, Any] | None,
    humanize_trade_gate_decision: Callable[[object], str],
    humanize_yes_no: Callable[[object], str],
) -> None:
    st.subheader("执行前门禁快照（TradeGate）")
    st.caption("这里先看今天计划在执行前有没有被门禁挡住，以及挡住的直接原因是什么。")
    st.caption("数据来源：runtime_data/trade_gate_pre_execution.json（只读事实）。")

    if snapshot is None:
        st.info("暂无门禁快照（尚未落盘）。它会由 daily_workflow -> TRADER_PLAN_EXPORT 生成并写入。")
        return

    decision_raw = snapshot.get("trade_gate_pre_execution")
    decision: dict[str, Any] = decision_raw if isinstance(decision_raw, dict) else {}
    as_of_date = snapshot.get("as_of_date")
    workflow_id = snapshot.get("workflow_id")
    snapshot_path = snapshot.get("_snapshot_path")
    gate_version_id = decision.get("gate_version_id")
    trade_enabled = decision.get("trade_enabled")
    decision_code = decision.get("decision")
    reason = decision.get("reason")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("计划日", str(as_of_date) if as_of_date else "-")
    with c2:
        st.metric("门禁版本", str(gate_version_id) if gate_version_id else "-")
    with c3:
        st.metric("门禁决策", humanize_trade_gate_decision(decision_code))
    with c4:
        st.metric("是否允许交易", humanize_yes_no(trade_enabled))

    if workflow_id:
        st.caption(f"工作流 ID：{workflow_id}")
    if snapshot_path:
        st.caption(f"来源文件：{snapshot_path}")
    if reason:
        st.write(f"阻断或放行原因：{reason}")

    evidence_raw = decision.get("evidence")
    evidence: dict[str, Any] = evidence_raw if isinstance(evidence_raw, dict) else {}
    rec_raw = evidence.get("recommendation")
    rec: dict[str, Any] = rec_raw if isinstance(rec_raw, dict) else {}
    if rec:
        st.markdown("**建议摘要（只作证据展示，不直接绑定执行）**")
        st.json(rec)

    with st.expander("原始快照（只读 JSON）", expanded=False):
        st.json(snapshot)


def render_latest_stock_selection_summary(
    *,
    st: Any,
    expected_trader_types: tuple[str, ...],
    snapshot: dict[str, Any] | None,
    load_stock_name_map_for_ui: Callable[[], dict[str, str]],
) -> None:
    st.subheader("🎯 每日工作流选股落盘摘要（最近一次）")
    st.caption("这里先看今天 4 个 Trader 有没有产出候选，再看各自产出了多少。")
    st.caption("数据来源：runtime_data/stock_selection_history/*_stock_selection_by_trader.json（只读事实）。")

    if snapshot is None:
        st.info("暂无选股落盘事实文件。")
        return

    as_of_date = snapshot.get("as_of_date")
    generated_at = snapshot.get("generated_at")
    trace_id = snapshot.get("trace_id")
    snapshot_path = snapshot.get("_snapshot_path")
    by_trader_raw = snapshot.get("stock_selection_by_trader")
    by_trader: dict[str, Any] = by_trader_raw if isinstance(by_trader_raw, dict) else {}

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("快照日", str(as_of_date) if as_of_date else "-")
    with c2:
        st.metric("生成时间", str(generated_at) if generated_at else "-")
    with c3:
        st.metric("已产出 Trader 数", str(len(by_trader)) if by_trader else "0")
    with c4:
        total_selected = 0
        for tt in expected_trader_types:
            item = by_trader.get(tt)
            if not isinstance(item, dict):
                continue
            cnt = item.get("selection_count")
            if isinstance(cnt, int):
                total_selected += cnt
        st.metric("合计入选数", str(total_selected))

    if snapshot_path:
        st.caption(f"来源文件：{snapshot_path}")
    if trace_id:
        st.caption(f"跟踪 ID：{trace_id}")

    rows: list[dict[str, Any]] = []
    for tt in expected_trader_types:
        item = by_trader.get(tt)
        if not isinstance(item, dict):
            rows.append({"trader_type": tt, "selected_count": 0, "selection_kind": ""})
            continue
        sel = item.get("selected_symbols")
        count = item.get("selection_count")
        selected_count = count if isinstance(count, int) else (len(sel) if isinstance(sel, list) else 0)
        diagnostics = item.get("diagnostics")
        selection_kind = str(diagnostics.get("selection_kind") or "") if isinstance(diagnostics, dict) else ""
        rows.append(
            {
                "trader_type": str(item.get("trader_type") or tt),
                "selected_count": int(selected_count),
                "selection_kind": selection_kind,
            }
        )

    cols = st.columns(4)
    for i, row in enumerate(rows[:4]):
        with cols[i]:
            st.metric(label=str(row.get("trader_type") or ""), value=str(row.get("selected_count") or 0))
            if row.get("selection_kind"):
                st.caption(f"产出口径：{row['selection_kind']}")

    if all(int(r.get("selected_count") or 0) == 0 for r in rows):
        st.warning("本次快照中所有 Trader 的选股结果均为空（可能是数据缺失/过滤过严/尚未跑通该日期数据链路）。")

    with st.expander("查看摘要表与入选样例（只读）", expanded=False):
        st.table(rows)
        name_map = load_stock_name_map_for_ui()
        top20_rows: list[dict[str, Any]] = []
        for tt in expected_trader_types:
            item = by_trader.get(tt)
            if not isinstance(item, dict):
                continue
            sel = item.get("selected_symbols")
            if not isinstance(sel, list) or not sel:
                continue
            scores = item.get("scores") if isinstance(item.get("scores"), list) else []
            for rank, symbol in enumerate([str(x) for x in sel[:20] if str(x).strip()], start=1):
                score_value = scores[rank - 1] if rank - 1 < len(scores) else None
                top20_rows.append(
                    {
                        "trader_type": tt,
                        "rank": rank,
                        "symbol": symbol,
                        "股票名称": name_map.get(symbol, ""),
                        "score": f"{float(score_value):.6f}" if isinstance(score_value, (int, float)) else "",
                    }
                )
        if top20_rows:
            st.markdown("**4 个 Trader 最近一次入选前 20（只读）**")
            st.dataframe(
                pd.DataFrame(top20_rows).rename(columns={"trader_type": "Trader", "score": "分数"}),
                use_container_width=True,
                hide_index=True,
            )
            if not name_map:
                st.caption("提示：未读取到 stock_basic 名称映射，本表仅展示代码。")


def render_workflow_history_section(
    *,
    st: Any,
    today: date,
    workflow_plan_root: Path,
    build_today_workflow_plan_status: Callable[..., dict[str, Any]],
    load_workflow_plans_index: Callable[[], list[dict[str, Any]]],
    load_workflow_plan: Callable[[dict[str, Any]], dict[str, Any] | None],
    build_view_plan_from_raw_plan: Callable[..., dict[str, Any]],
    render_plan: Callable[[dict[str, Any]], None],
) -> None:
    st.caption(
        "数据来源：reports/trader_plans/YYYY-MM-DD/*.json（每日工作流落盘，近1年）；"
        "业务主口径只看 baseline / final，default 只作为正式入口展示。"
    )
    today_status = build_today_workflow_plan_status(
        plan_root=workflow_plan_root,
        today=today,
    )
    banner_text = str(today_status.get("today_formal_plan_banner_text") or "").strip()
    banner_level = str(today_status.get("today_formal_plan_banner_level") or "").strip().lower()
    if banner_text:
        if banner_level == "error":
            st.error(banner_text)
        elif banner_level == "warning":
            st.warning(banner_text)
        elif banner_level == "success":
            st.success(banner_text)

    plans = load_workflow_plans_index()
    if not plans:
        st.info("暂无落盘交易计划文件。")
        return

    available_dates = sorted({p["date"] for p in plans if p.get("date")})
    preferred_date = st.session_state.get("workflow_plan_selected_date")
    date_index = (
        available_dates.index(preferred_date)
        if isinstance(preferred_date, str) and preferred_date in available_dates
        else len(available_dates) - 1
    )

    selector_left, selector_right = st.columns(2)
    with selector_left:
        selected_date = st.selectbox(
            "选择日期（落盘）",
            options=available_dates,
            index=date_index,
            key="workflow_plan_selected_date",
        )

    date_plans = [p for p in plans if p.get("date") == selected_date]
    if not date_plans:
        st.info("该日期下没有落盘计划文件。")
        return

    file_options = [p.get("file_name", "") for p in date_plans]
    display_by_file = {
        str(p.get("file_name") or ""): str(p.get("display_label") or p.get("file_name") or "")
        for p in date_plans
    }
    preferred_file = st.session_state.get("workflow_plan_selected_file")
    file_index = (
        file_options.index(preferred_file)
        if isinstance(preferred_file, str) and preferred_file in file_options
        else 0
    )

    with selector_right:
        file_choice = st.selectbox(
            "选择计划文件",
            options=file_options,
            index=file_index,
            format_func=lambda value: display_by_file.get(str(value), str(value)),
            key="workflow_plan_selected_file",
        )

    selected = next((p for p in date_plans if p.get("file_name") == file_choice), None)
    if selected is None:
        st.error("选择的计划文件不存在（索引异常）。")
        return

    full_plan = load_workflow_plan(selected)
    if not full_plan:
        st.error("计划文件读取失败或内容为空。")
        return

    with st.expander("查看计划详情", expanded=True):
        render_plan(
            build_view_plan_from_raw_plan(
                as_of_date=str(selected_date),
                raw_plan=full_plan,
                plan_path=str(selected.get("path") or ""),
            )
        )
