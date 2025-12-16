"""轻量级页面渲染函数

为每个页面提供轻量级的render函数，延迟实例化直到实际渲染时。
使用Streamlit的session_state缓存页面实例，避免重复初始化。
"""

import logging

import streamlit as st

logger = logging.getLogger(__name__)


def render_data_management() -> None:
    """渲染数据管理页面"""
    from zui.pages.data_management_page import DataManagementPage

    # 使用session_state缓存页面实例
    cache_key = "page_instance_data_management"
    if cache_key not in st.session_state:
        logger.info("初始化数据管理页面实例")
        st.session_state[cache_key] = DataManagementPage()

    page = st.session_state[cache_key]
    page.render_content()


def render_stock_pool_stats() -> None:
    """渲染股票池统计页面"""
    from zui.pages.stock_pool_stats_page import StockPoolStatsPage

    cache_key = "page_instance_stock_pool_stats"
    if cache_key not in st.session_state:
        logger.info("初始化股票池统计页面实例")
        st.session_state[cache_key] = StockPoolStatsPage()

    page = st.session_state[cache_key]
    page.render_content()


def render_news_policy_training() -> None:
    """渲染新闻政策训练页面"""
    from zui.pages.news_policy_training_page import NewsPolicyTrainingPage

    cache_key = "page_instance_news_policy_training"
    if cache_key not in st.session_state:
        logger.info("初始化新闻政策训练页面实例")
        st.session_state[cache_key] = NewsPolicyTrainingPage()

    page = st.session_state[cache_key]
    page.render()


def render_backtest_training() -> None:
    """渲染回测训练中心页面"""
    from zui.pages.backtest_training_page import BacktestTrainingPage

    cache_key = "page_instance_backtest_training"
    if cache_key not in st.session_state:
        logger.info("初始化回测训练中心页面实例")
        st.session_state[cache_key] = BacktestTrainingPage()

    page = st.session_state[cache_key]
    page.render()


def render_system_overview() -> None:
    """渲染系统概览页面"""
    from zui.pages.system_overview_page import SystemOverviewPage

    cache_key = "page_instance_system_overview"
    if cache_key not in st.session_state:
        logger.info("初始化系统概览页面实例")
        st.session_state[cache_key] = SystemOverviewPage()

    page = st.session_state[cache_key]
    page.render()


def render_background_service() -> None:
    """渲染后台服务管理页面"""
    from zui.pages.background_service_page import BackgroundServicePage

    cache_key = "page_instance_background_service"
    if cache_key not in st.session_state:
        logger.info("初始化后台服务管理页面实例")
        st.session_state[cache_key] = BackgroundServicePage()

    page = st.session_state[cache_key]
    page.render_content()


def render_alert_center() -> None:
    """渲染告警中心页面"""
    from zui.pages.alert_center_page import AlertCenterPage

    cache_key = "page_instance_alert_center"
    if cache_key not in st.session_state:
        logger.info("初始化告警中心页面实例")
        st.session_state[cache_key] = AlertCenterPage()

    page = st.session_state[cache_key]
    page.render_content()


def render_evolution_monitoring() -> None:
    """渲染进化监控页面"""
    from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage

    cache_key = "page_instance_evolution_monitoring"
    if cache_key not in st.session_state:
        logger.info("初始化进化监控页面实例")
        st.session_state[cache_key] = EvolutionMonitoringPage()

    page = st.session_state[cache_key]
    page.render()


def render_opponent_analyzer_dashboard() -> None:
    """渲染对手分析仪表盘页面"""
    from zui.pages.opponent_analyzer_dashboard import OpponentAnalyzerDashboard

    cache_key = "page_instance_opponent_analyzer"
    if cache_key not in st.session_state:
        logger.info("初始化对手分析仪表盘页面实例")
        st.session_state[cache_key] = OpponentAnalyzerDashboard()

    page = st.session_state[cache_key]
    page.render()


def render_system_introspection_page() -> None:
    """渲染系统内省页面"""
    from zui.pages.system_introspection_page import SystemIntrospectionPage

    cache_key = "page_instance_system_introspection"
    if cache_key not in st.session_state:
        logger.info("初始化系统内省页面实例")
        st.session_state[cache_key] = SystemIntrospectionPage()

    page = st.session_state[cache_key]
    page.render()


def render_trading_plan() -> None:
    """渲染交易计划页面"""
    from zui.pages.trading_plan_page import TradingPlanPage

    cache_key = "page_instance_trading_plan"
    if cache_key not in st.session_state:
        logger.info("初始化交易计划页面实例")
        st.session_state[cache_key] = TradingPlanPage()

    page = st.session_state[cache_key]
    page.render()
