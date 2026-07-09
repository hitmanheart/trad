"""文件路径: zui/pages/stock_pool_stats_page.py
文件名: stock_pool_stats_page.py
主要功能/职责: Web UI 页面 - 展示基础股票池（Universe）的来源与筛选口径，并展示当日 CandidateGeneration 落盘事实。
口径（强制）：
- Universe/基础股票池：选股链路会参与的基础候选集合（不是“已下载行情数据的股票集合”）。
- 仅展示可追溯的真实数据；不提供演示/模拟/硬编码业务数据。
- 单一 Universe：全项目仅保留一个口径；缺字段则跳过并可观测（见 runtime_data/stock_pool_last.json）。
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast, runtime_checkable

import pandas as pd
import streamlit as st

from zui.base import BasePage

if TYPE_CHECKING:
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


@runtime_checkable
class _UnifiedConfigV2Like(Protocol):
    def get_data_source_config(self) -> object: ...


@runtime_checkable
class _ResolveStockPoolManagerFactoryFn(Protocol):
    def __call__(self) -> StockPoolManagerFactoryLike: ...

try:
    _unified_config_v2: object | None = importlib.import_module("config.unified_config_v2")
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _unified_config_v2 = None

try:
    _stock_pool_factory_mod: object | None = importlib.import_module("trad_data.stock_pool_factory")
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _resolve_stock_pool_manager_factory: _ResolveStockPoolManagerFactoryFn | None = None
else:
    _resolver = getattr(_stock_pool_factory_mod, "resolve_stock_pool_manager_factory", None)
    _resolve_stock_pool_manager_factory = (
        cast(_ResolveStockPoolManagerFactoryFn, _resolver) if callable(_resolver) else None
    )

_FILTER_LABELS = {
    "st_filter": "ST/*ST 过滤",
    "loss_filter": "连续亏损过滤",
    "local_market_features": "本地行情特征准备",
    "float_cap_filter": "流通市值过滤",
    "avg_amount_filter": "日均成交额过滤",
    "price_filter": "最新价格过滤",
    "delisting_risk_filter": "退市风险过滤",
}

_FEATURE_LABELS = {
    "avg_amount_60d": "60日平均成交额",
    "close_latest": "最新收盘价",
    "return_20d": "20日涨跌幅",
    "volatility_20d": "20日波动率",
    "float_mv_billion": "流通市值",
    "trend_persistence_10d": "10日趋势延续度",
    "pullback_from_20d_high": "距离20日高点回撤",
    "structure_pullback_quality": "结构性回撤质量",
    "structure_distribution_risk_score": "结构性派发风险",
}

_CONFIG_LABELS = {
    "st_threshold": "过滤 ST/*ST",
    "loss_threshold": "连续亏损年数上限",
    "float_cap_threshold": "最低流通市值（亿元）",
    "avg_volume_threshold": "最低日均成交额（万元）",
    "price_threshold": "最低股价（元）",
    "delisting_risk": "过滤退市风险",
    "update_frequency": "自动更新间隔（分钟）",
}

_SOURCE_LABELS = {
    "local": "本地数据",
    "local_file": "本地文件",
    "tushare": "Tushare",
    "akshare": "AkShare",
    "baostock": "BaoStock",
    "efinance": "EFinance",
}


def _to_float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, int, float)):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if not isinstance(value, (float, str, bytes, bytearray)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


class StockPoolStatsPage(BasePage):
    """基础股票池（Universe）页面（真实数据）"""

    def __init__(self, metadata: JsonDict | None = None) -> None:
        super().__init__(page_name="stock_pool_stats", title="基础股票池")
        self.metadata = metadata or {}

    def _get_default_config(self) -> JsonDict:
        return {
            "page_name": "stock_pool_stats",
            "page_title": "基础股票池",
            "description": "展示 Universe 的来源/筛选口径，并展示当日 CandidateGeneration 落盘事实（仅真实数据）",
            "version": "2.0.0",
        }

    def _initialize(self, **kwargs) -> None:
        _ = kwargs

    def _validate_config_impl(self) -> None:
        return

    def _on_config_updated(self, config_updates: JsonDict) -> None:
        _ = config_updates

    def _perform_health_check(self) -> JsonDict:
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
            if _resolve_stock_pool_manager_factory is None:
                raise ImportError("trad_data.stock_pool_factory unavailable")

            spm = _resolve_stock_pool_manager_factory().get_stock_pool_manager(config_manager=None)
            if hasattr(spm, "is_initialized") and not spm.is_initialized:
                spm.initialize()
            return spm
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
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
        except (AttributeError, KeyError, TypeError, ValueError):
            return pd.DataFrame()

    def _try_load_stock_pool_last_meta(self) -> JsonDict | None:
        """读取 StockPoolManager 最近一次生成的元数据（只读，不触发构建）。"""
        try:
            p = Path("runtime_data") / "stock_pool_last.json"
            if not p.exists():
                return None
            with p.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return _dict_or_empty(data) if isinstance(data, dict) else None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def _build_or_update_stock_pool_df(self) -> pd.DataFrame:
        """显式构建/更新：可能慢、可能依赖外部数据能力。"""
        spm = self._get_spm()
        if spm is None:
            return pd.DataFrame()

        try:
            if hasattr(spm, "update_stock_pool"):
                return spm.update_stock_pool()
        except (RuntimeError, AttributeError, TypeError, ValueError):
            pass

        try:
            if hasattr(spm, "build_stock_pool"):
                return spm.build_stock_pool()
        except (RuntimeError, AttributeError, TypeError, ValueError):
            return pd.DataFrame()

        try:
            return spm.get_stock_pool()
        except (RuntimeError, AttributeError, TypeError, ValueError):
            return pd.DataFrame()

    def _get_stock_pool_context(self) -> JsonDict:
        """获取基础股票池（Universe）的来源/配置上下文（只读）。"""
        ctx: JsonDict = {}

        try:
            if _unified_config_v2 is None:
                raise ImportError("config.unified_config_v2 unavailable")
            if not isinstance(_unified_config_v2, _UnifiedConfigV2Like):
                raise ImportError("config.unified_config_v2 contract unavailable")

            dsc = _unified_config_v2.get_data_source_config()
            source_priority = getattr(dsc, "source_priority", None)
            if isinstance(source_priority, dict):
                ctx["stock_basic_sources"] = list(source_priority.get("stock_basic") or [])
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            pass

        spm = self._get_spm()
        if spm is not None:
            cfg = getattr(spm, "config", None)
            if not isinstance(cfg, dict):
                cfg = getattr(spm, "_config", {})
            if isinstance(cfg, dict):
                ctx["stock_pool_config"] = _dict_or_empty(cfg.get("stock_pool"))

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

    def _try_load_json(self, path: Path) -> JsonDict | None:
        try:
            if not path.exists():
                return None
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return _dict_or_empty(data) if isinstance(data, dict) else None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def _load_candidate_generation_snapshot(self) -> JsonDict | None:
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
        except OSError:
            return None
        return None

    def _load_candidate_generation_shadow_snapshot(self) -> JsonDict | None:
        """读取 CandidateGeneration shadow 落盘快照（只读真实事实）。"""
        root = Path("runtime_data") / "candidate_shadow"
        shadow = root / "candidate_symbols_by_trader.json"
        data = self._try_load_json(shadow)
        if data:
            data["_snapshot_path"] = str(shadow)
        return data

    def _label_for(self, key: str, mapping: dict[str, str]) -> str:
        return mapping.get(str(key), str(key))

    def _format_percent(self, value: object) -> str:
        number = _to_float_or_none(value)
        if number is None:
            return str(value)
        return f"{number * 100:.1f}%"

    def _format_skip_reason(self, reason: object) -> str:
        text = str(reason or "")
        if "missing local SSOT for financial reports" in text:
            return "本地财务报表数据不可用；为避免页面或调度临时联网请求，本次跳过连续亏损过滤。"
        if "missing" in text and "skip" in text:
            return "所需字段或数据能力缺失，本次跳过该过滤步骤。"
        return text or "未记录具体原因"

    def _render_filter_execution_summary(self, meta: JsonDict) -> None:
        removed = _dict_or_empty(meta.get("filter_removed_counts"))
        skipped = _dict_or_empty(meta.get("filter_skipped"))
        coverage = meta.get("local_feature_coverage_ratio")

        st.caption("这部分回答：最近一次生成基础股票池时，哪些规则实际删掉了股票，哪些规则因为缺数据被跳过。")

        if removed:
            rows = [
                {
                    "过滤步骤": self._label_for(key, _FILTER_LABELS),
                    "剔除股票数": _int_or_zero(value),
                    "原始字段": str(key),
                }
                for key, value in removed.items()
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("最近一次生成没有记录过滤剔除数量，可能尚未生成或旧产物未带该字段。")

        if skipped:
            st.markdown("**跳过的过滤步骤**")
            rows = [
                {
                    "过滤步骤": self._label_for(key, _FILTER_LABELS),
                    "业务含义": self._format_skip_reason(reason),
                    "原始字段": str(key),
                }
                for key, reason in skipped.items()
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.success("最近一次生成未记录跳过的过滤步骤。")

        if isinstance(coverage, dict) and coverage:
            st.markdown("**本地特征覆盖率**")
            rows = [
                {
                    "特征": self._label_for(key, _FEATURE_LABELS),
                    "覆盖率": self._format_percent(value),
                    "原始字段": str(key),
                }
                for key, value in coverage.items()
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        elif coverage is not None:
            st.markdown(f"**本地特征覆盖率**：`{coverage}`")

        snapshot_rows: JsonRows = []
        snapshot_labels = {
            "local_stock_daily_snapshot_yyyymmdd": "股票日行情快照日期",
            "local_share_capital_snapshot_yyyymmdd": "股本/流通市值快照日期",
        }
        for key, label in snapshot_labels.items():
            value = meta.get(key)
            if value:
                snapshot_rows.append({"项目": label, "日期": str(value), "原始字段": key})
        if snapshot_rows:
            st.dataframe(pd.DataFrame(snapshot_rows), use_container_width=True, hide_index=True)

        with st.expander("开发字段（原始 JSON，仅用于追溯）", expanded=False):
            st.json(
                {
                    "filter_removed_counts": removed,
                    "filter_skipped": skipped,
                    "local_feature_coverage_ratio": coverage,
                    "local_stock_daily_snapshot_yyyymmdd": meta.get("local_stock_daily_snapshot_yyyymmdd"),
                    "local_share_capital_snapshot_yyyymmdd": meta.get("local_share_capital_snapshot_yyyymmdd"),
                }
            )

    def _render_source_explanation(self, sources: list[object]) -> None:
        st.caption("这部分回答：基础股票池的基础标的信息优先从哪里读取；靠前的数据源优先使用。")
        if sources:
            rows = [
                {
                    "优先级": index,
                    "数据源": _SOURCE_LABELS.get(str(source), str(source)),
                    "原始值": str(source),
                }
                for index, source in enumerate(sources, start=1)
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("未读取到基础标的信息数据源优先级配置。")

    def _render_candidate_snapshot(self, snapshot: JsonDict, *, title: str) -> None:
        st.subheader(title)
        snapshot_path = snapshot.get("_snapshot_path")
        if snapshot_path:
            st.caption(f"来源文件：`{snapshot_path}`")

        request = _dict_or_empty(snapshot.get("request"))
        as_of_date = request.get("as_of_date") or snapshot.get("base_trade_date") or "unknown"
        st.write(f"交易日期 / 快照日期：`{as_of_date}`")

        universe_symbols = _list_or_empty(request.get("universe_symbols"))
        st.metric("候选生成输入股票数（request.universe_symbols）", str(len(universe_symbols)))

        by_trader = _dict_or_empty(snapshot.get("candidate_symbols_by_trader"))
        if not by_trader:
            st.info("快照中未包含 `candidate_symbols_by_trader`。人话：可能当天还没生成按 Trader 分组的候选结果。")
            return

        rows: JsonRows = []
        merged: list[str] = []
        seen: set[str] = set()
        for trader_type, symbols in sorted(by_trader.items(), key=lambda x: str(x[0])):
            syms = symbols if isinstance(symbols, list) else []
            rows.append({"trader_type": str(trader_type), "candidate_count": len(syms)})
            for s in syms:
                ss = str(s)
                if ss not in seen:
                    seen.add(ss)
                    merged.append(ss)

        st.metric("合并去重后的候选总数（按 Trader 合并）", str(len(merged)))
        st.dataframe(
            pd.DataFrame(rows).rename(columns={"trader_type": "Trader", "candidate_count": "候选数量"}),
            use_container_width=True,
        )

        st.subheader("候选股票预览（合并去重）")
        st.dataframe(pd.DataFrame({"股票代码（symbol）": merged[:200]}), use_container_width=True)

    def render_content(self) -> None:
        st.markdown("---")
        st.subheader("基础股票池")
        st.caption("口径：Universe ≠ 已下载行情集合；本页仅展示真实数据。")
        st.markdown("### 口径说明（面向业务）")
        st.markdown(("""
