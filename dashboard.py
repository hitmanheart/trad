"""Streamlit 入口：简化且稳健的 Dashboard

- 负责渲染导航与当前页面
- 避免复杂路径与外部依赖导致的启动失败
- 自动启动后台服务管理器
"""

import logging

import streamlit as st
from zservices.services.background_service_manager import get_service_manager

from zui.page_factory import page_factory

logger = logging.getLogger(__name__)


def initialize_services():
    """初始化后台服务"""
    try:
        # 启动事件系统
        from zservices.events import UnifiedQueueProcessor

        processor = UnifiedQueueProcessor.get_instance()
        if processor and not processor.is_running():
            processor.start()
            logger.info("统一事件处理器已启动")

        # 获取服务管理器实例
        service_manager = get_service_manager()

        # 启动所有自动启动的服务
        service_manager.start_all_auto_services()

        logger.info("后台服务管理器已启动")
        return True
    except Exception as e:
        logger.error(f"启动后台服务失败: {e}")
        return False


def main() -> None:
    """应用主函数：渲染导航与当前页面"""
    st.set_page_config(page_title="量化交易仪表盘", page_icon="📊", layout="wide")

    # 初始化后台服务（仅在首次运行时）
    if "services_initialized" not in st.session_state:
        with st.spinner("正在启动后台服务..."):
            success = initialize_services()
            st.session_state.services_initialized = success
            if success:
                st.success("后台服务启动成功", icon="✅")
            else:
                st.error("后台服务启动失败，部分功能可能不可用", icon="❌")

    # 左侧导航
    page_factory.render_navigation()

    # 顶部标题区
    st.title("📊 仪表盘")
    st.caption("量化系统运行态监控与操作入口")

    # 渲染当前页面
    page_factory.render_current_page()


if __name__ == "__main__":
    main()
