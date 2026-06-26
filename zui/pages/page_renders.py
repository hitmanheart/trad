"""轻量级页面渲染函数

为每个页面提供轻量级的render函数，延迟实例化直到实际渲染时。
使用Streamlit的session_state缓存页面实例，避免重复初始化。
"""


import streamlit as st

from zinfra.logging import get_logger

logger = get_logger(__name__)


def render_data_management() -> None:
    """渲染数据管理页面"""
    from zui.pages.data_management_page import DataManagementPage

    # 使用session_state缓存页面实例
    cache_key = "page_instance_data_management"
    if cache_key not in st.session_state:
        logger.info("初始化数据管理页面实例")
        st.session_state[cache_key] = DataManagementPage()

    page = st.session_state[cache_key]
    page.render()


def render_stock_pool_stats() -> None:
    """渲染基础股票池（Universe）页面"""
    from zui.pages.stock_pool_stats_page import StockPoolStatsPage

    cache_key = "page_instance_stock_pool_stats"
    if cache_key not in st.session_state:
        logger.info("初始化基础股票池（Universe）页面实例")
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
    from zui.pages.backtest_training.btp_main import BacktestTrainingPage

    cache_key = "page_instance_backtest_training"
    if cache_key not in st.session_state:
        logger.info("初始化回测训练中心页面实例")
        st.session_state[cache_key] = BacktestTrainingPage()

    page = st.session_state[cache_key]
    page.render()


def render_rl_training_page() -> None:
    """渲染 RL 训练总览页面"""
    from zui.pages.rl_training_page import RlTrainingPage

    cache_key = "page_instance_rl_training_workspace"
    if cache_key not in st.session_state:
        logger.info("初始化 RL训练总览 页面实例")
        st.session_state[cache_key] = RlTrainingPage()

    page = st.session_state[cache_key]
    page.render()


def render_rl_research_page() -> None:
    """渲染 RL 研究专项页面"""
    from zui.pages.rl_research_page import RlResearchPage

    cache_key = "page_instance_rl_research"
    if cache_key not in st.session_state:
        logger.info("初始化 RL研究专项 页面实例")
        st.session_state[cache_key] = RlResearchPage()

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
    from zui.pages.alert_center_page_v2 import AlertCenterPageV2

    cache_key = "page_instance_alert_center"
    if cache_key not in st.session_state:
        logger.info("初始化告警中心页面实例")
        st.session_state[cache_key] = AlertCenterPageV2()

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

def render_system_introspection_page() -> None:
    """渲染系统内省页面"""
    from zui.pages.system_introspection_page import SystemIntrospectionPage

    cache_key = "page_instance_system_introspection"
    if cache_key not in st.session_state:
        logger.info("初始化系统内省页面实例")
        st.session_state[cache_key] = SystemIntrospectionPage()

    page = st.session_state[cache_key]
    page.render()


def render_tools_catalog_page() -> None:
    """渲染工具总览页面"""
    from zui.pages.tools_catalog_page import ToolsCatalogPage

    cache_key = "page_instance_tools_catalog"
    if cache_key not in st.session_state:
        logger.info("初始化工具总览页面实例")
        st.session_state[cache_key] = ToolsCatalogPage()

    page = st.session_state[cache_key]
    page.render()


def render_optional_capabilities_page() -> None:
    """渲染外挂能力看板页面"""
    from zui.pages.optional_capabilities_page import OptionalCapabilitiesPage

    cache_key = "page_instance_optional_capabilities"
    if cache_key not in st.session_state:
        logger.info("初始化 外挂能力看板 页面实例")
        st.session_state[cache_key] = OptionalCapabilitiesPage()

    page = st.session_state[cache_key]
    page.render()


def render_production_replay_page() -> None:
    """渲染生产对齐回放页面"""
    from zui.pages.production_replay_page import ProductionReplayPage

    cache_key = "page_instance_production_replay"
    if cache_key not in st.session_state:
        logger.info("初始化生产对齐回放页面实例")
        st.session_state[cache_key] = ProductionReplayPage()

    page = st.session_state[cache_key]
    page.render()


