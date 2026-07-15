"""路径: web_ui.py
文件名: web_ui.py
主要功能/职责: Web UI 入口（Streamlit），负责渲染导航与当前页面，并异步启动后台服务。
"""

import threading
from typing import Any

import streamlit as st

from zinfra.di.container import Container
from zinfra.logging.log_config import configure_logging, get_logger
from zui.page_factory import page_factory

configure_logging()
logger = get_logger(__name__)

RECOVERABLE_WEB_INIT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
    ModuleNotFoundError,
)

_WEB_SERVICE_INIT_LOCK = threading.RLock()
_WEB_SERVICE_INIT_THREAD: threading.Thread | None = None
_WEB_SERVICE_INIT_STATE: dict[str, Any] = {
    "init_started": False,
    "init_completed": False,
    "di_initialized": False,
    "last_error": None,
}


def initialize_web_di_container() -> Container:
    """初始化 Web UI 所需 DI 容器，走 ServiceBootstrap 正式路径。"""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import ServiceBootstrap

    container = get_container()
    ServiceBootstrap(container).register_all_services()
    from zservices.services.background_service_manager import BackgroundServiceManager
    from zui.services.background_service_operations import configure_service_manager
    from zui.services.shared_resources import configure_di_container

    configure_di_container(lambda: container)
    configure_service_manager(lambda: container.resolve(BackgroundServiceManager))
    return container


def _get_web_service_init_state() -> dict[str, Any]:
    """返回 Web 后台初始化的进程级状态快照。"""
    with _WEB_SERVICE_INIT_LOCK:
        return {
            "init_started": bool(_WEB_SERVICE_INIT_STATE.get("init_started", False)),
            "init_completed": bool(_WEB_SERVICE_INIT_STATE.get("init_completed", False)),
            "di_initialized": bool(_WEB_SERVICE_INIT_STATE.get("di_initialized", False)),
            "last_error": _WEB_SERVICE_INIT_STATE.get("last_error"),
            "thread_alive": bool(_WEB_SERVICE_INIT_THREAD and _WEB_SERVICE_INIT_THREAD.is_alive()),
            "thread_name": (
                _WEB_SERVICE_INIT_THREAD.name if _WEB_SERVICE_INIT_THREAD is not None else None
            ),
        }


def _update_web_service_init_state(**kwargs: Any) -> None:
    """更新 Web 后台初始化的进程级状态。"""
    with _WEB_SERVICE_INIT_LOCK:
        _WEB_SERVICE_INIT_STATE.update(kwargs)


def _sync_web_service_state_to_session() -> dict[str, Any]:
    """将进程级初始化状态镜像到当前 Streamlit session。"""
    snapshot = _get_web_service_init_state()
    st.session_state["services_init_started"] = bool(snapshot["init_started"])
    st.session_state["services_initialized"] = bool(snapshot["init_completed"])
    st.session_state["di_initialized"] = bool(snapshot["di_initialized"])
    st.session_state["services_init_thread_alive"] = bool(snapshot["thread_alive"])
    st.session_state["services_init_last_error"] = snapshot.get("last_error")
    return snapshot


def initialize_services() -> bool:
    """初始化后台服务（优化版 - 使用更可靠的标志和后台启动）"""
    try:
        snapshot = _sync_web_service_state_to_session()
        if snapshot["init_completed"]:
            return True
        if snapshot["init_started"] and snapshot["thread_alive"]:
            return False
        if snapshot["init_started"] and not snapshot["thread_alive"]:
            logger.warning("检测到 Web 后台初始化线程已退出但未完成，允许重新初始化")

        _update_web_service_init_state(
            init_started=True,
            init_completed=False,
            last_error=None,
        )
        _sync_web_service_state_to_session()

        # 初始化 DI/跨层服务注册（让 Web UI 可用正式 zservices 能力）
        try:
            container = initialize_web_di_container()
            _update_web_service_init_state(di_initialized=True)
        except RECOVERABLE_WEB_INIT_EXCEPTIONS as e:
            logger.error("DI 初始化/跨层注册失败: %s", e, exc_info=True)
            _update_web_service_init_state(
                di_initialized=False,
                last_error=f"DI 初始化/跨层注册失败: {e}",
            )

        def _start_services_async():
            """异步启动后台服务"""
            try:
                # 启动事件系统
                from zservices.events.unified_queue_processor import UnifiedQueueProcessor
                from zservices.services.background_service_manager import BackgroundServiceManager

                processor = container.try_resolve(UnifiedQueueProcessor)
                if processor and not processor.is_running():
                    processor.start()
                    logger.info("统一事件处理器已启动")

                service_manager = container.resolve(BackgroundServiceManager)

                # 启动所有自动启动的服务
                service_manager.start_all_auto_services()

                logger.info("后台服务管理器已启动")

                # 重要：Web/UI 不再内嵌启动 DataUpdateScheduler。
                # - 避免与 `docker compose up -d scheduler` 的独立调度器进程重复运行，
                #   导致重复任务/重复落盘（SSOT 污染）。
                # - UI 仅做展示/触发（通过稳定入口/SSOT），调度器由独立容器常驻运行。

                # 标记初始化完成
                _update_web_service_init_state(
                    init_started=True,
                    init_completed=True,
                )

            except RECOVERABLE_WEB_INIT_EXCEPTIONS as e:
                logger.error("异步启动后台服务失败: %s", e)
                _update_web_service_init_state(
                    init_started=False,
                    init_completed=False,
                    last_error=f"异步启动后台服务失败: {e}",
                )

        # 在后台线程启动服务
        thread = threading.Thread(target=_start_services_async, daemon=True, name="service-init")
        with _WEB_SERVICE_INIT_LOCK:
            global _WEB_SERVICE_INIT_THREAD
            _WEB_SERVICE_INIT_THREAD = thread
        thread.start()

        logger.info("后台服务正在异步启动...")
        return True

    except RECOVERABLE_WEB_INIT_EXCEPTIONS as e:
        logger.error("启动后台服务失败: %s", e)
        _update_web_service_init_state(
            init_started=False,
            init_completed=False,
            last_error=f"启动后台服务失败: {e}",
        )
        _sync_web_service_state_to_session()
        return False


def main() -> None:
    """应用主函数：渲染导航与当前页面（极简版）"""
    st.set_page_config(page_title="自进化交易决策系统", page_icon="📊", layout="wide")

    # Global UI readability defaults:
    st.markdown(
        """
        <style>
        /* Captions + small text */
        div[data-testid="stCaptionContainer"] p,
        .stCaption,
        .stMarkdown small,
        .stTooltipContent {
          font-size: 0.95rem !important;
          line-height: 1.35 !important;
        }

        /* Code blocks / inline code */
        code, pre {
          font-size: 0.90rem !important;
        }

        /* Dataframe text (avoid tiny fonts on dense tables) */
        div[data-testid="stDataFrame"] * {
          font-size: 0.92rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # 静默启动后台服务（不阻塞UI）；内部负责进程级幂等与状态同步
    initialize_services()

    # 左侧导航
    page_factory.render_navigation()

    # 渲染当前页面
    page_factory.render_current_page()


if __name__ == "__main__":
    main()
