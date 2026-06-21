"""
文件路径：zui/pages/system_overview_page_sections.py
文件名：system_overview_page_sections.py
文件职责：承接 system_overview_page 中稳定的大块 section 渲染，降低主页面文件长度并保持 UI 只读语义不变。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd


def render_system_status_section(
    *,
    st: Any,
    service_orchestrator: object | None,
    logger: Any,
    coerce_service_states_from_orchestration_status: Callable[[object | None], dict[str, str]],
    load_latest_trader_rl_training_entries: Callable[[], dict[str, dict[str, Any]]],
    load_latest_rl_manual_compat_training_report: Callable[[], dict[str, Any] | None],
    build_rl_workspace_entry_summary: Callable[..., dict[str, Any]],
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
    try_read_json_dict: Callable[..., dict[str, Any] | None],
    extract_team_seat_readout_from_offline_eval: Callable[[dict[str, Any] | None], dict[str, Any] | None],
) -> None:
    st.subheader("📊 系统状态")
    all_status: object | None = None
    if service_orchestrator is not None:
        try:
            all_status = service_orchestrator.get_orchestration_status()
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("获取编排状态失败: %s", e)
            all_status = None

    service_states = coerce_service_states_from_orchestration_status(all_status)
    orch_enabled = bool(service_states)
    bad_modules_preview: list[str] = []
    if orch_enabled:
        bad_modules_preview = [
            str(name)
            for name, state in service_states.items()
            if str(state).lower() != "running"
        ][:10]
    if bad_modules_preview:
        st.warning("编排器内存在未运行服务（预览）：" + "、".join(bad_modules_preview))
    if orch_enabled and service_states:
        with st.expander("查看模块状态详情（ServiceOrchestrator）", expanded=False):
            rows = [{"module": str(k), "state": str(v)} for k, v in sorted(service_states.items())]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if st.button("打开后台服务页（推荐）", use_container_width=True):
        st.session_state.current_page = "background_service"
        st.rerun()

    st.divider()
    st.subheader("🎯 选股信息入口")
    st.write(
        "原来的 `选股链路摘要` 和 `StockSelector 配置` 已迁到导航 `选股与模型 -> 选股总览`。"
        "想看正式选股版本、最近快照、当前生效配置（effective_config），请去新页。"
    )
    if st.button("打开选股信息页（推荐）", use_container_width=True):
        st.session_state.current_page = "stock_selection_info"
        st.rerun()

    rl_latest = load_latest_trader_rl_training_entries()
    rl_manual_compat_last = load_latest_rl_manual_compat_training_report() or {}
    rl_workspace_summary = build_rl_workspace_entry_summary(
        rl_latest=rl_latest,
        rl_manual_compat_last=rl_manual_compat_last,
    )
    st.markdown("### 🧠 RL 摘要入口")
    st.write(
        "这里只保留 RL 的全局摘要。想看正式冠军、最近训练、正式赚钱证据、RL 归因、训练后云端复盘，请转到导航 `选股与模型 -> RL训练总览`。"
    )
    rr1, rr2, rr3, rr4 = st.columns(4)
    with rr1:
        st.metric("最近有训练记录的 Trader 数", int(rl_workspace_summary.get("latest_ready_trader_count") or 0))
    with rr2:
        st.metric("最近观察版本", text_or_dash(rl_workspace_summary.get("latest_schema")))
    with rr3:
        st.metric(
            "手工训练状态",
            status_text(
                rl_workspace_summary.get("manual_training_status")
                or rl_workspace_summary.get("high_budget_status")
            ),
        )
    with rr4:
        st.metric("最近晋升数", int(rl_workspace_summary.get("promoted_count") or 0))
    st.write(f"- **手工训练报告文件**：`{text_or_dash(rl_workspace_summary.get('report_path'))}`")
    promoted_traders = list(rl_workspace_summary.get("promoted_traders") or [])
    if promoted_traders:
        st.write(f"- **最近晋升 Trader**：`{','.join(str(item) for item in promoted_traders)}`")
    st.info("需要深入看 RL 时，请转到左侧导航 `选股与模型 -> RL训练总览`。")

    st.divider()
    st.subheader("🧰 系统工具入口")
    t1, t2, t3 = st.columns(3)
    with t1:
        if st.button("打开系统工具页", use_container_width=True, key="system_overview_jump_tools_catalog"):
            st.session_state.current_page = "tools_catalog"
            st.rerun()
    with t2:
        if st.button("打开后台服务页", use_container_width=True, key="system_overview_jump_background_service"):
            st.session_state.current_page = "background_service"
            st.rerun()
    with t3:
        if st.button("打开系统内省页", use_container_width=True, key="system_overview_jump_system_introspection"):
            st.session_state.current_page = "system_introspection"
            st.rerun()

    st.divider()
    st.subheader("📈 交易计划离线评估摘要（只读事实）")

    tp_eval = try_read_json_dict("runtime_data/trading_plan_offline_eval_last.json") or {}
    if not tp_eval:
        st.info("暂无离线评估报告：runtime_data/trading_plan_offline_eval_last.json")
        return

    gen = text_or_dash(tp_eval.get("generated_at"))
    win_end = text_or_dash(tp_eval.get("window_end"))
    st.caption(f"生成时间（UTC）：{gen}；窗口终点：{win_end}")
    st.caption(
        "说明：cand=交易计划信号回放；gov=governed 并行产物回放；eq=同 universe 等权基线；delta=cand-eq。默认展示 horizon=60（不足则回退 20/5）。"
    )

    team_readout = extract_team_seat_readout_from_offline_eval(tp_eval)
    if isinstance(team_readout, dict) and team_readout:
        st.markdown("**团队协作与仓位风险（window_end 人话总览）**")
        st.caption("这块用于解释：最近一轮离线评估所对应的默认团队计划，在总账户层面是否已经出现拥挤或席位限制。")
        c_t1, c_t2, c_t3, c_t4 = st.columns(4)
        with c_t1:
            st.metric("同票拥挤", int(team_readout.get("same_symbol_count") or 0))
        with c_t2:
            st.metric("拥挤行业", int(team_readout.get("crowded_industry_count") or 0))
        with c_t3:
            st.metric("拥挤主题", int(team_readout.get("crowded_theme_count") or 0))
        with c_t4:
            st.metric(
                "受限/冻结席位",
                int(team_readout.get("limited_count") or 0) + int(team_readout.get("frozen_count") or 0),
            )
        summary_bits: list[str] = []
        if team_readout.get("same_symbol_preview"):
            summary_bits.append("同票=" + "、".join([str(x) for x in (team_readout.get("same_symbol_preview") or [])[:3]]))
        if team_readout.get("crowded_industry_preview"):
            summary_bits.append("行业=" + "、".join([str(x) for x in (team_readout.get("crowded_industry_preview") or [])[:3]]))
        if team_readout.get("limited_preview") or team_readout.get("frozen_preview"):
            seats_preview = [
                str(x)
                for x in ((team_readout.get("limited_preview") or [])[:2] + (team_readout.get("frozen_preview") or [])[:2])
            ]
            summary_bits.append("受影响席位=" + "、".join(seats_preview))
        if summary_bits:
            st.write("- " + "；".join(summary_bits))
        top_constraints = team_readout.get("top_constraints") if isinstance(team_readout.get("top_constraints"), list) else []
        if top_constraints:
            st.write(
                "- 主要限制原因：" + "；".join([
                    f"{str(x.get('reason') or '未知')}（{int(x.get('seat_count') or 0)}席位）"
                    for x in top_constraints[:3]
                    if isinstance(x, dict)
                ])
            )
        evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
        if evidence_status_line:
            st.caption("证据来源：" + evidence_status_line)
        trader_feedback_rows = team_readout.get("trader_feedback_rows") if isinstance(team_readout.get("trader_feedback_rows"), list) else []
        if trader_feedback_rows:
            st.write("- 分 Trader 席位反馈：" + "；".join([
                f"{str(r.get('trader') or '')}={status_text(r.get('status'))}，限制={str(r.get('constraints') or '')}"
                for r in trader_feedback_rows[:3]
                if isinstance(r, dict)
            ]))
        seat_state_action_rows = team_readout.get("seat_state_action_rows") if isinstance(team_readout.get("seat_state_action_rows"), list) else []
        if seat_state_action_rows:
            st.write("- Trader 席位动作：" + "；".join([
                f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
                for r in seat_state_action_rows[:3]
                if isinstance(r, dict)
            ]))
        action_evidence_rows = team_readout.get("seat_state_action_evidence_rows") if isinstance(team_readout.get("seat_state_action_evidence_rows"), list) else []
        if action_evidence_rows:
            st.caption("结构化 held 证据：这能直接看出各席位当前仓位、目标仓位和预算事实。")
            st.table(action_evidence_rows[:6])
        comparison_rows = team_readout.get("seat_state_action_comparison_rows") if isinstance(team_readout.get("seat_state_action_comparison_rows"), list) else []
        comparison_summary_line = str(team_readout.get("seat_state_action_comparison_summary_line") or "").strip()
        alert_summary_line = str(team_readout.get("seat_state_action_alert_summary_line") or "").strip()
        if comparison_rows:
            st.caption("4 个 Trader 并排对比：更适合一眼判断谁偏保守、谁更激进。")
            if comparison_summary_line:
                st.write("- Held 动作对比：" + comparison_summary_line)
            if alert_summary_line:
                st.write("- 异常高亮：" + alert_summary_line)
            st.table(comparison_rows[:4])
        held_add_summary_line = str(team_readout.get("held_add_summary_line") or "").strip()
        if held_add_summary_line:
            st.write("- 加仓动作摘要：" + held_add_summary_line)


def render_periodic_workbench_section(
    *,
    st: Any,
    get_data_update_schedule_config: Callable[[], dict[str, str]],
    get_data_update_history_entries: Callable[..., list[dict[str, Any]]],
    build_periodic_workbench_rows: Callable[..., list[dict[str, Any]]],
    build_periodic_non_training_workbench_rows: Callable[..., list[dict[str, Any]]],
    load_active_training_tasks: Callable[[], list[dict[str, Any]]],
    normalize_utc_text: Callable[[object], str],
    format_progress_pct: Callable[[object], str],
    format_eta_compact: Callable[[object], str],
    summarize_active_training_profile: Callable[[dict[str, Any]], str],
    status_text: Callable[[object], str],
    humanize_periodic_workbench_dataframe: Callable[[pd.DataFrame], pd.DataFrame],
) -> None:
    st.subheader("🗂️ 周期工作台")
    st.caption(
        '说明：拆成"训练任务表"和"其他自动任务表"，统一展示正式 cron / 最近一次落盘结果 / 手工正式训练进度。'
        "只读 facts-only（事实文件），不在 UI 内发明任务状态，也不触发训练。"
    )
    schedule = get_data_update_schedule_config()
    history_entries = get_data_update_history_entries(limit=300)
    training_rows = build_periodic_workbench_rows(schedule=schedule, history_entries=history_entries)
    active_training_tasks = [
        task
        for task in load_active_training_tasks()
        if isinstance(task, dict) and str(task.get("status") or "").strip().lower() == "running"
    ]
    automation_rows = build_periodic_non_training_workbench_rows(schedule=schedule, history_entries=history_entries)
    if not training_rows and not automation_rows:
        st.info("暂无周期工作台数据。")
        return

    training_name_map = {
        str(row.get("job_key") or ""): {
            "job_name_en": str(row.get("job_name_en") or "-"),
            "job_name_zh": str(row.get("job_name_zh") or "-"),
        }
        for row in training_rows
        if isinstance(row, dict)
    }
    if active_training_tasks:
        st.markdown("**当前运行中训练**")
        active_rows = []
        for task in active_training_tasks:
            name_row = training_name_map.get(str(task.get("job_key") or ""), {})
            active_rows.append(
                {
                    "job_name_en": str(name_row.get("job_name_en") or task.get("job_key") or "-"),
                    "job_name_zh": str(name_row.get("job_name_zh") or task.get("job_key") or "-"),
                    "targets": ",".join(list(task.get("targets") or [])) or "-",
                    "active_traders": ",".join(list(task.get("active_traders") or [])) or "-",
                    "started_at_utc": normalize_utc_text(task.get("started_at_utc")),
                    "progress_pct": format_progress_pct(task.get("progress_pct")),
                    "eta": format_eta_compact(task.get("eta_seconds")),
                    "last_event": str(task.get("last_event") or "-"),
                    "profile_summary": summarize_active_training_profile(task),
                    "result_path": str(task.get("result_path") or "-"),
                }
            )
        st.dataframe(
            pd.DataFrame(active_rows).rename(
                columns={
                    "job_name_en": "任务英文名",
                    "job_name_zh": "任务中文名",
                    "targets": "训练对象",
                    "active_traders": "当前活跃 Trader",
                    "started_at_utc": "开始时间",
                    "progress_pct": "整体进度",
                    "eta": "预计剩余时间",
                    "last_event": "最近事件",
                    "profile_summary": "关键参数",
                    "result_path": "结果文件",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

    manual_training_row = next(
        (
            row
            for row in training_rows
            if str(row.get("job_key") or "").strip() in {"rl_manual_compat_training", "rl_high_budget_training"}
        ),
        None,
    )
    if isinstance(manual_training_row, dict) and str(manual_training_row.get("last_status") or "").lower() == "running":
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("手工训练进度", str(manual_training_row.get("progress_pct") or "-"))
        with c2:
            st.metric("手工训练预计剩余时间", str(manual_training_row.get("eta") or "-"))
        with c3:
            st.metric("当前状态", status_text(manual_training_row.get("last_status")))
        with c4:
            st.metric("最近完成", str(manual_training_row.get("last_result_summary") or "-"))

    preferred = [
        "job_name_en",
        "job_name_zh",
        "business_meaning_zh",
        "frequency",
        "cron",
        "last_started_at",
        "last_finished_at",
        "last_status",
        "last_result_summary",
        "progress_pct",
        "eta",
        "artifact_path",
    ]
    rename = {
        "job_name_en": "英文名",
        "job_name_zh": "中文名",
        "business_meaning_zh": "业务意义",
        "frequency": "周期频率",
        "cron": "正式调度表达式",
        "last_started_at": "上次开始时间",
        "last_finished_at": "上次结束时间",
        "last_status": "上次结果",
        "last_result_summary": "结果摘要",
        "progress_pct": "整体进度",
        "eta": "预计剩余时间",
        "artifact_path": "结果文件",
    }
    st.markdown("**训练任务表**")
    if training_rows:
        df_training = pd.DataFrame(training_rows)
        show_cols = [c for c in preferred if c in df_training.columns]
        view = humanize_periodic_workbench_dataframe(df_training[show_cols]).rename(columns=rename)
        st.dataframe(view, use_container_width=True, hide_index=True)
    else:
        st.info("暂无训练任务事实。")

    st.markdown("**其他自动任务表**")
    if automation_rows:
        df_auto = pd.DataFrame(automation_rows)
        show_cols = [c for c in preferred if c in df_auto.columns]
        view = humanize_periodic_workbench_dataframe(df_auto[show_cols]).rename(columns=rename)
        st.dataframe(view, use_container_width=True, hide_index=True)
    else:
        st.info("暂无其他自动任务事实。")
    st.caption(
        '注：手工正式训练的"整体进度/预计剩余时间"优先来自 '
        '`runtime_data/tmp/rl_manual_compat_training_progress_last.json`，'
        '旧兼容别名仍是 `runtime_data/tmp/rl_high_budget_training_progress_last.json`；'
        "当前运行中训练来自 `runtime_data/tmp/active_training_tasks.json`；"
        "其他自动任务以 `data_cache/data_update_history/` 的最近一次真实落盘为准。"
    )
