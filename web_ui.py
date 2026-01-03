"""路径: web_ui.py
文件名: web_ui.py
主要功能/职责: Web UI 入口（Streamlit），负责渲染导航与当前页面，并异步启动后台服务。
"""

import logging

import streamlit as st

from zservices.services.background_service_manager import get_service_manager
from zui.page_factory import page_factory

logger = logging.getLogger(__name__)


def initialize_services():
    """初始化后台服务（优化版 - 使用更可靠的标志和后台启动）"""
    try:
        # 使用更可靠的初始化标志
        # 检查是否已经开始初始化（防止重复初始化）
        if st.session_state.get("services_init_started", False):
            # 已经开始初始化，检查是否完成
            if st.session_state.get("services_initialized", False):
                return True
            # 正在初始化中
            return False

        # 标记开始初始化
        st.session_state.services_init_started = True

        # 初始化 DI/跨层服务注册（让 Web UI 可用 planner/market_env_judge 等）
        try:
            from bootstrap_app_services import register_zservices_adapters
            from zinfra.app_config import initialize_app

            app_config = initialize_app()
            register_zservices_adapters(app_config.get_container())
            st.session_state.di_initialized = True
        except Exception as e:
            logger.error(f"DI 初始化/跨层注册失败: {e}", exc_info=True)
            st.session_state.di_initialized = False

        # 异步启动服务，避免阻塞UI渲染
        import threading

        def _start_services_async():
            """异步启动后台服务"""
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

                # ===== 启动 DataUpdateScheduler（方案A：直接启动）=====
                try:
                    from zservices.jobs.data_update_scheduler import (
                        DataUpdateScheduler,
                        DataUpdateSchedulerConfig,
                        set_data_update_scheduler,
                    )

                    scheduler_config = DataUpdateSchedulerConfig(
                        max_concurrent_tasks=3,
                        queue_check_interval=10,
                        enable_retry=True,
                    )
                    scheduler = DataUpdateScheduler(scheduler_config)
                    scheduler.start_scheduler()
                    # 关键：注册进程内单例，供 UI 页面在 rerun/页面切换后继续获取同一实例
                    set_data_update_scheduler(scheduler)
                    logger.info("DataUpdateScheduler 已启动（10秒检查间隔）")
                except Exception as e:
                    logger.error(f"启动 DataUpdateScheduler 失败: {e}", exc_info=True)

                # ===== 数据下载调度已集成到DataUpdateScheduler中 =====
                # 无需单独启动，DataUpdateScheduler已包含数据下载任务

                # 标记初始化完成
                st.session_state.services_initialized = True

            except Exception as e:
                logger.error(f"异步启动后台服务失败: {e}")
                st.session_state.services_initialized = False

        # 在后台线程启动服务
        thread = threading.Thread(target=_start_services_async, daemon=True, name="service-init")
        thread.start()

        logger.info("后台服务正在异步启动...")
        return True

    except Exception as e:
        logger.error(f"启动后台服务失败: {e}")
        st.session_state.services_init_started = False
        return False


def main() -> None:
    """应用主函数：渲染导航与当前页面（极简版）"""
    st.set_page_config(page_title="量化交易 Web UI（Streamlit）", page_icon="📊", layout="wide")

    # 静默启动后台服务（不阻塞UI）
    if not st.session_state.get("services_init_started", False):
        initialize_services()

    # 左侧导航
    page_factory.render_navigation()

    # 渲染当前页面
    page_factory.render_current_page()


if __name__ == "__main__":
    main()
