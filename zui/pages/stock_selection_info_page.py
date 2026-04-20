"""
文件路径：zui/pages/stock_selection_info_page.py
文件名：stock_selection_info_page.py
文件职责：
- 在 Web UI 中独立展示正式选股主链的当前事实；
- 把原来堆在系统概览里的“选股链路摘要 + StockSelector 配置”收口到单独页面；
- 只读展示，不触发任何写盘或训练。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from share.contracts.model_version_contracts import get_stock_selection_feature_set_lifecycle
from zui.base import ZBasePage
from zui.pages.system_overview_page import (
    _load_latest_stock_selection_snapshot,
    _load_stock_selector_registry,
    _resolve_effective_stock_selector_config,
    _try_read_json_dict,
)


def _safe_metric_text(value: Any, *, default: str = "N/A") -> str:
    text = str(value or "").strip()
    return text or default


def _style_fit_source_human(value: Any) -> str:
    source = str(value or "").strip().lower()
    if source == "supervised":
        return "监督学习影子证据"
    if not source:
        return "来源缺失"
    return f"非正式来源：{source}"


def _style_fit_status_human(value: Any) -> str:
    status = str(value or "").strip()
    mapping = {
        "supervised_shadow_trained": "监督式影子模型已训练完成",
        "supervised_shadow_pending_refresh": "监督式影子已绑定，等待正式选股刷新读板",
        "stale_previous_version_kept": "本次重训失败，继续沿用上一版成功影子",
        "missing_supervised_shadow_model": "当前缺少监督式影子模型",
        "missing_supervised_calibration": "当前缺少监督式分数标定",
    }
    return mapping.get(status, status or "状态缺失")


def _load_style_fit_artifact_summary(current_meta: dict[str, Any]) -> dict[str, Any]:
    raw = str(current_meta.get("style_fit_shadow_artifact_path") or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        return {}
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict) or not payload:
        return {}
    sample_weight_policy_by_trader = (
        payload.get("sample_weight_policy_by_trader")
        if isinstance(payload.get("sample_weight_policy_by_trader"), dict)
        else {}
    )
    return {
        "artifact_path": raw,
        "successful_traders": list(payload.get("successful_traders") or []),
        "sample_weight_policy_by_trader": dict(sample_weight_policy_by_trader),
    }


class StockSelectionInfoPage(ZBasePage):
    """正式选股主链信息页（只读事实）"""

    def __init__(self) -> None:
        super().__init__(page_name="stock_selection_info", title="🧾 选股信息")

    def _initialize_impl(self) -> None:
        return

    def _start_impl(self) -> None:
        return

    def _stop_impl(self) -> None:
        return

    def render_content(self) -> None:
        st.caption(
            "这页专门看正式选股主链。人话：先看这里，就能知道今天系统拿哪版选股模型、最近选股快照有没有出来、当前配置口径是什么。"
        )
        st.caption(
            "边界：只展示 `runtime_data` / `config` 的真实落盘事实；不触发训练、不触发切换、不猜测缺失数据。"
        )

        meta_universe = _try_read_json_dict(Path("runtime_data") / "stock_pool_last.json") or {}
        selection_last = _load_latest_stock_selection_snapshot() or {}
        eff_selector_cfg = _resolve_effective_stock_selector_config(env_tag="global")
        reg = _load_stock_selector_registry(env_tag="global")
        current = reg.get("current") if isinstance(reg.get("current"), dict) else {}
        current_meta = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}

        st.subheader("🎯 选股链路摘要（运行态事实）")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric(
                "Universe 最近规模",
                str(int(meta_universe.get("stock_count") or 0)) if meta_universe else "N/A",
            )
            if meta_universe.get("generated_at"):
                st.caption(f"generated_at: `{meta_universe.get('generated_at')}`")
        with c2:
            snapshot_day = (
                str(meta_universe.get("local_stock_daily_snapshot_yyyymmdd") or "N/A")
                if meta_universe
                else "N/A"
            )
            st.metric("Universe 快照日", snapshot_day)
        with c3:
            st.metric("正式选股版本", str(eff_selector_cfg.get("_version_id") or "N/A"))
            updated_at = str(current.get("updated_at") or "").strip()
            if updated_at:
                st.caption(f"updated_at: `{updated_at}`")
        with c4:
            stock_by_trader = selection_last.get("stock_selection_by_trader")
            trader_count = len(stock_by_trader) if isinstance(stock_by_trader, dict) else 0
            st.metric("最近选股快照(trader数)", str(trader_count) if trader_count else "N/A")
            if selection_last.get("_snapshot_path"):
                st.caption(f"path: `{selection_last.get('_snapshot_path')}`")

        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.metric("正式选股引擎", str(current_meta.get("selector_engine") or "N/A"))
        with t2:
            st.metric("训练 profile", str(current_meta.get("training_profile_id") or "N/A"))
        with t3:
            feature_set_version = str(current_meta.get("feature_set_version") or "N/A")
            st.metric("特征集版本", feature_set_version)
            lifecycle = get_stock_selection_feature_set_lifecycle(current_meta.get("feature_set_version"))
            st.caption(
                f"生命周期: `{str(lifecycle.get('lifecycle') or 'unknown')}`"
                f" / history_only={bool(lifecycle.get('history_only'))}"
            )
        with t4:
            st.metric("标签族版本", str(current_meta.get("label_family_version") or "N/A"))

        s1, s2, s3, s4 = st.columns(4)
        with s1:
            st.metric("风格影子来源", _safe_metric_text(current_meta.get("style_fit_source_mode")))
        with s2:
            st.metric("风格影子状态", _safe_metric_text(current_meta.get("style_fit_shadow_status")))
        with s3:
            st.metric("风格影子版本", _safe_metric_text(current_meta.get("style_fit_shadow_version_id")))
        with s4:
            st.metric("风格影子标签版", _safe_metric_text(current_meta.get("style_fit_shadow_label_version")))
            refreshed_at = _safe_metric_text(current_meta.get("style_fit_shadow_refreshed_at"), default="")
            if refreshed_at:
                st.caption(f"refreshed_at: `{refreshed_at}`")

        st.caption(
            "人话：当前正式选股已经把监督式 style_fit 以小权重混入 LGBM 主分；"
            "它不是新的下单主脑，但也不再只是纯解释层。"
        )
        st.caption(
            "当前来源说明："
            f"{_style_fit_source_human(current_meta.get('style_fit_source_mode'))}；"
            "当前状态说明："
            f"{_style_fit_status_human(current_meta.get('style_fit_shadow_status'))}。"
        )
        style_fit_artifact_path = _safe_metric_text(current_meta.get("style_fit_shadow_artifact_path"), default="")
        if style_fit_artifact_path:
            st.caption(f"style_fit_shadow_report: `{style_fit_artifact_path}`")
        artifact_summary = _load_style_fit_artifact_summary(current_meta)
        if artifact_summary:
            successful_traders = list(artifact_summary.get("successful_traders") or [])
            sample_weight_policy_by_trader = (
                artifact_summary.get("sample_weight_policy_by_trader")
                if isinstance(artifact_summary.get("sample_weight_policy_by_trader"), dict)
                else {}
            )
            if successful_traders:
                st.caption(
                    "当前正式 artifact 说明："
                    f"已绑定 `{len(successful_traders)}/4` 个 trader 模型，当前文件为 "
                    f"`{str(artifact_summary.get('artifact_path') or '')}`。"
                )
            explorer_weight_policy = str(sample_weight_policy_by_trader.get("explorer") or "").strip()
            if explorer_weight_policy:
                st.caption(
                    "当前 trader 训练权重说明："
                    f"`stable/trend/opportunistic=uniform_v1`；"
                    f"`explorer={explorer_weight_policy}`。"
                    "人话：修复探索型现在会更重点学习“错杀后修复”的历史样本。"
                )

        stock_by_trader = selection_last.get("stock_selection_by_trader")
        if isinstance(stock_by_trader, dict):
            rows: list[dict[str, Any]] = []
            for trader_type, item in stock_by_trader.items():
                if not isinstance(item, dict):
                    continue
                selected_symbols = item.get("selected_symbols")
                rows.append(
                    {
                        "trader_type": str(trader_type),
                        "selected_count": len(selected_symbols) if isinstance(selected_symbols, list) else 0,
                    }
                )
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("当前还没有最近选股快照。人话：这通常表示今天的选股结果还没生成，或本地还没有对应落盘文件。")

        st.subheader("🧩 StockSelector 配置（只读事实）")
        st.caption(
            "说明：base=`config/config.json`；overlay=`runtime_data/stock_selector_registry__*.json`；本页只读展示，不触发写入。"
        )
        cfg1, cfg2, cfg3 = st.columns(3)
        with cfg1:
            st.metric("env_tag", str(eff_selector_cfg.get("_env_tag") or "global"))
        with cfg2:
            st.metric(
                "version_id",
                str(eff_selector_cfg.get("_version_id") or "lgbm_ranker_formal_default"),
            )
        with cfg3:
            st.metric(
                "选股排序策略",
                str(eff_selector_cfg.get("moe_selection_score_strategy") or "weighted_average"),
            )

        with st.expander("查看 effective_config（JSON）", expanded=False):
            show = dict(eff_selector_cfg)
            show.pop("_env_tag", None)
            show.pop("_version_id", None)
            st.json(show)
