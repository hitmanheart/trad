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

_REPLAY_MODE_LABELS: dict[str, str] = {
    "historical_artifacts_only": "历史原始工件直读（historical_artifacts_only）",
    "rebuild_missing_artifacts": "只补缺失工件后重放（rebuild_missing_artifacts）",
    "rebuild_all_with_current_incumbents": "按当前正式主链整段重放（rebuild_all_with_current_incumbents）",
}

_WINDOW_SAMPLING_LABELS: dict[str, str] = {
    "latest_only": "每段只取最新窗口（latest_only）",
    "weekly": "按周抽样窗口（weekly）",
}

_STATUS_LABELS: dict[str, str] = {
    "missing": "缺失",
    "idle": "空闲",
    "running": "运行中",
    "started": "已启动",
    "busy": "忙碌",
    "ready": "就绪",
    "success": "成功",
    "completed": "已完成",
    "done": "已完成",
    "error": "错误",
    "failed": "失败",
    "unknown": "未知",
}

_HISTORY_COLUMN_LABELS: dict[str, str] = {
    "generated_at": "生成时间",
    "status": "结果状态",
    "start_date": "开始日期",
    "end_date": "结束日期",
    "replay_mode": "回放模式",
    "window_sampling": "窗口采样",
    "duration_seconds": "耗时（秒）",
    "resume_hits": "断点续跑命中次数",
    "ok_count": "成功窗口数",
    "error_count": "失败窗口数",
    "path": "结果文件",
}

_WINDOW_RESULT_COLUMN_LABELS: dict[str, str] = {
    "window_end": "窗口终点",
    "status": "结果状态",
    "summary": "结果摘要",
    "resumed": "是否断点续跑",
    "artifact_last": "最新工件路径",
    "artifact_history": "历史工件路径",
}

JsonDict = dict[str, object]
JsonList = list[object]
JsonRows = list[JsonDict]


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "未知"
    return _STATUS_LABELS.get(key, str(value))


def _humanize_replay_mode(value: object) -> str:
    key = str(value or "").strip()
    if not key:
        return "未知"
    return _REPLAY_MODE_LABELS.get(key, key)


def _humanize_window_sampling(value: object) -> str:
    key = str(value or "").strip()
    if not key:
        return "未知"
    return _WINDOW_SAMPLING_LABELS.get(key, key)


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


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _select_options(value: object) -> JsonList:
    return list(value) if isinstance(value, list) and value else []


def _select_index(options: JsonList, selected: object, default: object) -> int:
    target = str(selected or default)
    values = [str(item) for item in options]
    return values.index(target) if target in values else 0


