"""统一下载入口组件

提供统一的下载状态进度、异步任务管理功能，消除各页面中重复的下载入口逻辑。
"""

import threading
import time
from collections.abc import Callable
from importlib import import_module
from typing import Any

import streamlit as st

from zinfra.base.audit import audit_logger, generate_trace_id
from zui.services.task_dispatcher import submit_background_task

JsonDict = dict[str, object]


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


DOWNLOAD_ENTRY_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _get_streamlit_callable(name: str) -> Callable[..., Any] | None:
    """Resolve a Streamlit callable from the live module so tests can patch it."""
    try:
        streamlit_module = import_module("streamlit")
    except ImportError:
        streamlit_module = st

    candidate = getattr(streamlit_module, name, None)
    if callable(candidate):
        return candidate
    return None


class DownloadEntry:
    """统一下载入口组件"""

    @staticmethod
    def render_download_button(
        button_text: str,
        button_key: str,
        download_config: JsonDict | None = None,
        on_confirm: Callable[[], None] | None = None,
        disabled: bool = False,
        button_type: str = "primary",
    ) -> bool:
        """渲染下载按钮

        Args:
            button_text: 按钮文本
            button_key: 按钮键
            download_config: 下载配置信息
            on_confirm: 确认下载时的回调函数
            disabled: 是否禁用按钮
            button_type: 按钮类型

        Returns:
            bool: 是否点击了按钮

        """
        if disabled:
            st.button(button_text, key=button_key, disabled=True)
            return False

        # 显式从 live streamlit 模块获取 button，确保测试中的 patch 生效。
        button_fn = _get_streamlit_callable("button")

        if not callable(button_fn):
            return False

        if button_fn(button_text, key=button_key, type=button_type):
            _ = download_config  # 预留：未来可用于确认弹窗/审计信息
            if callable(on_confirm):
                on_confirm()
            return True

        return False

    @staticmethod
    def initialize_progress_state(
        progress_key: str,
        data_name: str = "",
        initial_step: str = "初始化",
        max_retries: int = 3,
    ) -> JsonDict:
        """初始化进度状态（契约优先 + 兼容旧调用）。

        Args:
            progress_key: 进度键
            data_name: 数据名称（用于UI展示与审计）
            initial_step: 初始步骤文案
            max_retries: 最大重试次数

        Returns:
            dict: 初始化的进度状态（同时写入 st.session_state）

        """
        if not isinstance(progress_key, str) or not progress_key:
            raise ValueError("progress_key must be a non-empty string")
        now = time.time()

        initial_state: JsonDict = {
            # 契约字段（tests/contracts/test_download_entry_contract.py）
            "status": "准备中",
            "progress": 0,
            "current_step": initial_step,
            "downloaded": 0,
            "total": 0,
            "data_name": data_name,
            "started_at": now,
            "retry_count": 0,
            "max_retries": int(max_retries),
            "errors": [],
            # 兼容字段（旧页面/组件可能仍在使用）
            "start_time": None,
            "end_time": None,
            "error": None,
            "is_running": False,
            "thread": None,
            "trace_id": generate_trace_id(),
            "last_update": now,
            "download_speed": 0,
            "eta": None,
            "success_count": 0,
            "error_count": 0,
            "skip_count": 0,
            "details": [],
        }

        state = st.session_state.get(progress_key)
        if not isinstance(state, dict):
            state = None

        if state is None:
            st.session_state[progress_key] = initial_state
            return st.session_state[progress_key]

        # 已存在：补齐缺失字段（不做静默降级，只做 fail-safe 的字段补齐）
        for key, value in initial_state.items():
            state.setdefault(key, value)

        # 显式传入 data_name/initial_step 时，优先写入（保证调用方契约）
        if data_name:
            state["data_name"] = data_name
        if initial_step:
            state["current_step"] = initial_step

        st.session_state[progress_key] = state
        return st.session_state[progress_key]

    @staticmethod
    def start_background_download(
        task_name: str,
        download_func: Callable[[], Any],
        progress_key: str,
        data_name: str = "",
        trace_id: str | None = None,
    ) -> None:
        """启动后台下载任务

        Args:
            task_name: 任务名称
            download_func: 下载函数
            progress_key: 进度键
            data_name: 数据名称
            trace_id: 追踪ID

        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 初始化进度状态
        progress_state = DownloadEntry.initialize_progress_state(progress_key)
        progress_state.update(
            {
                "status": "启动中",
                "current_step": f"启动{data_name}下载",
                "is_running": True,
                "start_time": time.time(),
                "trace_id": trace_id,
            }
        )

        def download_wrapper():
            """下载包装函数"""
            try:
                audit_logger.info(
                    f"开始下载任务: {task_name}",
                    extra={
                        "trace_id": trace_id,
                        "task_name": task_name,
                        "data_name": data_name,
                        "progress_key": progress_key,
                    },
                )

                # 更新状态为进行中
                progress_state.update(
                    {
                        "status": "下载中",
                        "current_step": f"正在下载{data_name}",
                    }
                )

                # 执行下载函数
                result = download_func()

                # 下载成功
                progress_state.update(
                    {
                        "progress": 100,
                        "status": "完成",
                        "current_step": f"{data_name}下载完成",
                        "is_running": False,
                        "end_time": time.time(),
                    }
                )

                audit_logger.info(
                    f"下载任务完成: {task_name}",
                    extra={
                        "trace_id": trace_id,
                        "task_name": task_name,
                        "result": str(result)[:200],  # 限制日志长度
                    },
                )

            except DOWNLOAD_ENTRY_RECOVERABLE_EXCEPTIONS as e:
                # 下载失败
                progress_state.update(
                    {
                        "status": "失败",
                        "current_step": f"{data_name}下载失败",
                        "error": str(e),
                        "is_running": False,
                        "end_time": time.time(),
                    }
                )

                audit_logger.log_exception(
                    f"下载任务失败: {task_name}",
                    e,
                    extra={
                        "trace_id": trace_id,
                        "task_name": task_name,
                        "error": str(e),
                    },
                )

        # 提交后台任务
        submit_background_task(task_name, download_wrapper)

    @staticmethod
    def start_threaded_download(
        download_func: Callable[[], Any],
        progress_key: str,
        data_name: str = "",
        trace_id: str | None = None,
    ) -> threading.Thread:
        """启动线程下载

        Args:
            download_func: 下载函数
            progress_key: 进度键
            data_name: 数据名称
            trace_id: 追踪ID

        Returns:
            threading.Thread: 下载线程

        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 初始化进度状态
        progress_state = DownloadEntry.initialize_progress_state(progress_key)
        progress_state.update(
            {
                "status": "启动中",
                "current_step": f"启动{data_name}下载",
                "is_running": True,
                "start_time": time.time(),
                "trace_id": trace_id,
            }
        )

        def download_wrapper():
            """下载包装函数"""
            try:
                audit_logger.info(
                    f"开始线程下载: {data_name}",
                    extra={
                        "trace_id": trace_id,
                        "data_name": data_name,
                        "progress_key": progress_key,
                    },
                )

                # 更新状态为进行中
                progress_state.update(
                    {
                        "status": "下载中",
                        "current_step": f"正在下载{data_name}",
                    }
                )

                # 执行下载函数
                result = download_func()

                # 下载成功
                progress_state.update(
                    {
                        "progress": 100,
                        "status": "完成",
                        "current_step": f"{data_name}下载完成",
                        "is_running": False,
                        "end_time": time.time(),
                    }
                )

                audit_logger.info(
                    f"线程下载完成: {data_name}",
                    extra={
                        "trace_id": trace_id,
                        "result": str(result)[:200],  # 限制日志长度
                    },
                )

            except DOWNLOAD_ENTRY_RECOVERABLE_EXCEPTIONS as e:
                # 下载失败
                progress_state.update(
                    {
                        "status": "失败",
                        "current_step": f"{data_name}下载失败",
                        "error": str(e),
                        "is_running": False,
                        "end_time": time.time(),
                    }
                )

                audit_logger.log_exception(
                    f"线程下载失败: {data_name}",
                    e,
                    extra={
                        "trace_id": trace_id,
                        "error": str(e),
                    },
                )

        # 创建并启动线程
        thread = threading.Thread(target=download_wrapper, daemon=True)
        progress_state["thread"] = thread
        thread.start()

        return thread

    @staticmethod
    def render_download_confirmation(
        title: str,
        download_items: list[str],
        button_text: str = "开始下载",
        button_key: str = "download_confirm",
    ) -> bool:
        """渲染下载确认提示（契约方法）"""
        markdown_fn = _get_streamlit_callable("markdown")
        info_fn = _get_streamlit_callable("info")
        button_fn = _get_streamlit_callable("button")

        if not (callable(markdown_fn) and callable(info_fn) and callable(button_fn)):
            return False

        markdown_fn(f"### {title}")
        if download_items:
            info_fn("将下载以下项目：\n- " + "\n- ".join(download_items))
        else:
            info_fn("无下载项目")
        return bool(button_fn(button_text, key=button_key))

    @staticmethod
    def update_download_history(
        history_key: str,
        record: JsonDict,
        max_records: int = 10,
    ) -> None:
        """更新下载历史记录（契约方法）"""
        if history_key not in st.session_state or not isinstance(
            st.session_state.get(history_key), list
        ):
            st.session_state[history_key] = []

        entry = {"time": time.time(), **(record or {})}
        st.session_state[history_key].insert(0, entry)
        st.session_state[history_key] = st.session_state[history_key][: int(max_records)]

    @staticmethod
    def check_download_timeout(progress_key: str, timeout_seconds: int = 300) -> bool:
        """检查下载是否超时（契约方法）"""
        state = st.session_state.get(progress_key)
        if not isinstance(state, dict):
            return False

        started_at = state.get("started_at") or state.get("start_time")
        if not isinstance(started_at, (int, float)):
            return False

        if not state.get("is_running", False):
            return False

        return (time.time() - float(started_at)) > float(timeout_seconds)

    @staticmethod
    def handle_download_retry(
        progress_key: str,
        download_func: Callable[[], Any],
        data_name: str,
        max_retries: int = 3,
        retry_interval: int = 30,
    ) -> bool:
        """下载重试逻辑（契约方法）"""
        state = DownloadEntry.initialize_progress_state(
            progress_key, data_name, max_retries=max_retries
        )
        for attempt in range(int(max_retries)):
            try:
                state["retry_count"] = attempt
                result = download_func()
                return bool(result is not None or result is True)
            except DOWNLOAD_ENTRY_RECOVERABLE_EXCEPTIONS as e:
                errors = _string_list(state.get("errors"))
                errors.append(str(e))
                state["errors"] = errors
                if attempt < int(max_retries) - 1:
                    time.sleep(int(retry_interval))
        return False

    @staticmethod
    def show_download_status(progress_key: str) -> None:
        """显示下载状态

        Args:
            progress_key: 进度键

        """
        if progress_key not in st.session_state:
            return

        progress_state = st.session_state[progress_key]

        # 显示当前状态
        col1, col2, col3 = st.columns([2, 1, 1])

        with col1:
            st.write(f"**状态**: {progress_state['status']}")
            st.write(f"**当前步骤**: {progress_state['current_step']}")

        with col2:
            if progress_state["total"] > 0:
                st.metric("进度", f"{progress_state['downloaded']}/{progress_state['total']}")
            else:
                st.metric("进度", f"{progress_state['progress']}%")

        with col3:
            if progress_state["is_running"]:
                st.write("🔄 运行中")
            elif progress_state["status"] == "完成":
                st.write("✅ 已完成")
            elif progress_state["status"] == "失败":
                st.write("❌ 失败")

        # 显示进度条
        if progress_state["total"] > 0:
            progress_value = progress_state["downloaded"] / progress_state["total"]
        else:
            progress_value = progress_state["progress"] / 100

        st.progress(progress_value)

        # 显示错误信息
        if progress_state.get("error"):
            st.error(f"错误: {progress_state['error']}")

    @staticmethod
    def clear_progress_state(progress_key: str) -> None:
        """清除进度状态

        Args:
            progress_key: 进度键

        """
        if progress_key in st.session_state:
            del st.session_state[progress_key]

    @staticmethod
    def is_download_in_progress(progress_key: str) -> bool:
        """检查下载是否正在进行

        Args:
            progress_key: 进度键

        Returns:
            bool: 是否正在下载

        """
        if progress_key not in st.session_state:
            return False

        progress_state = st.session_state[progress_key]
        return progress_state.get("is_running", False)

    @staticmethod
    def get_download_progress(progress_key: str) -> JsonDict | None:
        """获取下载进度

        Args:
            progress_key: 进度键

        Returns:
            dict: 进度信息，如果不存在则返回None

        """
        if progress_key not in st.session_state:
            return None

        state = st.session_state[progress_key]
        if not isinstance(state, dict):
            return None
        return {str(key): value for key, value in state.items()}

    @staticmethod
    def update_download_progress(
        progress_key: str,
        progress: int | None = None,
        current_step: str | None = None,
        downloaded: int | None = None,
        total: int | None = None,
        status: str | None = None,
    ) -> None:
        """更新下载进度

        Args:
            progress_key: 进度键
            progress: 进度百分比
            current_step: 当前步骤
            downloaded: 已下载数量
            total: 总数量
            status: 状态

        """
        if progress_key not in st.session_state:
            DownloadEntry.initialize_progress_state(progress_key)

        progress_state = st.session_state[progress_key]

        if progress is not None:
            progress_state["progress"] = progress
        if current_step is not None:
            progress_state["current_step"] = current_step
        if downloaded is not None:
            progress_state["downloaded"] = downloaded
        if total is not None:
            progress_state["total"] = total
        if status is not None:
            progress_state["status"] = status

        progress_state["last_update"] = time.time()


# 全局下载入口实例
download_entry = DownloadEntry()


# 便捷函数
def render_download_button(*args, **kwargs) -> bool:
    """便捷的下载按钮渲染函数"""
    return download_entry.render_download_button(*args, **kwargs)


def start_background_download(*args, **kwargs) -> None:
    """便捷的后台下载启动函数"""
    return download_entry.start_background_download(*args, **kwargs)


def show_download_status(progress_key: str) -> None:
    """便捷的下载状态显示函数"""
    return download_entry.show_download_status(progress_key)


__all__ = [
    "DownloadEntry",
    "download_entry",
    "render_download_button",
    "show_download_status",
    "start_background_download",
]
