"""
文件路径：zui/pages/optional_capabilities_page.py
文件名：optional_capabilities_page.py
文件职责：
- 提供 Pandera / RL Optuna / LGBM Optuna / QuantStats 可插拔能力的独立只读看板；
- 展示 capability status、旧 HPO 退役状态、最近一次 Optuna 研究摘要与 QuantStats 报告入口；
- 帮助新人和新 AI 先定位“外挂能力在哪、当前能不能用、最近一次产物在哪里”。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from zui.base import ZBasePage
from zui.services.optional_capabilities_data_service import build_optional_capabilities_view_model

_STATUS_LABELS: dict[str, str] = {
    "available": "可用",
    "aligned_to_registry": "已直连正式冠军",
    "completed": "已完成",
    "ok": "正常",
    "not_ready": "未就绪",
    "ready": "就绪",
    "registry_signature_mismatch": "签名不兼容",
    "registry_missing_artifact_id": "正式冠军缺少 artifact",
    "registry_formal_ineligible": "正式冠军不满足 formal 条件",
    "fallback_best_eligible": "历史兼容 incumbent（仅限历史诊断，不应用于正式/研究 compare 或续训）",
    "no_incumbent_candidate": "没有 incumbent 候选",
    "missing_training_manifest": "缺少训练清单",
    "missing_registry_entry": "缺少 registry 条目",
    "retired_entrypoint": "已退役入口",
    "missing": "缺失",
    "unknown": "未知",
    "failed": "失败",
    "error": "错误",
}

_OBJECTIVE_MODE_LABELS: dict[str, str] = {
    "formal_anchor_v1": "正式赚钱锚点 v1",
    "formal_delta_anchor_v1": "正式相对冠军 20 日费后收益差锚点 v1",
    "val_ndcg10_primary_v1": "验证集 NDCG@10 主目标 v1",
}

_SECONDARY_ACCEPTANCE_MODE_LABELS: dict[str, str] = {
    "holding_band_guard_v1": "持仓天数带宽护栏 v1",
    "holding_drawdown_guard_v1": "持仓天数带宽 + 回撤护栏 v1",
    "bend_proxy_v1": "收益弯折代理校验 v1",
}

_SCHEDULE_MODE_LABELS: dict[str, str] = {
    "smoke": "轻量冒烟",
}

_TRAINING_MODE_LABELS: dict[str, str] = {
    "smoke_precheck": "冒烟预检",
}

_RETURNS_SOURCE_LABELS: dict[str, str] = {
    "raw.daily_returns": "原始日收益序列",
}

_REPORT_SECTION_LABELS: dict[str, str] = {
    "candidate": "候选结果段",
}

_HOLDING_ALIGNMENT_STATUS_LABELS: dict[str, str] = {
    "aligned": "已对齐",
}

_HOLDING_ALIGNMENT_BAND_LABELS: dict[str, str] = {
    "band_20d": "20 日带宽",
}


def _fmt_text(value: object, *, default: str = "-") -> str:
    text = str(value or "").strip()
    return text or default


def _fmt_number(value: object, *, default: str = "-") -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.4f}"
    return default if value in (None, "") else str(value)


def _fmt_bool_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    key = str(value or "").strip().lower()
    if key in {"true", "1", "yes", "y", "是"}:
        return "是"
    if key in {"false", "0", "no", "n", "否", "-", ""}:
        return "否"
    return "是" if bool(value) else "否"


def _humanize_status(value: object) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    return _STATUS_LABELS.get(key, str(value))


def _fmt_list_text(value: object, *, default: str = "-") -> str:
    items = [str(item) for item in list(value or []) if str(item).strip()]
    return "，".join(items) if items else default


def _fmt_humanized(value: object, mapping: dict[str, str], *, default: str = "-") -> str:
    text = str(value or "").strip()
    if not text:
        return default
    return mapping.get(text, text)


def _fmt_jsonish(value: object, *, default: str = "-") -> str:
    if value in (None, "", [], {}):
        return default
    return str(value)


def _is_retired_raw_formal_ui_item(value: object) -> bool:
    text = str(value or "").strip().lower()
    return "raw_intent_vs_formal" in text or "light_formal_vs_raw" in text


class OptionalCapabilitiesPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="optional_capabilities", title="🧩 外挂能力看板")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def _render_capability_status(self, view: dict[str, object]) -> None:
        st.markdown("### 当前能力状态")
        rows = list(view.get("capability_rows") or [])
        if rows:
            display_df = pd.DataFrame(rows)
            if "状态" in display_df.columns:
                display_df["状态"] = display_df["状态"].map(_humanize_status)
            st.dataframe(display_df, use_container_width=True, hide_index=True)
        else:
            st.info("当前没有可展示的能力状态。")

    def _render_legacy_hpo(self, view: dict[str, object]) -> None:
        st.markdown("### 旧 HPO 退役状态")
        legacy_hpo = view.get("legacy_hpo") if isinstance(view.get("legacy_hpo"), dict) else {}
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(legacy_hpo.get("status")))
        with c2:
            st.metric("CLI 仍暴露", "是" if legacy_hpo.get("cli_entrypoint_exists") else "否")
        with c3:
            st.metric("退役标记已接", "是" if legacy_hpo.get("retired_marker_detected") else "否")
        with c4:
            st.metric("Optuna 复用配置保留", "是" if legacy_hpo.get("hpo_config_declared") else "否")

        guidance = _fmt_text(legacy_hpo.get("guidance"), default="")
        if guidance:
            st.info(guidance)

        for title, items in (
            ("仍有残留引用", legacy_hpo.get("still_referenced")),
            ("已退役但保留", legacy_hpo.get("retired_but_retained")),
            ("保留给 Optuna research 复用", legacy_hpo.get("retained_for_research_reuse")),
            ("物理删除时仍应保留", legacy_hpo.get("physical_delete_keep_for_research_reuse")),
            ("当前仍属于退役兼容面", legacy_hpo.get("physical_delete_keep_as_retired_compat_surface")),
            ("配置侧物理删除候选", legacy_hpo.get("physical_delete_candidate_config_field_cleanup")),
            ("CLI 侧待确认后删除候选", legacy_hpo.get("physical_delete_candidate_cli_cleanup_after_confirmation")),
        ):
            entries = [str(x) for x in list(items or []) if str(x).strip()]
            if not entries:
                continue
            st.write(f"**{title}**")
            for item in entries:
                st.write(f"- {item}")

    def _render_rl_optuna_batch_readiness(self, view: dict[str, object]) -> None:
        st.markdown("### RL Optuna 高预算批次 Readiness")
        st.caption("人话：这是开高预算 4-trader research-only 批次前的只读预检。先看 ready 不 ready，再看卡在 scheduler_iofast 还是签名对齐。")
        node = view.get("rl_optuna_batch_readiness") if isinstance(view.get("rl_optuna_batch_readiness"), dict) else {}
        c1, c2, c3 = st.columns(3)
        latest_batch = node.get("latest_optuna_batch") if isinstance(node.get("latest_optuna_batch"), dict) else {}
        last_completed_batch = (
            node.get("last_completed_optuna_batch")
            if isinstance(node.get("last_completed_optuna_batch"), dict)
            else {}
        )
        batch_used_for_readiness = (
            node.get("batch_used_for_readiness")
            if isinstance(node.get("batch_used_for_readiness"), dict)
            else {}
        )
        scan = node.get("scheduler_iofast_scan") if isinstance(node.get("scheduler_iofast_scan"), dict) else {}
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("最近 batch", _fmt_text(latest_batch.get("batch_id")))
        with c3:
            st.metric("scheduler_iofast", _humanize_status(scan.get("status")))

        headline = _fmt_text(node.get("headline"), default="")
        if headline:
            st.write(f"- **摘要**：{headline}")
        st.write(f"- **readiness 文件**：`{_fmt_text(node.get('path'))}`")
        st.write(f"- **生成时间**：`{_fmt_text(node.get('generated_at_utc'))}`")
        st.write(f"- **readiness 取样来源**：`{_fmt_text(node.get('readiness_batch_source'))}`")
        if last_completed_batch:
            st.write(
                f"- **最近成功完成 batch（last_completed）**：`{_fmt_text(last_completed_batch.get('batch_id'))}`"
                f"｜状态=`{_humanize_status(last_completed_batch.get('status'))}`"
            )
        if batch_used_for_readiness:
            st.write(
                f"- **本次 readiness 实际使用 batch**：`{_fmt_text(batch_used_for_readiness.get('batch_id'))}`"
                f"｜状态=`{_humanize_status(batch_used_for_readiness.get('status'))}`"
            )

        blockers = [str(x) for x in list(node.get("blockers") or []) if str(x).strip()]
        warnings = [str(x) for x in list(node.get("warnings") or []) if str(x).strip()]
        if blockers:
            st.write("**当前阻塞项**")
            for item in blockers:
                st.write(f"- {item}")
        if warnings:
            st.write("**当前警告**")
            for item in warnings:
                st.write(f"- {item}")

        conflicting = [
            str(x)
            for x in list(scan.get("conflicting_processes") or [])
            if str(x).strip() and not _is_retired_raw_formal_ui_item(x)
        ]
        if conflicting:
            st.write("**scheduler_iofast 冲突进程**")
            for item in conflicting:
                st.write(f"- `{item}`")

    def _render_optuna(self, view: dict[str, object]) -> None:
        st.markdown("### 最近一次 Optuna 研究")
        st.caption("人话：这是单个 Trader 的 RL Optuna 调参结果，先看有没有跑完、有没有最优参数，再看门禁和持仓对齐。")
        node = view.get("optuna_latest") if isinstance(view.get("optuna_latest"), dict) else {}
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("完成试验数", _fmt_number(node.get("completed_trial_count")))
        with c3:
            st.metric("失败试验数", _fmt_number(node.get("failed_trial_count")))
        with c4:
            st.metric("最优值", _fmt_number(node.get("best_value")))

        headline = _fmt_text(node.get("headline"), default="")
        if headline:
            st.write(f"- **摘要**：{headline}")
        st.write(f"- **研究编号（study_id）**：`{_fmt_text(node.get('study_id'))}`")
        st.write(f"- **Trader**：`{_fmt_text(node.get('trader_type'))}`")
        st.write(f"- **调参所在配置块（param_section）**：`{_fmt_text(node.get('param_section'))}`")
        st.write(f"- **最优参数（best_params）**：`{_fmt_jsonish(node.get('best_params'))}`")
        st.write(f"- **摘要文件**：`{_fmt_text(node.get('summary_path'))}`")
        st.write(f"- **清单文件**：`{_fmt_text(node.get('manifest_path'))}`")
        st.write(f"- **试验明细**：`{_fmt_text(node.get('trials_path'))}`")
        diagnostics = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
        if diagnostics:
            st.write("**固定诊断口径（底层字段对照）**")
            st.write(f"- **研究主目标（objective_mode）**：`{_fmt_humanized(diagnostics.get('objective_mode'), _OBJECTIVE_MODE_LABELS)}`")
            st.write(f"- **二级验收口径（secondary_acceptance_mode）**：`{_fmt_humanized(diagnostics.get('secondary_acceptance_mode'), _SECONDARY_ACCEPTANCE_MODE_LABELS)}`")
            st.write(f"- **研究标签（study_tag）**：`{_fmt_text(diagnostics.get('study_tag'))}`")
            st.write(f"- **是否写全局 last 指针（write_last_pointer）**：`{_fmt_bool_text(diagnostics.get('write_last_pointer'))}`")
            st.write(f"- **调度档位（schedule_mode）**：`{_fmt_humanized(diagnostics.get('schedule_mode'), _SCHEDULE_MODE_LABELS)}`")
            st.write(f"- **窗口天数（window_days）**：`{_fmt_number(diagnostics.get('window_days'))}`")
            st.write(
                f"- **训练步数（stage1/stage2）**：`{_fmt_number(diagnostics.get('stage1_timesteps'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('stage2_timesteps'))}`"
            )
            st.write(f"- **评估轮数（eval_episodes）**：`{_fmt_number(diagnostics.get('eval_episodes'))}`")
            st.write(f"- **股票数量（symbol_count）**：`{_fmt_number(diagnostics.get('symbol_count'))}`")
            st.write(f"- **目标来源（objective_source）**：`{_fmt_text(diagnostics.get('objective_source'))}`")
            st.write(f"- **训练模式（training_mode）**：`{_fmt_humanized(diagnostics.get('training_mode'), _TRAINING_MODE_LABELS)}`")
            st.write(f"- **质量门是否通过（quality_gate_passed）**：`{_fmt_bool_text(diagnostics.get('quality_gate_passed'))}`")
            st.write(f"- **证据门是否通过（evidence_gate_passed）**：`{_fmt_bool_text(diagnostics.get('evidence_gate_passed'))}`")
            st.write(
                f"- **二级验收结果（status/accepted/reason）**：`{_fmt_humanized(diagnostics.get('secondary_acceptance_status'), _HOLDING_ALIGNMENT_STATUS_LABELS)}`"
                f"`/`"
                f"`{_fmt_bool_text(diagnostics.get('secondary_acceptance_accepted'))}`"
                f"`/`"
                f"`{_fmt_text(diagnostics.get('best_trial_selection_reason'))}`"
            )
            st.write(
                f"- **持仓天数对齐（status/band/p50/mean）**：`{_fmt_humanized(diagnostics.get('holding_alignment_status'), _HOLDING_ALIGNMENT_STATUS_LABELS)}`"
                f"`/`"
                f"`{_fmt_humanized(diagnostics.get('holding_alignment_band'), _HOLDING_ALIGNMENT_BAND_LABELS)}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('holding_alignment_p50'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('holding_alignment_mean'))}`"
            )
            incumbent_alignment = (
                diagnostics.get("incumbent_alignment")
                if isinstance(diagnostics.get("incumbent_alignment"), dict)
                else {}
            )
            if incumbent_alignment:
                st.write(
                    f"- **冠军对照对齐（status/source/mismatch）**：`{_humanize_status(incumbent_alignment.get('status'))}`"
                    f"`/`"
                    f"`{_fmt_text(incumbent_alignment.get('incumbent_candidate_source'))}`"
                    f"`/`"
                    f"`{_fmt_list_text(incumbent_alignment.get('mismatch_keys'))}`"
                )
                st.write(
                    f"- **动作空间对照（training/registry）**：`{_fmt_text(incumbent_alignment.get('training_action_space_family'))}`"
                    f"`/`"
                    f"`{_fmt_text(incumbent_alignment.get('registry_action_space_family'))}`"
                )
                st.write(
                    f"- **feature_set 对照（training/registry）**：`{_fmt_text(incumbent_alignment.get('training_feature_set_id'))}`"
                    f"`/`"
                    f"`{_fmt_text(incumbent_alignment.get('registry_feature_set_id'))}`"
                )
                st.write(
                    f"- **distribution_risk 开关（training/registry）**：`{_fmt_bool_text(incumbent_alignment.get('training_distribution_risk_enabled'))}`"
                    f"`/`"
                    f"`{_fmt_bool_text(incumbent_alignment.get('registry_distribution_risk_enabled'))}`"
                )
                st.write(
                    f"- **根因提示（root_cause_hints）**：`{_fmt_list_text(incumbent_alignment.get('root_cause_hints'))}`"
                )
            st.write(f"- **捕获错误（caught_error）**：`{_fmt_text(diagnostics.get('caught_error'))}`")

    def _render_optuna_batch(self, view: dict[str, object]) -> None:
        st.markdown("### 最近一次 RL Optuna 批量研究")
        st.caption("人话：这是多 Trader 并行调参批次；latest 可能只是最近一次尝试，真正可复用的默认候选要额外确认最近成功完成的 last_completed。")
        node = view.get("optuna_batch_latest") if isinstance(view.get("optuna_batch_latest"), dict) else {}
        last_completed_node = (
            view.get("optuna_batch_last_completed")
            if isinstance(view.get("optuna_batch_last_completed"), dict)
            else {}
        )
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("完成 trader 数", _fmt_number(node.get("completed_trader_count")))
        with c3:
            st.metric("失败 trader 数", _fmt_number(node.get("failed_trader_count")))
        with c4:
            diagnostics = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
            st.metric("并行度", _fmt_number(diagnostics.get("effective_max_parallel_traders")))

        headline = _fmt_text(node.get("headline"), default="")
        if headline:
            st.write(f"- **摘要**：{headline}")
        st.write(f"- **批次编号（batch_id）**：`{_fmt_text(node.get('batch_id'))}`")
        st.write(f"- **追踪 ID / 请求指纹**：`{_fmt_text(node.get('trace_id'))}` / `{_fmt_text(node.get('request_fingerprint'))}`")
        st.write(f"- **Trader 列表**：`{_fmt_list_text(node.get('trader_types'))}`")
        st.write(f"- **摘要文件**：`{_fmt_text(node.get('summary_path'))}`")
        st.write(f"- **清单文件**：`{_fmt_text(node.get('manifest_path'))}`")
        if last_completed_node:
            st.write(
                f"- **最近成功完成 batch（last_completed）**：`{_fmt_text(last_completed_node.get('batch_id'))}`"
                f"｜状态=`{_humanize_status(last_completed_node.get('status'))}`"
            )
            st.write(
                f"- **last_completed 追踪 ID / 请求指纹**：`{_fmt_text(last_completed_node.get('trace_id'))}`"
                f" / `{_fmt_text(last_completed_node.get('request_fingerprint'))}`"
            )
            st.write(f"- **last_completed 摘要文件**：`{_fmt_text(last_completed_node.get('summary_path'))}`")
            if (
                str(last_completed_node.get("batch_id") or "").strip()
                and str(last_completed_node.get("batch_id") or "").strip()
                != str(node.get("batch_id") or "").strip()
            ):
                st.write("- **提示**：当前 latest 与 last_completed 不同；若 latest 为 failed/aborted，导出与 challenger 默认应优先 last_completed。")
        if diagnostics:
            st.write("**固定诊断口径（底层字段对照）**")
            st.write(f"- **研究主目标（objective_mode）**：`{_fmt_humanized(diagnostics.get('objective_mode'), _OBJECTIVE_MODE_LABELS)}`")
            st.write(f"- **二级验收口径（secondary_acceptance_mode）**：`{_fmt_humanized(diagnostics.get('secondary_acceptance_mode'), _SECONDARY_ACCEPTANCE_MODE_LABELS)}`")
            st.write(f"- **调度档位（schedule_mode）**：`{_fmt_humanized(diagnostics.get('schedule_mode'), _SCHEDULE_MODE_LABELS)}`")
            st.write(
                f"- **每个 Trader 的试验数 / 评估轮数**：`{_fmt_number(diagnostics.get('n_trials_requested'))}`"
                f"` / `"
                f"`{_fmt_number(diagnostics.get('eval_episodes'))}`"
            )
            st.write(
                f"- **训练步数（stage1/stage2）**：`{_fmt_number(diagnostics.get('stage1_timesteps'))}`"
                f"` / `"
                f"`{_fmt_number(diagnostics.get('stage2_timesteps'))}`"
            )
            st.write(
                f"- **请求并行数 / 实际并行数**：`{_fmt_number(diagnostics.get('requested_max_parallel_traders'))}`"
                f"` / `"
                f"`{_fmt_number(diagnostics.get('effective_max_parallel_traders'))}`"
            )
            st.write(
                f"- **正式冠军已对齐 Trader 数 / 对齐最佳试验数**：`{_fmt_number(diagnostics.get('registry_aligned_trader_count'))}`"
                f"` / `"
                f"`{_fmt_number(diagnostics.get('aligned_best_trial_count'))}`"
            )
            st.write(
                f"- **质量门通过数**：`{_fmt_number(diagnostics.get('quality_gate_passed_count'))}`"
            )
            st.write(f"- **失败 Trader**：`{_fmt_list_text(diagnostics.get('failed_traders'))}`")
            alignment_rows = [
                item
                for item in list(diagnostics.get("incumbent_alignment_rows") or [])
                if isinstance(item, dict)
            ]
            if alignment_rows:
                st.write("**冠军对照对齐摘要**")
                for item in alignment_rows:
                    st.write(
                        "- "
                        f"Trader={_fmt_text(item.get('trader_type'))}"
                        f"；状态={_humanize_status(item.get('status'))}"
                        f"；source={_fmt_text(item.get('incumbent_candidate_source'))}"
                        f"；mismatch={_fmt_list_text(item.get('mismatch_keys'))}"
                        f"；hint={_fmt_list_text(item.get('root_cause_hints'))}"
                    )

        trader_runs = [item for item in list(node.get("trader_runs") or []) if isinstance(item, dict)]
        if trader_runs:
            st.write("**按 Trader 摘要**")
            for item in trader_runs:
                st.write(
                    "- "
                    f"Trader={_fmt_text(item.get('trader_type'))}"
                    f"；退出码={_fmt_number(item.get('returncode'))}"
                    f"；最优值={_fmt_number(item.get('best_value'))}"
                    f"；持仓对齐={_fmt_humanized(item.get('holding_alignment_status'), _HOLDING_ALIGNMENT_STATUS_LABELS)}"
                    f"；入选原因={_fmt_text(item.get('best_trial_selection_reason'))}"
                )

    def _render_quantstats(self, view: dict[str, object]) -> None:
        st.markdown("### 最近一次 QuantStats 报告")
        st.caption("人话：这是只读绩效报告入口，先看收益序列来自哪里、样本够不够，再决定要不要打开 HTML 细看。")
        node = view.get("quantstats_latest") if isinstance(view.get("quantstats_latest"), dict) else {}
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("收益来源", _fmt_humanized(node.get("returns_source"), _RETURNS_SOURCE_LABELS))
        with c3:
            st.metric("收益样本数", _fmt_number(node.get("returns_count")))
        with c4:
            st.metric("报告区段", _fmt_humanized(node.get("section"), _REPORT_SECTION_LABELS))

        headline = _fmt_text(node.get("headline"), default="")
        if headline:
            st.write(f"- **摘要**：{headline}")
        st.write(f"- **报告编号（report_id）**：`{_fmt_text(node.get('report_id'))}`")
        st.write(f"- **来源报告文件**：`{_fmt_text(node.get('source_report_path'))}`")
        st.write(f"- **HTML 报告**：`{_fmt_text(node.get('html_path'))}`")
        st.write(f"- **摘要文件**：`{_fmt_text(node.get('summary_path'))}`")
        st.write(f"- **清单文件**：`{_fmt_text(node.get('manifest_path'))}`")

    def _render_optuna_lgbm(self, view: dict[str, object]) -> None:
        st.markdown("### 最近一次 LGBM Optuna 研究")
        st.caption("人话：这是选股模型的 Optuna 调参结果，重点看样本窗口、分组数量、二级验收和最终产物路径。")
        node = view.get("optuna_lgbm_latest") if isinstance(view.get("optuna_lgbm_latest"), dict) else {}
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("完成试验数", _fmt_number(node.get("completed_trial_count")))
        with c3:
            st.metric("失败试验数", _fmt_number(node.get("failed_trial_count")))
        with c4:
            st.metric("最优值", _fmt_number(node.get("best_value")))

        headline = _fmt_text(node.get("headline"), default="")
        if headline:
            st.write(f"- **摘要**：{headline}")
        st.write(f"- **研究编号（study_id）**：`{_fmt_text(node.get('study_id'))}`")
        st.write(f"- **Trader 列表**：`{_fmt_list_text(node.get('trader_types'))}`")
        st.write(f"- **样本日期（as_of_date）**：`{_fmt_text(node.get('as_of_date'))}`")
        st.write(f"- **调参所在配置块（param_section）**：`{_fmt_text(node.get('param_section'))}`")
        st.write(f"- **最优参数（best_params）**：`{_fmt_jsonish(node.get('best_params'))}`")
        st.write(f"- **摘要文件**：`{_fmt_text(node.get('summary_path'))}`")
        st.write(f"- **清单文件**：`{_fmt_text(node.get('manifest_path'))}`")
        st.write(f"- **试验明细**：`{_fmt_text(node.get('trials_path'))}`")
        diagnostics = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
        if diagnostics:
            st.write("**固定诊断口径（底层字段对照）**")
            st.write(f"- **研究主目标（objective_mode）**：`{_fmt_humanized(diagnostics.get('objective_mode'), _OBJECTIVE_MODE_LABELS)}`")
            st.write(f"- **二级验收口径（secondary_acceptance_mode）**：`{_fmt_humanized(diagnostics.get('secondary_acceptance_mode'), _SECONDARY_ACCEPTANCE_MODE_LABELS)}`")
            st.write(f"- **研究标签（study_tag）**：`{_fmt_text(diagnostics.get('study_tag'))}`")
            st.write(f"- **是否写全局 last 指针（write_last_pointer）**：`{_fmt_bool_text(diagnostics.get('write_last_pointer'))}`")
            st.write(f"- **冒烟档位（smoke_profile）**：`{_fmt_text(diagnostics.get('smoke_profile'))}`")
            st.write(f"- **有效窗口（月，train/val/test）**：`{_fmt_text(diagnostics.get('window_signature'))}`")
            st.write(
                f"- **分组数量（train/val/test）**：`{_fmt_number(diagnostics.get('train_group_count'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('val_group_count'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('test_group_count'))}`"
            )
            st.write(
                f"- **数据切分（train/val/test）**：`{_fmt_number(diagnostics.get('dataset_split_train'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('dataset_split_val'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('dataset_split_test'))}`"
            )
            st.write(
                f"- **被丢弃分组（purged/too_small）**：`{_fmt_number(diagnostics.get('dropped_group_purged'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('dropped_group_too_small'))}`"
            )
            st.write(f"- **目标来源（objective_source）**：`{_fmt_text(diagnostics.get('objective_source'))}`")
            st.write(
                f"- **二级验收（status/primary_mean/support）**：`{_fmt_text(diagnostics.get('secondary_acceptance_status'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('secondary_acceptance_primary_mean'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('secondary_acceptance_support_positive_count'))}`"
                f"`/`"
                f"`{_fmt_number(diagnostics.get('secondary_acceptance_support_available_count'))}`"
            )
            st.write(f"- **捕获错误（caught_error）**：`{_fmt_text(diagnostics.get('caught_error'))}`")
            st.write(f"- **最佳试验清单**：`{_fmt_text(diagnostics.get('best_trial_manifest_path'))}`")

    def _render_pandera(self, view: dict[str, object]) -> None:
        st.markdown("### Pandera 告警摘要")
        st.caption("人话：这里看的是数据质量告警，不是交易信号结果。先看最近是否有错，再决定要不要下钻。")
        node = view.get("pandera_alert_summary") if isinstance(view.get("pandera_alert_summary"), dict) else {}
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("状态", _humanize_status(node.get("status")))
        with c2:
            st.metric("最近告警条数", _fmt_number(node.get("entry_count")))
        with c3:
            st.metric("无效 JSON 行", _fmt_number(node.get("invalid_json_lines")))
        with c4:
            st.metric("最新告警时间", _fmt_text(node.get("latest_created_at_utc")))

        if str(node.get("status") or "") == "missing":
            st.info(_fmt_text(node.get("guidance")))
            return

        st.write(f"- **告警文件**：`{_fmt_text(node.get('path'))}`")
        recent_entries = list(node.get("recent_entries") or [])
        if recent_entries:
            st.write("**最近告警**")
            for item in recent_entries:
                if not isinstance(item, dict):
                    continue
                st.write(
                    "- "
                    f"{_fmt_text(item.get('created_at_utc'))}；"
                    f"{_fmt_text(item.get('source'))}；"
                    f"{_fmt_text(item.get('data_type'))}；"
                    f"问题数={_fmt_number(item.get('issue_count'))}；"
                    f"{_fmt_text(item.get('first_issue_message'))}"
                )

    def render_content(self) -> None:
        st.info(
            "这里只读展示 Pandera / RL Optuna / LGBM Optuna / QuantStats 四类外挂能力的当前状态与最近产物。"
            "人话：先看这里，确认它们能不能用、最近一次跑到了哪里，再决定是否深入到具体工具。"
        )
        view = build_optional_capabilities_view_model()
        st.write(f"- **生成时间**：`{_fmt_text(view.get('generated_at_utc'))}`")
        st.write(f"- **运行目录（runtime_root）**：`{_fmt_text(view.get('runtime_root'))}`")
        self._render_capability_status(view)
        self._render_legacy_hpo(view)
        self._render_rl_optuna_batch_readiness(view)
        self._render_optuna_batch(view)
        self._render_optuna(view)
        self._render_optuna_lgbm(view)
        self._render_quantstats(view)
        with st.expander("Pandera 告警摘要（需要时再看）", expanded=False):
            self._render_pandera(view)


def render_optional_capabilities_page() -> None:
    page = OptionalCapabilitiesPage()
    page.render()


__all__ = ["OptionalCapabilitiesPage", "render_optional_capabilities_page"]
