import types

import streamlit as st

from ui.page_factory import PageFactory


def test_page_factory_registers_dashboard():
    pf = PageFactory()
    pages_meta = pf.get_available_pages()
    assert "dashboard" in pages_meta

    render = pf.get_page("dashboard")
    assert isinstance(render, (types.FunctionType, types.BuiltinFunctionType))


def test_optional_pages_placeholder_registration():
    pf = PageFactory()

    # 这些模块当前项目中不存在，应以占位方式注册但可调用
    for key in ("data_management", "stock_pool_stats", "news_policy_training"):
        render = pf.get_page(key)
        assert render is not None
        assert callable(render)


def test_set_current_page_switching_and_guard():
    pf = PageFactory()

    # 清理 session_state，确保默认值
    st.session_state.clear()
    assert pf.get_current_page() == "dashboard"

    # 切换到存在的占位页面
    pf.set_current_page("data_management")
    assert pf.get_current_page() == "data_management"

    # 切换到不存在的页面应被忽略（保持原值）
    pf.set_current_page("__not_exists__")
    assert pf.get_current_page() == "data_management"