def _safe_int(value: object, *, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            text = value.strip()
            return int(float(text)) if text else default
        if isinstance(value, (int, float)):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _json_rows(value: object) -> JsonRows:
    return [_dict_or_empty(item) for item in _list_or_empty(value) if isinstance(item, dict)]


def _build_history_display_df(history_rows: JsonRows) -> pd.DataFrame:
    hist_df = pd.DataFrame(history_rows)
    if hist_df.empty:
        return hist_df
    display_df = hist_df.copy()
    if "status" in display_df.columns:
        display_df["status"] = display_df["status"].map(_humanize_status)
    if "replay_mode" in display_df.columns:
        display_df["replay_mode"] = display_df["replay_mode"].map(_humanize_replay_mode)
    if "window_sampling" in display_df.columns:
        display_df["window_sampling"] = display_df["window_sampling"].map(_humanize_window_sampling)
    return display_df.rename(columns=_HISTORY_COLUMN_LABELS)


def _build_window_result_display_df(window_rows: JsonRows) -> pd.DataFrame:
    window_df = pd.DataFrame(window_rows)
    if window_df.empty:
        return window_df
    display_df = window_df.copy()
    if "status" in display_df.columns:
        display_df["status"] = display_df["status"].map(_humanize_status)
    if "resumed" in display_df.columns:
        display_df["resumed"] = display_df["resumed"].map(_yes_no_text)
    return display_df.rename(columns=_WINDOW_RESULT_COLUMN_LABELS)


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
        st.info(
            "这是研究/诊断入口，不是正式账本入口。它会把结果写到独立回放目录，"
            "不会覆盖正式 `reports/trader_plans/*`、`runtime_data/accounting/*` 或正式账户摘要。"
        )
        st.caption(
            "如果你的目标是重置正式模拟账户，请回到 `交易计划` 页使用“正式账户重置”；"
            "不要在这里给正式链临时换账户。"
        )
        view = _dict_or_empty(build_production_aligned_replay_view_model())
        runtime = _dict_or_empty(view.get("runtime"))
        runtime_progress = _dict_or_empty(runtime.get("progress"))
        snapshot_bounds = _dict_or_empty(view.get("snapshot_bounds"))
        plan_bounds = _dict_or_empty(view.get("plan_bounds"))
        supported_replay_modes = _select_options(view.get("supported_replay_modes"))
        supported_window_sampling = _select_options(view.get("supported_window_sampling"))
        default_trader_types = _list_or_empty(view.get("default_trader_types"))
        default_horizons = _list_or_empty(view.get("default_horizons"))

        st.write(f"- **当前状态**：`{_humanize_status(view.get('status') or 'missing')}`")
        st.write(f"- **运行态文件**：`{_text_or_dash(view.get('runtime_path'))}`")
        st.write(f"- **历史目录**：`{_text_or_dash(view.get('history_dir'))}`")
        st.write(f"- **锁文件**：`{_text_or_dash(view.get('lock_path'))}`")
        st.write(
            f"- **可用快照范围**：`{_text_or_dash(snapshot_bounds.get('first_date') or '未知')}`"
            f" → `{_text_or_dash(snapshot_bounds.get('last_date') or '未知')}`"
        )
        st.write(
            f"- **历史计划范围**：`{_text_or_dash(plan_bounds.get('first_date') or '未知')}`"
            f" → `{_text_or_dash(plan_bounds.get('last_date') or '未知')}`"
        )

        default_start = str(view.get("default_start_date") or "")
        default_end = str(view.get("default_end_date") or "")
        form_key_prefix = "production_replay_form"
        with st.form(key=form_key_prefix):
            start_date = st.text_input("开始日期", value=default_start)
            end_date = st.text_input("结束日期", value=default_end)
            replay_mode = st.selectbox(
                "回放模式",
                options=supported_replay_modes,
                index=_select_index(
                    supported_replay_modes,
                    view.get("default_replay_mode"),
                    "rebuild_all_with_current_incumbents",
                ),
                format_func=_humanize_replay_mode,
                help="推荐默认用当前正式主链整段重建；如果你想看历史原证据，就切到 historical_artifacts_only。",
            )
            window_sampling = st.selectbox(
                "窗口采样",
                options=supported_window_sampling,
                index=_select_index(
                    supported_window_sampling,
                    view.get("default_window_sampling"),
                    "latest_only",
                ),
                format_func=_humanize_window_sampling,
            )
            trader_types = st.multiselect(
                "Trader（角色）",
                options=default_trader_types,
                default=default_trader_types,
            )
            horizons = st.multiselect(
                "持有窗口（交易日）",
                options=[25, 5, 20, 60],
                default=default_horizons,
            )
            dry_run = st.checkbox("只做试跑（dry-run，不写正式结果）", value=False)
            submitted = st.form_submit_button("启动后台回放")

        st.caption(
            "账户口径：默认读取正式账户快照做回放背景；若后端研究入口显式传隔离账户快照，"
            "也只能影响研究目录，不得反写正式账本。"
        )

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
                st.write(f"- **后台 PID**：`{_safe_int(result.get('pid'))}`")
                st.write(f"- **日志文件**：`{_text_or_dash(result.get('log_path'))}`")
            elif str(result.get("status") or "") == "busy":
                st.warning(str(result.get("message") or "已有任务运行中"))
            else:
                for item in _list_or_empty(result.get("issues")):
                    st.error(str(item))

        st.markdown("### 当前运行态")
        st.write(f"- **运行状态**：`{_humanize_status(runtime.get('status') or 'missing')}`")
        st.write(f"- **阶段**：`{_text_or_dash(runtime.get('phase') or '未知')}`")
        st.write(f"- **开始时间**：`{_text_or_dash(runtime.get('started_at'))}`")
        st.write(f"- **结束时间**：`{_text_or_dash(runtime.get('finished_at'))}`")
        st.write(f"- **结果状态**：`{_humanize_status(runtime.get('result_status') or '')}`")
        st.write(f"- **结果原因**：`{_text_or_dash(runtime.get('result_reason'))}`")
        if runtime_progress:
            completed_days = _safe_int(runtime_progress.get("completed_days"))
            total_days = _safe_int(runtime_progress.get("total_days"))
            completed_windows = _safe_int(runtime_progress.get("completed_windows"))
            total_windows = _safe_int(runtime_progress.get("total_windows"))
            eta_seconds = runtime_progress.get("eta_seconds")
            if total_days > 0:
                st.progress(min(1.0, float(completed_days / max(total_days, 1))))
                st.write(f"- **日度进度**：`{completed_days}/{total_days}`")
            if total_windows > 0:
                st.write(f"- **窗口进度**：`{completed_windows}/{total_windows}`")
            if eta_seconds is not None:
                st.write(f"- **预计剩余时间（秒）**：`{_safe_int(eta_seconds)}`")
            if str(runtime_progress.get("current_day") or "").strip():
                st.write(f"- **当前交易日**：`{_text_or_dash(runtime_progress.get('current_day'))}`")
            if str(runtime_progress.get("current_window_end") or "").strip():
                st.write(f"- **当前窗口终点**：`{_text_or_dash(runtime_progress.get('current_window_end'))}`")

        history_rows = _json_rows(view.get("history_rows"))
        st.markdown("### 历史记录")
        if history_rows:
            hist_df = _build_history_display_df(history_rows)
            preferred_cols = [
                "生成时间",
                "结果状态",
                "开始日期",
                "结束日期",
                "回放模式",
                "窗口采样",
                "耗时（秒）",
                "断点续跑命中次数",
                "成功窗口数",
                "失败窗口数",
                "结果文件",
            ]
            cols = [c for c in preferred_cols if c in hist_df.columns]
            st.dataframe(hist_df[cols], width="stretch", hide_index=True)

            history_options = []
            for row in history_rows:
                if not isinstance(row, dict):
                    continue
                label = (
                    f"{str(row.get('generated_at') or '未知时间')}；"
                    f"{str(row.get('start_date') or '?')}→{str(row.get('end_date') or '?')}；"
                    f"{_humanize_replay_mode(row.get('replay_mode'))}；"
                    f"结果状态={_humanize_status(row.get('status'))}"
                )
                history_options.append((label, str(row.get("path") or "")))

            if history_options:
                selected_label = st.selectbox(
                    "选择一条历史回放查看详情",
                    options=[item[0] for item in history_options],
                    index=0,
                )
                selected_path = next((path for label, path in history_options if label == selected_label), "")
                detail = _dict_or_empty(build_production_aligned_replay_report_detail(selected_path))

                st.markdown("### 历史结果详情")
                st.write(f"- **结果状态**：`{_humanize_status(detail.get('result_status') or 'unknown')}`")
                st.write(f"- **结果原因**：`{_text_or_dash(detail.get('result_reason'))}`")
                st.write(f"- **回放摘要**：`{_text_or_dash(detail.get('summary'))}`")
                st.write(f"- **计划根目录**：`{_text_or_dash(detail.get('effective_plan_root'))}`")
                st.write(f"- **示例窗口终点**：`{_text_or_dash(detail.get('sample_window_end'))}`")
                st.write(
                    f"- **近20交易日口径可比较角色数**："
                    f"`{_safe_int(detail.get('compare_available_role_count'))}`"
                )
                st.write(f"- **离线评估结果文件**：`{_text_or_dash(detail.get('offline_eval_artifact_history_path'))}`")
                if str(detail.get("offline_eval_artifact_status") or "") != "ok":
                    st.warning(
                        "历史离线评估不可用（unavailable），未展示收益比较；"
                        f"原因：{_text_or_dash(detail.get('offline_eval_artifact_reason'))}"
                    )

                window_rows = _json_rows(detail.get("window_rows"))
                if window_rows:
                    st.markdown("**窗口级结果**")
                    st.dataframe(
                        _build_window_result_display_df(window_rows),
                        width="stretch",
                        hide_index=True,
                    )

                compare_rows = _json_rows(detail.get("compare_rows"))
                if compare_rows:
                    st.markdown("**五路整体对比（default + 4 个 Trader）**")
                    st.caption(
                        f"人话：下面统一按近 {_safe_int(detail.get('compare_horizon_days'), default=20)} "
                        "个交易日正式回放口径比较谁最终更赚钱；这里的收益是最终净结果，"
                        "按当前正式成本模型已包含费用/滑点影响。"
                    )
                    st.dataframe(pd.DataFrame(compare_rows), width="stretch", hide_index=True)

                curve_rows = _json_rows(detail.get("curve_rows"))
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
                        st.markdown(
                            f"**近{_safe_int(detail.get('compare_horizon_days'), default=20)}交易日累计收益折线**"
                        )
                        st.line_chart(chart_df, width="stretch")
                    else:
                        st.info("当前未选择任何收益曲线。")
        else:
            st.info("当前还没有生产对齐回放历史记录。")

        with st.expander("查看原始运行态（只读 JSON）", expanded=False):
            st.json(runtime)


def render_production_replay_page() -> None:
    page = ProductionReplayPage()
    page.render()


__all__ = ["ProductionReplayPage", "render_production_replay_page"]
