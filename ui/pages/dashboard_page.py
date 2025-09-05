"""
仪表盘页面（类化 + 方法拆分 + 通用组件 + 薄Facade）
- 对外仍保留 render_dashboard() 作为兼容入口
- 仅添加所需类与私有方法，不移除现有能力
"""

from __future__ import annotations

import logging
import time

from typing import Any

import pandas as pd
import streamlit as st

from ui.base_page import BasePage, GlobalServiceMixin

# 允许在服务缺失时回退到既有适配层（用户允许打破严格"仅注入服务"的约束，选择更稳健方案）
from ui.utils.data_adapter import (
    DashboardMetrics,
    get_dashboard_metrics,
    get_recent_trades,
    get_stock_pool_overview,
)

# 性能优化工具
from ui.utils.performance_optimizer import (
    cache_dataframe,
    measure_execution_time,
    optimize_dataframe_display,
)

# 沿用统一错误处理装饰器
from utils.error_handler import error_handler


class DashboardPage(BasePage):
    """仪表盘页面（类化实现）

    - 子渲染函数：指标区、股票池概览、最近交易
    - 通用UI组件：状态卡片、表格、告警、空态
    - 数据Facade：优先从注入服务读取；缺失则回退到全局适配层，统一空态处理
    """

    def __init__(self) -> None:
        super().__init__(page_id="dashboard", title="📊 交易仪表盘")

    # -----------------------------
    # 渲染主流程
    # -----------------------------
    @error_handler
    @measure_execution_time
    def render(self) -> None:
        start_time = time.time()

        st.title(self.title)
        # 顶部指标区
        self._render_metrics_section()
        # 股票池概览
        self._render_stock_pool_section()
        # 最近交易
        self._render_recent_trades_section()

        # 记录总渲染时间
        end_time = time.time()
        render_time = end_time - start_time
        self.record_performance_metric("total_render_time", render_time)

    # -----------------------------
    # 子渲染区域（单一职责）
    # -----------------------------
    def _render_metrics_section(self) -> None:
        """渲染顶部关键指标区（避免过长函数，职责单一）"""
        metrics = self._get_dashboard_metrics()
        display = metrics.to_display()

        col1, col2 = st.columns(2)
        with col1:
            # 状态卡片：今日收益、持仓市值
            self._ui_status_card(
                "今日收益", display["today_return"]["value"], display["today_return"]["delta"]
            )  # 百分比
            self._ui_status_card(
                "持仓市值", display["portfolio_value"]["value"], display["portfolio_value"]["delta"]
            )  # 金额

        with col2:
            # 状态卡片：今日交易、胜率
            self._ui_status_card(
                "今日交易", display["todays_trades"]["value"], display["todays_trades"]["delta"]
            )  # 笔数
            self._ui_status_card("胜率", display["win_rate"]["value"], display["win_rate"]["delta"])  # 百分比

    def _render_stock_pool_section(self) -> None:
        """渲染股票池概览区"""
        st.subheader("股票池概览")
        stock_df = self._get_stock_pool_overview()
        if stock_df is None or stock_df.empty:
            self._ui_empty_hint("暂无股票池数据，请先在数据管理页面导入或同步数据。")
            return
        self._ui_table(stock_df)

    def _render_recent_trades_section(self) -> None:
        """渲染最近交易区"""
        st.subheader("最近交易")
        trade_df = self._get_recent_trades()
        if trade_df is None or trade_df.empty:
            self._ui_empty_hint("暂无最近交易记录。")
            return
        self._ui_table(trade_df)

    # -----------------------------
    # 通用UI组件（内部复用，不引入新依赖）
    # -----------------------------
    def _ui_status_card(self, label: str, value: str, delta: str | None = None) -> None:
        """状态卡片（统一风格与复用）"""
        st.metric(label, value, delta)

    def _ui_table(self, df: pd.DataFrame) -> None:
        """数据表格展示（统一参数与样式）"""
        st.dataframe(df, use_container_width=True)

    def _ui_warning(self, text: str) -> None:
        """告警提示组件"""
        st.warning(text)

    def _ui_empty_hint(self, text: str) -> None:
        """空态提示组件"""
        st.info(text)

    # -----------------------------
    # 数据Facade（优先服务，其次适配层；空态安全）
    # -----------------------------
    @measure_execution_time
    def _get_dashboard_metrics(self) -> DashboardMetrics:
        """获取仪表盘指标（优先从服务读取，缺失时回退到适配层）"""
        # 记录开始时间
        start_time = time.time()

        # 检查页面缓存
        cached_metrics = self.get_cached_data("dashboard_metrics")
        if cached_metrics is not None and isinstance(cached_metrics, DashboardMetrics):
            # 记录性能指标（缓存命中）
            end_time = time.time()
            self.record_performance_metric("metrics_fetch_time_cached", end_time - start_time)
            return cached_metrics

        # 缓存未命中，尝试从服务容器读取
        svc = self._get_service("dashboard_metrics_provider")
        if callable(svc):
            try:
                data: dict[str, Any] = svc() or {}
                # 由适配层对象化，确保数据格式一致
                metrics = DashboardMetrics(
                    today_return_pct=data.get("today_return_pct"),
                    today_return_delta_pct=data.get("today_return_delta_pct"),
                    portfolio_value=data.get("portfolio_value"),
                    portfolio_value_delta=data.get("portfolio_value_delta"),
                    todays_trades=data.get("todays_trades"),
                    todays_trades_delta=data.get("todays_trades_delta"),
                    win_rate_pct=data.get("win_rate_pct"),
                    win_rate_delta_pct=data.get("win_rate_delta_pct"),
                )

                # 更新页面缓存
                self.cache_data("dashboard_metrics", metrics)

                # 记录性能指标
                end_time = time.time()
                self.record_performance_metric("metrics_fetch_time", end_time - start_time)

                return metrics
            except Exception as e:
                # 服务不可用或异常时，退回适配层
                logging.warning(f"Dashboard metrics service failed: {e}, falling back to adapter.")

        # 回退到既有适配层（内部已做空态保护与格式化）
        metrics = get_dashboard_metrics()

        # 更新页面缓存
        self.cache_data("dashboard_metrics", metrics)

        # 记录性能指标
        end_time = time.time()
        self.record_performance_metric("metrics_fetch_time", end_time - start_time)

        return metrics

    @measure_execution_time
    def _get_stock_pool_overview(self) -> pd.DataFrame:
        """获取股票池概览（优先服务，其次适配层）"""
        # 检查页面缓存
        cached_df = self.get_cached_data("stock_pool_overview")
        if cached_df is not None and isinstance(cached_df, pd.DataFrame) and not cached_df.empty:
            return cached_df

        # 缓存未命中，从服务获取
        svc = self._get_service("stock_pool_fetcher")
        if callable(svc):
            try:
                df = svc()
                if df is not None and isinstance(df, pd.DataFrame):
                    # 应用缓存和优化
                    df = cache_dataframe(df)
                    df = optimize_dataframe_display(df)
                    # 更新页面缓存
                    self.cache_data("stock_pool_overview", df)
                    return df
            except Exception as e:
                logging.warning(f"Stock pool service failed: {e}, falling back to adapter.")

        # 从适配层获取并应用缓存
        df = get_stock_pool_overview()
        df = cache_dataframe(df)
        df = optimize_dataframe_display(df)
        # 更新页面缓存
        self.cache_data("stock_pool_overview", df)
        return df

    @measure_execution_time
    def _get_recent_trades(self) -> pd.DataFrame:
        """获取最近交易（优先服务，其次适配层）"""
        # 检查页面缓存
        cached_df = self.get_cached_data("recent_trades")
        if cached_df is not None and isinstance(cached_df, pd.DataFrame) and not cached_df.empty:
            return cached_df

        # 缓存未命中，从服务获取
        svc = self._get_service("recent_trades_fetcher")
        if callable(svc):
            try:
                df = svc()
                if df is not None and isinstance(df, pd.DataFrame):
                    # 应用缓存和优化
                    df = cache_dataframe(df)
                    df = optimize_dataframe_display(df)
                    # 更新页面缓存
                    self.cache_data("recent_trades", df)
                    return df
            except Exception as e:
                self._ui_warning(f"服务异常: {e}")

        # 从适配层获取并应用缓存
        df = get_recent_trades()
        df = cache_dataframe(df)
        df = optimize_dataframe_display(df)
        # 更新页面缓存
        self.cache_data("recent_trades", df)
        return df

    def _get_trading_signals(self) -> pd.DataFrame | None:
        """获取交易信号（预留扩展位）"""
        svc = self._get_service("trading_signals_fetcher")
        if callable(svc):
            try:
                df = svc()
                if isinstance(df, pd.DataFrame):
                    return df
            except Exception:
                return None
        return None

    def _get_backtest_history(self) -> pd.DataFrame | None:
        """获取回测历史（预留扩展位）"""
        svc = self._get_service("backtest_history_fetcher")
        if callable(svc):
            try:
                df = svc()
                if isinstance(df, pd.DataFrame):
                    return df
            except Exception:
                return None
        return None

    def _get_training_status(self) -> dict[str, Any] | None:
        """获取训练状态（预留扩展位）"""
        svc = self._get_service("training_status_provider")
        if callable(svc):
            try:
                data = svc()
                if isinstance(data, dict):
                    return data
            except Exception:
                return None
        return None

    def _get_system_status(self) -> dict[str, Any] | None:
        """获取系统状态（预留扩展位）"""
        svc = self._get_service("system_status_provider")
        if callable(svc):
            try:
                data = svc()
                if isinstance(data, dict):
                    return data
            except Exception:
                return None
        return None

    # -----------------------------
    # 服务容器读取（兼容两种容器来源，保证一致性）
    # -----------------------------
    def _get_service(self, name: str) -> Any | None:
        """统一服务读取：优先使用 ui.service_container，其次使用 BasePage 全局容器
        - 这样既兼容测试注入（常见在 ui.service_container），也兼容 BasePage 的全局容器
        """
        # 1) ui.service_container（若存在）
        try:
            from ui.service_container import service_container as sc  # 延迟导入，避免循环依赖

            if getattr(sc, "has", None) and sc.has(name):
                return sc.get(name)
        except Exception as e:
            logging.debug(f"UI service container not found or failed: {e}")

        # 2) BasePage模块内的容器（通过全局方法访问）
        try:
            svc = GlobalServiceMixin.get_global_service(name)
            if svc is not None:
                return svc
        except Exception as e:
            logging.debug(f"Global service lookup failed for {name}: {e}")

        return None


# 兼容旧入口：保持对外方法名不变
@error_handler
def render_dashboard() -> None:
    page = DashboardPage()
    page.render()