def render_stock_selection_quality_page() -> None:
    """渲染 ICIR 选股质量页面"""
    from zui.pages.stock_selection_quality_page import StockSelectionQualityPage

    cache_key = "page_instance_stock_selection_quality"
    if cache_key not in st.session_state:
        logger.info("初始化 ICIR 选股质量页面实例")
        st.session_state[cache_key] = StockSelectionQualityPage()

    page = st.session_state[cache_key]
    page.render()


def render_profit_path_diagnostics_page() -> None:
    """渲染赚钱诊断页面"""
    from zui.pages.profit_path_diagnostics_page import ProfitPathDiagnosticsPage

    cache_key = "page_instance_profit_path_diagnostics"
    if cache_key not in st.session_state:
        logger.info("初始化 赚钱诊断 页面实例")
        st.session_state[cache_key] = ProfitPathDiagnosticsPage()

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


def render_trade_switches() -> None:
    """渲染交易固定策略状态（只读面板）页面"""
    from zui.pages.trade_switches_page import TradeSwitchesPage

    cache_key = "page_instance_trade_switches"
    if cache_key not in st.session_state:
        logger.info("初始化 交易固定策略状态 面板页面实例")
        st.session_state[cache_key] = TradeSwitchesPage()

    page = st.session_state[cache_key]
    page.render()


def render_manual_review() -> None:
    """渲染人工审核中心（提示聚合页）"""
    from zui.pages.manual_review_page import ManualReviewPage

    cache_key = "page_instance_manual_review"
    if cache_key not in st.session_state:
        logger.info("初始化人工审核中心页面实例")
        st.session_state[cache_key] = ManualReviewPage()

    page = st.session_state[cache_key]
    page.render()


def render_trade_gate_review() -> None:
    """渲染 TradeGate 审核详情页（从人工审核中心跳转）"""
    from zui.pages.trade_gate_review_page import TradeGateReviewPage

    cache_key = "page_instance_trade_gate_review"
    if cache_key not in st.session_state:
        logger.info("初始化 TradeGate 审核详情页实例")
        st.session_state[cache_key] = TradeGateReviewPage()

    page = st.session_state[cache_key]
    page.render()


def render_market_env_review() -> None:
    """渲染 MarketEnv 回滚审批详情页（从人工审核中心跳转）"""
    from zui.pages.market_env_review_page import MarketEnvReviewPage

    cache_key = "page_instance_market_env_review"
    if cache_key not in st.session_state:
        logger.info("初始化 MarketEnv 回滚审批详情页实例")
        st.session_state[cache_key] = MarketEnvReviewPage()

    page = st.session_state[cache_key]
    page.render()

def render_promotion_review() -> None:
    """渲染 TradingPlan 晋升证据审核详情页（从人工审核中心跳转）"""
    from zui.pages.promotion_review_page import PromotionReviewPage

    cache_key = "page_instance_promotion_review"
    if cache_key not in st.session_state:
        logger.info("初始化 TradingPlan 晋升证据审核详情页实例")
        st.session_state[cache_key] = PromotionReviewPage()

    page = st.session_state[cache_key]
    page.render_content()


def render_stock_selection_info() -> None:
    """渲染选股信息页面"""
    from zui.pages.stock_selection_info_page import StockSelectionInfoPage

    cache_key = "page_instance_stock_selection_info"
    if cache_key not in st.session_state:
        logger.info("初始化选股信息页面实例")
        st.session_state[cache_key] = StockSelectionInfoPage()

    page = st.session_state[cache_key]
    page.render()


def render_cloud_review_settings() -> None:
    """渲染云端归因设置页"""
    from zui.pages.cloud_review_settings_page import CloudReviewSettingsPage

    cache_key = "page_instance_cloud_review_settings"
    if cache_key not in st.session_state:
        logger.info("初始化 云端归因设置 页面实例")
        st.session_state[cache_key] = CloudReviewSettingsPage()

    page = st.session_state[cache_key]
    page.render()


