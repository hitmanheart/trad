"""股票池统计页面（真实数据版）

目标：
- 仅展示可追溯的真实数据；不提供演示/模拟/硬编码业务数据。
- 当真实数据不可用时，显式提示并返回空态。
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from zui.base import BasePage


class StockPoolStatsPage(BasePage):
    """股票池统计页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        super().__init__(page_name="stock_pool_stats", title="股票池统计")
        self.metadata = metadata or {}

    def _get_default_config(self) -> dict[str, Any]:
        return {
            "page_name": "stock_pool_stats",
            "page_title": "股票池统计",
            "description": "股票池数据统计和分析（仅真实数据）",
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

    def _get_stock_pool_df(self, *, force_refresh: bool = False) -> pd.DataFrame:
        """获取股票池 DataFrame（真实数据）。"""
        try:
            from trad_data.stock_pool_factory import get_configured_stock_pool_manager

            spm = get_configured_stock_pool_manager()
            if force_refresh:
                try:
                    return spm.update_stock_pool(lightweight=True)
                except Exception:
                    # If update is unavailable, fall back to get_stock_pool
                    pass
            return spm.get_stock_pool(lightweight=True)
        except Exception:
            return pd.DataFrame()

    def render_content(self) -> None:
        st.markdown("---")
        st.subheader("📈 股票池统计")

        col1, col2 = st.columns([1, 2])
        with col1:
            force_refresh = st.button("🔄 刷新股票池", use_container_width=True)
        with col2:
            st.caption("仅展示真实数据；已移除演示/模拟/硬编码业务数据")

        df = self._get_stock_pool_df(force_refresh=force_refresh)
        if df is None or getattr(df, "empty", True):
            st.warning("暂无可用股票池数据。请先完成数据准备/下载，并确保 StockPoolManager 可用。")
            return

        # Basic metrics
        total = int(len(df))
        st.metric("股票数量", str(total))

        # Show key columns if present
        preferred_cols = [c for c in ["ts_code", "symbol", "name", "exchange", "market"] if c in df.columns]
        if not preferred_cols:
            st.info("股票池数据缺少常用字段（ts_code/symbol/name/exchange/market），仅展示原始表格。")
            st.dataframe(df.head(200), use_container_width=True)
            return

        st.subheader("📋 股票池预览")
        st.dataframe(df[preferred_cols].head(200), use_container_width=True)


def render_stock_pool_stats() -> None:
    page = StockPoolStatsPage()
    page.render_content()


__all__ = ["StockPoolStatsPage", "render_stock_pool_stats"]
