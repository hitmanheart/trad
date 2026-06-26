from zinfra.logging import get_logger

# 文件路径：zui/pages/data_management_page_modules/news_tab_renderer.py
# 文件名：news_tab_renderer.py
# 主要功能：数据管理页的新闻/政策 Tab（只读；不生成演示/模拟/硬编码业务数据）

"""新闻管理标签页渲染器

本模块只提供只读信息与“如何接入真实抓取链路”的提示：
- 不生成任何演示/模拟/硬编码业务数据；
- 不提供伪进度条/伪历史记录；
- 后续若接入真实 downloader，可在此处打开按钮与进度展示。
"""


import streamlit as st

_module_logger = get_logger(__name__)


def render_news_tab(page_instance: object) -> None:
    """渲染新闻/政策数据 Tab（只读）。

    Args:
        page_instance: DataManagementPage 实例（当前不依赖其具体属性）
    """
    _ = page_instance
    try:
        st.subheader("📰 新闻/政策数据")
        st.caption("仅展示可追溯的真实状态；抓取/下载功能需接入真实数据源后才启用。")

        with st.expander("🔌 数据源状态（只读）", expanded=True):
            st.info("尚未接入数据源健康检查/连通性探测。当前状态：未知。")

        st.markdown("---")
        with st.expander("🚀 数据抓取（未启用）", expanded=True):
            st.info("已移除模拟抓取与伪进度条/伪历史记录，避免误导。")
            st.caption("如需启用，请接入真实 NewsDataDownloader/PolicyDataDownloader，并在此处打开按钮与进度展示。")

    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        _module_logger.error("渲染新闻管理标签页失败: %s", e, exc_info=True)
        st.error(f"新闻管理显示失败: {e!s}")
