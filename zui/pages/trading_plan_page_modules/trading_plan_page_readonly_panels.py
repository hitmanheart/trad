"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_readonly_panels.py
文件名：trading_plan_page_readonly_panels.py
文件职责：承接 TradingPlan 页面中的只读摘要面板渲染，减少主页面文件体积。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _StreamlitContext(Protocol):
    def __enter__(self) -> object: ...

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> object: ...


class _StreamlitSessionState(Protocol):
    def get(self, key: str, default: object = None) -> object: ...


class _StreamlitLike(Protocol):
    session_state: _StreamlitSessionState

    def caption(self, *args: object, **kwargs: object) -> object: ...

    def checkbox(self, *args: object, **kwargs: object) -> bool: ...

    def columns(self, *args: object, **kwargs: object) -> list[_StreamlitContext]: ...

    def dataframe(self, *args: object, **kwargs: object) -> object: ...

    def error(self, *args: object, **kwargs: object) -> object: ...

    def expander(self, *args: object, **kwargs: object) -> _StreamlitContext: ...

    def info(self, *args: object, **kwargs: object) -> object: ...

    def json(self, *args: object, **kwargs: object) -> object: ...

    def markdown(self, *args: object, **kwargs: object) -> object: ...

    def metric(self, *args: object, **kwargs: object) -> object: ...

    def selectbox(self, *args: object, **kwargs: object) -> object: ...

    def subheader(self, *args: object, **kwargs: object) -> object: ...

    def success(self, *args: object, **kwargs: object) -> object: ...

    def table(self, *args: object, **kwargs: object) -> object: ...

    def warning(self, *args: object, **kwargs: object) -> object: ...

    def write(self, *args: object, **kwargs: object) -> object: ...


