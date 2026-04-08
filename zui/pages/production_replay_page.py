"""
文件路径：zui/pages/production_replay_page.py
文件名：production_replay_page.py
文件职责：
- 在 UI 中展示生产对齐回放的运行状态、历史记录和启动入口；
- 帮助用户直接用“当前正式主链”做历史重放，而不是只靠命令行。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.production_replay_page_service import start_production_replay_background
from zui.services.system_tools_data_service import (
    build_production_aligned_replay_report_detail,
    build_production_aligned_replay_view_model,
)


class ProductionReplayPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="production_replay", title="🎬 生产对齐回放")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "这页回答的是：如果用今天最新正式主链去重放过去一段时间，结果会怎样。人话：它更接近“真钱前最后验收”，不是普通训练快验。"
        )
        view = build_production_aligned_replay_view_model()
        runtime = view.get("runtime") if isinstance(view.get("runtime"), dict) else {}
        runtime_progress = runtime.get("progress") if isinstance(runtime.get("progress"), dict) else {}

        st.write(f"- **当前状态**：`{str(view.get('status') or 'missing')}`")
        st.write(f"- **运行态文件**：`{str(view.get('runtime_path') or '')}`")
        st.write(f"- **历史目录**：`{str(view.get('history_dir') or '')}`")
        st.write(f"- **锁文件**：`{str(view.get('lock_path') or '')}`")
        st.write(
            f"- **可用快照范围**：`{str((view.get('snapshot_bounds') or {}).get('first_date') or '未知')}`"
            f" → `{str((view.get('snapshot_bounds') or {}).get('last_date') or '未知')}`"
        )
        st.write(
            f"- **历史计划范围**：`{str((view.get('plan_bounds') or {}).get('first_date') or '未知')}`"
            f" → `{str((view.get('plan_bounds') or {}).get('last_date') or '未知')}`"
        )

        default_start = str(view.get("default_start_date") or "")
        default_end = str(view.get("default_end_date") or "")
        form_key_prefix = "production_replay_form"
        with st.form(key=form_key_prefix):
            start_date = st.text_input("开始日期", value=default_start)
            end_date = st.text_input("结束日期", value=default_end)
            replay_mode = st.selectbox(
                "回放模式",
                options=list(view.get("supported_replay_modes") or []),
                index=max(0, list(view.get("supported_replay_modes") or []).index(str(view.get("default_replay_mode") or "rebuild_all_with_current_incumbents"))),
                help="推荐默认用当前正式主链整段重建；如果你想看历史原证据，就切到 historical_artifacts_only。",
            )
            window_sampling = st.selectbox(
                "窗口采样",
                options=list(view.get("supported_window_sampling") or []),
                index=max(0, list(view.get("supported_window_sampling") or []).index(str(view.get("default_window_sampling") or "latest_only"))),
            )
            trader_types = st.multiselect(
                "Traders",
                options=list(view.get("default_trader_types") or []),
                default=list(view.get("default_trader_types") or []),
            )
            horizons = st.multiselect(
                "Horizons",
                options=[5, 20, 60],
                default=list(view.get("default_horizons") or []),
            )
            dry_run = st.checkbox("只做 dry-run（不正式回放）", value=False)
            submitted = st.form_submit_button("启动后台回放")

        if submitted:
            result = start_production_replay_background(
                start_date=str(start_date).strip(),
                end_date=str(end_date).strip(),
                replay_mode=str(replay_mode),
                window_sampling=str(window_sampling),
                trader_types=[str(item) for item in trader_types],
                horizons=[int(item) for item in horizons],
                dry_run=bool(dry_run),
            )
            if str(result.get("status") or "") == "started":
                st.success(str(result.get("message") or "已启动"))
                st.write(f"- **后台 PID**：`{int(result.get('pid') or 0)}`")
                st.write(f"- **日志文件**：`{str(result.get('log_path') or '')}`")
            elif str(result.get("status") or "") == "busy":
                st.warning(str(result.get("message") or "已有任务运行中"))
            else:
                for item in list(result.get("issues") or []):
                    st.error(str(item))

        st.markdown("### 当前运行态")
        st.write(f"- **运行状态**：`{str(runtime.get('status') or 'missing')}`")
        st.write(f"- **阶段**：`{str(runtime.get('phase') or '未知')}`")
        st.write(f"- **开始时间**：`{str(runtime.get('started_at') or '')}`")
        st.write(f"- **结束时间**：`{str(runtime.get('finished_at') or '')}`")
        st.write(f"- **结果状态**：`{str(runtime.get('result_status') or '')}`")
        st.write(f"- **结果原因**：`{str(runtime.get('result_reason') or '')}`")
        if runtime_progress:
            completed_days = int(runtime_progress.get("completed_days") or 0)
            total_days = int(runtime_progress.get("total_days") or 0)
            completed_windows = int(runtime_progress.get("completed_windows") or 0)
            total_windows = int(runtime_progress.get("total_windows") or 0)
            eta_seconds = runtime_progress.get("eta_seconds")
            if total_days > 0:
                st.progress(min(1.0, float(completed_days / max(total_days, 1))))
                st.write(f"- **日度进度**：`{completed_days}/{total_days}`")
            if total_windows > 0:
                st.write(f"- **窗口进度**：`{completed_windows}/{total_windows}`")
            if eta_seconds is not None:
                st.write(f"- **预计剩余秒数**：`{int(eta_seconds)}`")
            if str(runtime_progress.get("current_day") or "").strip():
                st.write(f"- **当前交易日**：`{str(runtime_progress.get('current_day') or '')}`")
            if str(runtime_progress.get("current_window_end") or "").strip():
                st.write(f"- **当前窗口末日**：`{str(runtime_progress.get('current_window_end') or '')}`")

        history_rows = list(view.get("history_rows") or [])
        st.markdown("### 历史记录")
        if history_rows:
            hist_df = pd.DataFrame(history_rows)
            preferred_cols = [
                "generated_at",
                "status",
                "start_date",
                "end_date",
                "replay_mode",
                "window_sampling",
                "duration_seconds",
                "resume_hits",
                "ok_count",
                "error_count",
                "path",
            ]
            cols = [c for c in preferred_cols if c in hist_df.columns]
            st.dataframe(hist_df[cols], use_container_width=True, hide_index=True)

            history_options = []
            for row in history_rows:
                if not isinstance(row, dict):
                    continue
                label = (
                    f"{str(row.get('generated_at') or '未知时间')}｜"
                    f"{str(row.get('start_date') or '?')}→{str(row.get('end_date') or '?')}｜"
                    f"{str(row.get('replay_mode') or '未知模式')}｜"
                    f"status={str(row.get('status') or 'unknown')}"
                )
                history_options.append((label, str(row.get("path") or "")))

            if history_options:
                selected_label = st.selectbox(
                    "选择一条历史回放查看详情",
                    options=[item[0] for item in history_options],
                    index=0,
                )
                selected_path = next((path for label, path in history_options if label == selected_label), "")
                detail = build_production_aligned_replay_report_detail(selected_path)

                st.markdown("### 历史结果详情")
                st.write(f"- **结果状态**：`{str(detail.get('result_status') or 'unknown')}`")
                st.write(f"- **结果原因**：`{str(detail.get('result_reason') or '')}`")
                st.write(f"- **回放摘要**：`{str(detail.get('summary') or '')}`")
                st.write(f"- **计划根目录**：`{str(detail.get('effective_plan_root') or '')}`")
                st.write(f"- **示例窗口**：`{str(detail.get('sample_window_end') or '')}`")
                st.write(f"- **20日收益口径可用角色数**：`{int(detail.get('compare_available_role_count') or 0)}`")
                st.write(f"- **离线评估结果文件**：`{str(detail.get('offline_eval_artifact_history_path') or '')}`")

                window_rows = list(detail.get("window_rows") or [])
                if window_rows:
                    st.markdown("**窗口级结果**")
                    st.dataframe(pd.DataFrame(window_rows), use_container_width=True, hide_index=True)

                compare_rows = list(detail.get("compare_rows") or [])
                if compare_rows:
                    st.markdown("**五路整体对比（default + 4 trader）**")
                    st.caption(
                        f"人话：下面统一按近 {int(detail.get('compare_horizon_days') or 20)} 个交易日正式回放口径比较谁最终更赚钱；这里的收益是最终净结果，按当前正式成本模型已包含费用/滑点影响。"
                    )
                    st.dataframe(pd.DataFrame(compare_rows), use_container_width=True, hide_index=True)

                curve_rows = list(detail.get("curve_rows") or [])
                if curve_rows:
                    curve_df = pd.DataFrame(curve_rows)
                    role_options = list(curve_df["role"].dropna().unique())
                    selected_roles = st.multiselect(
                        "折线图显示角色",
                        options=role_options,
                        default=role_options,
                        help="人话：勾选你想看的收益曲线，默认 5 条全开。",
                    )
                    if selected_roles:
                        chart_df = curve_df[curve_df["role"].isin(selected_roles)].pivot(
                            index="date",
                            columns="role",
                            values="cumulative_return",
                        )
                        st.markdown("**近20交易日累计收益折线**")
                        st.line_chart(chart_df, use_container_width=True)
                    else:
                        st.info("当前未选择任何收益曲线。")
        else:
            st.info("当前还没有生产对齐回放历史记录。")

        with st.expander("查看原始运行态 JSON", expanded=False):
            st.json(runtime)


def render_production_replay_page() -> None:
    page = ProductionReplayPage()
    page.render()


__all__ = ["ProductionReplayPage", "render_production_replay_page"]
