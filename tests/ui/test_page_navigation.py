"""测试页面导航和切换功能"""

from unittest.mock import MagicMock, patch

import streamlit as st

from ui.page_factory import PageFactory


# 测试页面导航渲染
def test_render_navigation():
    """测试导航栏渲染"""
    pf = PageFactory()

    # 模拟sidebar和button
    mock_sidebar = MagicMock()
    mock_button = MagicMock(return_value=False)

    with (
        patch("streamlit.sidebar", return_value=mock_sidebar),
        patch("streamlit.markdown"),
        patch("streamlit.button", mock_button),
        patch("streamlit.caption"),
        patch.object(pf, "get_current_page", return_value="dashboard"),
    ):
        pf.render_navigation()

        # 验证导航按钮创建
        # 每个页面应该创建一个按钮
        expected_calls = len(pf.get_available_pages())
        assert mock_button.call_count == expected_calls


# 测试页面切换功能
def test_page_switching():
    """测试页面切换功能"""
    pf = PageFactory()

    # 清理session_state
    st.session_state.clear()

    # 验证默认页面
    assert pf.get_current_page() == "dashboard"

    # 切换到数据管理页面
    pf.set_current_page("data_management")
    assert pf.get_current_page() == "data_management"
    assert st.session_state.get("current_page") == "data_management"

    # 切换到股票池统计页面
    pf.set_current_page("stock_pool_stats")
    assert pf.get_current_page() == "stock_pool_stats"
    assert st.session_state.get("current_page") == "stock_pool_stats"

    # 切换到不存在的页面应被忽略
    pf.set_current_page("non_existent_page")
    assert pf.get_current_page() == "stock_pool_stats"  # 保持原值
    assert st.session_state.get("current_page") == "stock_pool_stats"  # 保持原值


# 测试当前页面渲染
def test_render_current_page():
    """测试当前页面渲染"""
    pf = PageFactory()

    # 模拟渲染函数
    mock_render = MagicMock()
    pf._pages = {"test_page": mock_render}

    # 设置当前页面
    st.session_state["current_page"] = "test_page"

    # 测试渲染
    with patch("streamlit.error"), patch("streamlit.exception"), patch("streamlit.info"):
        pf.render_current_page()
        # 验证渲染函数被调用
        mock_render.assert_called_once()

    # 测试渲染不存在的页面
    st.session_state["current_page"] = "non_existent_page"
    with patch("streamlit.error") as mock_error, patch("streamlit.info") as mock_info:
        pf.render_current_page()
        # 验证错误提示
        mock_error.assert_called_once()
        mock_info.assert_called_once()


# 测试渲染函数异常处理
def test_render_exception_handling():
    """测试渲染函数异常处理"""
    pf = PageFactory()

    # 创建会抛出异常的渲染函数
    def failing_render():
        raise ValueError("测试异常")

    pf._pages = {"test_page": failing_render}
    st.session_state["current_page"] = "test_page"

    # 测试异常处理
    with patch("streamlit.error") as mock_error, patch("streamlit.exception") as mock_exception:
        pf.render_current_page()
        # 验证错误提示
        mock_error.assert_called_once()
        mock_exception.assert_called_once()


# 测试主入口函数
def test_main_entry_point():
    """测试主入口函数"""
    from dashboard import main

    with (
        patch("streamlit.set_page_config"),
        patch("ui.page_factory.page_factory.render_navigation") as mock_render_nav,
        patch("streamlit.title"),
        patch("streamlit.caption"),
        patch("ui.page_factory.page_factory.render_current_page") as mock_render_page,
    ):
        main()

        # 验证导航和页面渲染被调用
        mock_render_nav.assert_called_once()
        mock_render_page.assert_called_once()
