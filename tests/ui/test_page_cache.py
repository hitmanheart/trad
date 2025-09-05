"""测试页面缓存机制"""

import pandas as pd
import streamlit as st

from ui.base_page import BasePage
from ui.utils.page_cache_manager import PageCacheManager


# 创建测试用的页面类
class TestPage(BasePage):
    """测试用页面类"""

    def __init__(self):
        super().__init__("test_page", "Test Page")

    def render(self):
        """渲染页面"""
        pass


# 测试页面缓存管理器初始化
def test_page_cache_manager_init():
    """测试页面缓存管理器初始化"""
    cache_manager = PageCacheManager()
    assert cache_manager.cache_ttl == 3600
    assert cache_manager.cache_stats == {}


# 测试页面数据缓存和获取
def test_page_data_cache_and_get():
    """测试页面数据缓存和获取"""
    # 清理session_state
    st.session_state.clear()

    cache_manager = PageCacheManager()

    # 缓存数据
    test_data = {"key": "value"}
    cache_manager.cache_page_data("test_page", "test_data", test_data)

    # 获取缓存数据
    cached_data = cache_manager.get_page_data("test_page", "test_data")
    assert cached_data == test_data

    # 验证缓存统计
    stats = cache_manager.get_cache_stats()
    assert "test_page" in stats
    assert "test_data" in stats["test_page"]
    assert stats["test_page"]["test_data"]["hits"] == 1


# 测试页面缓存过期
def test_page_cache_expiration():
    """测试页面缓存过期"""
    # 清理session_state
    st.session_state.clear()

    # 创建短期缓存管理器
    cache_manager = PageCacheManager(cache_ttl=0)  # 立即过期

    # 缓存数据
    test_data = {"key": "value"}
    cache_manager.cache_page_data("test_page", "test_data", test_data)

    # 获取缓存数据（应该过期）
    cached_data = cache_manager.get_page_data("test_page", "test_data")
    assert cached_data is None

    # 验证缓存统计
    stats = cache_manager.get_cache_stats()
    assert stats["test_page"]["test_data"]["misses"] >= 1


# 测试清除页面缓存
def test_clear_page_cache():
    """测试清除页面缓存"""
    # 清理session_state
    st.session_state.clear()

    cache_manager = PageCacheManager()

    # 缓存多个数据
    cache_manager.cache_page_data("test_page", "data1", "value1")
    cache_manager.cache_page_data("test_page", "data2", "value2")

    # 清除特定数据缓存
    cache_manager.clear_page_cache("test_page", "data1")

    # 验证缓存状态
    assert cache_manager.get_page_data("test_page", "data1") is None
    assert cache_manager.get_page_data("test_page", "data2") == "value2"

    # 清除页面所有缓存
    cache_manager.clear_page_cache("test_page")

    # 验证缓存状态
    assert cache_manager.get_page_data("test_page", "data2") is None


# 测试清除所有缓存
def test_clear_all_cache():
    """测试清除所有缓存"""
    # 清理session_state
    st.session_state.clear()

    cache_manager = PageCacheManager()

    # 缓存多个页面的数据
    cache_manager.cache_page_data("page1", "data1", "value1")
    cache_manager.cache_page_data("page2", "data2", "value2")

    # 清除所有缓存
    cache_manager.clear_all_cache()

    # 验证缓存状态
    assert cache_manager.get_page_data("page1", "data1") is None
    assert cache_manager.get_page_data("page2", "data2") is None
    assert cache_manager.get_cache_stats() == {}


# 测试DataFrame缓存
def test_dataframe_cache():
    """测试DataFrame缓存"""
    # 清理session_state
    st.session_state.clear()

    cache_manager = PageCacheManager()

    # 创建测试DataFrame
    df = pd.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})

    # 缓存DataFrame
    cache_manager.cache_dataframe("test_page", "test_df", df)

    # 获取缓存的DataFrame
    cached_df = cache_manager.get_dataframe("test_page", "test_df")

    # 验证DataFrame
    assert cached_df is not None
    assert isinstance(cached_df, pd.DataFrame)
    assert cached_df.equals(df)


# 测试BasePage缓存集成
def test_base_page_cache_integration():
    """测试BasePage缓存集成"""
    # 清理session_state
    st.session_state.clear()

    # 创建测试页面
    page = TestPage()

    # 缓存数据
    test_data = {"key": "value"}
    page.cache_data("test_data", test_data)

    # 获取缓存数据
    cached_data = page.get_cached_data("test_data")
    assert cached_data == test_data

    # 清除缓存
    page.clear_cache("test_data")
    assert page.get_cached_data("test_data") is None

    # 获取缓存统计
    stats = page.get_cache_stats()
    assert isinstance(stats, dict)