- **可参与选股（Universe）**：用于生成候选与信号的基础集合；口径由 stock_pool 过滤条件决定。
- **可实际下单交易**：在 Universe 基础上，还需要通过可交易性与风控（例如停牌/涨跌停/交易权限/资金与仓位/TradeGate 等）。
""").strip())

        ctx = self._get_stock_pool_context()
        sp_cfg = _dict_or_empty(ctx.get("stock_pool_config"))
        sources = _list_or_empty(ctx.get("stock_basic_sources"))

        st.markdown("### 整体概览")
        meta = self._try_load_stock_pool_last_meta() or {}
        meta_count = _int_or_zero(meta.get("stock_count"))
        meta_ts = meta.get("generated_at")

        st.caption(
            "本页只读：不提供“构建/刷新 Universe”按钮；Universe 由 DataUpdateScheduler 的 daily_workflow 自动生成，并写入 runtime_data/stock_pool_last.json。"
        )

        if "sp_df" not in st.session_state:
            st.session_state["sp_df"] = self._try_get_cached_stock_pool_df()

        df = st.session_state.get("sp_df")
        if not isinstance(df, pd.DataFrame):
            df = pd.DataFrame()

        c1, c2 = st.columns([1, 1])
        with c1:
            st.metric("Universe 最近一次生成规模", str(meta_count) if meta_count > 0 else "未知/未生成")
            if meta_ts:
                st.caption(f"生成时间：`{meta_ts}`")
        with c2:
            st.metric("页面当前缓存规模", str(int(len(df))) if not df.empty else "缓存为空")

        st.markdown("### 过滤执行摘要（最近一次生成）")
        if isinstance(meta, dict) and meta:
            self._render_filter_execution_summary(meta)
        else:
            st.info("未找到运行态元数据：`runtime_data/stock_pool_last.json`（需先构建一次）。")

        st.markdown("### 来源说明")
        self._render_source_explanation(sources)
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
            rows = [
                {
                    "配置项": _CONFIG_LABELS.get(str(key), str(key)),
                    "当前值": str(value),
                    "原始字段": str(key),
                }
                for key, value in shown.items()
            ]
            st.markdown("**当前 Universe 配置（stock_pool，只读）**")
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.markdown("### 股票池预览")
        if df is None or df.empty:
            st.warning("股票池缓存为空：尚未生成（请等待调度器生成后再查看）。")
        else:
            preferred_cols = [c for c in ["ts_code", "symbol", "name", "exchange", "market", "list_status", "delist_date", "is_hs"] if c in df.columns]
            st.dataframe((df[preferred_cols] if preferred_cols else df).head(200), use_container_width=True)

        st.markdown("---")
        st.subheader("当日实际参与选股（落盘事实）")
        st.caption("来源：每日工作流 CandidateGeneration 的落盘快照；若未生成则为空态（不猜测）。")

        snapshot = self._load_candidate_generation_snapshot()
        if snapshot:
            self._render_candidate_snapshot(snapshot, title="候选生成（CandidateGeneration，生产快照）")
        else:
            st.info("未找到 CandidateGeneration 落盘快照：`runtime_data/candidate_symbols_by_trader.json`。")

        shadow = self._load_candidate_generation_shadow_snapshot()
        if shadow:
            with st.expander("Shadow 候选快照（如果启用）", expanded=False):
                self._render_candidate_snapshot(shadow, title="候选生成（CandidateGeneration，Shadow）")


def render_stock_pool_stats() -> None:
    page = StockPoolStatsPage()
    page.render_content()


__all__ = ["StockPoolStatsPage", "render_stock_pool_stats"]
