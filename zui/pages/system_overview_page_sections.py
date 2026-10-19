"""
文件路径：zui/pages/system_overview_page_sections.py
文件名：system_overview_page_sections.py
文件职责：承接 system_overview_page 中稳定的大块 section 渲染，降低主页面文件长度并保持 UI 只读语义不变。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
JsonList = list[object]


class _ServiceOrchestratorLike(Protocol):
    def get_orchestration_status(self) -> object: ...


class _StreamlitContext(Protocol):
    def __enter__(self) -> object: ...

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> object: ...


class _StreamlitSessionState(Protocol):
    current_page: object

    def get(self, key: str, default: object = None) -> object: ...


class _StreamlitLike(Protocol):
    session_state: _StreamlitSessionState

    def button(self, *args: object, **kwargs: object) -> bool: ...

    def caption(self, *args: object, **kwargs: object) -> object: ...

    def code(self, *args: object, **kwargs: object) -> object: ...

    def columns(self, *args: object, **kwargs: object) -> list[_StreamlitContext]: ...

    def dataframe(self, *args: object, **kwargs: object) -> object: ...

    def divider(self, *args: object, **kwargs: object) -> object: ...

    def error(self, *args: object, **kwargs: object) -> object: ...

    def expander(self, *args: object, **kwargs: object) -> _StreamlitContext: ...

    def info(self, *args: object, **kwargs: object) -> object: ...

    def json(self, *args: object, **kwargs: object) -> object: ...

    def markdown(self, *args: object, **kwargs: object) -> object: ...

    def metric(self, *args: object, **kwargs: object) -> object: ...

    def rerun(self, *args: object, **kwargs: object) -> object: ...

    def subheader(self, *args: object, **kwargs: object) -> object: ...

    def table(self, *args: object, **kwargs: object) -> object: ...

    def warning(self, *args: object, **kwargs: object) -> object: ...

    def write(self, *args: object, **kwargs: object) -> object: ...


class _LoggerLike(Protocol):
    def error(self, *args: object, **kwargs: object) -> object: ...


def as_streamlit_like(value: object) -> _StreamlitLike:
    return cast(_StreamlitLike, value)


def as_logger_like(value: object) -> _LoggerLike:
    return cast(_LoggerLike, value)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _dict_rows_or_empty(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(item) for item in value if isinstance(item, dict)]


def _int_or_zero(value: object) -> int:
    return _int_or_none(value) or 0


def _text_csv_from_list(value: object) -> str:
    text = ",".join(str(item) for item in _list_or_empty(value) if str(item))
    return text or "-"


def _clean_text_list(value: object, *, limit: int = 5) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text:
            out.append(text)
        if len(out) >= int(limit):
            break
    return out


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_none(value: object) -> int | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _render_promotion_evidence_window_alignment(
    *,
    st: _StreamlitLike,
    promotion_evidence: JsonDict,
    current_fair25d_window_end: str | None,
) -> None:
    """在只读页面统一标注晋升证据与当前 F25D 的窗口关系。"""

    evidence_window_end = str(
        promotion_evidence.get("window_end")
        or _dict_or_empty(promotion_evidence.get("inputs")).get("offline_eval_window_end")
        or ""
    ).strip()
    evidence_generated_at = str(
        promotion_evidence.get("generated_at")
        or promotion_evidence.get("generated_at_utc")
        or ""
    ).strip()
    current_window_end = str(current_fair25d_window_end or "").strip()
    if evidence_window_end and current_window_end and evidence_window_end != current_window_end:
        st.warning(
            "当前展示的晋升证据属于历史窗口，不能当作当前 F25D 晋级结论："
            f"证据窗口终点={evidence_window_end}；当前 F25D 终点={current_window_end}。"
            "请等待正式晋升证据按当前窗口刷新后再作晋级判断。"
        )
    elif current_window_end and not evidence_window_end:
        st.warning(
            "当前晋升证据未提供可核对的窗口终点，不能当作当前 F25D 晋级结论；"
            f"当前 F25D 终点={current_window_end}。"
        )
    elif evidence_window_end and current_window_end:
        st.caption(f"晋升证据窗口终点：`{evidence_window_end}`（与当前 F25D 终点一致）")
    elif evidence_window_end:
        st.caption(f"晋升证据窗口终点：`{evidence_window_end}`（当前 F25D 窗口不可用，尚未确认对齐）")
    if evidence_generated_at:
        st.caption(f"晋升证据生成时间：`{evidence_generated_at}`（仅作证据新鲜度参考）")


def _yes_no_text(value: object) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    text = str(value or "").strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return "是"
    if text in {"false", "0", "no", "n"}:
        return "否"
    return _text_or_dash(value)


def _status_text(value: object) -> str:
    labels = {
        "ok": "正常",
        "success": "成功",
        "completed": "已完成",
        "running": "运行中",
        "pending": "等待中",
        "partial": "部分完成",
        "error": "错误",
        "failed": "失败",
        "missing": "暂缺",
        "unknown": "未知",
    }
    text = str(value or "").strip()
    if not text:
        return "暂缺"
    return labels.get(text.lower(), text)


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


def humanize_service_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    view = df.copy()
    if "status" in view.columns:
        view["status"] = view["status"].apply(_status_text)
    if "状态(中文)" in view.columns:
        view["状态(中文)"] = view["状态(中文)"].apply(_text_or_dash)
    if "auto_start" in view.columns:
        view["auto_start"] = view["auto_start"].apply(_yes_no_text)
    for col in ["error_message", "restart_policy", "service_type", "last_start_time", "last_stop_time", "display_name", "service_id"]:
        if col in view.columns:
            view[col] = view[col].apply(_text_or_dash)
    return view


def service_state_to_cn(state: str) -> str:
    s = str(state or "").strip().lower()
    return {
        "running": "运行中",
        "starting": "启动中",
        "stopping": "停止中",
        "stopped": "已停止",
        "failed": "失败",
        "unknown": "未知",
    }.get(s, s or "未知")


def render_system_status_intro_section(
    *,
    st: _StreamlitLike,
    service_orchestrator: _ServiceOrchestratorLike | None,
    logger: _LoggerLike,
    coerce_service_states_from_orchestration_status: Callable[[object | None], dict[str, str]],
    load_latest_trader_rl_training_entries: Callable[[], dict[str, JsonDict]],
    load_latest_rl_manual_compat_training_report: Callable[[], JsonDict | None],
    build_rl_workspace_entry_summary: Callable[..., JsonDict],
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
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
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    if st.button("打开后台服务页（推荐）", width="stretch"):
        st.session_state.current_page = "background_service"
        st.rerun()

    st.divider()
    st.subheader("🎯 选股信息入口")
    st.write(
        "原来的 `选股链路摘要` 和 `StockSelector 配置` 已迁到导航 `选股与模型 -> 选股总览`。"
        "想看正式选股版本、最近快照、当前生效配置（effective_config），请去新页。"
    )
    if st.button("打开选股信息页（推荐）", width="stretch"):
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
        "这里只保留 RL 的全局摘要。想看正式冠军、最近训练、正式赚钱证据和 RL 归因，请转到导航 `选股与模型 -> RL训练总览`。"
    )
    rr1, rr2, rr3, rr4 = st.columns(4)
    with rr1:
        st.metric("最近有训练记录的 Trader 数", _int_or_zero(rl_workspace_summary.get("latest_ready_trader_count")))
    with rr2:
        st.metric("最近观察版本", text_or_dash(rl_workspace_summary.get("latest_schema")))
    with rr3:
        st.metric(
            "手工训练状态",
            status_text(rl_workspace_summary.get("manual_training_status")),
        )
    with rr4:
        st.metric("最近晋升数", _int_or_zero(rl_workspace_summary.get("promoted_count")))
    st.write(f"- **手工训练报告文件**：`{text_or_dash(rl_workspace_summary.get('report_path'))}`")
    promoted_traders = _list_or_empty(rl_workspace_summary.get("promoted_traders"))
    if promoted_traders:
        st.write(f"- **最近晋升 Trader**：`{','.join(str(item) for item in promoted_traders)}`")
    st.info("需要深入看 RL 时，请转到左侧导航 `选股与模型 -> RL训练总览`。")

    st.divider()
    st.subheader("🧰 系统工具入口")
    t1, t2, t3 = st.columns(3)
    with t1:
        if st.button("打开系统工具页", width="stretch", key="system_overview_jump_tools_catalog"):
            st.session_state.current_page = "tools_catalog"
            st.rerun()
    with t2:
        if st.button("打开后台服务页", width="stretch", key="system_overview_jump_background_service"):
            st.session_state.current_page = "background_service"
            st.rerun()
    with t3:
        if st.button("打开系统内省页", width="stretch", key="system_overview_jump_system_introspection"):
            st.session_state.current_page = "system_introspection"
            st.rerun()


def render_cognitive_review_summary_section(
    *,
    st: _StreamlitLike,
    review_memory: JsonDict | None,
    strategy_quality: JsonDict | None,
    rl_attribution: JsonDict | None,
    cognitive: JsonDict,
    build_cognitive_readout_display_blocks: Callable[[JsonDict], JsonDict],
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
) -> None:
    st.subheader("🧠 经验与复盘摘要（只读事实）")
    st.info(
        "这里只保留本地长期记忆、质量摘要和 RL 归因；旧云端归因已退役，"
        "历史 JSON 只作追溯，不再提供正文或手工触发入口。"
        "各认知快照按自身日期展示，不代表当前或同窗结论。"
    )
    if not review_memory and not strategy_quality and not rl_attribution:
        st.info("暂无长期记忆/质量摘要：runtime_data/review/review_memory_last.json / strategy_quality_last.json / runtime_data/rl_attribution_last.json")
        return

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("快照经验提醒", _int_or_zero(cognitive.get("warning_count")))
    with c2:
        st.metric("案卷样本数", _int_or_zero(cognitive.get("case_count")))
    with c3:
        st.metric("快照首要修复点", text_or_dash(cognitive.get("primary_focus_code")))
    with c4:
        st.metric("RL归因状态", status_text(cognitive.get("rl_attribution_status")))
    display_blocks = build_cognitive_readout_display_blocks(cognitive)
    if str(display_blocks.get("lane_priority_line") or "").strip():
        st.write(str(display_blocks.get("lane_priority_line") or ""))
    if str(display_blocks.get("primary_focus_line") or "").strip():
        st.write(str(display_blocks.get("primary_focus_line") or ""))
    if str(display_blocks.get("warning_header") or "").strip():
        st.write(str(display_blocks.get("warning_header") or ""))
        for line in _list_or_empty(display_blocks.get("warning_lines")):
            st.write(str(line))
    if str(display_blocks.get("rl_attribution_header") or "").strip():
        st.write(str(display_blocks.get("rl_attribution_header") or ""))
    if str(display_blocks.get("rl_attribution_headline_line") or "").strip():
        st.write(str(display_blocks.get("rl_attribution_headline_line") or ""))
    if str(display_blocks.get("rl_attribution_claim_boundary_line") or "").strip():
        st.write(str(display_blocks.get("rl_attribution_claim_boundary_line") or ""))
    if str(display_blocks.get("rl_attribution_next_focus_line") or "").strip():
        st.write(str(display_blocks.get("rl_attribution_next_focus_line") or ""))
        st.write("更细的 RL 根因优先级与按 Trader 提示，统一到 `RL训练总览` 查看。")
    st.info("需要深入查看当前本地复盘事实时，请转到 `RL训练总览` 或对应复盘资产。")
    if str(display_blocks.get("source_caption") or "").strip():
        st.caption(str(display_blocks.get("source_caption") or ""))


def render_promotion_and_paper_auto_section(
    *,
    st: _StreamlitLike,
    promotion_evidence: JsonDict,
    paper_auto_evolution: JsonDict,
    paper_risk_promotion: JsonDict,
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
    current_fair25d_window_end: str | None = None,
) -> None:
    st.subheader("🧩 晋升证据 / Paper 自动演进（只读事实）")

    if not promotion_evidence:
        st.info("暂无晋升证据：runtime_data/promotion_evidence_last.json")
    else:
        _render_promotion_evidence_window_alignment(
            st=st,
            promotion_evidence=promotion_evidence,
            current_fair25d_window_end=current_fair25d_window_end,
        )
        rec = _dict_or_empty(promotion_evidence.get("recommendation"))
        c1, c2 = st.columns(2)
        with c1:
            st.metric("晋升建议(主线)", text_or_dash(rec.get("decision")))
        with c2:
            st.metric("晋升状态", status_text(rec.get("status")))

        blockers = _list_or_empty(rec.get("blockers"))
        if blockers:
            st.error("存在阻塞项（建议先排查，再谈晋升/自动化）： " + "、".join([str(x) for x in blockers if str(x)]))
        reason = str(rec.get("reason") or "").strip()
        if reason:
            st.write("原因: " + reason)

    c5, c8 = st.columns(2)
    with c5:
        st.metric("Paper自动进化状态", status_text(paper_auto_evolution.get("status")))
        st.write("只影响 paper：runtime_data/paper_active/trading_policy_config.json")
    with c8:
        st.metric("Paper风险晋级状态", status_text(paper_risk_promotion.get("status")))
        decision = _dict_or_empty(paper_risk_promotion.get("decision"))
        eff = decision.get("effective_max_position_size")
        if eff is not None:
            st.write("最大仓位上限（max_position_size）： " + str(eff))


def render_paper_trading_summary_section(
    *,
    st: _StreamlitLike,
    paper_last: JsonDict,
    try_read_json_dict: Callable[[object], JsonDict | None],
) -> None:
    st.subheader("🧾 PaperTrading 虚拟组合摘要（只读事实）")
    st.caption(
        "这是正式计划的T+1执行/回放监控报告，报告末态不是交易计划页的当前正式账户。"
        "成功成交只有写入 account_events.jsonl 后，才会进入正式现金与持仓。"
    )
    if not paper_last:
        st.info("暂无 paper_trading 报告：runtime_data/paper_trading_last.json（由调度器监控产物生成）")
        return

    status = str(paper_last.get("status") or "").strip() or "N/A"
    dropped_count = 0
    try:
        dropped_count = _int_or_zero(paper_last.get("universe_dropped_count"))
    except (TypeError, ValueError, OverflowError):
        dropped_count = 0

    st.write(
        f"生成时间(UTC): {paper_last.get('generated_at')}；"
        f"评估窗口: {paper_last.get('window_start')} ~ {paper_last.get('window_end')}；"
        f"状态={status}"
    )
    if status.lower() != "ok" and status != "N/A":
        st.warning(
            f"PaperTrading 状态={status}；被剔除标的数={dropped_count}。"
            "（可在 runtime_data/paper_trading_last.json 查看缺口证据）"
        )

    result = _dict_or_empty(paper_last.get("result"))
    m_basic = _dict_or_empty(result.get("metrics_basic"))
    m_per = _dict_or_empty(result.get("metrics_periodic"))

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("总收益(total_return)", str(m_basic.get("total_return") if m_basic else "N/A"))
    with c2:
        st.metric("最大回撤(max_drawdown)", str(m_basic.get("max_drawdown") if m_basic else "N/A"))
    with c3:
        w = _dict_or_empty(m_per.get("weekly"))
        st.metric("周收益(最新)", str(w.get("latest_period_return") if w else "N/A"))
    with c4:
        m = _dict_or_empty(m_per.get("monthly"))
        st.metric("月收益(最新)", str(m.get("latest_period_return") if m else "N/A"))

    d1, d2, d3 = st.columns(3)
    with d1:
        w = _dict_or_empty(m_per.get("weekly"))
        st.metric("WoW(周环比收益Δ)", str(w.get("wow_return_delta") if w else "N/A"))
    with d2:
        m = _dict_or_empty(m_per.get("monthly"))
        st.metric("MoM(月环比收益Δ)", str(m.get("mom_return_delta") if m else "N/A"))
    with d3:
        m = _dict_or_empty(m_per.get("monthly"))
        st.metric("YoY(月同比收益Δ)", str(m.get("yoy_return_delta") if m else "N/A"))

    diag = _dict_or_empty(result.get("execution_diagnostics"))
    if diag:
        cu = _dict_or_empty(diag.get("cash_utilization"))
        sw = _dict_or_empty(diag.get("signals_window"))
        od = _dict_or_empty(diag.get("orders"))
        hints = _list_or_empty(diag.get("hints"))

        avg_cash_ratio = _float_or_none(cu.get("avg_cash_ratio"))
        avg_sum_target = _float_or_none(sw.get("avg_sum_target_position"))

        with st.expander("资金利用率/信号覆盖解释（facts-only）"):
            c11, c12, c13, c14 = st.columns(4)
            with c11:
                st.metric("平均现金占比", f"{avg_cash_ratio:.2%}" if isinstance(avg_cash_ratio, float) else "N/A")
            with c12:
                st.metric("平均目标总仓位", f"{avg_sum_target:.3f}" if isinstance(avg_sum_target, float) else "N/A")
            with c13:
                st.metric("订单拒绝数", str(od.get("rejected") if od else "N/A"))
            with c14:
                st.metric("交易日(窗口)", str(diag.get("portfolio_days") or "N/A"))

            avg_invested = _float_or_none(cu.get("avg_invested_ratio"))
            if isinstance(avg_sum_target, float) and isinstance(avg_invested, float):
                gap = float(avg_sum_target - avg_invested)
                if avg_sum_target >= 0.60 and gap > 0.20:
                    st.warning(
                        f"计划-执行偏差偏大：平均计划总仓位≈{avg_sum_target:.3f}，但平均实际投入≈{avg_invested:.2%}。"
                        "这更像执行/约束导致未达成计划（常见：最小成交额/一手限制/订单拒绝/卖出买入顺序/风控上限）。"
                    )

            pc = _dict_or_empty(diag.get("plan_coverage"))
            if pc:
                try:
                    present = _int_or_zero(pc.get("plan_days_present"))
                    expected = _int_or_zero(pc.get("plan_days_expected"))
                    ratio = _float_or_none(pc.get("plan_coverage_ratio")) or 0.0
                    hz = pc.get("horizon_requested")
                    mode = str(pc.get("window_mode") or "").strip()
                except (TypeError, ValueError, OverflowError):
                    present, expected, ratio, hz, mode = 0, 0, 0.0, None, ""
                sample = _list_or_empty(pc.get("missing_days_sample"))
                sample_s = "、".join([str(x) for x in sample[:5] if str(x)])
                if expected > 0 and ratio < 0.80:
                    st.warning(
                        '计划覆盖偏低：回放窗口内大量交易日缺少落盘 team plan。系统会尝试在缺计划日沿用上一交易日计划，但指标可能代表"沿用旧计划"。'
                    )
                st.caption(
                    f"计划覆盖: {present}/{expected} (ratio={ratio:.2%})"
                    + (f"; horizon={hz}" if hz is not None else "")
                    + (f"; window_mode={mode}" if mode else "")
                    + (f"; 缺失样例: {sample_s}" if sample_s else "")
                )
                try:
                    cf_cnt = _int_or_zero(pc.get("carried_forward_days_count"))
                except (TypeError, ValueError, OverflowError):
                    cf_cnt = 0
                if cf_cnt > 0:
                    st.caption(f"缺计划日处理: carry_forward_last_plan; 沿用天数={cf_cnt}")

                fsd = _dict_or_empty(pc.get("fs_diagnostics"))
                if fsd:
                    counts = _dict_or_empty(fsd.get("counts"))
                    first_present = str(fsd.get("first_present_day") or "").strip()
                    st.caption(
                        "FS诊断(计划文件): "
                        + f"missing_dir={counts.get('missing_day_dir', 'N/A')}, "
                        + f"missing_file={counts.get('missing_plan_file', 'N/A')}, "
                        + f"invalid_json={counts.get('invalid_plan_json', 'N/A')}, "
                        + f"empty_signals={counts.get('present_empty_signals', 'N/A')}, "
                        + f"with_signals={counts.get('present_with_signals', 'N/A')}"
                        + (f"; 首个有计划日≈{first_present}" if first_present else "")
                    )

                sh = _dict_or_empty(pc.get("scheduler_history"))
                if sh:
                    st.caption(
                        "调度器历史(TRADER_PLAN_EXPORT): "
                        + f"days_with_task={sh.get('days_with_task', 'N/A')}/{sh.get('days_expected', 'N/A')}"
                        + (f"; first_task_day≈{sh.get('first_task_day')}" if sh.get("first_task_day") else "")
                    )
                    mt = _list_or_empty(sh.get("missing_task_days_sample"))
                    if mt:
                        mt_s = "、".join([str(x) for x in mt[:5] if str(x)])
                        if mt_s:
                            st.caption(f"未发现导出任务的日期样例: {mt_s}")

            try:
                audit_path = Path("runtime_data") / "audits" / "trading_plan_exposure_audit_last.json"
                aud = _dict_or_empty(try_read_json_dict(audit_path))
            except (OSError, RuntimeError, TypeError, ValueError):
                aud = {}
            if aud:
                audit_generated_at = str(aud.get("generated_at") or "").strip()
                audit_generated_day = (
                    audit_generated_at[:10]
                    if len(audit_generated_at) >= 10 and audit_generated_at[4:5] == "-" and audit_generated_at[7:8] == "-"
                    else ""
                )
                current_window_end = str(paper_last.get("window_end") or "").strip()[:10]
                audit_is_stale = bool(
                    audit_generated_day
                    and current_window_end
                    and audit_generated_day < current_window_end
                )
                if audit_is_stale:
                    st.warning(
                        "TradingPolicy 覆盖审计已过期，不能用于当前窗口判断："
                        f"生成日={audit_generated_day}；当前窗口终点={current_window_end}。"
                        f"请重新生成 {audit_path.as_posix()}。"
                    )
                else:
                    counts = _dict_or_empty(aud.get("counts"))
                    try:
                        n_scan = _int_or_zero(counts.get("days_scanned"))
                        n_emb = _int_or_zero(counts.get("days_policy_embedded_success"))
                        n_der = _int_or_zero(counts.get("days_policy_derived"))
                        n_un = _int_or_zero(counts.get("days_policy_unavailable"))
                    except (TypeError, ValueError, OverflowError):
                        n_scan, n_emb, n_der, n_un = 0, 0, 0, 0
                    if n_scan > 0:
                        st.caption(
                            "TradingPolicy 覆盖(审计/facts-only): "
                            f"embedded={n_emb}, derived={n_der}, unavailable={n_un} (days={n_scan})"
                            + f"; SSOT={audit_path.as_posix()}"
                        )
                        ud = _list_or_empty(aud.get("policy_unavailable_days_sample"))
                        if ud:
                            s = "、".join([str(x) for x in ud[:5] if str(x)])
                            if s:
                                st.caption(f"policy_unavailable 日期样例(多为旧产物缺 market_env): {s}")
                if audit_generated_at:
                    st.caption(f"TradingPolicy 审计生成时间(UTC)：`{audit_generated_at}`")

            ctx = _dict_or_empty(diag.get("plan_context_last_day"))
            if ctx:
                me = _dict_or_empty(ctx.get("market_env"))
                pol = _dict_or_empty(ctx.get("trading_policy"))
                tcr = _float_or_none(pol.get("target_cash_ratio"))
                env = str(me.get("environment") or "").strip()
                market_regime = _dict_or_empty(pol.get("market_regime_position"))
                bucket_4_state = str(market_regime.get("bucket_4_state") or "").strip()
                parts = []
                if env:
                    parts.append(f"environment={env}")
                if bucket_4_state:
                    parts.append(f"market_regime_4state={bucket_4_state}")
                if isinstance(tcr, float):
                    parts.append(f"target_cash_ratio={tcr:.0%}")
                if parts:
                    st.caption("当日市场/政策口径(用于解释轻仓/空仓是否合理): " + "; ".join(parts))

            if hints:
                st.info("\n".join(["- " + str(x) for x in hints if str(x)]))
            else:
                st.caption("暂无可解释提示（可能是旧产物未包含 execution_diagnostics）。")

    weekly_series = _list_or_empty(m_per.get("weekly_series"))
    monthly_series = _list_or_empty(m_per.get("monthly_series"))
    if weekly_series:
        with st.expander("查看周度盈亏/收益序列"):
            st.dataframe(pd.DataFrame(list(weekly_series)), width="stretch")
    if monthly_series:
        with st.expander("查看月度盈亏/收益序列"):
            st.dataframe(pd.DataFrame(list(monthly_series)), width="stretch")


def render_trade_gate_offline_compare_section(
    *,
    st: _StreamlitLike,
    trade_gate_compare: JsonDict,
    source_path_text: str,
    acked: bool,
    item_id: str,
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
) -> None:
    st.subheader("🚦 TradeGate 离线对照摘要（只读事实）")
    st.caption("说明：仅展示 runtime_data 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。")

    if not trade_gate_compare:
        st.info(f"暂无离线对照报告：{source_path_text}")
        return

    status = str(trade_gate_compare.get("review_status") or "pending").strip() or "pending"
    generated_at = text_or_dash(trade_gate_compare.get("generated_at"))
    window_start = text_or_dash(trade_gate_compare.get("window_start"))
    window_end = text_or_dash(trade_gate_compare.get("window_end"))

    ew = _dict_or_empty(trade_gate_compare.get("evaluation_window"))
    ew_start = str(ew.get("start_date") or window_start)
    ew_end = str(ew.get("end_date") or window_end)
    ew_meta = _dict_or_empty(ew.get("meta"))
    ew_adjusted = bool(ew_meta.get("adjusted"))

    rec = _dict_or_empty(trade_gate_compare.get("recommendation"))
    rec_status = str(rec.get("status") or "")
    rec_candidate = text_or_dash(rec.get("recommended_candidate"))
    rec_action = text_or_dash(rec.get("recommended_action"))

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("对照状态", status_text(status))
        st.caption(f"已读确认：`{'是' if acked else '否'}`；记录ID：`{item_id}`")
    with c2:
        st.metric("生成时间（UTC）", generated_at)
    with c3:
        st.metric("证据窗口", f"{window_start} -> {window_end}")
    with c4:
        st.metric("评估窗口", f"{ew_start} -> {ew_end}" + ("（已自动校正）" if ew_adjusted else ""))

    st.write(f"建议状态：`{status_text(rec_status)}`；候选对象：`{rec_candidate}`；建议动作：`{rec_action}`")
    summary = str(trade_gate_compare.get('summary') or '').strip()
    if summary:
        st.write(f"摘要：{summary}")
    st.caption(f"来源文件(SSOT): `{source_path_text}`")


def render_promotion_evidence_summary_section(
    *,
    st: _StreamlitLike,
    promotion_evidence: JsonDict,
    source_path_text: str,
    acked: bool,
    item_id: str,
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
    humanize_rejection_reason_category: Callable[[str], str],
    describe_execution_sanity_scope_caption: Callable[[], str],
    current_fair25d_window_end: str | None = None,
) -> None:
    st.subheader("🧾 晋升/切换证据摘要（只读事实）")
    st.caption(
        "说明：仅展示 promotion_evidence_last.json 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。"
    )
    if not promotion_evidence:
        st.info(f"暂无晋升证据：{source_path_text}")
        return

    _render_promotion_evidence_window_alignment(
        st=st,
        promotion_evidence=promotion_evidence,
        current_fair25d_window_end=current_fair25d_window_end,
    )

    rec2 = _dict_or_empty(promotion_evidence.get("recommendation"))
    summ2 = _dict_or_empty(promotion_evidence.get("summary"))
    decision2 = str(rec2.get("decision") or "N/A")
    status2 = str(rec2.get("status") or "N/A")
    avg2 = summ2.get("avg_gov_minus_cand_ret")
    traders2 = summ2.get("traders_with_governed")

    cc1, cc2, cc3, cc4 = st.columns(4)
    with cc1:
        st.metric("建议结论", text_or_dash(decision2))
        st.caption(f"已读确认：`{'是' if acked else '否'}`；记录ID：`{item_id}`")
    with cc2:
        st.metric("建议状态", status_text(status2))
    with cc3:
        st.metric("平均收益差（governed-candidate）", str(avg2) if avg2 is not None else "-")
    with cc4:
        st.metric("governed样本数（Trader数）", str(traders2) if traders2 is not None else "-")

    inputs2 = _dict_or_empty(promotion_evidence.get("inputs"))
    pg2 = _dict_or_empty(inputs2.get("profitability_gate"))
    if pg2:
        st.caption(
            "赚钱门槛(profitability_gate，只读阈值快照): "
            f"最少周数(min_weeks)={pg2.get('min_weeks')}, "
            f"窗口(horizons)={pg2.get('horizons')}, "
            f"最小收益差(epsilon_ret)={pg2.get('epsilon_ret')}"
        )

    pg_obj = _dict_or_empty(promotion_evidence.get("profitability_gate"))
    if pg_obj:
        pg_inputs = _dict_or_empty(pg_obj.get("inputs"))
        st.caption(
            "赚钱门槛（profitability_gate，只读结果）："
            f"状态={status_text(pg_obj.get('status'))}，原因={pg_obj.get('reason')}，"
            f"历史样本数={pg_inputs.get('history_reports_total')}，"
            f"去重窗口数={pg_inputs.get('history_reports_unique_window_ends')}"
        )
    if "trader_evidence_complete" in inputs2:
        st.caption(
            "Trader 证据（只读完整性）: "
            f"完整齐备(complete)={inputs2.get('trader_evidence_complete')}，"
            f"缺失席位(missing)={inputs2.get('trader_evidence_missing_traders')}"
        )

    ex2 = _dict_or_empty(promotion_evidence.get("execution_sanity"))
    if ex2:
        summ_ex2 = _dict_or_empty(ex2.get("summary"))
        top_cat2 = _list_or_empty(summ_ex2.get("top_rejection_reason_categories"))
        top_cat_txt = ""
        if top_cat2 and isinstance(top_cat2[0], dict):
            top_cat_txt = humanize_rejection_reason_category(str(top_cat2[0].get("key") or ""))
        validity_review_lines: list[str] = []
        for trader, row in sorted(_dict_or_empty(ex2.get("by_trader")).items()):
            info = _dict_or_empty(row)
            validity = _dict_or_empty(info.get("backtest_validity"))
            if not bool(validity.get("manual_review_required")):
                continue
            symbols = _clean_text_list(validity.get("delisting_affected_symbols_sample"))
            reasons = _clean_text_list(validity.get("reasons"))
            tail = f"，样例={','.join(symbols)}" if symbols else ""
            reason_text = f"，原因={','.join(reasons)}" if reasons else ""
            validity_review_lines.append(f"{trader}:需人工复核{reason_text}{tail}")
        st.caption(
            "执行可交易性摘要（execution_sanity，只读）："
            f"状态={status_text(ex2.get('status'))}，拒单数={summ_ex2.get('orders_rejected')}，"
            f"现金不足部分成交={summ_ex2.get('cash_constrained_partial_fill')}"
            + (f"，主要拒单原因={top_cat_txt}" if top_cat_txt else "")
            + (f"，回测有效性={'；'.join(validity_review_lines[:4])}" if validity_review_lines else "")
        )
        st.caption(describe_execution_sanity_scope_caption())

    if st.button("打开晋升证据审核页", width="stretch"):
        st.session_state.current_page = "promotion_review"
        st.rerun()
    st.caption(f"来源文件(SSOT): `{source_path_text}`")


def render_evidence_progress_and_governance_section(
    *,
    st: _StreamlitLike,
    local_data_coverage: JsonDict,
    local_data_coverage_path_text: str,
    weekly_governance_review: JsonDict,
    weekly_governance_review_path_text: str,
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
    format_metric_float: Callable[[object], str],
) -> None:
    st.subheader("🧪 本地数据覆盖率预检摘要（只读事实）")
    st.caption(
        "说明：仅基于 trad_data/unified 下的本地落盘文件做覆盖率预检（facts-only），不触发下载；用于判断回测/评估结果是否可能受数据缺失影响。"
    )
    if not local_data_coverage:
        st.info(f"暂无覆盖率预检：{local_data_coverage_path_text}")
    else:
        coverage_inputs = _dict_or_empty(local_data_coverage.get("inputs"))
        sd = _dict_or_empty(local_data_coverage.get("stock_daily"))
        stats = _dict_or_empty(sd.get("stats"))
        ok_flag = bool(sd.get("ok")) if sd else False
        checked = stats.get("checked")
        ok_cnt = stats.get("ok")
        miss = stats.get("missing_files")
        rr1, rr2, rr3, rr4 = st.columns(4)
        with rr1:
            st.metric("是否通过", "是" if ok_flag else "否")
        with rr2:
            st.metric("检查文件数", str(checked) if checked is not None else "N/A")
        with rr3:
            st.metric("通过数量", str(ok_cnt) if ok_cnt is not None else "N/A")
        with rr4:
            st.metric("缺失文件数", str(miss) if miss is not None else "N/A")
        st.caption(
            "覆盖窗口终点："
            f"{coverage_inputs.get('end_date') or stats.get('end_date') or '-'}；"
            "报告生成时间："
            f"{local_data_coverage.get('generated_at') or stats.get('generated_at') or '-'}。"
            "这是本地文件覆盖率预检，不代表当前下载任务已完成；当前数据健康以数据健康任务的最新回执为准。"
        )
    st.caption(f"来源文件(SSOT): `{local_data_coverage_path_text}`")

    st.subheader("🗓️ 周评审一键治理产物（只读事实）")
    st.caption(
        "说明：周评审任务会聚合生成 MarketEnv 权重校准策略、Walk-forward 治理统计、TradingPolicy tuning 等产物；"
        "本页仅展示回执索引与关键状态，不改变交易行为。"
    )
    if not weekly_governance_review:
        st.info(f"暂无周评审治理回执：{weekly_governance_review_path_text}")
        return

    status_w = str(weekly_governance_review.get("status") or "N/A")
    window_end = str(weekly_governance_review.get("window_end") or "")
    p1, p2, p3 = st.columns(3)
    with p1:
        st.metric("回执状态", status_text(status_w))
    with p2:
        st.metric("窗口终点", window_end or "-")
    with p3:
        st.metric("生成时间（UTC）", text_or_dash(weekly_governance_review.get("generated_at")))
    wgr_results = _dict_or_empty(weekly_governance_review.get("results"))
    market_breadth = _dict_or_empty(wgr_results.get("market_breadth_crosscheck"))
    if market_breadth:
        b1, b2, b3 = st.columns(3)
        with b1:
            st.metric("市场广度三源", str(market_breadth.get("crosscheck_signal") or "N/A"))
        with b2:
            st.metric("个股上涨占比", format_metric_float(market_breadth.get("breadth")))
        with b3:
            st.metric(
                "方向(指数/板块/个股)",
                "/".join(
                    [
                        str(market_breadth.get("index_direction") or "-"),
                        str(market_breadth.get("sector_direction") or "-"),
                        str(market_breadth.get("stock_direction") or "-"),
                    ]
                ),
            )
        risk_note = str(market_breadth.get("risk_note") or "").strip()
        if risk_note:
            st.caption(f"市场广度提醒：{risk_note}；仅作周治理只读展示，不改变交易行为。")
        st.caption(
            "S1 来源日期="
            f"{market_breadth.get('source_trade_date') or market_breadth.get('as_of_date') or window_end or '-'}；"
            f"不改变行为={ '是' if market_breadth.get('no_behavior_change', True) else '否' }；"
            f"周报生成时间={weekly_governance_review.get('generated_at') or '-'}"
        )
    stable_env_shadow = _dict_or_empty(wgr_results.get("stable_env_shadow_summary"))
    if stable_env_shadow:
        sector_resonance = _dict_or_empty(stable_env_shadow.get("sector_resonance"))
        s1, s2, s3 = st.columns(3)
        with s1:
            st.metric("S3环境影子", str(stable_env_shadow.get("stable_env_shadow_hint") or "N/A"))
        with s2:
            st.metric("板块resonance连续分", str(sector_resonance.get("sector_heat_resonance_score") or "N/A"))
        with s3:
            st.metric("行为改变", "否" if stable_env_shadow.get("no_behavior_change", True) else "需复核")
        st.caption(
            "S3 摘要仅合并市场广度与板块共振连续事实作为只读复盘线索；"
            "resonance_level / trend_phase 仅为历史诊断，不改变交易行为。"
        )
        st.caption(
            "S3 来源日期="
            f"{stable_env_shadow.get('as_of_date') or stable_env_shadow.get('window_end') or window_end or '-'}；"
            f"不改变行为={ '是' if stable_env_shadow.get('no_behavior_change', True) else '否' }；"
            f"周报生成时间={weekly_governance_review.get('generated_at') or '-'}"
        )
    arts = _dict_or_empty(weekly_governance_review.get("artifacts"))
    if arts:
        st.code(json.dumps(arts, ensure_ascii=False, indent=2)[:2000])
    st.caption(f"来源文件(SSOT): `{weekly_governance_review_path_text}`")


def render_governance_scan_cards_section(
    *,
    st: _StreamlitLike,
    invisible_mainline_scan: JsonDict,
    invisible_mainline_scan_path_text: str,
    import_surface_audit: JsonDict,
    import_surface_audit_path_text: str,
    status_text: Callable[[object], str],
) -> None:
    st.subheader("🕵️ 隐形主线扫描摘要（只读事实）")
    st.caption(
        "说明：只读扫描代码库中可能绕开 scheduler->trading_plan_generation_service 的调用点；"
        "用于反脑裂与治理告警，不改变交易行为。"
    )
    if not invisible_mainline_scan:
        st.info(f"暂无隐形主线扫描：{invisible_mainline_scan_path_text}")
    else:
        summ = _dict_or_empty(invisible_mainline_scan.get("summary"))
        status = str(invisible_mainline_scan.get("status") or "N/A")
        suspicious = summ.get("suspicious_findings")
        total = summ.get("total_findings")
        s1, s2, s3 = st.columns(3)
        with s1:
            st.metric("扫描状态", status_text(status))
        with s2:
            st.metric("可疑发现数", str(suspicious) if suspicious is not None else "N/A")
        with s3:
            st.metric("发现总数", str(total) if total is not None else "N/A")
        st.caption(f"来源文件(SSOT): `{invisible_mainline_scan_path_text}`")

    st.subheader("🧹 Import surface / scripts 依赖审计（只读事实）")
    st.caption(
        "说明：只读扫描生产链路代码中的 scripts 依赖与迁移期导入面依赖；"
        "用于去债与反脑裂治理，不改变交易行为。"
    )
    if not import_surface_audit:
        st.info(f"暂无审计报告：{import_surface_audit_path_text}")
        return

    summ_a = _dict_or_empty(import_surface_audit.get("summary"))
    status_a = str(import_surface_audit.get("status") or "N/A")
    scripts_cnt = summ_a.get("scripts_import_findings")
    shim_cnt = summ_a.get("shim_import_findings")
    a1, a2, a3 = st.columns(3)
    with a1:
        st.metric("状态", status_text(status_a))
    with a2:
        st.metric("脚本导入依赖数", str(scripts_cnt) if scripts_cnt is not None else "N/A")
    with a3:
        st.metric("shim 导入依赖数", str(shim_cnt) if shim_cnt is not None else "N/A")
    st.caption(f"来源文件(SSOT): `{import_surface_audit_path_text}`")


def render_background_service_status_section(
    *,
    st: _StreamlitLike,
    services: JsonRows,
    service_states: dict[str, str],
    all_status: object | None,
    humanize_service_dataframe: Callable[[pd.DataFrame], pd.DataFrame],
    service_state_to_cn: Callable[[str], str],
    service_overview_column_labels: dict[str, str],
) -> None:
    running = sum(1 for row in services if str(row.get("status") or "").strip().lower() == "running")
    stopped = sum(1 for row in services if str(row.get("status") or "").strip().lower() == "stopped")
    error = sum(1 for row in services if str(row.get("status") or "").strip().lower() == "error")

    st.subheader("🔧 后台服务汇总")
    st.caption("这里看后台服务是否健康、是否频繁重启，以及最近一次异常落在什么服务。")
    st.write(f"运行中：{running}｜已停止：{stopped}｜异常：{error}｜总数：{len(services)}")

    if services:
        df = pd.DataFrame(services)
        if "status" in df.columns:
            df["状态(中文)"] = df["status"].apply(lambda x: service_state_to_cn(str(x)))

        try:
            if "status" in df.columns:
                bad = df[df["status"].astype(str).str.lower() == "error"]
            else:
                bad = pd.DataFrame()
            if not bad.empty:
                st.error("检测到后台服务异常（请优先处理下面这些）：")
                preview = []
                for _idx, row in bad.head(6).iterrows():
                    name = str(row.get("display_name") or row.get("service_id") or "")
                    msg = str(row.get("error_message") or "").strip()
                    preview.append({"服务": name, "错误": msg or "（无错误信息）"})
                st.table(preview)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            pass

        preferred = [
            "service_id",
            "display_name",
            "status",
            "状态(中文)",
            "service_type",
            "restart_count",
            "last_start_time",
            "last_stop_time",
            "auto_start",
            "restart_policy",
            "error_message",
        ]
        cols = [c for c in preferred if c in df.columns]
        view = humanize_service_dataframe(df[cols]).rename(columns=service_overview_column_labels)
        st.dataframe(view, width="stretch")
    else:
        st.info("暂无后台服务状态（可能尚未读取到正式 background_services 配置，或服务管理器不可用）。")

    st.divider()
    st.subheader("📋 模块详细状态")
    if service_states:
        bad_services = {k: v for k, v in service_states.items() if str(v).lower() != "running"}
        if bad_services:
            st.warning(
                f"编排器内存在未运行服务：{len(bad_services)}/{len(service_states)}。"
                "（若这些服务本就不需要常驻，可忽略；若期望常驻，请检查后台服务管理/依赖。）"
            )
            st.write("未运行服务（预览）：" + "、".join(list(bad_services.keys())[:10]))
        for name, state in sorted(service_states.items(), key=lambda x: x[0]):
            with st.expander(f"📦 {name}", expanded=False):
                healthy = str(state).lower() == "running"
                status_icon = "✅" if healthy else "❌"
                st.write(f"**状态：** {status_icon} {'健康' if healthy else '异常'}")
                st.write("**最后更新：** N/A")
                st.write(f"**service_state：** {state}")
    elif isinstance(all_status, dict) and all_status:
        st.info(
            "ServiceOrchestrator 编排状态已接入，但当前未启用/未注册服务（service_states 为空）。"
            '因此"模块状态"不会按 1/9 之类的误导性口径计算。'
        )
        with st.expander("查看原始 orchestration_status（调试用）", expanded=False):
            st.json(all_status)
    else:
        st.info("暂无模块状态信息（ServiceOrchestrator 未接入或返回空）。")


def render_trading_plan_offline_eval_section(
    *,
    st: _StreamlitLike,
    tp_eval: JsonDict,
    source_path: str = "",
    text_or_dash: Callable[[object], str],
    status_text: Callable[[object], str],
    extract_team_seat_readout_from_offline_eval: Callable[[JsonDict | None], JsonDict | None],
) -> None:
    st.subheader("📈 当前冠军公平窗口 25d（只读事实）")

    if not tp_eval:
        st.info("暂无通过 current-incumbents 契约校验的 fair25d 报告。")
        return

    gen = text_or_dash(tp_eval.get("generated_at"))
    win_end = text_or_dash(tp_eval.get("window_end"))
    st.caption(f"生成时间（UTC）：{gen}；窗口终点：{win_end}")
    if str(source_path).strip():
        st.caption(f"来源：`{str(source_path).replace(chr(92), '/')}`")

    results = tp_eval.get("results") if isinstance(tp_eval.get("results"), dict) else {}
    trader_types = ("stable", "trend", "opportunistic", "explorer")
    st.caption(
        "说明：这里只展示通过冻结 selector/RL 指纹、20 万连续隔离账户和正式订单语义校验的当前冠军 25d 证据。"
    )

    team_readout = _dict_or_empty(extract_team_seat_readout_from_offline_eval(tp_eval))
    if team_readout:
        st.markdown("**团队协作与仓位风险（window_end 人话总览）**")
        st.caption("这块用于解释：最近一轮离线评估所对应的默认团队计划，在总账户层面是否已经出现拥挤或席位限制。")
        c_t1, c_t2, c_t3, c_t4 = st.columns(4)
        with c_t1:
            st.metric("同票拥挤", _int_or_zero(team_readout.get("same_symbol_count")))
        with c_t2:
            st.metric("拥挤行业", _int_or_zero(team_readout.get("crowded_industry_count")))
        with c_t3:
            st.metric("拥挤主题", _int_or_zero(team_readout.get("crowded_theme_count")))
        with c_t4:
            st.metric(
                "受限/冻结席位",
                _int_or_zero(team_readout.get("limited_count")) + _int_or_zero(team_readout.get("frozen_count")),
            )
        summary_bits: list[str] = []
        same_symbol_preview = _list_or_empty(team_readout.get("same_symbol_preview"))
        crowded_industry_preview = _list_or_empty(team_readout.get("crowded_industry_preview"))
        limited_preview = _list_or_empty(team_readout.get("limited_preview"))
        frozen_preview = _list_or_empty(team_readout.get("frozen_preview"))
        if same_symbol_preview:
            summary_bits.append("同票=" + "、".join([str(x) for x in same_symbol_preview[:3]]))
        if crowded_industry_preview:
            summary_bits.append("行业=" + "、".join([str(x) for x in crowded_industry_preview[:3]]))
        if limited_preview or frozen_preview:
            seats_preview = [
                str(x)
                for x in (limited_preview[:2] + frozen_preview[:2])
            ]
            summary_bits.append("受影响席位=" + "、".join(seats_preview))
        if summary_bits:
            st.write("- " + "；".join(summary_bits))
        top_constraints = _dict_rows_or_empty(team_readout.get("top_constraints"))
        if top_constraints:
            st.write(
                "- 主要限制原因：" + "；".join([
                    f"{str(x.get('reason') or '未知')}（{_int_or_zero(x.get('seat_count'))}席位）"
                    for x in top_constraints[:3]
                ])
            )
        evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
        if evidence_status_line:
            st.caption("证据来源：" + evidence_status_line)
        trader_feedback_rows = _dict_rows_or_empty(team_readout.get("trader_feedback_rows"))
        if trader_feedback_rows:
            st.write("- 分 Trader 席位反馈：" + "；".join([
                f"{str(r.get('trader') or '')}={status_text(r.get('status'))}，限制={str(r.get('constraints') or '')}"
                for r in trader_feedback_rows[:3]
            ]))
        seat_state_action_rows = _dict_rows_or_empty(team_readout.get("seat_state_action_rows"))
        if seat_state_action_rows:
            st.write("- Trader 席位动作：" + "；".join([
                f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
                for r in seat_state_action_rows[:3]
            ]))
        action_evidence_rows = _dict_rows_or_empty(team_readout.get("seat_state_action_evidence_rows"))
        if action_evidence_rows:
            st.caption("结构化 held 证据：这能直接看出各席位当前仓位、目标仓位和预算事实。")
            st.table(action_evidence_rows[:6])
        comparison_rows = _dict_rows_or_empty(team_readout.get("seat_state_action_comparison_rows"))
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
        phase25_readout = _dict_or_empty(team_readout.get("phase25_verify_readout"))
        if phase25_readout:
            st.write("- 学习/赚钱验收：" + str(phase25_readout.get("headline") or ""))
            phase25_summary_line = str(phase25_readout.get("summary_line") or "").strip()
            if phase25_summary_line:
                st.caption("验收摘要：" + phase25_summary_line)
            phase25_rows = _dict_rows_or_empty(phase25_readout.get("rows"))
            if phase25_rows:
                st.write("- Trader 赚钱验证：" + "；".join([
                    f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                    for r in phase25_rows[:3]
                    if str(r.get('headline') or '').strip()
                ]))
        seat_state_rows = _dict_rows_or_empty(team_readout.get("seat_state_snapshot_rows"))
        if seat_state_rows:
            st.write("- 批准后席位状态：" + "；".join([
                f"{str(r.get('trader') or '')}={status_text(r.get('status'))}，可批新增={str(r.get('approved_buying_power') or '')}，持仓={str(r.get('positions') or '')}"
                for r in seat_state_rows[:3]
            ]))
        seat_state_summary_line = str(team_readout.get("seat_state_snapshot_summary_line") or "").strip()
        if seat_state_summary_line:
            st.caption("批准后席位状态口径：" + seat_state_summary_line)
        order_policy_scope_summary = _dict_or_empty(team_readout.get("order_policy_scope_summary"))
        if order_policy_scope_summary:
            override_summary_line = str(order_policy_scope_summary.get("override_reason_summary_line") or "").strip()
            override_counts: JsonDict = {}
            bits = [
                f"seat={_int_or_zero(order_policy_scope_summary.get('seat_count'))}",
                f"global={_int_or_zero(order_policy_scope_summary.get('global_count'))}",
            ]
            if _int_or_zero(order_policy_scope_summary.get('missing_count')) > 0:
                bits.append(f"未标作用域={_int_or_zero(order_policy_scope_summary.get('missing_count'))}")
            st.write("- 订单动作归因：" + "；".join(bits))
            if not override_summary_line:
                override_counts_human = _dict_or_empty(
                    order_policy_scope_summary.get("override_reason_counts_human")
                )
                override_counts = override_counts_human or _dict_or_empty(
                    order_policy_scope_summary.get("override_reason_counts")
                )
            if override_counts:
                ordered = sorted(override_counts.items(), key=lambda kv: (-_int_or_zero(kv[1]), str(kv[0] or "")))
                override_summary_line = "；".join([f"{str(k)}={_int_or_zero(v)}" for k, v in ordered[:3]])
            if override_summary_line:
                st.caption("全局覆盖主因：" + override_summary_line)
        explicit_sell_summary = _dict_or_empty(team_readout.get("explicit_sell_summary"))
        if explicit_sell_summary:
            bits = [
                f"显式卖出 {_int_or_zero(explicit_sell_summary.get('sell_signal_count'))} 条",
                f"已落卖单 {_int_or_zero(explicit_sell_summary.get('sell_order_count'))} 条",
            ]
            missing_count = _int_or_zero(explicit_sell_summary.get('missing_sell_order_count'))
            if missing_count > 0:
                bits.append(f"未落卖单 {missing_count} 条")
            bypass_count = _int_or_zero(explicit_sell_summary.get('explicit_sell_bypass_count'))
            if bypass_count > 0:
                bits.append(f"直通清仓 {bypass_count} 条")
            st.write("- 卖出执行证据：" + "；".join(bits))
            reason_human = str(explicit_sell_summary.get('execution_reason_human') or '').strip()
            reason_code = str(explicit_sell_summary.get('execution_reason_code') or '').strip()
            if reason_human:
                st.caption("卖出执行摘要：" + reason_human)
            elif reason_code:
                st.caption("卖出执行摘要：" + reason_code)
        reduce_summary = _dict_or_empty(team_readout.get("reduce_summary"))
        if reduce_summary:
            bits = [
                f"减仓信号 {_int_or_zero(reduce_summary.get('reduce_signal_count'))} 条",
                f"已落减仓卖单 {_int_or_zero(reduce_summary.get('reduce_order_count'))} 条",
            ]
            missing_count = _int_or_zero(reduce_summary.get('missing_reduce_order_count'))
            if missing_count > 0:
                bits.append(f"未落减仓卖单 {missing_count} 条")
            preview_rows = _list_or_empty(reduce_summary.get('target_positions_preview'))
            preview_bits = []
            for preview_row in preview_rows[:2]:
                if not isinstance(preview_row, dict):
                    continue
                symbol = str(preview_row.get('symbol') or '').strip()
                target_position = _float_or_none(preview_row.get('target_position'))
                if target_position is None:
                    continue
                if symbol:
                    preview_bits.append(f"{symbol}->{target_position * 100:.1f}%")
            if preview_bits:
                bits.append("目标=" + ", ".join(preview_bits))
            st.write("- 减仓执行证据：" + "；".join(bits))
            reason_human = str(reduce_summary.get('execution_reason_human') or '').strip()
            reason_code = str(reduce_summary.get('execution_reason_code') or '').strip()
            if reason_human:
                st.caption("减仓执行摘要：" + reason_human)
            elif reason_code:
                st.caption("减仓执行摘要：" + reason_code)
        learned_fields_verify_readout = _dict_or_empty(team_readout.get("learned_fields_verify_readout"))
        if learned_fields_verify_readout:
            headline = str(learned_fields_verify_readout.get("headline") or "").strip()
            if headline:
                st.write("- 学习层卖出验收：" + headline)
            summary_line = str(learned_fields_verify_readout.get("summary_line") or "").strip()
            if summary_line:
                st.caption("学习层验收摘要：" + summary_line)
            note = str(learned_fields_verify_readout.get("note") or "").strip()
            if note:
                st.caption("学习层边界提示：" + note)
        legacy_unassigned_symbol_count = _int_or_zero(team_readout.get("legacy_unassigned_symbol_count"))
        if legacy_unassigned_symbol_count > 0:
            st.info(
                f"还有 {legacy_unassigned_symbol_count} 只历史持仓未稳定归属到具体席位；"
                "回放归因可以参考，但不要把它误当成完整席位绩效。"
            )

    rows2: JsonRows = []
    for tt2 in trader_types:
        picked_h: int | None = None
        picked_item: JsonDict | None = None
        picked_cand: JsonDict = {}
        picked_gov: JsonDict = {}
        picked_eq: JsonDict = {}

        for h2 in (60, 20, 5):
            item = results.get(f"{tt2}__{h2}") if isinstance(results, dict) else None
            if not isinstance(item, dict):
                continue
            cand = _dict_or_empty(item.get("candidate"))
            gov = _dict_or_empty(item.get("candidate_governed"))
            base = _dict_or_empty(item.get("baselines"))
            m_cand = _dict_or_empty(cand.get("metrics"))
            m_gov = _dict_or_empty(gov.get("metrics"))
            eq_blk = _dict_or_empty(base.get("equal_weight"))
            m_eq = _dict_or_empty(eq_blk.get("metrics"))
            if bool(m_cand.get("success")) and bool(m_eq.get("success")):
                picked_h = int(h2)
                picked_item = item
                picked_cand = dict(m_cand)
                picked_gov = dict(m_gov)
                picked_eq = dict(m_eq)
                break

        cand_ret: float | None = None
        eq_ret: float | None = None
        delta_ret: float | None = None
        gov_ret: float | None = None
        delta_gov_ret: float | None = None
        cand_sharpe: float | None = None
        cand_max_dd: float | None = None
        cand_trade_count: int | None = None
        cand_orders_rejected: int | None = None
        cand_cash_partial: int | None = None
        cand_turnover: float | None = None
        if picked_h is not None:
            cand_ret = _float_or_none(picked_cand.get("total_return"))
            eq_ret = _float_or_none(picked_eq.get("total_return"))
            if cand_ret is not None and eq_ret is not None:
                delta_ret = float(cand_ret - eq_ret)
            if bool(picked_gov.get("success")) and eq_ret is not None:
                gov_ret = _float_or_none(picked_gov.get("total_return"))
                if gov_ret is not None:
                    delta_gov_ret = float(gov_ret - float(eq_ret))
            cand_sharpe = _float_or_none(picked_cand.get("sharpe_ratio"))
            cand_max_dd = _float_or_none(picked_cand.get("max_drawdown"))
            cand_trade_count = _int_or_none(picked_cand.get("trade_count"))
            cand_blk = _dict_or_empty(picked_item.get("candidate") if picked_item else None)
            cand_exec = _dict_or_empty(cand_blk.get("execution_diagnostics"))
            orders = _dict_or_empty(cand_exec.get("orders"))
            cost = _dict_or_empty(cand_exec.get("cost"))
            if "rejected" in orders:
                cand_orders_rejected = _int_or_none(orders.get("rejected")) or 0
            if "cash_constrained_partial_fill" in orders:
                cand_cash_partial = _int_or_none(orders.get("cash_constrained_partial_fill")) or 0
            if "turnover" in cost:
                cand_turnover = _float_or_none(cost.get("turnover")) or 0.0

        rows2.append(
            {
                "trader_type": tt2,
                "horizon_used": picked_h,
                "cand_ret": cand_ret,
                "gov_ret": gov_ret,
                "eq_ret": eq_ret,
                "delta_ret": delta_ret,
                "delta_gov_ret": delta_gov_ret,
                "cand_sharpe": cand_sharpe,
                "cand_max_dd": cand_max_dd,
                "cand_trade_count": cand_trade_count,
                "cand_orders_rejected": cand_orders_rejected,
                "cand_cash_partial": cand_cash_partial,
                "cand_turnover": cand_turnover,
                "universe_size": _int_or_none(picked_item.get("universe_size")) if picked_item is not None else None,
            }
        )
    if rows2:
        df2 = pd.DataFrame(rows2)
        df2 = df2.rename(
            columns={
                "trader_type": "Trader",
                "horizon_used": "窗口(交易日)",
                "cand_ret": "计划收益",
                "eq_ret": "等权收益",
                "delta_ret": "计划-等权",
                "gov_ret": "governed收益",
                "delta_gov_ret": "governed-等权",
                "cand_sharpe": "夏普",
                "cand_max_dd": "最大回撤",
                "cand_trade_count": "交易次数",
                "cand_orders_rejected": "拒单数",
                "cand_cash_partial": "现金不足(部分成交)",
                "cand_turnover": "换手率",
                "universe_size": "候选池规模",
            }
        )
        st.dataframe(df2, width="stretch", hide_index=True)

    with st.expander("查看全部 horizons（5/20/60）"):
        rows3: JsonRows = []
        for tt3 in trader_types:
            horizon_row: JsonDict = {"trader_type": tt3}
            for h3 in (5, 20, 60):
                item = results.get(f"{tt3}__{h3}") if isinstance(results, dict) else None
                item_dict = _dict_or_empty(item)
                cand = _dict_or_empty(item_dict.get("candidate"))
                base = _dict_or_empty(item_dict.get("baselines"))
                m_cand = _dict_or_empty(cand.get("metrics"))
                m_eq = _dict_or_empty(_dict_or_empty(base.get("equal_weight")).get("metrics"))
                horizon_row[f"cand_ret_{h3}"] = _float_or_none(m_cand.get("total_return")) if m_cand.get("success") else None
                horizon_row[f"eq_ret_{h3}"] = _float_or_none(m_eq.get("total_return")) if m_eq.get("success") else None
                if m_cand.get("success") and m_eq.get("success"):
                    try:
                        cand_value = _float_or_none(horizon_row.get(f"cand_ret_{h3}"))
                        eq_value = _float_or_none(horizon_row.get(f"eq_ret_{h3}"))
                        if cand_value is None or eq_value is None:
                            horizon_row[f"delta_ret_{h3}"] = None
                        else:
                            horizon_row[f"delta_ret_{h3}"] = float(cand_value - eq_value)
                    except (TypeError, ValueError, OverflowError):
                        horizon_row[f"delta_ret_{h3}"] = None
            rows3.append(horizon_row)
        if rows3:
            df3 = pd.DataFrame(rows3)
            df3 = df3.rename(columns={"trader_type": "Trader"})
            st.dataframe(df3, width="stretch", hide_index=True)


def render_periodic_workbench_section(
    *,
    st: _StreamlitLike,
    get_data_update_schedule_config: Callable[[], dict[str, str]],
    get_data_update_history_entries: Callable[..., JsonRows],
    build_periodic_workbench_rows: Callable[..., JsonRows],
    build_periodic_non_training_workbench_rows: Callable[..., JsonRows],
    load_active_training_tasks: Callable[[], JsonRows],
    normalize_utc_text: Callable[[object], str],
    format_progress_pct: Callable[[object], str],
    format_eta_compact: Callable[[object], str],
    summarize_active_training_profile: Callable[[JsonDict], str],
    canonical_training_job_key: Callable[[object], str],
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
        canonical_training_job_key(row.get("job_key")): {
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
            name_row = training_name_map.get(canonical_training_job_key(task.get("job_key")), {})
            active_rows.append(
                {
                    "job_name_en": str(name_row.get("job_name_en") or task.get("job_key") or "-"),
                    "job_name_zh": str(name_row.get("job_name_zh") or task.get("job_key") or "-"),
                    "targets": _text_csv_from_list(task.get("targets")),
                    "active_traders": _text_csv_from_list(task.get("active_traders")),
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
            width="stretch",
            hide_index=True,
        )

    manual_training_row = next(
        (
            row
            for row in training_rows
            if canonical_training_job_key(row.get("job_key")) == "rl_manual_compat_training"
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
        st.dataframe(view, width="stretch", hide_index=True)
    else:
        st.info("暂无训练任务事实。")

    st.markdown("**其他自动任务表**")
    if automation_rows:
        df_auto = pd.DataFrame(automation_rows)
        show_cols = [c for c in preferred if c in df_auto.columns]
        view = humanize_periodic_workbench_dataframe(df_auto[show_cols]).rename(columns=rename)
        st.dataframe(view, width="stretch", hide_index=True)
    else:
        st.info("暂无其他自动任务事实。")
    st.caption(
        '注：手工正式训练的"整体进度/预计剩余时间"优先来自 '
        '`runtime_data/tmp/rl_manual_compat_training_progress_last.json`，'
        "当前运行中训练来自 `runtime_data/tmp/active_training_tasks.json`；"
        "其他自动任务以 `data_cache/data_update_history/` 的最近一次真实落盘为准。"
    )
