"""
文件路径: zui/pages/stock_selection_moe_weekly_compare_page.py
文件名: stock_selection_moe_weekly_compare_page.py
主要功能/职责:
- “MoE shadow 周对照”详情页：展示 SL vs MoE 的自然周对照结果（信号层10交易日 + 组合层周调仓B）。
- 仅展示可追溯的真实落盘事实（runtime_data/*.json）；需要时提供“一键生成/刷新报告”的入口。
"""

from __future__ import annotations

import json
from datetime import date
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

        st.markdown("### 监督学习 baseline（可选）")
        st.caption("用途：为选股提供一个可落地的监督学习 baseline；不引入 NEWS/POLICY。")
        _render_supervised_status()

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
    st.subheader("结论/提示（人类可读）")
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

    st.subheader("概要指标（浓缩）")
    summary0 = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    trader0 = summary0.get("trader") if isinstance(summary0.get("trader"), dict) else {}
    compact_rows: list[dict[str, Any]] = []
    for tt, s in trader0.items():
        if not isinstance(s, dict):
            continue
        sl_sig = s.get("signal_sl") if isinstance(s.get("signal_sl"), dict) else {}
        moe_sig = s.get("signal_moe") if isinstance(s.get("signal_moe"), dict) else {}
        sl_avg = sl_sig.get("avg_forward_return_mean")
        moe_avg = moe_sig.get("avg_forward_return_mean")
        compact_rows.append(
            {
                "trader_type": tt,
                "signal_weeks(sl/moe)": f"{sl_sig.get('weeks')}/{moe_sig.get('weeks')}",
                "signal_avg(sl)": sl_avg,
                "signal_avg(moe)": moe_avg,
                "signal_avg_delta(moe-sl)": (
                    None if sl_avg is None or moe_avg is None else float(moe_avg) - float(sl_avg)
                ),
            }
        )
    if compact_rows:
        st.dataframe(pd.DataFrame(compact_rows), use_container_width=True)
    else:
        st.info("暂无可展示概要（可能尚未生成对照报告或历史事实不足）。")

    st.subheader("概要指标（原始）")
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


def _load_latest_moe_training_entry() -> dict[str, Any] | None:
    path = Path("runtime_data") / "moe_training_history.json"
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not raw:
            return None
        items = [x for x in raw if isinstance(x, dict)]
        return items[-1] if items else None
    except Exception:
        return None


def _list_supervised_models() -> dict[str, str]:
    """返回每个 trader_type 最新模型路径（若存在）。"""
    try:
        from config.path_manager import get_path_manager

        base = Path(get_path_manager().get_model_dir()) / "stock_selection_supervised"
    except Exception:
        base = Path("models") / "stock_selection_supervised"

    if not base.exists() or not base.is_dir():
        return {}

    latest_by_key: dict[str, Path] = {}
    for p in base.glob("*.pkl"):
        name = p.name
        key = name.split("__", 1)[0].lower() if "__" in name else "unknown"
        old = latest_by_key.get(key)
        if old is None or p.stat().st_mtime > old.stat().st_mtime:
            latest_by_key[key] = p

    return {k: str(v.as_posix()) for k, v in sorted(latest_by_key.items())}


def _render_supervised_status() -> None:
    models = _list_supervised_models()
    last = _load_latest_moe_training_entry()

    c1, c2 = st.columns([2, 3])
    with c1:
        st.metric("监督学习模型（本地）", str(len(models)) if models else "0")
        if models:
            st.caption("最新模型（按 trader_type 归类）")
            st.write(models)
        else:
            st.caption("未发现模型文件：models/stock_selection_supervised/*.pkl")

    with c2:
        if last is None:
            st.caption("尚无训练历史：runtime_data/moe_training_history.json")
        else:
            st.caption(f"最近一次训练：{last.get('timestamp')} | job_id={last.get('job_id')}")
            sup = last.get("supervised") if isinstance(last.get("supervised"), dict) else {}
            st.write(
                {
                    "success": bool(sup.get("success")),
                    "total_samples": sup.get("total_samples"),
                    "manifest_path": sup.get("manifest_path"),
                }
            )

        st.divider()
        st.markdown("#### 训练任务状态（后台，不阻塞页面）")
        _render_moe_training_task_status()

        if st.button(
            "提交一次训练任务（后台执行）",
            help="提交 DataUpdateScheduler 的 MOE_TRAINING 任务；页面切换/刷新不会中断后台执行。",
            use_container_width=True,
        ):
            try:
                task_id = _enqueue_moe_training_task(window_days=90)
            except Exception as exc:  # noqa: BLE001
                st.error(f"提交失败：{exc!s}")
            else:
                st.success(f"已提交后台训练任务：{task_id}")
                st.info("提示：训练进行中时可点击“刷新状态”，或前往“系统概览→系统状态→任务历史”查看。")


def render_stock_selection_moe_weekly_compare_page() -> None:
    page = StockSelectionMoEWeeklyComparePage()
    page.render_content()


__all__ = ["StockSelectionMoEWeeklyComparePage", "render_stock_selection_moe_weekly_compare_page"]


def _enqueue_moe_training_task(*, window_days: int = 90) -> str:
    """提交后台 MOE_TRAINING 任务，避免在 Streamlit 回调内同步训练卡死页面。"""
    from zservices.jobs.data_update_scheduler import ensure_data_update_scheduler_started
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority

    scheduler = ensure_data_update_scheduler_started(wait_seconds=2.0)
    return scheduler.create_task(
        DataUpdateTaskType.MOE_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "window_days": int(window_days),
            "as_of_date": date.today().isoformat(),
            "trigger_source": "web_ui",
        },
    )


def _render_moe_training_task_status() -> None:
    """展示 MOE_TRAINING 的排队/运行/完成态（可读、低复杂度）。"""
    col1, col2 = st.columns([1, 3])
    with col1:
        if st.button("刷新状态", use_container_width=True):
            st.rerun()

    # 1) 进程内即时状态（排队/运行/已完成，重启会丢失）
    tasks: list[dict[str, Any]] = []
    try:
        from zservices.jobs.data_update_scheduler import ensure_data_update_scheduler_started
        from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

        scheduler = ensure_data_update_scheduler_started(wait_seconds=0.5)
        tasks = scheduler.list_tasks(task_type=DataUpdateTaskType.MOE_TRAINING, limit=10)
    except Exception:
        tasks = []

    with col2:
        if tasks:
            df = pd.DataFrame(tasks)
            keep_cols = [
                "task_id",
                "status",
                "created_at",
                "started_at",
                "completed_at",
                "error_message",
            ]
            cols = [c for c in keep_cols if c in df.columns]
            st.dataframe(df[cols], use_container_width=True)
        else:
            st.caption("当前无 MOE_TRAINING 排队/运行任务（或调度器尚未就绪）。")

    # 2) 落盘历史（稳定，可跨重启）
    try:
        from zui.services.system_tools_data_service import get_data_update_history_entries

        hist = get_data_update_history_entries(limit=200)
        moe_hist = [x for x in hist if isinstance(x, dict) and x.get("task_type") == "moe_training"]
        if moe_hist:
            last = moe_hist[0]
            st.caption("最近一次 MOE_TRAINING（落盘历史）")
            st.write(
                {
                    "status": last.get("status"),
                    "created_at": last.get("created_at"),
                    "started_at": last.get("started_at"),
                    "completed_at": last.get("completed_at"),
                    "error_message": last.get("error_message"),
                    "file": last.get("_file"),
                }
            )
    except Exception:
        # 观测增强兜底：不影响页面主功能
        pass
