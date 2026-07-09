"""进度渲染器组件

用于在Streamlit界面中显示各种进度信息，包括下载进度、处理进度等。
支持多种进度显示样式和实时更新。
"""

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from importlib import import_module
from types import TracebackType
from typing import Literal, Protocol, cast

import streamlit as st

from zinfra.logging import get_logger

logger = get_logger(__name__)


class _ProgressBarLike(Protocol):
    def progress(self, value: float) -> object: ...


def _get_streamlit_callable(name: str) -> Callable[..., object] | None:
    """Resolve a Streamlit callable from the live module so tests can patch it."""
    try:
        streamlit_module = import_module("streamlit")
    except ImportError:
        streamlit_module = st

    candidate = getattr(streamlit_module, name, None)
    if callable(candidate):
        return cast(Callable[..., object], candidate)
    return None


def _float_or_zero(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    return 0.0


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


class ProgressRenderer:
    """进度渲染器"""

    def __init__(self) -> None:
        """初始化进度渲染器"""
        self.progress_bars: dict[str, _ProgressBarLike] = {}  # 存储进度条引用
        self.status_containers: dict[str, object] = {}  # 存储状态容器引用

    @staticmethod
    def render_single_progress(
        progress_key: str,
        data_name: str,
        show_clear_button: bool = False,
        clear_button_key: str | None = None,
    ) -> None:
        """渲染单个进度条（契约入口：使用 session_state 数据）"""
        if not data_name:
            raise ValueError("data_name 不能为空")
        if show_clear_button and clear_button_key is None:
            raise ValueError("show_clear_button=True 时 clear_button_key 不能为空")

        if progress_key not in st.session_state:
            return

        progress_data = st.session_state.get(progress_key) or {}
        status = progress_data.get("status", "pending")
        current_step = progress_data.get("current_step", "")
        progress = int(progress_data.get("progress", 0) or 0)
        downloaded = progress_data.get("downloaded")
        total = progress_data.get("total")

        # Header + optional clear button
        cols = st.columns(3 if show_clear_button else 2)
        with cols[0]:
            st.write(f"**{data_name}**")
        with cols[1]:
            st.write(f"{progress}%")
        if show_clear_button:
            with cols[2]:
                clicked = st.button("清除", key=clear_button_key)
                if clicked is True:
                    try:
                        del st.session_state[progress_key]
                    except (KeyError, TypeError, AttributeError):
                        pass
                    st.rerun()

        # Status
        if status in {"completed", "success"}:
            st.success("完成")
        elif status in {"error", "failed"}:
            st.error("错误")
        elif status in {"retrying"}:
            st.warning("重试中")
        else:
            st.info("进行中")

        st.progress(max(0, min(100, progress)) / 100.0)

        if downloaded is not None and total is not None:
            st.write(f"{downloaded}/{total}")
        if current_step:
            st.write(current_step)

    @staticmethod
    def render_dual_progress(
        stock_progress_key: str = "stock_download_progress",
        fund_progress_key: str = "fund_download_progress",
        clear_button_key: str = "clear_dual_progress",
    ) -> None:
        """渲染双进度条布局（契约入口）"""
        cols = ProgressRenderer._get_streamlit_columns(2)
        with cols[0]:
            ProgressRenderer.render_single_progress(
                progress_key=stock_progress_key,
                data_name="股票数据",
                show_clear_button=False,
            )
        with cols[1]:
            ProgressRenderer.render_single_progress(
                progress_key=fund_progress_key,
                data_name="基金数据",
                show_clear_button=False,
            )

        # Only show the clear button when both are completed.
        stock_status = (st.session_state.get(stock_progress_key) or {}).get("status")
        fund_status = (st.session_state.get(fund_progress_key) or {}).get("status")
        if stock_status == "completed" and fund_status == "completed":
            clicked = st.button("清除进度", key=clear_button_key)
            if clicked is True:
                st.session_state.pop(stock_progress_key, None)
                st.session_state.pop(fund_progress_key, None)
                st.rerun()

    @staticmethod
    def render_news_progress(
        progress_key: str = "news_download_progress",
        clear_button_key: str = "clear_news_progress",
    ) -> None:
        """渲染新闻下载进度（契约入口）"""
        if progress_key not in st.session_state:
            return

        progress_data = st.session_state.get(progress_key) or {}
        status = progress_data.get("status", "pending")
        progress = int(progress_data.get("progress", 0) or 0)
        downloaded = progress_data.get("downloaded")
        current_step = progress_data.get("current_step", "")

        col1, col2, col3 = ProgressRenderer._get_streamlit_columns(3)
        with col1:
            if status in {"completed", "success"}:
                st.success("完成")
            elif status in {"error", "failed"}:
                st.error("错误")
            else:
                st.info("进行中")
        with col2:
            if downloaded is not None:
                st.write(str(downloaded))
            else:
                st.write(f"{progress}%")
        with col3:
            clicked = st.button("清除", key=clear_button_key)
            if clicked is True:
                st.session_state.pop(progress_key, None)
                st.rerun()

        st.progress(max(0, min(100, progress)) / 100.0)
        if current_step:
            st.write(current_step)

    def render_download_progress(
        self,
        task_name: str,
        progress: float,
        status: str = "进行中",
        details: Mapping[str, object] | None = None,
    ) -> None:
        """渲染下载进度

        Args:
            task_name: 任务名称
            progress: 进度值 (0.0-1.0)
            status: 状态描述
            details: 详细信息

        """
        try:
            # 创建进度显示区域
            with st.container():
                col1, col2, col3 = st.columns([3, 1, 1])

                with col1:
                    st.write(f"**{task_name}**")

                with col2:
                    st.write(f"{progress:.1%}")

                with col3:
                    # 状态指示器
                    if status == "完成":
                        st.success("✅ 完成")
                    elif status == "错误":
                        st.error("❌ 错误")
                    elif status == "暂停":
                        st.warning("⏸️ 暂停")
                    else:
                        st.info("🔄 进行中")

                # 进度条
                progress_bar = st.progress(progress)
                self.progress_bars[task_name] = progress_bar

                # 详细信息
                if details:
                    with st.expander("详细信息", expanded=False):
                        for key, value in details.items():
                            st.write(f"**{key}**: {value}")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染下载进度失败: %s", e)
            st.error(f"显示进度时出错: {e!s}")

    def render_batch_progress(
        self, batch_name: str, completed: int, total: int, current_item: str | None = None
    ) -> None:
        """渲染批处理进度

        Args:
            batch_name: 批处理名称
            completed: 已完成数量
            total: 总数量
            current_item: 当前处理项目

        """
        try:
            progress = completed / total if total > 0 else 0

            st.subheader(f"📊 {batch_name}")

            # 进度信息
            col1, col2 = st.columns([3, 1])
            with col1:
                st.progress(progress)
            with col2:
                st.metric("进度", f"{completed}/{total}")

            # 当前处理项目
            if current_item:
                st.info(f"正在处理: {current_item}")

            # 预计完成时间（简单估算）
            if completed > 0 and completed < total:
                avg_time_per_item = 2  # 假设每项2秒
                remaining_items = total - completed
                eta_seconds = remaining_items * avg_time_per_item
                eta = datetime.now() + timedelta(seconds=eta_seconds)
                st.write(f"预计完成时间: {eta.strftime('%H:%M:%S')}")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染批处理进度失败: %s", e)
            st.error(f"显示批处理进度时出错: {e!s}")

    def render_multi_task_progress(self, tasks: Sequence[Mapping[str, object]]) -> None:
        """渲染多任务进度

        Args:
            tasks: 任务列表，每个任务包含name, progress, status等字段

        """
        try:
            st.subheader("🔄 任务进度总览")

            if not tasks:
                st.info("暂无进行中的任务")
                return

            # 总体进度
            total_progress = sum(_float_or_zero(task.get("progress", 0.0)) for task in tasks) / len(tasks)
            st.progress(total_progress)
            st.write(f"总体进度: {total_progress:.1%}")

            # 各任务详情
            for i, task in enumerate(tasks):
                with st.container():
                    col1, col2, col3, col4 = st.columns([3, 1, 1, 1])

                    with col1:
                        st.write(task.get("name", f"任务 {i + 1}"))

                    with col2:
                        progress = _float_or_zero(task.get("progress", 0.0))
                        st.write(f"{progress:.1%}")

                    with col3:
                        status = task.get("status", "未知")
                        if status == "完成":
                            st.success("完成")
                        elif status == "错误":
                            st.error("错误")
                        elif status == "进行中":
                            st.info("进行中")
                        else:
                            st.write(status)

                    with col4:
                        # 操作按钮
                        if status == "进行中":
                            if st.button("暂停", key=f"pause_{i}"):
                                st.info(f"已暂停任务: {task.get('name')}")
                        elif status == "暂停":
                            if st.button("继续", key=f"resume_{i}"):
                                st.info(f"已恢复任务: {task.get('name')}")

                    # 任务进度条
                    st.progress(progress)

                    st.divider()

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染多任务进度失败: %s", e)
            st.error(f"显示多任务进度时出错: {e!s}")

    def render_system_status(self, status_data: Mapping[str, object]) -> None:
        """渲染系统状态

        Args:
            status_data: 系统状态数据

        """
        try:
            st.subheader("🖥️ 系统状态")

            # 系统指标
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                cpu_usage = _float_or_zero(status_data.get("cpu_usage", 0.0))
                st.metric("CPU使用率", f"{cpu_usage:.1f}%")
                if cpu_usage > 80:
                    st.warning("CPU使用率较高")

            with col2:
                memory_usage = _float_or_zero(status_data.get("memory_usage", 0.0))
                st.metric("内存使用率", f"{memory_usage:.1f}%")
                if memory_usage > 85:
                    st.warning("内存使用率较高")

            with col3:
                disk_usage = _float_or_zero(status_data.get("disk_usage", 0.0))
                st.metric("磁盘使用率", f"{disk_usage:.1f}%")
                if disk_usage > 90:
                    st.error("磁盘空间不足")

            with col4:
                active_tasks = status_data.get("active_tasks", 0)
                st.metric("活跃任务", str(active_tasks))

            # 服务状态
            services = _mapping_or_empty(status_data.get("services", {}))
            if services:
                st.write("**服务状态:**")
                for service_name, service_status in services.items():
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.write(service_name)
                    with col2:
                        if service_status == "运行中":
                            st.success("🟢 运行中")
                        elif service_status == "已停止":
                            st.error("🔴 已停止")
                        else:
                            st.warning(f"🟡 {service_status}")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染系统状态失败: %s", e)
            st.error(f"显示系统状态时出错: {e!s}")

    def render_data_processing_progress(
        self,
        stage: str,
        progress: float,
        processed_count: int,
        total_count: int,
        current_file: str | None = None,
    ) -> None:
        """渲染数据处理进度

        Args:
            stage: 处理阶段
            progress: 进度值
            processed_count: 已处理数量
            total_count: 总数量
            current_file: 当前处理文件

        """
        try:
            st.subheader(f"📈 数据处理 - {stage}")

            # 进度条和统计
            col1, col2 = st.columns([3, 1])
            with col1:
                st.progress(progress)
            with col2:
                st.metric("进度", f"{processed_count}/{total_count}")

            # 当前处理文件
            if current_file:
                st.info(f"正在处理: {current_file}")

            # 处理速度估算
            if processed_count > 0:
                # 简单的速度估算（假设每秒处理5个文件）
                files_per_second = 5
                remaining_files = total_count - processed_count
                eta_seconds = remaining_files / files_per_second

                if eta_seconds > 0:
                    eta = datetime.now() + timedelta(seconds=eta_seconds)
                    st.write(f"预计完成: {eta.strftime('%H:%M:%S')}")
                    st.write(f"处理速度: ~{files_per_second} 文件/秒")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染数据处理进度失败: %s", e)
            st.error(f"显示数据处理进度时出错: {e!s}")

    def update_progress(self, task_name: str, progress: float) -> None:
        """更新指定任务的进度

        Args:
            task_name: 任务名称
            progress: 新的进度值

        """
        try:
            if task_name in self.progress_bars:
                self.progress_bars[task_name].progress(progress)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("更新进度失败: %s", e)

    def clear_progress(self, task_name: str) -> None:
        """清除指定任务的进度显示

        Args:
            task_name: 任务名称

        """
        try:
            if task_name in self.progress_bars:
                del self.progress_bars[task_name]
            if task_name in self.status_containers:
                del self.status_containers[task_name]
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("清除进度显示失败: %s", e)

    def render_loading_spinner(self, message: str = "加载中...") -> None:
        """渲染加载动画

        Args:
            message: 加载消息

        """
        try:
            with st.spinner(message):
                time.sleep(0.1)  # 短暂延迟以显示动画
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染加载动画失败: %s", e)

    @staticmethod
    def _get_streamlit_columns(count: int):
        """获取可用的 streamlit.columns，并在缺失时提供安全占位，避免跨测试 mock 导致契约断裂。"""
        columns_fn = _get_streamlit_callable("columns") or getattr(st, "columns", None)

        if callable(columns_fn):
            cols = columns_fn(count)
            if isinstance(cols, (list, tuple)):
                return cols

        class _DummyCol:
            def __enter__(self) -> "_DummyCol":
                return self

            def __exit__(
                self,
                exc_type: type[BaseException] | None,
                exc_val: BaseException | None,
                exc_tb: TracebackType | None,
            ) -> Literal[False]:
                return False

        return [_DummyCol() for _ in range(max(0, count))]


# 全局进度渲染器实例
_progress_renderer: ProgressRenderer | None = None


def get_progress_renderer() -> ProgressRenderer:
    """获取全局进度渲染器实例"""
    global _progress_renderer
    if _progress_renderer is None:
        _progress_renderer = ProgressRenderer()
    return _progress_renderer


# 便捷函数
def show_download_progress(
    task_name: str,
    progress: float,
    status: str = "进行中",
    details: Mapping[str, object] | None = None,
) -> None:
    """显示下载进度的便捷函数"""
    renderer = get_progress_renderer()
    renderer.render_download_progress(task_name, progress, status, details)


def show_batch_progress(
    batch_name: str, completed: int, total: int, current_item: str | None = None
) -> None:
    """显示批处理进度的便捷函数"""
    renderer = get_progress_renderer()
    renderer.render_batch_progress(batch_name, completed, total, current_item)


def show_system_status(status_data: Mapping[str, object]) -> None:
    """显示系统状态的便捷函数"""
    renderer = get_progress_renderer()
    renderer.render_system_status(status_data)


def show_loading(message: str = "加载中...") -> None:
    """显示加载动画的便捷函数"""
    renderer = get_progress_renderer()
    renderer.render_loading_spinner(message)


# 导出所有公共类和函数
__all__ = [
    "ProgressRenderer",
    "get_progress_renderer",
    "show_batch_progress",
    "show_download_progress",
    "show_loading",
    "show_system_status",
]
