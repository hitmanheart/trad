"""文件路径: zui/pages/stock_pool_stats_page.py
文件名: stock_pool_stats_page.py
主要功能/职责: Web UI 页面 - 展示基础股票池（Universe）的来源与筛选口径，并展示当日选股候选落盘事实。

口径（强制）：
- 本页面展示的是“选股/交易链路会参与的基础标的候选集合（Universe）”，不是“已下载行情数据的股票集合”；
- 仅展示可追溯的真实数据；不提供演示/模拟/硬编码业务数据；
- 对“完整模式股票池”不做隐式重计算：默认只读缓存；只有用户显式点击按钮才尝试构建（可能慢/依赖外部数据能力）。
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
            "version": "1.0.0",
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

    def _try_get_cached_stock_pool_df(self, *, lightweight: bool) -> pd.DataFrame:
        """只读缓存：不触发构建/更新。"""
        spm = self._get_spm()
        if spm is None:
            return pd.DataFrame()

        cache = getattr(spm, "cache", None)
        if cache is None:
            return pd.DataFrame()

        cache_key = "stock_pool_lightweight" if lightweight else "stock_pool_full"
        try:
            cached = cache.get(cache_key)
            if cached is None:
                return pd.DataFrame()
            if isinstance(cached, pd.DataFrame):
                return cached
            return pd.DataFrame()
        except Exception:
            return pd.DataFrame()

    def _build_or_update_stock_pool_df(self, *, lightweight: bool) -> pd.DataFrame:
        """显式构建/更新：可能慢、可能依赖外部数据能力。"""
        spm = self._get_spm()
        if spm is None:
            return pd.DataFrame()

        try:
            if hasattr(spm, "update_stock_pool"):
                return spm.update_stock_pool(lightweight=lightweight)
        except Exception:
            pass

        try:
            if hasattr(spm, "build_stock_pool"):
                return spm.build_stock_pool(lightweight=lightweight)
        except Exception:
            return pd.DataFrame()

        try:
            return spm.get_stock_pool(lightweight=lightweight)
        except Exception:
            return pd.DataFrame()

    def _get_stock_pool_context(self) -> dict[str, Any]:
        """获取基础股票池（Universe）的来源/配置上下文（只读，失败返回空）。"""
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

        by_trader = (
            snapshot.get("candidate_symbols_by_trader")
            if isinstance(snapshot.get("candidate_symbols_by_trader"), dict)
            else {}
        )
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

        ctx = self._get_stock_pool_context()
        sp_cfg = ctx.get("stock_pool_config") if isinstance(ctx.get("stock_pool_config"), dict) else {}
        sources = ctx.get("stock_basic_sources") if isinstance(ctx.get("stock_basic_sources"), list) else []

        st.markdown("### 整体概览")

        col_a, col_b = st.columns([1, 1])
        with col_a:
            refresh_light = st.button("🔄 刷新轻量模式（快）", use_container_width=True)
        with col_b:
            build_full = st.button("🧱 尝试构建完整模式（可能慢）", use_container_width=True)

        if refresh_light:
            df_light = self._build_or_update_stock_pool_df(lightweight=True)
        else:
            df_light = self._try_get_cached_stock_pool_df(lightweight=True)

        if df_light is None or df_light.empty:
            # 轻量模式默认允许自动构建（相对快且不依赖大量历史数据）
            df_light = self._build_or_update_stock_pool_df(lightweight=True)


        if build_full:
            df_full = self._build_or_update_stock_pool_df(lightweight=False)
        else:
            df_full = self._try_get_cached_stock_pool_df(lightweight=False)

        light_count = int(len(df_light)) if df_light is not None and not df_light.empty else 0
        full_count = int(len(df_full)) if df_full is not None and not df_full.empty else 0

        c1, c2 = st.columns([1, 1])
        with c1:
            st.metric("轻量模式股票池数量", str(light_count))
        with c2:
            if full_count > 0:
                st.metric("完整模式股票池数量", str(full_count))
            else:
                st.metric("完整模式股票池数量", "未生成/缓存为空")

        st.markdown("### 来源说明")
        if sources:
            st.markdown("- **基础标的信息数据源优先级（stock_basic）**：")
            st.write([str(x) for x in sources])
        else:
            st.markdown("- **基础标的信息数据源优先级（stock_basic）**：未知（未读取到 source_priority 配置）")

        st.markdown("### 筛选条件")

        with st.expander("轻量模式筛选条件（当前选股链路默认更可能依赖它）", expanded=False):
            st.markdown(
                "- ST/*ST：`st_threshold=True` 时生效（优先 `is_st==0`；缺字段则按 `name` 包含 ST/*ST 推断）\n"
                "- 退市风险：`delisting_risk=True` 且存在 `delist_date` 字段时生效（仅保留 `delist_date` 为空的标的）"
            )

        with st.expander("完整模式筛选条件（需要更多数据能力；本页默认不隐式计算）", expanded=False):
            st.markdown(
                "- 轻量模式全部过滤 + 额外过滤（需要数据支持）：\n"
                "  - 连续亏损：`loss_threshold`（需要财务数据）\n"
                "  - 流通市值：`float_cap_threshold`（单位：亿，需要市值数据）\n"
                "  - 日均成交额：`avg_volume_threshold`（单位：万元，需要近 60 天日线）\n"
                "  - 最新股价：`price_threshold`（单位：元，需要最新价格）"
            )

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

        st.markdown("### Universe 预览")
        if df_light is None or df_light.empty:
            st.warning("轻量模式股票池为空：请先确保 StockPoolManager 可用，并具备基础标的信息来源。")
        else:
            preferred_cols = [c for c in ["ts_code", "symbol", "name", "exchange", "market"] if c in df_light.columns]
            if not preferred_cols:
                st.dataframe(df_light.head(200), use_container_width=True)
            else:
                st.dataframe(df_light[preferred_cols].head(200), use_container_width=True)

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
