"""
文件路径: zui/pages/stock_selection_moe_weekly_compare_page.py
文件名: stock_selection_moe_weekly_compare_page.py
主要功能/职责:
- “MoE shadow 周对照”详情页：展示 SL vs MoE 的自然周对照结果（信号层10交易日 + 组合层周调仓B）。
- 仅展示可追溯的真实落盘事实（runtime_data/*.json）；需要时提供“一键生成/刷新报告”的入口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage

logger = get_logger(__name__)


class StockSelectionMoEWeeklyComparePage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="stock_selection_moe_weekly_compare", title="📈 选股 MoE shadow 周对照")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption("说明：本页只读展示与生成对照报告；不会自动切换生产选股配置。")

        col1, col2 = st.columns([2, 3])
        with col1:
            months = st.number_input("窗口(月)", min_value=1, max_value=36, value=12, step=1)
            horizon = st.number_input("信号层持有期(交易日)", min_value=1, max_value=60, value=10, step=1)
            st.caption("组合层：周调仓(B)，RealDailyBacktestEngine(T+1 open) 分周复利。")
        with col2:
            trader_types = st.multiselect(
                "交易员类型",
                options=["stable", "trend", "opportunistic", "explorer"],
                default=["stable", "trend", "opportunistic"],
            )
            deep_only_stable = st.checkbox("深度回测仅评估 stable（推荐：节省时间）", value=True)
            recompute = st.checkbox(
                "离线重算选股（可能耗时/可能触发数据下载；默认优先复用 runtime_data 历史事实）",
                value=False,
            )

        if st.button("生成/刷新周对照报告", type="primary"):
            with st.spinner("生成中（可能较慢，取决于本地数据完整性）..."):
                try:
                    from zservices.trading.stock_selection_moe_weekly_compare_service import (
                        ComparePolicy,
                        generate_stock_selection_moe_weekly_compare_report,
                    )

                    pol = ComparePolicy(
                        months=int(months),
                        signal_horizon_trading_days=int(horizon),
                        deep_backtest_trader_types=("stable",) if bool(deep_only_stable) else tuple(trader_types),
                    )
                    generate_stock_selection_moe_weekly_compare_report(
                        policy=pol,
                        trader_types=list(trader_types),
                        write=True,
                        recompute=bool(recompute),
                        trace_id="web_ui",
                    )
                    st.success("报告已生成/更新。")
                except Exception as exc:  # noqa: BLE001
                    logger.error("生成周对照报告失败: %s", exc, exc_info=True)
                    st.error(f"生成失败：{exc!s}")

        st.divider()

        report = _load_report()
        if report is None:
            st.info("暂无报告：请点击“生成/刷新周对照报告”。")
            return

        _render_report(report)


def _load_report() -> dict[str, Any] | None:
    path = Path("runtime_data") / "stock_selection_moe_weekly_compare_last.json"
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _render_report(report: dict[str, Any]) -> None:
    st.subheader("结论/提示")
    rec = report.get("recommendation") if isinstance(report.get("recommendation"), dict) else {}
    decision = str(rec.get("decision") or "keep_shadow")
    reason = str(rec.get("reason") or "")
    if decision == "propose_promote":
        st.warning(f"建议：申请纳入生产（需人工确认）。原因：{reason}")
    elif decision == "propose_deprecate":
        st.error(f"建议：考虑废弃/降级（需人工确认）。原因：{reason}")
    else:
        st.info(f"建议：继续 shadow 观测。原因：{reason or 'insufficient_evidence'}")

    st.caption(f"生成时间：{report.get('generated_at')} | 窗口：{(report.get('window') or {}).get('start_date')} ~ {(report.get('window') or {}).get('end_date')}")

    st.subheader("概要指标")
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    trader = summary.get("trader") if isinstance(summary.get("trader"), dict) else {}
    rows: list[dict[str, Any]] = []
    for tt, s in trader.items():
        if not isinstance(s, dict):
            continue
        rows.append(
            {
                "trader_type": tt,
                "signal_sl_weeks": (s.get("signal_sl") or {}).get("weeks"),
                "signal_sl_avg": (s.get("signal_sl") or {}).get("avg_forward_return_mean"),
                "signal_moe_weeks": (s.get("signal_moe") or {}).get("weeks"),
                "signal_moe_avg": (s.get("signal_moe") or {}).get("avg_forward_return_mean"),
                "deep_sl_weeks": (s.get("deep_sl") or {}).get("weeks"),
                "deep_sl_total": (s.get("deep_sl") or {}).get("total_return_compound"),
                "deep_moe_weeks": (s.get("deep_moe") or {}).get("weeks"),
                "deep_moe_total": (s.get("deep_moe") or {}).get("total_return_compound"),
            }
        )
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True)
    else:
        st.info("暂无可展示概要。")

    tab_sig, tab_bt = st.tabs(["📌 信号层（10交易日）", "🧪 组合层（周调仓B深验）"])

    with tab_sig:
        payload = report.get("signal_weekly") if isinstance(report.get("signal_weekly"), dict) else {}
        for tt, v in payload.items():
            st.markdown(f"#### {tt}")
            sl = v.get("sl") if isinstance(v, dict) else None
            moe = v.get("moe") if isinstance(v, dict) else None
            c1, c2 = st.columns(2)
            with c1:
                st.caption("SL")
                if isinstance(sl, list) and sl:
                    st.dataframe(pd.DataFrame(sl).tail(20), use_container_width=True)
                else:
                    st.info("无数据。")
            with c2:
                st.caption("MoE shadow")
                if isinstance(moe, list) and moe:
                    st.dataframe(pd.DataFrame(moe).tail(20), use_container_width=True)
                else:
                    st.info("无数据。")

    with tab_bt:
        payload = report.get("deep_backtest_weekly") if isinstance(report.get("deep_backtest_weekly"), dict) else {}
        if not payload:
            st.info("深度回测未启用或无数据。")
        for tt, v in payload.items():
            st.markdown(f"#### {tt}")
            sl = v.get("sl") if isinstance(v, dict) else None
            moe = v.get("moe") if isinstance(v, dict) else None
            c1, c2 = st.columns(2)
            with c1:
                st.caption("SL（分周回测记录）")
                if isinstance(sl, list) and sl:
                    st.dataframe(pd.DataFrame(sl).tail(30), use_container_width=True)
                else:
                    st.info("无数据。")
            with c2:
                st.caption("MoE shadow（分周回测记录）")
                if isinstance(moe, list) and moe:
                    st.dataframe(pd.DataFrame(moe).tail(30), use_container_width=True)
                else:
                    st.info("无数据。")

    st.subheader("事实文件")
    st.caption("SSOT：runtime_data/stock_selection_moe_weekly_compare_last.json（+ history/）")


def render_stock_selection_moe_weekly_compare_page() -> None:
    page = StockSelectionMoEWeeklyComparePage()
    page.render_content()


__all__ = ["StockSelectionMoEWeeklyComparePage", "render_stock_selection_moe_weekly_compare_page"]
