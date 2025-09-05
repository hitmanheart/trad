"""测试所有页面是否能正常加载"""

from unittest.mock import patch

import pytest
import streamlit as st

from ui.page_factory import PageFactory
from ui.pages import (
    AlertCenterPage,
    DashboardPage,
    DataManagementPage,
    NewsPolicyTrainingPage,
    StockPoolStatsPage,
    render_alert_center_page,
    render_dashboard,
    render_data_management,
    render_news_policy_training,
    show_stock_pool_stats,
)


# 测试所有页面类是否能正常实例化
def test_all_page_classes_instantiation():
    """测试所有页面类是否能正常实例化"""
    # 创建所有页面类的实例
    dashboard_page = DashboardPage()
    data_management_page = DataManagementPage()
    stock_pool_stats_page = StockPoolStatsPage()
    news_policy_training_page = NewsPolicyTrainingPage()
    alert_center_page = AlertCenterPage()

    # 验证页面ID和标题
    assert dashboard_page.page_id == "dashboard"
    assert data_management_page.page_id == "data_management"
    assert stock_pool_stats_page.page_id == "stock_pool_stats"
    assert news_policy_training_page.page_id == "news_policy_training"
    assert alert_center_page.page_id == "alert_center"

    # 验证所有页面都有render方法
    assert hasattr(dashboard_page, "render") and callable(dashboard_page.render)
    assert hasattr(data_management_page, "render") and callable(data_management_page.render)
    assert hasattr(stock_pool_stats_page, "render") and callable(stock_pool_stats_page.render)
    assert hasattr(news_policy_training_page, "render") and callable(news_policy_training_page.render)
    assert hasattr(alert_center_page, "render") and callable(alert_center_page.render)


# 测试所有页面的渲染函数是否可调用
def test_all_page_render_functions():
    """测试所有页面的渲染函数是否可调用"""
    # 验证所有渲染函数都是可调用的
    assert callable(render_dashboard)
    assert callable(render_data_management)
    assert callable(show_stock_pool_stats)
    assert callable(render_news_policy_training)
    assert callable(render_alert_center_page)


# 测试页面工厂是否正确注册所有页面
def test_page_factory_registers_all_pages():
    """测试页面工厂是否正确注册所有页面"""
    pf = PageFactory()
    pages_meta = pf.get_available_pages()

    # 验证所有页面都在可用页面列表中
    assert "dashboard" in pages_meta
    assert "data_management" in pages_meta
    assert "stock_pool_stats" in pages_meta
    assert "news_policy_training" in pages_meta
    assert "alert_center" in pages_meta

    # 验证所有页面都有对应的渲染函数
    for key in pages_meta.keys():
        render = pf.get_page(key)
        assert render is not None
        assert callable(render)


# 模拟Streamlit环境，测试页面渲染
@pytest.mark.parametrize(
    "page_class",
    [
        DashboardPage,
        DataManagementPage,
        StockPoolStatsPage,
        NewsPolicyTrainingPage,
        AlertCenterPage,
    ],
)
def test_page_render_with_mocked_streamlit(page_class):
    """使用模拟的Streamlit环境测试页面渲染"""
    # 模拟Streamlit函数
    with patch("streamlit.title"), patch("streamlit.header"), patch("streamlit.subheader"), patch(
        "streamlit.write"
    ), patch("streamlit.metric"), patch("streamlit.info"), patch("streamlit.warning"), patch("streamlit.error"), patch(
        "streamlit.success"
    ), patch("streamlit.dataframe"), patch("streamlit.tabs", return_value=[None, None, None]), patch(
        "streamlit.columns", return_value=[None, None, None]
    ):
        # 创建页面实例并调用渲染方法
        page = page_class()
        # 这里只测试渲染方法是否会抛出异常，不验证具体渲染结果
        page.render()
        # 如果没有抛出异常，则测试通过


# 测试页面工厂的页面切换功能
def test_page_factory_page_switching():
    """测试页面工厂的页面切换功能"""
    pf = PageFactory()

    # 清理session_state，确保默认值
    st.session_state.clear()
    assert pf.get_current_page() == "dashboard"

    # 测试切换到每个页面
    for page_key in pf.get_available_pages().keys():
        pf.set_current_page(page_key)
        assert pf.get_current_page() == page_key

    # 测试切换到不存在的页面应被忽略
    pf.set_current_page("__not_exists__")
    assert pf.get_current_page() != "__not_exists__"
