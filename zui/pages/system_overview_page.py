"""\
文件路径：zui/pages/system_overview_page.py
文件名：system_overview_page.py
主要功能/职责：系统概览页（只展示可追溯的真实运行时信息与落盘事实；缺失则空态；禁止演示/模拟/硬编码指标）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage
from zui.services.manual_review_data_service import (
    TRADE_GATE_OFFLINE_COMPARE_LAST,
    is_acknowledged,
)
from zui.services.system_tools_data_service import (
    get_active_connections_count,
    get_background_services_status,
    get_data_update_history_entries,
    get_data_update_schedule_config,
    get_git_info,
    get_runtime_info,
    get_system_resource_snapshot,
)

logger = get_logger(__name__)


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_latest_stock_selection_snapshot() -> dict[str, Any] | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    root = Path("runtime_data") / "stock_selection_history"
    if not root.exists():
        return None
    files = sorted([p for p in root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return None
    latest = files[-1]
    obj = _try_read_json_dict(latest)
    if obj is not None:
        obj["_snapshot_path"] = str(latest.as_posix())
    return obj


def _load_latest_moe_training_history_entry() -> dict[str, Any] | None:
    """读取最近一次 MoE/监督学习训练的落盘事实（只读）。"""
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


def _load_latest_trader_rl_training_entries() -> dict[str, dict[str, Any]]:
    """Load latest Trader RL training facts grouped by trader_type (facts-only)."""
    path = Path("runtime_data") / "training_history.json"
    try:
        if not path.exists():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not raw:
            return {}
        items = [x for x in raw if isinstance(x, dict) and x.get("trainer") == "trader_rl_runtime"]
        latest: dict[str, dict[str, Any]] = {}
        for item in items:
            tt = str(item.get("trader_type") or "").strip().lower()
            if not tt:
                continue
            prev = latest.get(tt)
            if prev is None:
                latest[tt] = item
                continue
            if str(item.get("timestamp") or "") >= str(prev.get("timestamp") or ""):
                latest[tt] = item
        return latest
    except Exception:
        return {}


def _load_stock_selector_base_config() -> dict[str, Any]:
    """读取 StockSelector 基础配置（SSOT：config/config.json）。"""
    path = Path("config") / "config.json"
    try:
        if not path.exists():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        blk = raw.get("stock_selector")
        return dict(blk) if isinstance(blk, dict) else {}
    except Exception:
        return {}


def _load_stock_selector_registry(*, env_tag: str = "global") -> dict[str, Any]:
    """读取 StockSelector 配置版本注册表（runtime SSOT）。"""
    safe = str(env_tag or "global").replace("/", "_")
    path = Path("runtime_data") / f"stock_selector_registry__{safe}.json"
    try:
        obj = _try_read_json_dict(path)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _resolve_effective_stock_selector_config(*, env_tag: str = "global") -> dict[str, Any]:
    """base_config + current.config（overlay）合成 effective_config（只读展示）。"""
    base = _load_stock_selector_base_config()
    reg = _load_stock_selector_registry(env_tag=env_tag)
    current = reg.get("current") if isinstance(reg.get("current"), dict) else {}
    overlay = current.get("config") if isinstance(current.get("config"), dict) else {}

    eff = dict(base)
    eff.update(overlay)
    eff["_env_tag"] = str(env_tag)
    eff["_version_id"] = str(current.get("version_id") or "baseline")
    return eff


if TYPE_CHECKING:
    from zservices.governance.service_factory import get_service_factory
    from zservices.governance.service_orchestrator import ServiceOrchestrator
else:
    try:
        from zservices.governance.service_factory import get_service_factory
        from zservices.governance.service_orchestrator import ServiceOrchestrator
    except Exception:  # noqa: BLE001
        get_service_factory = None  # type: ignore[assignment]

        class ServiceOrchestrator:  # type: ignore[no-redef]
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def get_orchestration_status(self) -> dict[str, object]:
                return {}


class SystemOverviewPage(ZBasePage):
    """系统概览页面（真实信息优先）。"""

    def __init__(self) -> None:
        super().__init__(page_name="system_overview", title="🖥️ 系统概览")

        self.service_orchestrator: ServiceOrchestrator | None = None
        try:
            if get_service_factory is not None:
                self.service_orchestrator = ServiceOrchestrator(
                    service_factory=get_service_factory(),
                )
        except Exception as e:
            logger.error(f"初始化 ServiceOrchestrator 失败: {e}")
            self.service_orchestrator = None

    # UnifiedBaseManager 抽象方法实现
    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.markdown("---")

        tabs = st.tabs(["📊 系统状态", "📈 资源监控", "⏰ 定时任务", "🔧 服务管理", "⚙️ 系统配置"])

        with tabs[0]:
            self._render_system_status()

        with tabs[1]:
            self._render_resource_monitoring()

        with tabs[2]:
            self._render_scheduled_tasks()

        with tabs[3]:
            self._render_service_management()

        with tabs[4]:
            self._render_system_config()

    def _render_system_status(self) -> None:
        st.subheader("📊 系统状态")

        runtime = get_runtime_info()
        conn_count = get_active_connections_count()

        uptime_text = "N/A"
        try:
            started = runtime.get("process_create_time_utc")
            if isinstance(started, str) and started:
                dt = datetime.fromisoformat(started)
                now = datetime.now(tz=timezone.utc)
                delta = now - dt
                seconds = int(delta.total_seconds())
                uptime_text = _format_uptime(seconds)
        except Exception:
            pass

        module_status_text = "未接入"
        module_status_help = "健康模块数量/总模块数量"
        all_status: object | None = None
        if self.service_orchestrator is not None:
            try:
                all_status = self.service_orchestrator.get_orchestration_status()
            except Exception as e:
                logger.error(f"获取编排状态失败: {e}")
                all_status = None

        service_states = _coerce_service_states_from_orchestration_status(all_status)
        healthy_modules = 0
        total_modules = 0
        orch_enabled = bool(service_states)
        bad_modules_preview: list[str] = []
        if orch_enabled:
            total_modules = int(len(service_states))
            healthy_modules = int(sum(1 for s in service_states.values() if str(s).lower() == "running"))
            module_status_text = f"{healthy_modules}/{total_modules}"
            module_status_help = "ServiceOrchestrator 内服务状态：运行中/总数"
            bad_modules_preview = [
                str(name)
                for name, state in service_states.items()
                if str(state).lower() != "running"
            ][:10]
        elif isinstance(all_status, dict) and all_status:
            # Orchestrator status exists but service_states is empty -> treat as not enabled, not as an error.
            module_status_text = "未启用"
            module_status_help = "ServiceOrchestrator 未启用或暂无服务状态；不影响 scheduler 容器的 daily_workflow"

        services = get_background_services_status()
        running = sum(1 for s in services if str(s.get("status", "")).lower() == "running")
        error = sum(1 for s in services if str(s.get("status", "")).lower() == "error")
        stopped = sum(1 for s in services if str(s.get("status", "")).lower() == "stopped")

        overall = "未知"
        if services:
            overall = "异常" if error > 0 else "运行中"
        if orch_enabled and total_modules > 0:
            # Only let orchestrator influence overall when it is actually enabled (has service_states).
            overall = "健康" if (error == 0 and healthy_modules == total_modules) else "部分异常"
        if not services and not orch_enabled:
            overall = "未接入"

        metrics = [
            {"label": "系统状态", "value": overall, "help": "基于模块健康与后台服务状态的汇总"},
            {"label": "运行时间", "value": uptime_text, "help": "进程启动到当前的时长（UTC）"},
            {"label": "模块状态", "value": module_status_text, "help": module_status_help},
            {"label": "活跃连接", "value": str(conn_count) if conn_count is not None else "N/A", "help": "当前 inet 连接数（采集失败则 N/A）"},
        ]
        _render_metrics_grid(metrics, num_columns=4)
        if bad_modules_preview:
            st.warning("编排器内存在未运行服务（预览）：" + "、".join(bad_modules_preview))
        if orch_enabled and service_states:
            with st.expander("查看模块状态详情（ServiceOrchestrator）", expanded=False):
                rows = [{"module": str(k), "state": str(v)} for k, v in sorted(service_states.items())]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("🎯 选股链路摘要（运行态事实）")
        st.caption("说明：仅展示 runtime_data 落盘事实；缺失则空态，不猜测。")

        meta_universe = _try_read_json_dict(Path("runtime_data") / "stock_pool_last.json") or {}
        compare_last = (
            _try_read_json_dict(Path("runtime_data") / "stock_selection_moe_weekly_compare_last.json") or {}
        )
        selection_last = _load_latest_stock_selection_snapshot() or {}
        moe_training_last = _load_latest_moe_training_history_entry() or {}
        supervised_last = (
            moe_training_last.get("supervised") if isinstance(moe_training_last.get("supervised"), dict) else {}
        )
        sl_total_samples = supervised_last.get("total_samples") if isinstance(supervised_last, dict) else None
        sl_success = supervised_last.get("success") if isinstance(supervised_last, dict) else None

        moe_task_last: dict[str, Any] | None = None
        try:
            history = get_data_update_history_entries(limit=200)
            for item in history:
                if isinstance(item, dict) and item.get("task_type") == "moe_training":
                    moe_task_last = item
                    break
        except Exception:
            moe_task_last = None

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("Universe 最近规模", str(int(meta_universe.get("stock_count") or 0)) if meta_universe else "N/A")
            if meta_universe.get("generated_at"):
                st.caption(f"generated_at: `{meta_universe.get('generated_at')}`")
        with c2:
            snap = str(meta_universe.get("local_stock_daily_snapshot_yyyymmdd") or "N/A") if meta_universe else "N/A"
            st.metric("Universe 快照日", snap)
        with c3:
            rec = compare_last.get("recommendation") if isinstance(compare_last.get("recommendation"), dict) else {}
            st.metric("MoE 周对照决策", str(rec.get("decision") or "N/A"))
            if compare_last.get("generated_at"):
                st.caption(f"generated_at: `{compare_last.get('generated_at')}`")
        with c4:
            stock_by_trader = selection_last.get("stock_selection_by_trader")
            tt_count = len(stock_by_trader) if isinstance(stock_by_trader, dict) else 0
            st.metric("最近选股快照(trader数)", str(tt_count) if tt_count else "N/A")
            if selection_last.get("_snapshot_path"):
                st.caption(f"path: `{selection_last.get('_snapshot_path')}`")

        # 训练状态摘要（只读事实）：任务状态 + 训练产物
        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.metric("MoE训练(任务状态)", str((moe_task_last or {}).get("status") or "N/A"))
            if moe_task_last and moe_task_last.get("started_at"):
                st.caption(f"started_at: `{moe_task_last.get('started_at')}`")
        with t2:
            st.metric("MoE训练(完成时间)", str((moe_task_last or {}).get("completed_at") or "N/A"))
            if moe_task_last and moe_task_last.get("error_message"):
                st.caption(f"error: `{moe_task_last.get('error_message')}`")
        with t3:
            st.metric("监督学习样本数", str(sl_total_samples) if sl_total_samples is not None else "N/A")
            if moe_training_last.get("job_id"):
                st.caption(f"job_id: `{moe_training_last.get('job_id')}`")
        with t4:
            st.metric("监督学习结果", "success" if sl_success is True else ("failed" if sl_success is False else "N/A"))
            if moe_training_last.get("timestamp"):
                st.caption(f"trained_at: `{moe_training_last.get('timestamp')}`")

        rl_latest = _load_latest_trader_rl_training_entries()
        st.caption(
            "Trader RL 训练：只读展示最近一次 per-trader 的训练事实（runtime_data/training_history.json），不在 UI 内发明训练/晋升规则。"
        )
        r1, r2, r3, r4 = st.columns(4)
        for col, tt in zip(
            (r1, r2, r3, r4),
            ("stable", "trend", "opportunistic", "explorer"),
            strict=False,
        ):
            with col:
                item = rl_latest.get(tt) or {}
                st.metric(f"{tt} RL", str(item.get("status") or "N/A"))
                if item.get("timestamp"):
                    st.caption(f"at: `{item.get('timestamp')}`")
                if item.get("run_id"):
                    st.caption(f"run_id: `{item.get('run_id')}`")

        if isinstance(selection_last.get("stock_selection_by_trader"), dict):
            rows: list[dict[str, Any]] = []
            for tt, item in selection_last["stock_selection_by_trader"].items():
                if not isinstance(item, dict):
                    continue
                sel = item.get("selected_symbols")
                rows.append(
                    {
                        "trader_type": str(tt),
                        "selected_count": len(sel) if isinstance(sel, list) else 0,
                        "used_moe": bool(item.get("used_moe", False)),
                    }
                )
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

        st.subheader("🧩 StockSelector 配置（只读事实）")
        st.caption("说明：base=config/config.json；overlay=runtime_data/stock_selector_registry__*.json；本页仅展示，不触发写入。")
        eff_cfg = _resolve_effective_stock_selector_config(env_tag="global")
        c_cfg1, c_cfg2, c_cfg3 = st.columns(3)
        with c_cfg1:
            st.metric("env_tag", str(eff_cfg.get("_env_tag") or "global"))
        with c_cfg2:
            st.metric("version_id", str(eff_cfg.get("_version_id") or "baseline"))
        with c_cfg3:
            st.metric(
                "MoE 选股排序策略",
                str(eff_cfg.get("moe_selection_score_strategy") or "weighted_average"),
            )
        with st.expander("查看 effective_config（JSON）", expanded=False):
            show = dict(eff_cfg)
            # UI-only keys
            show.pop("_env_tag", None)
            show.pop("_version_id", None)
            st.json(show)

        st.divider()
        st.subheader("📈 交易计划离线评估摘要（只读事实）")

        tp_eval = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json") or {}
        if not tp_eval:
            st.info("暂无离线评估报告：runtime_data/trading_plan_offline_eval_last.json")
        else:
            gen = str(tp_eval.get("generated_at") or "N/A")
            win_end = str(tp_eval.get("window_end") or "N/A")
            st.caption(f"generated_at(UTC): {gen}; window_end: {win_end}")

            results = tp_eval.get("results") if isinstance(tp_eval.get("results"), dict) else {}
            trader_types = ("stable", "trend", "opportunistic", "explorer")
            st.caption(
                "说明：cand=交易计划信号回放；gov=governed 并行产物回放；eq=同 universe 等权基线；delta=cand-eq。默认展示 horizon=60（不足则回退 20/5）。"
            )

            rows2: list[dict[str, Any]] = []
            for tt2 in trader_types:
                picked_h: int | None = None
                picked_item: dict[str, Any] | None = None
                picked_cand: dict[str, Any] = {}
                picked_gov: dict[str, Any] = {}
                picked_eq: dict[str, Any] = {}

                for h2 in (60, 20, 5):
                    item = results.get(f"{tt2}__{h2}") if isinstance(results, dict) else None
                    if not isinstance(item, dict):
                        continue
                    cand = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
                    gov = item.get("candidate_governed") if isinstance(item.get("candidate_governed"), dict) else {}
                    base = item.get("baselines") if isinstance(item.get("baselines"), dict) else {}
                    m_cand = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
                    m_gov = gov.get("metrics") if isinstance(gov.get("metrics"), dict) else {}
                    eq_blk = base.get("equal_weight") if isinstance(base.get("equal_weight"), dict) else {}
                    m_eq = eq_blk.get("metrics") if isinstance(eq_blk.get("metrics"), dict) else {}
                    if bool(m_cand.get("success")) and bool(m_eq.get("success")):
                        picked_h = int(h2)
                        picked_item = item
                        picked_cand = dict(m_cand)
                        picked_gov = dict(m_gov) if isinstance(m_gov, dict) else {}
                        picked_eq = dict(m_eq)
                        break

                cand_ret = None
                eq_ret = None
                delta_ret = None
                gov_ret = None
                delta_gov_ret = None
                autogen_preview_ret = None
                delta_autogen_preview_ret = None
                if picked_h is not None:
                    try:
                        cand_ret = float(picked_cand.get("total_return"))
                        eq_ret = float(picked_eq.get("total_return"))
                        delta_ret = float(cand_ret - eq_ret)
                    except Exception:
                        cand_ret = None
                        eq_ret = None
                        delta_ret = None
                    try:
                        if bool(picked_gov.get("success")) and eq_ret is not None:
                            gov_ret = float(picked_gov.get("total_return"))
                            delta_gov_ret = float(gov_ret - float(eq_ret))
                    except Exception:
                        gov_ret = None
                        delta_gov_ret = None

                    # AutoGen preview (shadow lane): compare to candidate when present.
                    try:
                        ap_blk = (
                            (picked_item or {}).get("candidate_autogen_preview")
                            if isinstance(picked_item, dict)
                            else {}
                        )
                        ap_metrics = (
                            ap_blk.get("metrics")
                            if isinstance(ap_blk, dict) and isinstance(ap_blk.get("metrics"), dict)
                            else {}
                        )
                        if bool(ap_metrics.get("success")):
                            autogen_preview_ret = float(ap_metrics.get("total_return"))
                            if cand_ret is not None:
                                delta_autogen_preview_ret = float(autogen_preview_ret - float(cand_ret))
                    except Exception:
                        autogen_preview_ret = None
                        delta_autogen_preview_ret = None

                        cand_sharpe = None
                        cand_max_dd = None
                        cand_trade_count = None
                        cand_orders_rejected = None
                        cand_cash_partial = None
                        cand_turnover = None
                        if picked_h is not None:
                            try:
                                cand_sharpe = float(picked_cand.get("sharpe_ratio"))
                            except Exception:
                                cand_sharpe = None
                            try:
                                cand_max_dd = float(picked_cand.get("max_drawdown"))
                            except Exception:
                                cand_max_dd = None
                            try:
                                cand_trade_count = int(picked_cand.get("trade_count"))
                            except Exception:
                                cand_trade_count = None
                            try:
                                cand_blk = picked_item.get("candidate") if isinstance(picked_item, dict) else {}
                                cand_exec = (
                                    cand_blk.get("execution_diagnostics")
                                    if isinstance(cand_blk, dict) and isinstance(cand_blk.get("execution_diagnostics"), dict)
                                    else {}
                                )
                                orders = cand_exec.get("orders") if isinstance(cand_exec.get("orders"), dict) else {}
                                cost = cand_exec.get("cost") if isinstance(cand_exec.get("cost"), dict) else {}
                                if "rejected" in orders:
                                    cand_orders_rejected = int(orders.get("rejected") or 0)
                                if "cash_constrained_partial_fill" in orders:
                                    cand_cash_partial = int(orders.get("cash_constrained_partial_fill") or 0)
                                if "turnover" in cost:
                                    cand_turnover = float(cost.get("turnover") or 0.0)
                            except Exception:
                                cand_orders_rejected = None
                                cand_cash_partial = None
                                cand_turnover = None

                        rows2.append(
                            {
                                "trader_type": tt2,
                                "horizon_used": picked_h,
                                "cand_ret": cand_ret,
                                "gov_ret": gov_ret,
                                "autogen_preview_ret": autogen_preview_ret,
                                "eq_ret": eq_ret,
                                "delta_ret": delta_ret,
                                "delta_gov_ret": delta_gov_ret,
                                "delta_autogen_preview_ret": delta_autogen_preview_ret,
                                "cand_sharpe": cand_sharpe,
                                "cand_max_dd": cand_max_dd,
                                "cand_trade_count": cand_trade_count,
                                "cand_orders_rejected": cand_orders_rejected,
                                "cand_cash_partial": cand_cash_partial,
                                "cand_turnover": cand_turnover,
                                "universe_size": int((picked_item or {}).get("universe_size") or 0) if picked_h is not None else None,
                            }
                        )
            if rows2:
                df2 = pd.DataFrame(rows2)
                df2 = df2.rename(
                    columns={
                        "trader_type": "交易员",
                        "horizon_used": "窗口(交易日)",
                        "cand_ret": "计划收益",
                        "eq_ret": "等权收益",
                        "delta_ret": "计划-等权",
                        "gov_ret": "governed收益",
                        "delta_gov_ret": "governed-等权",
                        "autogen_preview_ret": "autogen预览收益",
                        "delta_autogen_preview_ret": "autogen-计划",
                        "cand_sharpe": "夏普",
                        "cand_max_dd": "最大回撤",
                        "cand_trade_count": "交易次数",
                        "cand_orders_rejected": "拒单数",
                        "cand_cash_partial": "现金不足(部分成交)",
                        "cand_turnover": "换手率",
                        "universe_size": "候选池规模",
                    }
                )
                st.dataframe(df2, use_container_width=True, hide_index=True)

            with st.expander("查看全部 horizons（5/20/60）"):
                rows3: list[dict[str, Any]] = []
                for tt3 in trader_types:
                    row: dict[str, Any] = {"trader_type": tt3}
                    for h3 in (5, 20, 60):
                        item = results.get(f"{tt3}__{h3}") if isinstance(results, dict) else None
                        cand = (item or {}).get("candidate") if isinstance(item, dict) else {}
                        base = (item or {}).get("baselines") if isinstance(item, dict) else {}
                        ap_blk = (item or {}).get("candidate_autogen_preview") if isinstance(item, dict) else {}
                        m_cand = (cand.get("metrics") if isinstance(cand, dict) else {}) or {}
                        m_eq = ((base.get("equal_weight") or {}).get("metrics") if isinstance(base, dict) else {}) or {}
                        m_ap = ((ap_blk.get("metrics") if isinstance(ap_blk, dict) else {}) or {})
                        row[f"cand_ret_{h3}"] = float(m_cand.get("total_return")) if m_cand.get("success") else None
                        row[f"eq_ret_{h3}"] = float(m_eq.get("total_return")) if m_eq.get("success") else None
                        row[f"autogen_preview_ret_{h3}"] = (
                            float(m_ap.get("total_return")) if m_ap.get("success") else None
                        )
                        if m_cand.get("success") and m_eq.get("success"):
                            try:
                                row[f"delta_ret_{h3}"] = float(row[f"cand_ret_{h3}"] - row[f"eq_ret_{h3}"])
                            except Exception:
                                row[f"delta_ret_{h3}"] = None
                        if m_ap.get("success") and m_cand.get("success"):
                            try:
                                row[f"delta_autogen_preview_{h3}"] = float(
                                    row[f"autogen_preview_ret_{h3}"] - row[f"cand_ret_{h3}"]
                                )
                            except Exception:
                                row[f"delta_autogen_preview_{h3}"] = None
                    rows3.append(row)
                if rows3:
                    df3 = pd.DataFrame(rows3)
                    df3 = df3.rename(columns={"trader_type": "交易员"})
                    st.dataframe(df3, use_container_width=True, hide_index=True)

        # Promotion evidence + paper lane auto actions (facts-only).
        st.subheader("🧩 晋升证据 / Paper 自动演进（只读事实）")
        pe = _try_read_json_dict(Path("runtime_data") / "promotion_evidence_last.json") or {}
        pae = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        pap = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_autogen_promotion_last.json") or {}
        pov = _try_read_json_dict(Path("runtime_data") / "paper_active" / "trader_model_overrides.json") or {}
        prp = _try_read_json_dict(
            Path("runtime_data") / "paper_active" / "paper_risk_management_promotion_last.json"
        ) or {}

        if not pe:
            st.info("暂无晋升证据：runtime_data/promotion_evidence_last.json")
        else:
            rec = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
            ap = pe.get("autogen_preview_recommendation") if isinstance(pe.get("autogen_preview_recommendation"), dict) else {}
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("晋升建议(主线)", str(rec.get("decision") or "N/A"))
            with c2:
                st.metric("晋升状态", str(rec.get("status") or "N/A"))
            with c3:
                st.metric("AutoGen preview 建议", str(ap.get("decision") or "N/A"))
            with c4:
                st.metric("AutoGen preview 状态", str(ap.get("status") or "N/A"))

            blockers = rec.get("blockers") if isinstance(rec.get("blockers"), list) else []
            if blockers:
                st.error("存在阻塞项（建议先排查，再谈晋升/自动化）： " + "、".join([str(x) for x in blockers if str(x)]))
            reason = str(rec.get("reason") or "").strip()
            if reason:
                st.caption("原因: " + reason)

        # Paper lane receipts
        c5, c6, c7, c8 = st.columns(4)
        with c5:
            st.metric("paper_auto_evolution", str(pae.get("status") or "N/A"))
            st.caption("只影响 paper：runtime_data/paper_active/trading_policy_config.json")
        with c6:
            st.metric("paper_autogen_promotion", str(pap.get("decision") or "N/A"))
            if pap:
                st.caption("原因: " + str(pap.get("reason") or ""))
        with c7:
            enabled = bool(pov.get("enabled")) if isinstance(pov, dict) else False
            ov = pov.get("overrides") if isinstance(pov.get("overrides"), dict) else {}
            st.metric("paper overrides", "启用" if enabled else "未启用")
            if enabled and ov:
                st.caption("trader覆盖: " + "、".join(sorted([str(k) for k in ov.keys()])))
        with c8:
            st.metric("paper_risk_promotion", str(prp.get("status") or "N/A"))
            decision = prp.get("decision") if isinstance(prp.get("decision"), dict) else {}
            eff = decision.get("effective_max_position_size") if isinstance(decision, dict) else None
            if eff is not None:
                st.caption("max_position_size: " + str(eff))

        st.divider()
        st.subheader("🧾 PaperTrading 虚拟组合摘要（只读事实）")
        paper_last = _try_read_json_dict(Path("runtime_data") / "paper_trading_last.json") or {}
        if not paper_last:
            st.info("暂无 paper_trading 报告：runtime_data/paper_trading_last.json（由调度器监控产物生成）")
        else:
            status = str(paper_last.get("status") or "").strip() or "N/A"
            dropped_count = 0
            try:
                dropped_count = int(paper_last.get("universe_dropped_count") or 0)
            except Exception:
                dropped_count = 0

            st.caption(
                f"generated_at(UTC): {paper_last.get('generated_at')}; "
                f"window: {paper_last.get('window_start')} ~ {paper_last.get('window_end')}; "
                f"status={status}"
            )
            if status.lower() != "ok" and status != "N/A":
                st.warning(
                    f"PaperTrading 状态={status}；被剔除标的数={dropped_count}。"
                    "（可在 runtime_data/paper_trading_last.json 查看缺口证据）"
                )

            result = paper_last.get("result") if isinstance(paper_last.get("result"), dict) else {}
            m_basic = result.get("metrics_basic") if isinstance(result.get("metrics_basic"), dict) else {}
            m_per = result.get("metrics_periodic") if isinstance(result.get("metrics_periodic"), dict) else {}

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("总收益(total_return)", str(m_basic.get("total_return") if m_basic else "N/A"))
            with c2:
                st.metric("最大回撤(max_drawdown)", str(m_basic.get("max_drawdown") if m_basic else "N/A"))
            with c3:
                w = m_per.get("weekly") if isinstance(m_per.get("weekly"), dict) else {}
                st.metric("周收益(最新)", str(w.get("latest_period_return") if w else "N/A"))
            with c4:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("月收益(最新)", str(m.get("latest_period_return") if m else "N/A"))

            d1, d2, d3 = st.columns(3)
            with d1:
                w = m_per.get("weekly") if isinstance(m_per.get("weekly"), dict) else {}
                st.metric("WoW(周环比收益Δ)", str(w.get("wow_return_delta") if w else "N/A"))
            with d2:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("MoM(月环比收益Δ)", str(m.get("mom_return_delta") if m else "N/A"))
            with d3:
                m = m_per.get("monthly") if isinstance(m_per.get("monthly"), dict) else {}
                st.metric("YoY(月同比收益Δ)", str(m.get("yoy_return_delta") if m else "N/A"))

            # Explainable cash utilization hints (facts-only).
            diag = (
                result.get("execution_diagnostics")
                if isinstance(result.get("execution_diagnostics"), dict)
                else {}
            )
            if isinstance(diag, dict) and diag:
                cu = diag.get("cash_utilization") if isinstance(diag.get("cash_utilization"), dict) else {}
                sw = diag.get("signals_window") if isinstance(diag.get("signals_window"), dict) else {}
                od = diag.get("orders") if isinstance(diag.get("orders"), dict) else {}
                hints = diag.get("hints") if isinstance(diag.get("hints"), list) else []

                try:
                    avg_cash_ratio = float(cu.get("avg_cash_ratio")) if cu.get("avg_cash_ratio") is not None else None
                except Exception:
                    avg_cash_ratio = None
                try:
                    avg_sum_target = float(sw.get("avg_sum_target_position")) if sw.get("avg_sum_target_position") is not None else None
                except Exception:
                    avg_sum_target = None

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

                    # Plan vs execution gap: only meaningful when plan intends to be invested.
                    try:
                        avg_invested = float(cu.get("avg_invested_ratio")) if cu.get("avg_invested_ratio") is not None else None
                    except Exception:
                        avg_invested = None
                    if isinstance(avg_sum_target, float) and isinstance(avg_invested, float):
                        gap = float(avg_sum_target - avg_invested)
                        if avg_sum_target >= 0.60 and gap > 0.20:
                            st.warning(
                                f"计划-执行偏差偏大：平均计划总仓位≈{avg_sum_target:.3f}，但平均实际投入≈{avg_invested:.2%}。"
                                "这更像执行/约束导致未达成计划（常见：最小成交额/一手限制/订单拒绝/卖出买入顺序/风控上限）。"
                            )

                    pc = diag.get("plan_coverage") if isinstance(diag.get("plan_coverage"), dict) else {}
                    if pc:
                        try:
                            present = int(pc.get("plan_days_present") or 0)
                            expected = int(pc.get("plan_days_expected") or 0)
                            ratio = float(pc.get("plan_coverage_ratio") or 0.0)
                            hz = pc.get("horizon_requested")
                            mode = str(pc.get("window_mode") or "").strip()
                        except Exception:
                            present, expected, ratio, hz, mode = 0, 0, 0.0, None, ""
                        sample = pc.get("missing_days_sample") if isinstance(pc.get("missing_days_sample"), list) else []
                        sample_s = "、".join([str(x) for x in sample[:5] if str(x)])
                        if expected > 0 and ratio < 0.80:
                            st.warning(
                                "计划覆盖偏低：回放窗口内大量交易日缺少落盘 team plan。系统会尝试在缺计划日沿用上一交易日计划，但指标可能代表“沿用旧计划”。"
                            )
                        st.caption(
                            f"计划覆盖: {present}/{expected} (ratio={ratio:.2%})"
                            + (f"; horizon={hz}" if hz is not None else "")
                            + (f"; window_mode={mode}" if mode else "")
                            + (f"; 缺失样例: {sample_s}" if sample_s else "")
                        )
                        try:
                            cf_cnt = int(pc.get("carried_forward_days_count") or 0)
                        except Exception:
                            cf_cnt = 0
                        if cf_cnt > 0:
                            st.caption(f"缺计划日处理: carry_forward_last_plan; 沿用天数={cf_cnt}")

                        fsd = pc.get("fs_diagnostics") if isinstance(pc.get("fs_diagnostics"), dict) else {}
                        if fsd:
                            counts = fsd.get("counts") if isinstance(fsd.get("counts"), dict) else {}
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

                        sh = pc.get("scheduler_history") if isinstance(pc.get("scheduler_history"), dict) else {}
                        if sh:
                            st.caption(
                                "调度器历史(TRADER_PLAN_EXPORT): "
                                + f"days_with_task={sh.get('days_with_task', 'N/A')}/{sh.get('days_expected', 'N/A')}"
                                + (f"; first_task_day≈{sh.get('first_task_day')}" if sh.get("first_task_day") else "")
                            )
                            mt = sh.get("missing_task_days_sample") if isinstance(sh.get("missing_task_days_sample"), list) else []
                            if mt:
                                mt_s = "、".join([str(x) for x in mt[:5] if str(x)])
                                if mt_s:
                                    st.caption(f"未发现导出任务的日期样例: {mt_s}")

                    # Policy coverage audit (facts-only): helps explain whether "light/cash" is policy-driven.
                    try:
                        audit_path = Path("runtime_data") / "audits" / "trading_plan_exposure_audit_last.json"
                        aud = _try_read_json_dict(audit_path) or {}
                    except Exception:
                        aud = {}
                    if isinstance(aud, dict) and aud:
                        counts = aud.get("counts") if isinstance(aud.get("counts"), dict) else {}
                        try:
                            n_scan = int(counts.get("days_scanned") or 0)
                            n_emb = int(counts.get("days_policy_embedded_success") or 0)
                            n_der = int(counts.get("days_policy_derived") or 0)
                            n_un = int(counts.get("days_policy_unavailable") or 0)
                        except Exception:
                            n_scan, n_emb, n_der, n_un = 0, 0, 0, 0
                        if n_scan > 0:
                            st.caption(
                                "TradingPolicy 覆盖(审计/facts-only): "
                                f"embedded={n_emb}, derived={n_der}, unavailable={n_un} (days={n_scan})"
                                + f"; SSOT={audit_path.as_posix()}"
                            )
                            ud = aud.get("policy_unavailable_days_sample") if isinstance(aud.get("policy_unavailable_days_sample"), list) else []
                            if ud:
                                s = "、".join([str(x) for x in ud[:5] if str(x)])
                                if s:
                                    st.caption(f"policy_unavailable 日期样例(多为旧产物缺 market_env): {s}")

                    ctx = (
                        diag.get("plan_context_last_day")
                        if isinstance(diag.get("plan_context_last_day"), dict)
                        else {}
                    )
                    if ctx:
                        me = ctx.get("market_env") if isinstance(ctx.get("market_env"), dict) else {}
                        pol = ctx.get("trading_policy") if isinstance(ctx.get("trading_policy"), dict) else {}
                        try:
                            tcr = float(pol.get("target_cash_ratio")) if pol.get("target_cash_ratio") is not None else None
                        except Exception:
                            tcr = None
                        env = str(me.get("environment") or "").strip()
                        rl = str(pol.get("risk_level") or me.get("risk_level") or "").strip()
                        parts = []
                        if env:
                            parts.append(f"environment={env}")
                        if rl:
                            parts.append(f"risk_level={rl}")
                        if isinstance(tcr, float):
                            parts.append(f"target_cash_ratio={tcr:.0%}")
                        if parts:
                            st.caption("当日市场/政策口径(用于解释轻仓/空仓是否合理): " + "; ".join(parts))

                    if hints:
                        st.info("\n".join(["- " + str(x) for x in hints if str(x)]))
                    else:
                        st.caption("暂无可解释提示（可能是旧产物未包含 execution_diagnostics）。")

            weekly_series = m_per.get("weekly_series") if isinstance(m_per.get("weekly_series"), list) else []
            monthly_series = m_per.get("monthly_series") if isinstance(m_per.get("monthly_series"), list) else []
            if weekly_series:
                with st.expander("查看周度盈亏/收益序列"):
                    st.dataframe(pd.DataFrame(list(weekly_series)), use_container_width=True)
            if monthly_series:
                with st.expander("查看月度盈亏/收益序列"):
                    st.dataframe(pd.DataFrame(list(monthly_series)), use_container_width=True)

        st.divider()
        st.subheader("🚦 TradeGate 离线对照摘要（只读事实）")
        st.caption("说明：仅展示 runtime_data 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。")

        tg = _try_read_json_dict(TRADE_GATE_OFFLINE_COMPARE_LAST) or {}
        if not tg:
            st.info(f"暂无离线对照报告：{TRADE_GATE_OFFLINE_COMPARE_LAST.as_posix()}")
        else:
            report_id = (
                str(tg.get("run_id") or "").strip()
                or str(tg.get("generated_at") or "").strip()
                or "last"
            )
            item_id = f"trade_gate_offline_compare:{report_id}"
            acked = bool(is_acknowledged(item_id=item_id))

            status = str(tg.get("review_status") or "pending").strip() or "pending"
            generated_at = str(tg.get("generated_at") or "N/A")
            window_start = str(tg.get("window_start") or "N/A")
            window_end = str(tg.get("window_end") or "N/A")

            ew = tg.get("evaluation_window") if isinstance(tg.get("evaluation_window"), dict) else {}
            ew_start = str((ew or {}).get("start_date") or window_start)
            ew_end = str((ew or {}).get("end_date") or window_end)
            ew_meta = (ew or {}).get("meta") if isinstance((ew or {}).get("meta"), dict) else {}
            ew_adjusted = bool(ew_meta.get("adjusted")) if isinstance(ew_meta, dict) else False

            rec = tg.get("recommendation") if isinstance(tg.get("recommendation"), dict) else {}
            rec_status = str((rec or {}).get("status") or "N/A")
            rec_candidate = str((rec or {}).get("recommended_candidate") or "N/A")
            rec_action = str((rec or {}).get("recommended_action") or "N/A")

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("对照状态", status)
                st.caption(f"ack: `{'yes' if acked else 'no'}`; id: `{item_id}`")
            with c2:
                st.metric("生成时间(UTC)", generated_at)
            with c3:
                st.metric("证据窗口", f"{window_start} → {window_end}")
            with c4:
                st.metric("评估窗口", f"{ew_start} → {ew_end}" + (" (adjusted)" if ew_adjusted else ""))

            st.write(f"建议状态: `{rec_status}`; candidate: `{rec_candidate}`; action: `{rec_action}`")
            summary = str(tg.get('summary') or '').strip()
            if summary:
                st.write(f"摘要: {summary}")
            st.caption(f"SSOT: `{TRADE_GATE_OFFLINE_COMPARE_LAST.as_posix()}`")

        st.subheader("🧾 晋升/切换证据摘要（只读事实）")
        st.caption(
            "说明：仅展示 promotion_evidence_last.json 落盘事实；ack 仅用于记录人工已阅，不会自动切换/晋升。"
        )
        pe_path = Path("runtime_data") / "promotion_evidence_last.json"
        pe = _try_read_json_dict(pe_path) or {}
        if not pe:
            st.info(f"暂无晋升证据：{pe_path.as_posix()}")
        else:
            report_id2 = (
                str(pe.get("run_id") or "").strip()
                or str(pe.get("generated_at") or "").strip()
                or "last"
            )
            item_id2 = f"promotion_evidence:{report_id2}"
            acked2 = bool(is_acknowledged(item_id=item_id2))

            rec2 = pe.get("recommendation") if isinstance(pe.get("recommendation"), dict) else {}
            summ2 = pe.get("summary") if isinstance(pe.get("summary"), dict) else {}
            decision2 = str(rec2.get("decision") or "N/A")
            status2 = str(rec2.get("status") or "N/A")
            avg2 = summ2.get("avg_gov_minus_cand_ret")
            traders2 = summ2.get("traders_with_governed")

            cc1, cc2, cc3, cc4 = st.columns(4)
            with cc1:
                st.metric("decision", decision2)
                st.caption(f"ack: `{'yes' if acked2 else 'no'}`; id: `{item_id2}`")
            with cc2:
                st.metric("status", status2)
            with cc3:
                st.metric("avg(gov-cand)", str(avg2) if avg2 is not None else "N/A")
            with cc4:
                st.metric("governed样本(trader数)", str(traders2) if traders2 is not None else "N/A")

            # profitability_gate 阈值快照（只读）
            inputs2 = pe.get("inputs") if isinstance(pe.get("inputs"), dict) else {}
            pg2 = (inputs2.get("profitability_gate") if isinstance(inputs2.get("profitability_gate"), dict) else {}) or {}
            if pg2:
                st.caption(
                    "profitability_gate（只读阈值快照）: "
                    f"min_weeks={pg2.get('min_weeks')}, horizons={pg2.get('horizons')}, epsilon_ret={pg2.get('epsilon_ret')}"
                )

            # profitability_gate 结果（只读）：展示为何 fail/insufficient_data，避免误解阈值含义。
            pg_obj = pe.get("profitability_gate") if isinstance(pe.get("profitability_gate"), dict) else {}
            if pg_obj:
                pg_inputs = pg_obj.get("inputs") if isinstance(pg_obj.get("inputs"), dict) else {}
                st.caption(
                    "profitability_gate（只读结果）: "
                    f"status={pg_obj.get('status')}, reason={pg_obj.get('reason')}, "
                    f"history_total={pg_inputs.get('history_reports_total')}, "
                    f"unique_window_ends={pg_inputs.get('history_reports_unique_window_ends')}"
                )
            if "trader_evidence_complete" in inputs2:
                st.caption(
                    "trader_evidence（只读完整性）: "
                    f"complete={inputs2.get('trader_evidence_complete')}, missing={inputs2.get('trader_evidence_missing_traders')}"
                )

            ex2 = pe.get("execution_sanity") if isinstance(pe.get("execution_sanity"), dict) else {}
            if ex2:
                summ_ex2 = ex2.get("summary") if isinstance(ex2.get("summary"), dict) else {}
                top_cat2 = (
                    summ_ex2.get("top_rejection_reason_categories")
                    if isinstance(summ_ex2.get("top_rejection_reason_categories"), list)
                    else []
                )
                top_cat_txt = ""
                if top_cat2 and isinstance(top_cat2[0], dict):
                    top_cat_txt = str(top_cat2[0].get("key") or "")
                st.caption(
                    "execution_sanity（只读，可交易性/成本摘要）: "
                    f"status={ex2.get('status')}, rejected={summ_ex2.get('orders_rejected')}, cash_partial={summ_ex2.get('cash_constrained_partial_fill')}"
                    + (f", top_cat={top_cat_txt}" if top_cat_txt else "")
                )

            if st.button("打开晋升证据审核页", use_container_width=True):
                st.session_state.current_page = "promotion_review"
                st.rerun()
            st.caption(f"SSOT: `{pe_path.as_posix()}`")

        st.subheader("🧪 本地数据覆盖率预检摘要（只读事实）")
        st.caption(
            "说明：仅基于 trad_data/unified 下的本地落盘文件做覆盖率预检（facts-only），不触发下载；用于判断回测/评估结果是否可能受数据缺失影响。"
        )
        cov_path = Path("runtime_data") / "local_data_coverage_last.json"
        cov = _try_read_json_dict(cov_path) or {}
        if not cov:
            st.info(f"暂无覆盖率预检：{cov_path.as_posix()}")
        else:
            sd = cov.get("stock_daily") if isinstance(cov.get("stock_daily"), dict) else {}
            stats = sd.get("stats") if isinstance(sd.get("stats"), dict) else {}
            ok_flag = bool(sd.get("ok")) if sd else False
            checked = stats.get("checked")
            ok_cnt = stats.get("ok")
            miss = stats.get("missing_files")
            rr1, rr2, rr3, rr4 = st.columns(4)
            with rr1:
                st.metric("ok", "yes" if ok_flag else "no")
            with rr2:
                st.metric("checked", str(checked) if checked is not None else "N/A")
            with rr3:
                st.metric("ok_count", str(ok_cnt) if ok_cnt is not None else "N/A")
            with rr4:
                st.metric("missing_files", str(miss) if miss is not None else "N/A")
        st.caption(f"SSOT: `{cov_path.as_posix()}`")

        st.subheader("📅 周度证据积累进度（只读事实）")
        st.caption(
            "说明：基于 trading_plan_offline_eval_history 汇总 unique window_end 计数；"
            "用于判断 profitability_gate 距离 min_weeks 还差多少周。"
        )
        prog_path = Path("runtime_data") / "weekly_evidence_progress_last.json"
        prog = _try_read_json_dict(prog_path) or {}
        if not prog:
            st.info(f"暂无周度证据进度：{prog_path.as_posix()}")
        else:
            summ_p = prog.get("summary") if isinstance(prog.get("summary"), dict) else {}
            target = (prog.get("inputs") if isinstance(prog.get("inputs"), dict) else {}).get("min_weeks_target")
            p1, p2, p3 = st.columns(3)
            with p1:
                st.metric("unique_window_ends", str(summ_p.get("unique_window_ends") or "N/A"))
            with p2:
                st.metric("weeks_remaining", str(summ_p.get("weeks_remaining") or "N/A"))
            with p3:
                st.metric("min_weeks_target", str(target) if target is not None else "N/A")
            st.caption(
                f"latest_window_end={summ_p.get('latest_window_end')}, "
                f"oldest_window_end={summ_p.get('oldest_window_end')}"
            )
            st.caption(f"SSOT: `{prog_path.as_posix()}`")

        st.subheader("🕵️ 隐形主线扫描摘要（只读事实）")
        st.caption(
            "说明：只读扫描代码库中可能绕开 scheduler→trading_plan_generation_service 的调用点；"
            "用于反脑裂与治理告警，不改变交易行为。"
        )
        scan_path = Path("runtime_data") / "invisible_mainline_scan_last.json"
        scan = _try_read_json_dict(scan_path) or {}
        if not scan:
            st.info(f"暂无隐形主线扫描：{scan_path.as_posix()}")
        else:
            summ = scan.get("summary") if isinstance(scan.get("summary"), dict) else {}
            status = str(scan.get("status") or "N/A")
            suspicious = summ.get("suspicious_findings")
            total = summ.get("total_findings")
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("status", status)
            with s2:
                st.metric("suspicious", str(suspicious) if suspicious is not None else "N/A")
            with s3:
                st.metric("total_findings", str(total) if total is not None else "N/A")
            st.caption(f"SSOT: `{scan_path.as_posix()}`")

        st.subheader("🧹 Import surface / scripts 依赖审计（只读事实）")
        st.caption(
            "说明：只读扫描生产链路代码中的 scripts 依赖与迁移期导入面依赖；"
            "用于去债与反脑裂治理，不改变交易行为。"
        )
        audit_path = Path("runtime_data") / "import_surface_audit_last.json"
        audit = _try_read_json_dict(audit_path) or {}
        if not audit:
            st.info(f"暂无审计报告：{audit_path.as_posix()}")
        else:
            summ_a = audit.get("summary") if isinstance(audit.get("summary"), dict) else {}
            status_a = str(audit.get("status") or "N/A")
            scripts_cnt = summ_a.get("scripts_import_findings")
            shim_cnt = summ_a.get("shim_import_findings")
            a1, a2, a3 = st.columns(3)
            with a1:
                st.metric("状态", status_a)
            with a2:
                st.metric("scripts_import（脚本导入）", str(scripts_cnt) if scripts_cnt is not None else "N/A")
            with a3:
                st.metric("shim_import（shim 导入）", str(shim_cnt) if shim_cnt is not None else "N/A")
            st.caption(f"SSOT: `{audit_path.as_posix()}`")

        st.subheader("🔧 后台服务汇总")
        st.write(f"运行中：{running}｜停止：{stopped}｜异常：{error}｜总数：{len(services)}")

        if services:
            df = pd.DataFrame(services)
            if "status" in df.columns:
                df["状态(中文)"] = df["status"].apply(lambda x: _service_state_to_cn(str(x)))

            # Put real problems first: show a short, human-readable error summary.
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
            except Exception:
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

            # Display-friendly column names (keep raw fields in parentheses).
            rename = {
                "service_id": "服务ID(service_id)",
                "display_name": "名称(display_name)",
                "status": "状态(status)",
                "service_type": "类型(service_type)",
                "restart_count": "重启次数(restart_count)",
                "last_start_time": "最近启动(last_start_time)",
                "last_stop_time": "最近停止(last_stop_time)",
                "auto_start": "自动启动(auto_start)",
                "restart_policy": "重启策略(restart_policy)",
                "error_message": "错误(error_message)",
            }
            view = df[cols].rename(columns=rename)
            st.dataframe(view, use_container_width=True)
        else:
            st.info("暂无后台服务状态（未注册 default_services 或服务管理器不可用）。")

        st.divider()
        st.subheader("📋 模块详细状态")
        if orch_enabled:
            # Show the actual per-service state list (instead of the orchestration_status top-level keys).
            bad = {k: v for k, v in service_states.items() if str(v).lower() != "running"}
            if bad:
                st.warning(
                    f"编排器内存在未运行服务：{len(bad)}/{len(service_states)}。"
                    "（若这些服务本就不需要常驻，可忽略；若期望常驻，请检查后台服务管理/依赖。）"
                )
                st.write("未运行服务（预览）：" + "、".join(list(bad.keys())[:10]))
            for name, state in sorted(service_states.items(), key=lambda x: x[0]):
                _render_module_status(
                    str(name),
                    {
                        "service_state": str(state),
                        "healthy": str(state).lower() == "running",
                        "last_update": "N/A",
                    },
                )
        elif isinstance(all_status, dict) and all_status:
            st.info(
                "ServiceOrchestrator 编排状态已接入，但当前未启用/未注册服务（service_states 为空）。"
                "因此“模块状态”不会按 1/9 之类的误导性口径计算。"
            )
            with st.expander("查看原始 orchestration_status（调试用）", expanded=False):
                st.json(all_status)
        else:
            st.info("暂无模块状态信息（ServiceOrchestrator 未接入或返回空）。")

    def _render_resource_monitoring(self) -> None:
        st.subheader("📈 资源监控（真实快照）")

        snap = get_system_resource_snapshot(disk_path="/app")
        st.caption(f"采集时间（UTC）：{snap.collected_at.replace(microsecond=0).isoformat()}")

        rows = [
            {"指标": "CPU(%)", "值": snap.cpu_percent},
            {"指标": "内存(%)", "值": snap.memory_percent},
            {
                "指标": "LoadAvg(1/5/15)",
                "值": None
                if snap.loadavg_1 is None
                else f"{snap.loadavg_1:.2f}/{snap.loadavg_5:.2f}/{snap.loadavg_15:.2f}",
            },
        ]
        if snap.memory_total_bytes is not None and snap.memory_available_bytes is not None:
            rows.append(
                {
                    "指标": "内存(可用/总)",
                    "值": f"{snap.memory_available_bytes/(1024**3):.2f}GB / {snap.memory_total_bytes/(1024**3):.2f}GB",
                }
            )
        if snap.disk_total_bytes is not None and snap.disk_used_bytes is not None and snap.disk_free_bytes is not None:
            rows.append(
                {
                    "指标": "磁盘(/app)",
                    "值": f"{snap.disk_used_bytes/(1024**3):.2f}GB 已用 / {snap.disk_total_bytes/(1024**3):.2f}GB 总 (free {snap.disk_free_bytes/(1024**3):.2f}GB)",
                }
            )

        st.table(pd.DataFrame(rows))
        st.info("说明：该页仅展示可从系统实时采集到的资源信息；不展示任何随机/模拟曲线。")

    def _render_scheduled_tasks(self) -> None:
        st.subheader("⏰ 定时任务")
        st.caption("说明：此处展示“配置事实（cron）”与“落盘历史（json）”；不伪造调度器运行状态。")

        schedule = get_data_update_schedule_config()
        if schedule:
            df = pd.DataFrame([{"task": k, "cron": v} for k, v in schedule.items()])
            st.dataframe(df, use_container_width=True)
        else:
            st.info("暂无 cron 配置（DataUpdateScheduler defaults 不可用或为空）。")

        st.divider()
        st.subheader("🧾 最近任务历史（落盘）")
        history = get_data_update_history_entries(limit=30)
        if history:
            dfh = pd.DataFrame(history)
            show_cols = [c for c in ["_file", "task_type", "status", "created_at", "started_at", "completed_at", "error", "error_message"] if c in dfh.columns]
            st.dataframe(dfh[show_cols], use_container_width=True)
        else:
            st.info("暂无任务历史文件。")

    def _render_service_management(self) -> None:
        st.subheader("🔧 服务管理")
        st.info("该页为概览视图；更完整的操作请使用“后台服务”页面。")

        services = get_background_services_status()
        if not services:
            st.info("暂无后台服务状态。")
            return
        df = pd.DataFrame(services)
        st.dataframe(df, use_container_width=True)

    def _render_system_config(self) -> None:
        st.subheader("⚙️ 系统配置（只读）")
        st.caption("说明：UI 不写配置；关键配置以 SSOT 模块与运行环境为准。")

        # SSOT 解析（只展示可公开的关键字段；不展示密码等敏感信息）
        try:
            from zinfra.config import mongo_settings, path_settings, redis_settings

            data_dir = path_settings.resolve_data_dir()
            mongo_uri = mongo_settings.resolve_mongo_uri()
            redis_host = redis_settings.resolve_redis_host()
            redis_port = redis_settings.resolve_redis_port()
            redis_db = redis_settings.resolve_redis_db()

            st.markdown(
                """