def as_streamlit_like(value: object) -> _StreamlitLike:
    return cast(_StreamlitLike, value)


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _dict_rows_or_empty(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(item) for item in value if isinstance(item, dict)]


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _float_or_none(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _format_position(value: object) -> str:
    position = _float_or_none(value)
    return f"{position:.1%}" if position is not None else "-"


def _format_money_metric(value: object) -> str:
    amount = _float_or_none(value)
    return f"{amount:,.2f}" if amount is not None else "-"


def _table_height(row_count: int, *, row_height: int = 35, header_height: int = 38) -> int:
    """按行数给只读表预留空间，避免常见的小表出现内部滚动条。"""
    rows = max(int(row_count), 1)
    return min(max(header_height + rows * row_height + 8, 150), 620)


def _humanize_ai_research_blocker(value: object) -> str:
    code = str(value or "").strip()
    labels = {
        "ai_exact_date_history_missing": "未找到与本计划日严格对应的 A 轨历史记录",
        "ai_fallback_prepared_selection_unsealed": (
            "A 轨请求已准备，结果尚未封存，不能作为可执行订单"
        ),
        "current_formal_plan_digest_mismatch": "A 轨请求绑定的 F 计划已变化，需等待新请求",
        "current_formal_plan_path_missing": "无法核对 A 轨请求所绑定的 F 计划",
        "current_formal_plan_digest_invalid": "无法核对 A 轨请求所绑定的 F 计划",
        "current_formal_plan_source_missing_or_invalid": "无法核对 A 轨请求所绑定的 F 计划",
        "ai_exact_date_validated_target_missing": "该计划日没有通过校验的 AI 目标组合",
        "ai_policy_missing_or_invalid": "AI 决策规则缺失或格式无效",
        "ai_policy_disabled": "AI 决策规则当前未启用",
        "ai_validated_bundle_missing_or_invalid": "AI 校验后的业务材料缺失或无效",
        "ai_execution_selection_missing_or_invalid": "该计划日没有可验证的 A 轨执行封存记录",
        "ai_fallback_selection_conflict": "该计划日存在冲突的 A 轨连续性计划记录",
        "ai_execution_selection_account_epoch_mismatch": "执行封存属于旧 A 账户 epoch，不能用于当前账户",
    }
    if code in labels:
        return labels[code]
    if code.startswith("ai_execution_selection_") or code.startswith("ai_selected_plan_"):
        return "A 轨封存计划未通过身份或完整性校验"
    if code.startswith(("ai_manifest_", "ai_outbox_", "ai_target_", "ai_response_", "ai_validator_")):
        return "AI 决策材料未通过身份或完整性校验"
    return code or "未提供具体原因"


def _render_execution_boundary_warning(
    *,
    st: _StreamlitLike,
    research_view: JsonDict,
) -> None:
    """把历史执行边界缺失明确标成只读，不改变执行或记账语义。"""
    if research_view.get("execution_allowed") is True:
        return
    boundary_status = str(
        research_view.get("execution_boundary_status") or "unknown"
    ).strip().lower()
    timing_messages = {
        "a_execution_selection_not_ready_before_open": (
            "AI 补跑未满足开盘前完成条件，不能按更早的开盘价追溯成交。"
            "本区保留决策记录，账户保持原持仓和现金并无订单结转。"
        ),
        "a_execution_selection_open_timing_unavailable": (
            "AI 补跑缺少可信的开盘前完成时间，本区仅供只读，不能执行或记账。"
        ),
    }
    message = timing_messages.get(boundary_status) or (
        "历史记录缺少 execution_allowed：本区仅作只读审计，禁止执行或记账。"
        if boundary_status == "missing"
        else "该历史 AI 计划未获执行权限：本区仅作只读审计，禁止执行或记账。"
    )
    st.markdown(
        f"<p style='color:#b00020;font-weight:700'>{message}</p>",
        unsafe_allow_html=True,
    )


def _humanize_research_position_intent(value: object) -> str:
    return {
        "open": "新开",
        "increase": "加仓",
        "maintain": "维持",
        "reduce": "减仓",
        "exit": "清仓",
    }.get(str(value or "").strip(), "-")


def _humanize_portfolio_proposal_status(value: object) -> str:
    return {
        "adopted": "已采纳",
        "not_adopted": "未采纳",
        "zero_confirmed": "零目标确认",
        "overridden_by_portfolio": "由账户组合调整",
    }.get(str(value or "").strip(), "状态未知")


def _humanize_ai_account_status(value: object) -> str:
    return {
        "missing": "未找到账户快照",
        "history_missing": "未找到所选日期的账户快照",
        "invalid": "账户快照格式无效",
        "unavailable": "账户快照暂不可读",
        "unknown": "账户状态未知",
    }.get(str(value or "").strip().lower(), str(value or "未知"))


def _display_stock(
    value: object,
    *,
    name_map: dict[str, str],
    lookup_stock_name_for_ui: Callable[[object, dict[str, str] | None], str] | None,
) -> str:
    symbol = str(value or "-")
    name = (
        lookup_stock_name_for_ui(value, name_map)
        if lookup_stock_name_for_ui is not None
        else name_map.get(symbol, "")
    )
    name_text = str(name or "").strip()
    return f"{name_text} {symbol}" if name_text else symbol


def _render_ai_account_metrics(*, st: _StreamlitLike, readout: JsonDict) -> None:
    available = str(readout.get("status") or "").strip().lower() == "ok"
    total_value = _float_or_none(readout.get("current_portfolio_value")) if available else None
    cash = _float_or_none(readout.get("cash")) if available else None
    holding_value = (
        max(total_value - cash, 0.0)
        if total_value is not None and cash is not None
        else None
    )
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("总资产", _format_money_metric(total_value))
    with c2:
        st.metric("现金", _format_money_metric(cash))
    with c3:
        st.metric("持仓市值", _format_money_metric(holding_value))
    with c4:
        st.metric(
            "持仓股票数",
            str(_int_or_zero(readout.get("position_count"))) if available else "-",
        )


def _render_ai_holdings(
    *,
    st: _StreamlitLike,
    readout: JsonDict,
    name_map: dict[str, str],
    humanize_trader: Callable[[object], str],
    lookup_stock_name_for_ui: Callable[[object, dict[str, str] | None], str] | None,
    historical_reference: bool = False,
) -> None:
    rows = _dict_rows_or_empty(readout.get("rows"))
    status = str(readout.get("status") or "missing").strip().lower()
    label = "快照持仓" if historical_reference else "当前持仓"
    suffix = f"-{len(rows)}只" if status == "ok" else "（快照未就绪）"
    st.markdown(f"#### A轨{label}{suffix}")
    if status != "ok":
        st.warning(
            f"A 轨账户当前不可用：{_humanize_ai_account_status(status)}；"
            "请确认所选日期的账户估值是否已就绪。"
        )
        return
    if not rows:
        st.info("A 轨当前没有持仓。")
        return
    st.dataframe(
        [
            {
                "股票": _display_stock(
                    row.get("symbol"),
                    name_map=name_map,
                    lookup_stock_name_for_ui=lookup_stock_name_for_ui,
                ),
                "持股(股)": _int_or_zero(row.get("shares")),
                "可卖(股)": "-" if historical_reference else _int_or_zero(row.get("sellable_shares")),
                "席位": "、".join(
                    humanize_trader(item)
                    for item in _list_or_empty(row.get("owner_traders"))
                    if str(item).strip()
                )
                or "-",
                "成本": _format_money_metric(row.get("avg_cost")),
            }
            for row in rows
        ],
        width="stretch",
        hide_index=True,
        height=_table_height(len(rows)),
    )


def _render_ai_plan_orders(
    *,
    st: _StreamlitLike,
    research_view: JsonDict,
    order_rows: JsonRows,
    style_order_rows: Callable[[JsonRows], object] | None,
) -> None:
    def _source_trader_text(row: JsonDict) -> str:
        sources = [
            str(item).strip()
            for item in _list_or_empty(row.get("source_traders"))
            if str(item).strip()
        ]
        if sources:
            return "A-" + "/".join(sources)
        return str(row.get("owner_trader_label") or row.get("owner_trader") or "-")

    def _comfortable_price_text(row: JsonDict) -> str:
        action = str(row.get("action") or "").strip()
        value = row.get("comfortable_buy_price")
        if action not in {"买入", "新建仓", "增仓"} or value in {None, ""}:
            return "-"
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            return "-"
        try:
            return f"{float(value):.2f}"
        except (ValueError, OverflowError):
            return "-"

    execution_date = str(research_view.get("execution_date") or research_view.get("as_of_date") or "-")
    try:
        parsed_execution_date = date.fromisoformat(execution_date)
        execution_date_label = f"{parsed_execution_date.year}年{parsed_execution_date.month}月{parsed_execution_date.day}日"
    except ValueError:
        execution_date_label = execution_date
    status = str(research_view.get("status") or "").strip().lower()
    if status != "ready":
        st.markdown(f"#### A轨计划状态 {execution_date_label}")
        if status == "no_ai_plan":
            st.info("本执行日没有可执行的 AI 订单。")
        return
    execution_allowed = research_view.get("execution_allowed") is True
    heading = (
        "A轨计划订单（预计执行日）"
        if execution_allowed
        else "A轨历史AI计划（仅供只读）"
    )
    st.markdown(f"#### {heading} {execution_date_label}")
    if status == "ready" and order_rows:
        display_rows: JsonRows = [
            {
                "计划动作": str(row.get("action") or "待定"),
                "股票": (
                    ((str(row.get("name") or "").strip() + " ") if str(row.get("name") or "").strip() else "")
                    + str(row.get("symbol") or "")
                ),
                "股数": _int_or_zero(row.get("quantity")),
                "计划金额": _format_money_metric(row.get("value")),
                "推荐舒适价": _comfortable_price_text(row),
                "来源TRADER": _source_trader_text(row),
            }
            for row in order_rows
        ]
        st.dataframe(
            style_order_rows(display_rows) if style_order_rows is not None else display_rows,
            width="stretch",
            hide_index=True,
            height=_table_height(len(display_rows)),
        )
    elif execution_allowed:
        st.info("A 轨计划已通过校验，计划订单为空：不买、不卖、不调仓。")
    else:
        st.info("该历史 AI 计划没有订单。")
    if status == "ready":
        _render_execution_boundary_warning(st=st, research_view=research_view)


def render_ai_trading_decision_comparison_panel(
    *,
    st: _StreamlitLike,
    research_view: JsonDict,
    account_readout: JsonDict,
    order_rows: JsonRows,
    humanize_trader: Callable[[object], str],
    style_order_rows: Callable[[JsonRows], object] | None = None,
    load_stock_name_map_for_ui: Callable[[], dict[str, str]] | None = None,
    lookup_stock_name_for_ui: Callable[[object, dict[str, str] | None], str] | None = None,
    continuity_readout: JsonDict | None = None,
) -> None:
    """用与正式业务一致的结构展示 A 轨账户、持仓和已封存计划。"""
    status = str(research_view.get("status") or "unavailable").strip().lower()
    st.markdown("---")
    st.markdown("### AI 业务线（A轨，隔离模拟）")
    st.caption("目标信号是 AI 对候选组合的判断，计划订单是按账户、席位和交易约束生成的实际计划；两者都不等同于已成交。推荐舒适价只作参考，不改变成交价设计。当前不展示未经校准的盈利置信度。")
    if status == "no_ai_plan":
        plan_date = str(research_view.get("as_of_date") or "-")
        execution_date = str(research_view.get("execution_date") or "-")
        late_reference = _dict_or_empty(research_view.get("late_reference"))
        report = str(late_reference.get("report_markdown") or "").strip()
        has_late_reference = bool(report and late_reference.get("finished_at_beijing"))
        st.markdown(
            "<p style='color:#b00020;font-weight:700'>"
            + ("本日盘前未生成有效 AI 计划。" if has_late_reference else "本日未生成有效 AI 计划。")
            + "</p>",
            unsafe_allow_html=True,
        )
        st.warning(
            f"A 轨计划日={plan_date}、执行日={execution_date} 盘前未形成可验证 AI 计划；"
            "没有可执行的 AI 订单，这不能解释为 AI 主动选择持有。"
        )
        audits = _dict_rows_or_empty(research_view.get("failure_audit"))
        if not audits:
            st.caption("失败审计：未找到身份闭合的同日请求回执，具体原因未知。")
        for audit in audits:
            reason = str(audit.get("failure_reason") or "")
            reason_label = {
                "provider_identity_mismatch": "AI 服务配置与冻结请求不一致，调用前被拒绝",
                "timeout": "AI 调用超时",
            }.get(reason, reason or "未提供可核验失败原因")
            errors = "、".join(str(item) for item in _list_or_empty(audit.get("validator_errors")))
            st.caption(
                f"失败审计：请求 {audit.get('request_id')}；"
                f"运行状态={audit.get('runner_status')}；原因={reason_label}；"
                f"校验状态={audit.get('validator_status')}"
                + (f"；校验原因={errors}" if errors else "")
            )
        if has_late_reference:
            st.info(
                f"迟到补跑已完成：北京时间 {late_reference.get('finished_at_beijing')}。"
                "AI 已返回参考结果，仅供查看和复盘；不替代盘前正式计划，"
                "不执行交易，不补记开盘成交，也不计入无偏前瞻评价。"
            )
            with st.expander("查看迟到补跑参考结果", expanded=False):
                st.markdown(report, unsafe_allow_html=False)
                st.caption(f"参考报告来源：{late_reference.get('source_path')}")
    elif status == "prepared_unsealed":
        plan_date = str(research_view.get("as_of_date") or "-")
        execution_date = str(research_view.get("execution_date") or "-")
        st.info(
            f"A 轨计划日={plan_date}、执行日={execution_date} 的请求已准备，结果待封存；"
            "selection 尚未封存，暂不展示为可执行订单；"
            "该状态不能证明 AI 未运行，需核查后台 AI 运行、校验与封存结果。"
        )
    elif research_view.get("enabled") is not True or status not in {
        "ready",
    }:
        blocker_codes = [
            str(item).strip()
            for item in _list_or_empty(research_view.get("blockers"))
            if str(item).strip()
        ]
        blockers = "；".join(_humanize_ai_research_blocker(code) for code in blocker_codes) or "未提供具体原因"
        st.warning(f"AI 业务计划当前不可用：{blockers}")
        if blocker_codes:
            st.caption("机器原因：" + "、".join(blocker_codes))
        st.caption("当前正式计划不受影响；A 轨账户若已有同日快照仍按事实展示。")
    else:
        if research_view.get("execution_allowed") is not True:
            _render_execution_boundary_warning(st=st, research_view=research_view)
        technical = _dict_or_empty(research_view.get("technical_difference"))
        account_portfolio_rows = _dict_rows_or_empty(
            technical.get("account_portfolio_rows")
        )
        buy_order_count = sum(
            1 for row in order_rows if str(row.get("action") or "") in {"买入", "新建仓", "增仓"}
        )
        sell_order_count = sum(
            1 for row in order_rows if str(row.get("action") or "") in {"卖出", "减仓", "清仓"}
        )
        zero_target_count = sum(
            1
            for row in account_portfolio_rows
            if (_float_or_none(row.get("compiled_target_position_account")) or 0.0)
            <= 1e-12
        )
        order_summary_label = (
            "获准执行的计划订单"
            if research_view.get("execution_allowed") is True
            else "只读计划记录（无执行权限）"
        )
        st.info(
            f"{order_summary_label}：卖出计划 {sell_order_count} 笔、买入计划 {buy_order_count} 笔。"
            f"统一账户目标中{zero_target_count}个标的为零仓位。"
            "新增仓位必须先证明优于现金，未满足时保留现金。"
        )
        st.caption(
            "本区只读同计划日已封存的 A 轨 AI 计划和独立账户；"
            f"计划日={research_view.get('as_of_date') or '-'}，"
            f"执行日={research_view.get('execution_date') or '-'}，"
            f"策略版本={research_view.get('policy_version') or '-'}。"
        )
        activity = _dict_or_empty(research_view.get("research_activity"))
        external_count = activity.get("external_evidence_count")
        capture_time = activity.get("capture_time")
        capture_scope = activity.get("capture_time_scope")
        exact_capture_time = activity.get("exact_tool_capture_time")
        scan_status = activity.get("event_scan_status")
        if isinstance(external_count, int) and not isinstance(external_count, bool):
            st.caption(f"本次采用外部事实：{external_count} 条；零条不代表没有尝试查询。")
        else:
            st.caption("本次外部事实数量：未知（历史记录未提供）。")
        if capture_time and capture_scope == "response_received":
            st.caption(
                f"外部事实响应捕获时间上界：{capture_time}；"
                f"逐工具抓取时间：{exact_capture_time or 'unavailable'}。"
            )
        elif external_count:
            st.caption("外部事实逐工具抓取时间：unavailable（历史回执未提供）。")
        if activity.get("event_scan_due") is True and scan_status == "not_observed":
            st.warning("事件风险扫描到期，但本次未观察到事件类工具调用；扫描未完成，不能视为已排除解禁等风险。")
        elif activity.get("event_scan_due") is True and scan_status == "attempted":
            st.caption("事件风险扫描已观察到尝试；调用本身不证明覆盖完整或已排除风险。")
        elif activity.get("event_scan_due") is True:
            st.caption("事件风险扫描到期；本次请求缺少可识别的工具活动记录，无法确认是否尝试。")
        elif activity.get("event_scan_due") is None:
            st.caption("事件风险扫描状态：未知（历史请求未提供）。")

    historical_reference = (
        status in {"ready", "no_ai_plan"}
        and account_readout.get("status") == "history_missing"
        and continuity_readout is not None
        and continuity_readout.get("status") == "ok"
        and continuity_readout.get("as_of_date") == research_view.get("as_of_date")
    )
    if historical_reference and continuity_readout is not None:
        if status == "ready":
            st.info(
                f"执行日 {research_view.get('execution_date')} 的账户估值尚未生成。"
                f"当前显示计划日 {continuity_readout.get('as_of_date')} 的连续账户快照；"
                "空仓/现金信息有效，可卖数量待本日账户更新。"
            )
        else:
            st.warning(
                f"执行日 {research_view.get('execution_date')} 的账户估值尚未就绪。"
                f"以下为连续账户参考，快照日 {continuity_readout.get('as_of_date')}；"
                "资产和市值属于该快照日，可卖数量待本日账户更新。"
            )
        account_readout = continuity_readout
    account_status = str(account_readout.get("status") or "missing").strip().lower()
    _render_ai_account_metrics(st=st, readout=account_readout)
    if account_status == "ok":
        st.caption(
            f"账户快照日：{account_readout.get('as_of_date') or '-'}｜"
            f"更新时间：{account_readout.get('updated_at') or '-'}｜"
            f"状态：{account_readout.get('status') or '-'}｜"
            f"来源：`{account_readout.get('source_path') or '-'}`"
        )

    name_map = load_stock_name_map_for_ui() if load_stock_name_map_for_ui is not None else {}
    left, right = st.columns(2)
    with left:
        _render_ai_holdings(
            st=st,
            readout=account_readout,
            name_map=name_map,
            humanize_trader=humanize_trader,
            lookup_stock_name_for_ui=lookup_stock_name_for_ui,
            historical_reference=historical_reference,
        )
    with right:
        _render_ai_plan_orders(
            st=st,
            research_view=research_view,
            order_rows=order_rows,
            style_order_rows=style_order_rows,
        )
        if status not in {
            "ready",
            "no_ai_plan",
            "prepared_unsealed",
        }:
            st.info("A 轨同计划日没有可展示的已封存计划订单。")

    if status != "ready":
        st.caption("A 轨账户与正式账户隔离；未通过校验或 AI 未参与的日期不会伪装成 AI 有效决策。")
        return

    technical = _dict_or_empty(research_view.get("technical_difference"))
    technical_rows = _dict_rows_or_empty(technical.get("rows"))
    account_portfolio_rows = _dict_rows_or_empty(
        technical.get("account_portfolio_rows")
    )

    with st.expander("查看 formal / RAW / AI 技术差异（研究详情）", expanded=False):
        st.caption(
            "这里展示 AI 的统一账户最终目标、多席提议和 formal/RAW/AI 差异；目标行不是订单，"
            "RAW 不是第三套操作建议，本表也不构成收益证据。"
        )
        if account_portfolio_rows:
            st.markdown("#### AI 统一账户最终目标与席位提议")
            st.dataframe(
                [
                    {
                        "股票": _display_stock(
                            row.get("symbol"),
                            name_map=name_map,
                            lookup_stock_name_for_ui=lookup_stock_name_for_ui,
                        ),
                        "账户最终目标": _format_position(
                            row.get("compiled_target_position_account")
                        ),
                        "来源席位": "、".join(
                            humanize_trader(item)
                            for item in _list_or_empty(row.get("source_traders"))
                            if str(item).strip()
                        )
                        or "无",
                        "席位提议与采纳": "；".join(
                            f"{humanize_trader(proposal.get('trader'))} "
                            f"{_format_position(proposal.get('target_position_seat_local'))} "
                            f"{_humanize_portfolio_proposal_status(proposal.get('adoption_status'))}"
                            for proposal in _dict_rows_or_empty(
                                row.get("seat_proposals")
                            )
                        )
                        or "无席位显式提议",
                        "AI组合是否原样采用": (
                            "是" if row.get("ai_portfolio_adopted") is True else "否"
                        ),
                        "现金比较": str(row.get("cash_comparison") or "未记录"),
                        "现金比较结论": {
                            "beats_cash": "优于现金",
                            "not_better_than_cash": "不优于现金",
                            "uncertain": "无法证明优于现金",
                            "not_applicable": "不适用",
                        }.get(
                            str(row.get("cash_comparison_status") or ""),
                            "未记录",
                        ),
                        "失效条件": str(row.get("invalidation_condition") or "-"),
                    }
                    for row in account_portfolio_rows
                ],
                width="stretch",
                hide_index=True,
            )
        elif str(technical.get("account_portfolio_status") or "") == "invalid":
            portfolio_blockers = [
                str(item).strip()
                for item in _list_or_empty(
                    technical.get("account_portfolio_blockers")
                )
                if str(item).strip()
            ]
            st.warning(
                "统一账户最终目标暂不可读："
                + ("；".join(portfolio_blockers) or "未提供具体原因")
            )
        elif str(technical.get("account_portfolio_status") or "") == "legacy_unavailable":
            st.caption("该历史版本尚未记录账户级 AI 最终目标，继续展示原有席位技术差异。")
        elif str(technical.get("account_portfolio_status") or "") == "ready":
            st.info("AI 已形成合法的全现金账户目标：当前不持有，也不新增股票仓位。")
        if str(technical.get("status") or "").strip().lower() != "ready":
            technical_blockers = [
                str(item).strip()
                for item in _list_or_empty(technical.get("blockers"))
                if str(item).strip()
            ]
            detail = "；".join(technical_blockers) or "未提供具体原因"
            st.warning(
                "AI 主计划已通过验证并正常展示；formal / RAW / AI 技术差异仅为只读诊断，"
                f"本次暂不可用：{detail}。"
            )
        if technical_rows:
            st.dataframe(
                [
                    {
                        "席位": humanize_trader(row.get("trader")),
                        "股票": _display_stock(
                            row.get("symbol"),
                            name_map=name_map,
                            lookup_stock_name_for_ui=lookup_stock_name_for_ui,
                        ),
                        "候选来源": {
                            "ai_discovery": "AI有界发现",
                            "selector_or_holding": "原选股/持仓",
                            "policy_raw": "RAW信号",
                            "eligible_other": "其他合格候选",
                        }.get(str(row.get("candidate_source") or ""), "未知"),
                        "正式目标(席位内)": _format_position(row.get("formal_target_position_seat_local")),
                        "RAW目标(席位内)": _format_position(row.get("raw_target_position_seat_local")),
                        "当前仓位(席位内)": _format_position(
                            row.get("raw_current_position_seat_local")
                        ),
                        "AI目标(席位内)": _format_position(row.get("ai_target_position_seat_local")),
                        "编译目标(席位内)": _format_position(row.get("compiled_target_position_seat_local")),
                        "研究仓位意图": _humanize_research_position_intent(
                            row.get("research_position_intent")
                        ),
                        "AI是否采纳": "是" if row.get("ai_adopted") is True else "否",
                        "未采纳原因": "、".join(
                            str(item)
                            for item in _list_or_empty(row.get("not_adopted_reasons"))
                            if str(item).strip()
                        )
                        or "-",
                    }
                    for row in technical_rows
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("当日没有可展示的技术差异。")


def render_ai_account_snapshot_panel(
    *,
    st: _StreamlitLike,
    readout: JsonDict,
    load_stock_name_map_for_ui: Callable[[], dict[str, str]] | None = None,
    lookup_stock_name_for_ui: Callable[[object, dict[str, str] | None], str] | None = None,
) -> None:
    """展示 A 轨隔离账户的连续快照；不与正式 F 轨账户合并。"""
    st.markdown("---")
    st.markdown("### A轨 AI业务账户（隔离，只读）")
    st.caption(
        "该区域只读 `ai_trading/runtime/accounts/A` 的独立业务账户快照；"
        "不接入 F 轨正式订单；A 轨独立记录计划、成交、资金和持仓。"
    )
    status = str(readout.get("status") or "missing").strip().lower()
    if status != "ok":
        st.warning(
            f"A 轨 AI业务账户当前不可用：状态={status}；"
            "请先检查 shadow runner 是否完成账户快照。"
        )
        st.caption(f"来源：`{readout.get('source_path') or '-'}`")
        return

    total_value = _float_or_none(readout.get("current_portfolio_value"))
    cash = _float_or_none(readout.get("cash"))
    holding_value = (
        max(total_value - cash, 0.0)
        if total_value is not None and cash is not None
        else None
    )
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("总资产", _format_money_metric(total_value))
    with c2:
        st.metric("现金", _format_money_metric(cash))
    with c3:
        st.metric("持仓市值", _format_money_metric(holding_value))
    with c4:
        st.metric("持仓股票数", str(_int_or_zero(readout.get("position_count"))))

    st.caption(
        f"账户快照日：{readout.get('as_of_date') or '-'}｜"
        f"更新时间：{readout.get('updated_at') or '-'}｜"
        f"状态：{readout.get('status') or '-'}｜"
        f"来源：`{readout.get('source_path') or '-'}`"
    )
    rows = _dict_rows_or_empty(readout.get("rows"))
    if rows:
        name_map = load_stock_name_map_for_ui() if load_stock_name_map_for_ui is not None else {}

        def _display_stock(value: object) -> str:
            symbol = str(value or "-")
            name = (
                lookup_stock_name_for_ui(value, name_map)
                if lookup_stock_name_for_ui is not None
                else name_map.get(symbol, "")
            )
            name_text = str(name or "").strip()
            return f"{name_text} {symbol}" if name_text else symbol

        st.dataframe(
            [
                {
                    "股票": _display_stock(row.get("symbol")),
                    "持股(股)": _int_or_zero(row.get("shares")),
                    "可卖(股)": _int_or_zero(row.get("sellable_shares")),
                    "市值": _format_money_metric(row.get("market_value")),
                    "成本": _format_money_metric(row.get("avg_cost")),
                }
                for row in rows
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("A 轨当前没有持仓。")
    st.caption(
        f"epoch={readout.get('epoch_id') or '-'}；"
        "A 轨账户与正式账户隔离，模拟成交和持仓只在 A 轨内部连续记录。"
    )


def render_market_overview_panel(
    *,
    st: _StreamlitLike,
    envs: list[tuple[str, JsonDict]],
) -> None:
    """展示当前大盘/市场环境状态（真实数据优先；无数据则空态）。"""
    st.subheader("📌 大盘状态（市场环境官）")

    st.caption(
        "说明：本区基于本地落盘指数数据（SSOT）推导市场环境标签/趋势/波动；"
        '不展示非事实性的"建议/置信度"。'
    )

    if not envs:
        st.info("当前未接入可用的大盘状态数据源（MarketEnvJudge 不可用或指数数据不可得）。")
        st.caption("如需展示板块/热点/主升板块等，需要先接入可回放的板块识别数据源（本页不会生成模拟数据）。")
        return

    features: JsonDict | None = None
    for title, env in envs:
        st.markdown(f"#### {title}")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("环境类型", str(env.get("environment", "未知")))
        with col2:
            st.metric("波动率", str(env.get("volatility", "未知")))
        with col3:
            st.metric("趋势", str(env.get("trend", "未知")))

        raw_features = env.get("features")
        features = raw_features if isinstance(raw_features, dict) else None
        if features:
            with st.expander("查看环境特征（原始）", expanded=False):
                st.json(features)

    sector_keys = [
        "hot_sectors",
        "leading_sectors",
        "ranging_sectors",
        "falling_sectors",
        "sector_states",
    ]
    sector_payload = None
    if isinstance(features, dict):
        for key in sector_keys:
            if key in features:
                sector_payload = {key: features.get(key)}
                break
    if sector_payload is not None:
        st.markdown("#### 板块/热点")
        st.json(sector_payload)
    else:
        st.caption("板块/热点信息：当前未接入（不展示）。")


def render_today_workflow_plan_status(
    *,
    st: _StreamlitLike,
    status: JsonDict,
) -> None:
    st.markdown("### 🗂️ 今日计划状态")
    st.caption("业务主读法只保留两层：基础计划(baseline)=前夜计划；最终计划(final)=今日正式计划。")

    banner_text = str(status.get("today_formal_plan_banner_text") or "").strip()
    banner_level = str(status.get("today_formal_plan_banner_level") or "").strip().lower()
    if banner_text:
        if banner_level == "error":
            st.error(banner_text)
        elif banner_level == "warning":
            st.warning(banner_text)
        else:
            st.success(banner_text)

    col1, col2 = st.columns(2)
    with col1:
        st.metric("基础计划(baseline)", "已生成" if status.get("baseline_exists") else "未生成")
        st.caption(f"生成时间：{status.get('baseline_generated_at') or '未生成'}")
    with col2:
        st.metric("最终计划(final)", "已生成" if status.get("final_exists") else "未生成")
        st.caption(f"生成时间：{status.get('final_generated_at') or '未生成'}")

    if status.get("baseline_exists"):
        st.success(str(status.get("baseline_status_text") or "今日基础计划已生成"))
    else:
        st.error(str(status.get("baseline_status_text") or "今日基础计划未生成"))

    if status.get("final_exists"):
        st.success(str(status.get("final_status_text") or "今日最终计划已生成"))
    else:
        st.error(str(status.get("final_status_text") or "今日最终计划未生成"))

    st.caption(
        "当前正式计划读取结果："
        + str(status.get("current_formal_plan_role_label") or "未知")
        + (
            f"；文件=`{status.get('current_formal_plan_file')}`"
            if str(status.get("current_formal_plan_file") or "").strip()
            else ""
        )
    )
    resolved_plan_dir_path = str(status.get("resolved_plan_dir_path") or "").strip()
    resolved_source_as_of_date = str(status.get("resolved_source_as_of_date") or "").strip()
    if resolved_plan_dir_path:
        st.caption(
            "今日计划来源："
            + (f"快照日 `{resolved_source_as_of_date}`；" if resolved_source_as_of_date else "")
            + f"目录=`{resolved_plan_dir_path}`"
        )
    else:
        st.caption(f"今日目录锚点：`{status.get('today_dir_path') or ''}`")


def render_distribution_plan_adjustment_summary(
    *,
    st: _StreamlitLike,
    readout: JsonDict,
    payload: JsonDict | None,
    compare_readout: JsonDict,
    humanize_distribution_usage_boundary: Callable[[object], str],
    lookup_stock_name_for_ui: Callable[[object, dict[str, str] | None], str],
    load_stock_name_map_for_ui: Callable[[], dict[str, str]],
    format_money_metric: Callable[[object], str],
    format_ratio_metric: Callable[[object], str],
) -> None:
    if not bool(readout.get("available")):
        return
    st.markdown("### 🔁 盘前修订差异（T轨，只读）")
    st.caption("这里显示当天的计划修订记录。实际买卖以执行订单和成交记录为准。")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("修订状态", str(readout.get("status_label") or "未知"))
    with col2:
        st.metric("调整股票数", _int_or_zero(readout.get("adjusted_count")))
    with col3:
        st.metric("新买阻断数", _int_or_zero(readout.get("blocked_count")))
    with col4:
        st.metric("目标仓位下调数", _int_or_zero(readout.get("reduced_held_count")))

    st.caption(f"生成时间：{readout.get('generated_at') or '生成时间缺失'}")
    st.caption(f"原因摘要：{readout.get('status_reason') or '无'}")
    st.caption(
        "边界："
        + humanize_distribution_usage_boundary(
            readout.get("usage_boundary") or ("research_only" if bool(readout.get("research_only", True)) else "formal")
        )
        + ("；允许正式生效=是" if bool(readout.get("formal_use_allowed")) else "；允许正式生效=否")
    )
    st.caption(
        "相关计划文件："
        f"基础计划=`{readout.get('baseline_plan_path') or ''}`；"
        f"最终计划=`{readout.get('final_plan_path') or ''}`；"
        f"修订后采用的正式计划=`{readout.get('adopted_formal_plan_path') or ''}`"
    )

    blocked_rows = _dict_rows_or_empty(readout.get("blocked_rows"))
    reduced_rows = _dict_rows_or_empty(readout.get("reduced_rows"))
    if blocked_rows:
        st.markdown("#### 被阻断的新买票")
        st.dataframe(blocked_rows, width="stretch")
    if reduced_rows:
        st.markdown("#### 目标仓位下调的持仓票")
        st.dataframe(reduced_rows, width="stretch")
    removed_order_symbols = _list_or_empty(readout.get("removed_order_symbols"))
    if removed_order_symbols:
        st.caption("被移除的买入订单：" + ", ".join(str(item) for item in removed_order_symbols))
    snapshot_path = str(readout.get("snapshot_path") or "").strip()
    if snapshot_path:
        st.caption(f"来源：`{snapshot_path}`")

    plan_rows = _dict_rows_or_empty(compare_readout.get("plan_rows"))
    diff_rows = _dict_rows_or_empty(compare_readout.get("diff_rows"))
    compare_target_label = str(compare_readout.get("compare_target_label") or "final")
    name_map = load_stock_name_map_for_ui()
    if plan_rows:
        if compare_target_label == "final":
            st.markdown("#### 同日基础/修订/正式对照")
        else:
            st.markdown("#### 同日基础/正式对照")
            st.caption("该日期未发现最终计划(final)文件，下面的差异改用历史兼容 default 样本做只读对照。")
        st.table(
            [
                {
                    "计划角色": str(row.get("display_label") or ""),
                    "生成时间": str(row.get("generated_at") or ""),
                    "信号数": _int_or_zero(row.get("signal_count")),
                    "正向信号数": _int_or_zero(row.get("positive_signal_count")),
                    "订单数": _int_or_zero(row.get("order_count")),
                    "计划金额": format_money_metric(row.get("total_order_value")),
                }
                for row in plan_rows
            ]
        )
    if diff_rows:
        st.markdown("#### 逐条差异（只读）")
        st.table(
            [
                {
                    "变化类型": str(row.get("变化类型") or ""),
                    "symbol": str(row.get("symbol") or ""),
                    "名称": lookup_stock_name_for_ui(row.get("symbol"), name_map),
                    "调整前目标仓位": format_ratio_metric(row.get("调整前目标仓位")),
                    "调整后目标仓位": format_ratio_metric(row.get("调整后目标仓位")),
                    "变化幅度": format_ratio_metric(row.get("变化幅度")),
                    "来源": str(row.get("来源") or ""),
                }
                for row in diff_rows
            ]
        )


def render_paper_lane_status_panel(
    *,
    st: _StreamlitLike,
    paper_auto_evolution_payload: JsonDict,
    humanize_common_status: Callable[[object], str],
) -> None:
    with st.expander("🧬 Paper 通道状态（只读事实）", expanded=False):
        c1 = st.columns(1)[0]
        with c1:
            st.metric("Paper 自动进化状态", humanize_common_status(paper_auto_evolution_payload.get("status")))
            if paper_auto_evolution_payload.get("window_end"):
                st.caption(f"窗口终点：`{paper_auto_evolution_payload.get('window_end')}`")

        st.caption(
            "说明：Paper 通道（paper lane）的自动演进只影响 runtime_data/paper_active/；"
            "不改写 git 跟踪配置，也不影响生产 enforce。"
        )


def render_distribution_t_track_manual_entry_panel(
    *,
    st: _StreamlitLike,
    plan_date: date,
    humanize_distribution_usage_boundary: Callable[[object], str],
    humanize_t_track_review_status: Callable[[object], str],
    humanize_yes_no: Callable[[object], str],
    load_distribution_t_track_formal_pre_review_snapshot: Callable[..., JsonDict | None],
    build_distribution_t_track_formal_pre_review_readout: Callable[..., JsonDict],
) -> None:
    with st.expander("出货风险盘前修订（T轨；页面手动补跑入口）", expanded=False):
        st.caption("09:00 自动正式修订已在生产链固定运行；这里仅用于从页面手动补跑，或查看手动入口边界。")
        adjustment_enabled = st.checkbox(
            "本次生成后补跑 T轨 盘前修订",
            key="distribution_t_track_adjustment_enabled_ui",
            value=bool(st.session_state.get("distribution_t_track_adjustment_enabled_ui", False)),
            help="09:00 自动正式修订已在生产链固定运行；这里只影响你这次从页面发起的补跑请求。",
        )
        st.selectbox(
            "本次手动补跑边界",
            options=["research_only", "formal_candidate", "formal_active"],
            index=["research_only", "formal_candidate", "formal_active"].index(
                str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only")
                if str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only")
                in {"research_only", "formal_candidate", "formal_active"}
                else "research_only"
            ),
            key="distribution_t_track_usage_boundary_ui",
            disabled=not adjustment_enabled,
            format_func=humanize_distribution_usage_boundary,
            help="如果选 formal_active，仍要满足预检(pre-review)和手动签出；否则执行端会自动降级为 formal_candidate。",
        )
        st.caption(
            "边界说明：只做研究对照=只生成研究对照，不动正式入口；"
            "手动候选入口=允许生成 formal_candidate 结果继续复核；"
            "正式入口=允许请求 formal_active，但仍要过签出与执行端检查。"
        )
        c1, c2 = st.columns(2)
        with c1:
            st.checkbox(
                "修订后刷新交易计划摘要(trading_plan_brief)",
                key="distribution_t_track_refresh_trading_plan_brief_ui",
                value=bool(st.session_state.get("distribution_t_track_refresh_trading_plan_brief_ui", False)),
                disabled=not adjustment_enabled,
            )
        with c2:
            st.checkbox(
                "修订后刷新每日信号(daily_signals)",
                key="distribution_t_track_refresh_daily_signals_ui",
                value=bool(st.session_state.get("distribution_t_track_refresh_daily_signals_ui", False)),
                disabled=not adjustment_enabled,
            )
        if adjustment_enabled:
            selected_boundary = str(st.session_state.get("distribution_t_track_usage_boundary_ui") or "research_only")
            st.caption(
                "这次页面请求会复用既有交易计划导出主链(trader_plan_export)，不会重跑全链。"
                "formal_candidate 只生成手动候选结果；formal_active 若缺预检(pre-review)或手动签出，会被执行端自动降级。"
            )
            if selected_boundary in {"formal_candidate", "formal_active"}:
                pre_review_payload = load_distribution_t_track_formal_pre_review_snapshot(as_of_date=str(plan_date))
                pre_review = build_distribution_t_track_formal_pre_review_readout(
                    plan_date=str(plan_date),
                    payload=pre_review_payload,
                )
                st.caption("T轨手动入口预检卡（只读）：09:00 自动正式修订已在生产链固定运行；这里仅判断页面手动补跑边界。")
                if bool(pre_review.get("available")):
                    pc1, pc2, pc3, pc4 = st.columns(4)
                    with pc1:
                        st.metric("复核状态", humanize_t_track_review_status(pre_review.get("review_status")))
                    with pc2:
                        st.metric(
                            "推荐边界",
                            humanize_distribution_usage_boundary(pre_review.get("recommended_usage_boundary") or "未知"),
                        )
                    with pc3:
                        st.metric(
                            "正式候选可用",
                            humanize_yes_no(pre_review.get("formal_candidate_ready")),
                        )
                    with pc4:
                        st.metric(
                            "自动入口护栏满足",
                            humanize_yes_no(pre_review.get("formal_active_ready")),
                        )
                    st.caption(str(pre_review.get("human_read_focus") or ""))
                    st.caption(f"摘要：{pre_review.get('summary_line') or '无'}")
                    st.caption(str(pre_review.get("human_read_boundary") or ""))
                    st.caption(
                        "执行预演："
                        f"candidate=`{pre_review.get('candidate_preview_status') or '-'}`"
                        f"/`{pre_review.get('candidate_preview_adjustment_status') or '-'}`；"
                        f"active=`{pre_review.get('active_preview_status') or '-'}`"
                        f"/`{pre_review.get('active_preview_adjustment_status') or '-'}`"
                    )
                    st.caption(
                        f"手动入口需要签出：{humanize_yes_no(pre_review.get('manual_signoff_required'))}；"
                        f"阻断原因：{pre_review.get('blocking_reasons_text') or '无'}"
                    )
                    st.caption(
                        f"生成时间：{pre_review.get('generated_at') or '生成时间缺失'}；"
                        f"来源文件：`{pre_review.get('snapshot_path') or ''}`"
                    )
                else:
                    st.info(str(pre_review.get("status_reason") or "当前未读到 T轨 手动入口预检(pre-review)。"))
            if selected_boundary == "formal_active":
                st.checkbox(
                    "确认本次手动补跑已完成 formal_active 签出",
                    key="distribution_t_track_formal_active_manual_signoff_approved_ui",
                    value=bool(
                        st.session_state.get(
                            "distribution_t_track_formal_active_manual_signoff_approved_ui",
                            False,
                        )
                    ),
                    help="这里只提交本次页面手动补跑的签出字段；09:00 自动入口不需要你手工签字，执行端仍会继续检查预检(pre-review)。",
                )
                st.warning("当前选择正式入口（formal_active）：执行端仍会检查预检(pre-review)和手动签出；缺失时会自动降级为 formal_candidate。")


def render_trade_gate_pre_execution_summary(
    *,
    st: _StreamlitLike,
    snapshot: JsonDict | None,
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
    decision: JsonDict = decision_raw if isinstance(decision_raw, dict) else {}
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
    evidence: JsonDict = evidence_raw if isinstance(evidence_raw, dict) else {}
    rec_raw = evidence.get("recommendation")
    rec: JsonDict = rec_raw if isinstance(rec_raw, dict) else {}
    if rec:
        st.markdown("**建议摘要（只作证据展示，不直接绑定执行）**")
        st.json(rec)

    with st.expander("原始快照（只读 JSON）", expanded=False):
        st.json(snapshot)


def render_latest_stock_selection_summary(
    *,
    st: _StreamlitLike,
    expected_trader_types: tuple[str, ...],
    snapshot: JsonDict | None,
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
    by_trader: JsonDict = by_trader_raw if isinstance(by_trader_raw, dict) else {}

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

    rows: JsonRows = []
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

    if all(_int_or_zero(r.get("selected_count")) == 0 for r in rows):
        st.warning("本次快照中所有 Trader 的选股结果均为空（可能是数据缺失/过滤过严/尚未跑通该日期数据链路）。")

    with st.expander("查看摘要表与入选样例（只读）", expanded=False):
        st.table(rows)
        name_map = load_stock_name_map_for_ui()
        top20_rows: JsonRows = []
        for tt in expected_trader_types:
            item = by_trader.get(tt)
            if not isinstance(item, dict):
                continue
            sel = item.get("selected_symbols")
            if not isinstance(sel, list) or not sel:
                continue
            scores_raw = item.get("scores")
            scores: list[object] = scores_raw if isinstance(scores_raw, list) else []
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
                width="stretch",
                hide_index=True,
            )
            if not name_map:
                st.caption("提示：未读取到 stock_basic 名称映射，本表仅展示代码。")


def render_trader_top3_candidates_summary(
    *,
    st: _StreamlitLike,
    expected_trader_types: tuple[str, ...],
    snapshot: JsonDict | None,
    load_stock_name_map_for_ui: Callable[[], dict[str, str]],
) -> None:
    if not isinstance(snapshot, dict):
        return
    by_trader = snapshot.get("stock_selection_by_trader")
    if not isinstance(by_trader, dict) or not by_trader:
        return

    st.markdown("### 🎯 4个Trader当日前3候选（只读）")
    st.caption("这是各 Trader 自己最看好的原始候选及分数，仅供盘前理解，不等于最终执行单。")

    name_map = load_stock_name_map_for_ui()
    cols = st.columns(4)
    for idx, trader_type in enumerate(expected_trader_types[:4]):
        item_raw = by_trader.get(trader_type)
        item: JsonDict = item_raw if isinstance(item_raw, dict) else {}
        selected_raw = item.get("selected_symbols")
        selected: list[object] = selected_raw if isinstance(selected_raw, list) else []
        scores_raw = item.get("scores")
        scores: list[object] = scores_raw if isinstance(scores_raw, list) else []
        top_rows: JsonRows = []
        for rank, symbol in enumerate([str(x) for x in selected[:3] if str(x).strip()], start=1):
            score_value = scores[rank - 1] if rank - 1 < len(scores) else None
            top_rows.append(
                {
                    "名次": rank,
                    "代码": symbol,
                    "名称": name_map.get(symbol, ""),
                    "分数": f"{float(score_value):.6f}" if isinstance(score_value, (int, float)) else "",
                }
            )
        with cols[idx]:
            st.markdown(f"**{trader_type}**")
            if top_rows:
                st.dataframe(pd.DataFrame(top_rows), width="stretch", hide_index=True)
            else:
                st.caption("当天无候选")


def render_workflow_history_section(
    *,
    st: _StreamlitLike,
    today: date,
    workflow_plan_root: Path,
    build_today_workflow_plan_status: Callable[..., JsonDict],
    load_workflow_plans_index: Callable[[], JsonRows],
    load_workflow_plan: Callable[[JsonDict], JsonDict | None],
    build_view_plan_from_raw_plan: Callable[..., JsonDict],
    render_plan: Callable[[JsonDict], None],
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

    available_dates = sorted({str(p.get("date")) for p in plans if str(p.get("date") or "").strip()})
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
        str(p.get("file_name") or ""): str(
            p.get("display_label_with_counts")
            or p.get("display_label")
            or p.get("file_name")
            or ""
        )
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

    selected_path = Path(str(selected.get("path") or ""))
    file_mtime = "-"
    file_size = "-"
    try:
        stat = selected_path.stat()
        file_mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        file_size = f"{stat.st_size / 1024:.1f} KB"
    except (OSError, TypeError, ValueError):
        pass

    st.markdown("#### 基础信息")
    info_cols = st.columns(4)
    with info_cols[0]:
        st.metric("计划日期", str(selected_date))
    with info_cols[1]:
        st.metric("计划文件", str(selected.get("display_label") or selected.get("file_name") or "-"))
    with info_cols[2]:
        st.metric("文件大小", file_size)
    with info_cols[3]:
        st.metric("文件更新时间", file_mtime)
    st.caption(f"路径：`{selected.get('path') or ''}`")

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
