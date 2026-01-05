"""文件路径: zui/pages/stock_pool_stats_page.py
文件名: stock_pool_stats_page.py
主要功能/职责: Web UI 页面 - 展示基础股票池（Universe）的来源与筛选口径，并展示当日 CandidateGeneration 落盘事实。
口径（强制）：
- Universe/基础股票池：选股链路会参与的基础候选集合（不是“已下载行情数据的股票集合”）。
- 仅展示可追溯的真实数据；不提供演示/模拟/硬编码业务数据。
- 单一 Universe：全项目仅保留一个口径；缺字段则跳过并可观测（见 runtime_data/stock_pool_last.json）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zui.base import BasePage


class StockPoolStatsPage(BasePage):
    """基础股票池（Universe）页面（真实数据）"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        super().__init__(page_name="stock_pool_stats", title="基础股票池（Universe）")
        self.metadata = metadata or {}

    def _get_default_config(self) -> dict[str, Any]:
        return {
            "page_name": "stock_pool_stats",
            "page_title": "基础股票池（Universe）",
            "description": "展示 Universe 的来源/筛选口径，并展示当日 CandidateGeneration 落盘事实（仅真实数据）",
            "version": "2.0.0",
        }

    def _initialize(self, **kwargs) -> None:
        _ = kwargs

    def _validate_config_impl(self) -> None:
        return

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        _ = config_updates

    def _perform_health_check(self) -> dict[str, Any]:
        return {"page_health": "ok"}

    def _initialize_impl(self) -> None:
        return

    def _start_impl(self) -> None:
        return

    def _stop_impl(self) -> None:
        return

    def _post_stop(self) -> None:
        return

    def _get_spm(self):
        try:
            from trad_data.stock_pool_factory import get_configured_stock_pool_manager

            spm = get_configured_stock_pool_manager()
            if hasattr(spm, "is_initialized") and not spm.is_initialized:
                spm.initialize()
            return spm
        except Exception:
            return None

    def _try_get_cached_stock_pool_df(self) -> pd.DataFrame:
        """只读缓存：不触发构建/更新。"""
        spm = self._get_spm()
        if spm is None:
            return pd.DataFrame()

        cache = getattr(spm, "cache", None)
        if cache is None:
            return pd.DataFrame()

        try:
            cached = cache.get("stock_pool")
            if cached is None:
                return pd.DataFrame()
            if isinstance(cached, pd.DataFrame):
                return cached
            return pd.DataFrame()
        except Exception:
            return pd.DataFrame()

    def _try_load_stock_pool_last_meta(self) -> dict[str, Any] | None:
        """读取 StockPoolManager 最近一次生成的元数据（只读，不触发构建）。"""
        try:
            p = Path("runtime_data") / "stock_pool_last.json"
            if not p.exists():
                return None
            with p.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _build_or_update_stock_pool_df(self) -> pd.DataFrame:
        """显式构建/更新：可能慢、可能依赖外部数据能力。"""
        spm = self._get_spm()
        if spm is None:
            return pd.DataFrame()

        try:
            if hasattr(spm, "update_stock_pool"):
                return spm.update_stock_pool()
        except Exception:
            pass

        try:
            if hasattr(spm, "build_stock_pool"):
                return spm.build_stock_pool()
        except Exception:
            return pd.DataFrame()

        try:
            return spm.get_stock_pool()
        except Exception:
            return pd.DataFrame()

    def _get_stock_pool_context(self) -> dict[str, Any]:
        """获取基础股票池（Universe）的来源/配置上下文（只读）。"""
        ctx: dict[str, Any] = {}

        try:
            from config.unified_config_v2 import get_data_source_config

            dsc = get_data_source_config()
            source_priority = getattr(dsc, "source_priority", None)
            if isinstance(source_priority, dict):
                ctx["stock_basic_sources"] = list(source_priority.get("stock_basic") or [])
        except Exception:
            pass

        spm = self._get_spm()
        if spm is not None:
            cfg = getattr(spm, "config", None)
            if not isinstance(cfg, dict):
                cfg = getattr(spm, "_config", {})
            if isinstance(cfg, dict):
                ctx["stock_pool_config"] = dict(cfg.get("stock_pool") or {})

            data_loader = getattr(spm, "data_loader", None)
            ctx["data_loader_ready"] = data_loader is not None
            ctx["data_loader_methods"] = {
                "get_financial_reports": bool(getattr(data_loader, "get_financial_reports", None)) if data_loader else False,
                "get_market_cap": bool(getattr(data_loader, "get_market_cap", None)) if data_loader else False,
                "get_daily_data": bool(getattr(data_loader, "get_daily_data", None)) if data_loader else False,
                "get_latest_prices": bool(getattr(data_loader, "get_latest_prices", None)) if data_loader else False,
                "load_stock_basic": bool(getattr(data_loader, "load_stock_basic", None)) if data_loader else False,
            }

        return ctx

    def _try_load_json(self, path: Path) -> dict[str, Any] | None:
        try:
            if not path.exists():
                return None
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _load_candidate_generation_snapshot(self) -> dict[str, Any] | None:
        """读取 CandidateGeneration 落盘快照（只读真实事实）。"""
        root = Path("runtime_data")
        primary = root / "candidate_symbols_by_trader.json"
        data = self._try_load_json(primary)
        if data:
            data["_snapshot_path"] = str(primary)
            return data

        history_dir = root / "candidate_history"
        if not history_dir.exists():
            return None

        try:
            candidates = sorted(
                [p for p in history_dir.glob("*_candidate_symbols_by_trader*.json") if p.is_file()],
                key=lambda p: p.name,
                reverse=True,
            )
            for p in candidates:
                data = self._try_load_json(p)
                if data:
                    data["_snapshot_path"] = str(p)
                    return data
        except Exception:
            return None
        return None

    def _load_candidate_generation_shadow_snapshot(self) -> dict[str, Any] | None:
        """读取 CandidateGeneration shadow 落盘快照（只读真实事实）。"""
        root = Path("runtime_data") / "candidate_shadow"
        shadow = root / "candidate_symbols_by_trader.json"
        data = self._try_load_json(shadow)
        if data:
            data["_snapshot_path"] = str(shadow)
        return data

    def _render_candidate_snapshot(self, snapshot: dict[str, Any], *, title: str) -> None:
        st.subheader(title)
        snapshot_path = snapshot.get("_snapshot_path")
        if snapshot_path:
            st.caption(f"snapshot_path: `{snapshot_path}`")

        request = snapshot.get("request") if isinstance(snapshot.get("request"), dict) else {}
        as_of_date = request.get("as_of_date") or snapshot.get("base_trade_date") or "unknown"
        st.write(f"trade_date/as_of_date: `{as_of_date}`")

        universe_symbols = request.get("universe_symbols") if isinstance(request.get("universe_symbols"), list) else []
        st.metric("候选生成输入 Universe 数量（request.universe_symbols）", str(len(universe_symbols)))

        by_trader = snapshot.get("candidate_symbols_by_trader") if isinstance(snapshot.get("candidate_symbols_by_trader"), dict) else {}
        if not by_trader:
            st.info("快照中未包含 `candidate_symbols_by_trader`（可能当日未启用候选预收敛）。")
            return

        rows: list[dict[str, Any]] = []
        merged: list[str] = []
        seen: set[str] = set()
        for trader_type, symbols in sorted(by_trader.items(), key=lambda x: str(x[0])):
            syms = symbols if isinstance(symbols, list) else []
            rows.append({"trader_type": str(trader_type), "candidate_count": int(len(syms))})
            for s in syms:
                ss = str(s)
                if ss not in seen:
                    seen.add(ss)
                    merged.append(ss)

        st.metric("合并去重后的候选集合数量（按 trader 合并）", str(len(merged)))
        st.dataframe(pd.DataFrame(rows), use_container_width=True)

        st.subheader("候选集合预览（合并去重）")
        st.dataframe(pd.DataFrame({"symbol": merged[:200]}), use_container_width=True)

    def render_content(self) -> None:
        st.markdown("---")
        st.subheader("基础股票池（Universe）")
        st.caption("口径：Universe ≠ 已下载行情集合；本页仅展示真实数据。")
        st.markdown("### 口径说明（面向业务）")
        st.markdown(("""
- **可参与选股（Universe）**：用于生成候选与信号的基础集合；口径由 stock_pool 过滤条件决定。
- **可实际下单交易**：在 Universe 基础上，还需要通过可交易性与风控（例如停牌/涨跌停/交易权限/资金与仓位/TradeGate 等）。
""").strip())

        ctx = self._get_stock_pool_context()
        sp_cfg = ctx.get("stock_pool_config") if isinstance(ctx.get("stock_pool_config"), dict) else {}
        sources = ctx.get("stock_basic_sources") if isinstance(ctx.get("stock_basic_sources"), list) else []

        st.markdown("### 整体概览")
        meta = self._try_load_stock_pool_last_meta() or {}
        meta_count = int(meta.get("stock_count") or 0) if isinstance(meta, dict) else 0
        meta_ts = meta.get("generated_at") if isinstance(meta, dict) else None

        refresh = st.button("🔄 构建/刷新 Universe（写入缓存与运行态元数据）", use_container_width=True)
        if refresh:
            with st.spinner("正在构建/刷新 Universe..."):
                st.session_state["sp_df"] = self._build_or_update_stock_pool_df()
                st.session_state["sp_meta"] = self._try_load_stock_pool_last_meta() or meta

        if "sp_df" not in st.session_state:
            st.session_state["sp_df"] = self._try_get_cached_stock_pool_df()

        df = st.session_state.get("sp_df")
        if not isinstance(df, pd.DataFrame):
            df = pd.DataFrame()

        c1, c2 = st.columns([1, 1])
        with c1:
            st.metric("Universe（最近一次生成）", str(meta_count) if meta_count > 0 else "未知/未生成")
            if meta_ts:
                st.caption(f"generated_at: `{meta_ts}`")
        with c2:
            st.metric("Universe（当前缓存）", str(int(len(df))) if not df.empty else "缓存为空")

        st.markdown("### 过滤执行摘要（最近一次生成）")
        if isinstance(meta, dict) and meta:
            removed = meta.get("filter_removed_counts") if isinstance(meta.get("filter_removed_counts"), dict) else {}
            skipped = meta.get("filter_skipped") if isinstance(meta.get("filter_skipped"), dict) else {}
            coverage = meta.get("local_feature_coverage_ratio")

            if removed:
                st.markdown("- **已执行过滤步骤移除数量**")
                st.json(removed)
            else:
                st.markdown("- **已执行过滤步骤移除数量**：无（或尚未生成）。")

            if skipped:
                st.markdown("- **跳过的过滤步骤（缺字段/能力不足）**")
                st.json(skipped)
            else:
                st.markdown("- **跳过的过滤步骤**：无（或尚未生成）。")

            if coverage is not None:
                st.markdown(f"- **local_market_features 覆盖率**：`{coverage}`")

            for k in ["local_stock_daily_snapshot_yyyymmdd", "local_share_capital_snapshot_yyyymmdd"]:
                v = meta.get(k)
                if v:
                    st.markdown(f"- **{k}**：`{v}`")
        else:
            st.info("未找到运行态元数据：`runtime_data/stock_pool_last.json`（需先构建一次）。")

        st.markdown("### 来源说明")
        if sources:
            st.markdown("- **基础标的信息数据源优先级（stock_basic）**：")
            st.write([str(x) for x in sources])
        else:
            st.markdown("- **基础标的信息数据源优先级（stock_basic）**：未知（未读取到 source_priority 配置）")
        st.markdown("### 筛选条件（单一 Universe）")
        with st.expander("筛选条件说明", expanded=True):
            st.markdown(("""
- ST/*ST：`st_threshold=True` 时生效（优先 `is_st==0`；缺字段则按 `name` 包含 ST/*ST 推断）
- 上市状态/退市风险：优先使用 `list_status`（仅保留 `L`）；若缺失则尝试 `delist_date`；两者都缺失则跳过并可观测
- 连续亏损：`loss_threshold`（需要财务数据；缺能力则跳过并可观测）
- 流通市值：`float_cap_threshold`（单位：亿；缺能力则跳过并可观测）
- 日均成交额：`avg_volume_threshold`（单位：万元；缺能力则跳过并可观测）
- 最新股价：`price_threshold`（单位：元；缺能力则跳过并可观测）
""").strip())

        if sp_cfg:
            key_order = [
                "st_threshold",
                "loss_threshold",
                "float_cap_threshold",
                "avg_volume_threshold",
                "price_threshold",
                "delisting_risk",
                "update_frequency",
            ]
            shown = {k: sp_cfg.get(k) for k in key_order if k in sp_cfg}
            st.markdown(f"- **当前 stock_pool 配置（只读）**：`{shown}`")

        st.markdown("### 股票池预览")
        if df is None or df.empty:
            st.warning("股票池缓存为空：点击上方“构建/刷新 Universe”后再查看。")
        else:
            preferred_cols = [c for c in ["ts_code", "symbol", "name", "exchange", "market", "list_status", "delist_date", "is_hs"] if c in df.columns]
            st.dataframe((df[preferred_cols] if preferred_cols else df).head(200), use_container_width=True)

        st.markdown("---")
        st.subheader("当日实际参与选股（落盘事实）")
        st.caption("来源：每日工作流 CandidateGeneration 的落盘快照；若未生成则为空态（不猜测）。")

        snapshot = self._load_candidate_generation_snapshot()
        if snapshot:
            self._render_candidate_snapshot(snapshot, title="CandidateGeneration（生产快照）")
        else:
            st.info("未找到 CandidateGeneration 落盘快照：`runtime_data/candidate_symbols_by_trader.json`。")

        shadow = self._load_candidate_generation_shadow_snapshot()
        if shadow:
            with st.expander("Shadow 候选快照（如果启用）", expanded=False):
                self._render_candidate_snapshot(shadow, title="CandidateGeneration（shadow）")


def render_stock_pool_stats() -> None:
    page = StockPoolStatsPage()
    page.render_content()


__all__ = ["StockPoolStatsPage", "render_stock_pool_stats"]