+- Mongo：`zinfra.config.mongo_settings`
+- Redis：`zinfra.config.redis_settings`
+- 路径（data_dir 等）：`zinfra.config.path_settings`
+- 组合根（DI 装配）：`bootstrap_app_services.py`
+"""
            )

            st.table(
                pd.DataFrame(
                    [
                        {"key": "data_dir", "value": data_dir},
                        {"key": "mongo_uri", "value": _redact_uri(mongo_uri)},
                        {"key": "redis_host", "value": redis_host},
                        {"key": "redis_port", "value": redis_port},
                        {"key": "redis_db", "value": redis_db},
                    ]
                )
            )
        except Exception as e:
            st.warning(f"SSOT 配置读取失败：{e!s}")

        st.divider()
        st.subheader("🔎 版本信息")
        git = get_git_info()
        runtime = get_runtime_info()
        if not isinstance(git, dict):
            git = {}
        if not isinstance(runtime, dict):
            runtime = {}
        st.table(
            pd.DataFrame(
                [
                    {"项目": "Git 引用", "值": git.get("ref")},
                    {"项目": "Git 提交", "值": git.get("commit")},
                    {"项目": "Python", "值": runtime.get("python_version")},
                    {"项目": "平台", "值": runtime.get("platform")},
                    {"项目": "进程ID", "值": runtime.get("pid")},
                ]
            )
        )


def _is_healthy(raw_status: object) -> bool:
    if isinstance(raw_status, bool):
        return raw_status
    if isinstance(raw_status, dict):
        if "healthy" in raw_status:
            return bool(raw_status.get("healthy", False))
        # Backward/alternate shapes: treat a service_state/status field as health evidence.
        for k in ("service_state", "state", "status"):
            v = raw_status.get(k)
            if isinstance(v, str) and v.strip().lower() == "running":
                return True
    return False


def _render_module_status(module_name: str, status_info: object) -> None:
    with st.expander(f"📦 {module_name}", expanded=False):
        healthy = _is_healthy(status_info)
        status_icon = "✅" if healthy else "❌"
        st.write(f"**状态：** {status_icon} {'健康' if healthy else '异常'}")

        if isinstance(status_info, dict) and "error" in status_info:
            st.error(f"**错误：** {status_info['error']}")

        last_update = "未知"
        if isinstance(status_info, dict):
            last_update = str(status_info.get("last_update", "未知"))
        st.write(f"**最后更新：** {last_update}")

        if isinstance(status_info, dict):
            for key, value in status_info.items():
                if key not in ["healthy", "error", "last_update"]:
                    st.write(f"**{key}：** {value}")


def _coerce_service_states_from_orchestration_status(all_status: object | None) -> dict[str, str]:
    """Extract service_states mapping from ServiceOrchestrator.get_orchestration_status() output."""
    if not isinstance(all_status, dict) or not all_status:
        return {}
    # If orchestrator is not running, treat service_states as not enabled (avoid misleading 1/9).
    if "orchestrator_running" in all_status and not bool(all_status.get("orchestrator_running")):
        return {}
    raw = all_status.get("service_states")
    if not isinstance(raw, dict) or not raw:
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        name = str(k or "").strip()
        if not name:
            continue
        state = str(v or "").strip().lower() or "unknown"
        out[name] = state
    return out


def _service_state_to_cn(state: str) -> str:
    s = str(state or "").strip().lower()
    return {
        "running": "运行中",
        "starting": "启动中",
        "stopping": "停止中",
        "stopped": "已停止",
        "failed": "失败",
        "unknown": "未知",
    }.get(s, s or "未知")


def _render_metrics_grid(metrics_data: list[dict[str, Any]], *, num_columns: int) -> None:
    cols = st.columns(num_columns)
    for i, metric in enumerate(metrics_data):
        with cols[i % num_columns]:
            delta = metric.get("delta")
            st.metric(
                label=str(metric.get("label", "")),
                value=str(metric.get("value", "")),
                delta=str(delta) if delta not in (None, "") else None,
                help=str(metric.get("help", "")),
            )


def _format_uptime(seconds: int) -> str:
    if seconds < 0:
        return "N/A"
    if seconds < 60:
        return f"{seconds}秒"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}分{s}秒"
    if seconds < 86400:
        h, rem = divmod(seconds, 3600)
        m = rem // 60
        return f"{h}小时{m}分钟"
    d, rem = divmod(seconds, 86400)
    h = rem // 3600
    return f"{d}天{h}小时"


def _redact_uri(uri: str) -> str:
    # 仅做轻量脱敏：如果 uri 包含用户名/密码形式 user:pass@ 则掩码 pass
    if "@" not in uri or "://" not in uri:
        return uri
    try:
        scheme, rest = uri.split("://", 1)
        if "@" not in rest or ":" not in rest.split("@", 1)[0]:
            return uri
        userinfo, hostpart = rest.split("@", 1)
        user, _pwd = userinfo.split(":", 1)
        return f"{scheme}://{user}:***@{hostpart}"
    except Exception:
        return uri


def render_system_overview() -> None:
    page = SystemOverviewPage()
    page.render()


__all__ = ["SystemOverviewPage", "render_system_overview"]
