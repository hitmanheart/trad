"""
统一下载入口组件

提供统一的下载按钮、进度管理、异步任务启动等功能，
消除各页面中重复的下载入口逻辑。
"""

import time
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import streamlit as st

from core.audit import audit_logger, generate_trace_id
from ui.services.task_dispatcher import submit_background_task


class DownloadEntry:
    """统一下载入口组件"""

    @staticmethod
    def render_download_button(
        button_text: str,
        button_key: str,
        download_config: Dict[str, Any],
        on_confirm: Callable[[], None],
        disabled: bool = False,
        button_type: str = "primary"
    ) -> bool:
        """
        渲染下载按钮
        
        Args:
            button_text: 按钮文本
            button_key: 按钮唯一键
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
            
        if st.button(button_text, key=button_key, type=button_type):
            on_confirm()
            return True
            
        return False

    @staticmethod
    def initialize_progress_state(
        progress_key: str,
        data_name: str,
        initial_step: str = "初始化下载任务..."
    ) -> Dict[str, Any]:
        """
        初始化进度状态
        
        Args:
            progress_key: 进度状态键
            data_name: 数据名称
            initial_step: 初始步骤描述
            
        Returns:
            Dict[str, Any]: 初始化的进度状态
            
        Raises:
            ValueError: 当progress_key或data_name为空时
        """
        if not progress_key or not progress_key.strip():
            raise ValueError("progress_key不能为空")
        if not data_name or not data_name.strip():
            raise ValueError("data_name不能为空")
            
        progress_state = {
            "status": "running",
            "progress": 0,
            "current_step": initial_step,
            "downloaded": 0,
            "total": 0,
            "data_name": data_name,
            "started_at": time.time(),
            "retry_count": 0,
            "max_retries": 3,
            "errors": []
        }
        
        st.session_state[progress_key] = progress_state
        return progress_state

    @staticmethod
    def start_background_download(
        task_name: str,
        download_func: Callable[[], Any],
        progress_key: str,
        data_name: str,
        trace_id: Optional[str] = None
    ) -> None:
        """
        启动后台下载任务
        
        Args:
            task_name: 任务名称
            download_func: 下载函数
            progress_key: 进度状态键
            data_name: 数据名称
            trace_id: 追踪ID
        """
        if not trace_id:
            trace_id = generate_trace_id()
            
        def download_worker():
            try:
                # 记录开始审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="download_started",
                    data={
                        "task_name": task_name,
                        "data_name": data_name,
                        "progress_key": progress_key
                    },
                    trace_id=trace_id,
                )
                
                # 执行下载
                result = download_func()
                
                # 更新进度状态
                if progress_key in st.session_state:
                    progress_state = st.session_state[progress_key]
                    if result:
                        progress_state["status"] = "completed"
                        progress_state["progress"] = 100
                        progress_state["current_step"] = f"{data_name}下载完成"
                    else:
                        progress_state["status"] = "error"
                        progress_state["current_step"] = f"{data_name}下载失败"
                
                # 记录完成审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="download_completed",
                    data={
                        "task_name": task_name,
                        "success": bool(result)
                    },
                    trace_id=trace_id,
                )
                
            except Exception as e:
                # 更新错误状态
                if progress_key in st.session_state:
                    progress_state = st.session_state[progress_key]
                    progress_state["status"] = "error"
                    progress_state["current_step"] = f"错误: {str(e)}"
                    progress_state["errors"].append(str(e))
                
                # 记录错误审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="download_failed",
                    data={
                        "task_name": task_name,
                        "error": str(e)
                    },
                    trace_id=trace_id,
                )
        
        submit_background_task(task_name, download_worker)

    @staticmethod
    def start_threaded_download(
        download_func: Callable[[], Any],
        progress_key: str,
        data_name: str,
        trace_id: Optional[str] = None
    ) -> threading.Thread:
        """
        启动线程下载任务
        
        Args:
            download_func: 下载函数
            progress_key: 进度状态键
            data_name: 数据名称
            trace_id: 追踪ID
            
        Returns:
            threading.Thread: 下载线程
        """
        if not trace_id:
            trace_id = generate_trace_id()
            
        def download_worker():
            try:
                # 记录开始审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="threaded_download_started",
                    data={
                        "data_name": data_name,
                        "progress_key": progress_key
                    },
                    trace_id=trace_id,
                )
                
                # 执行下载
                result = download_func()
                
                # 更新进度状态
                if progress_key in st.session_state:
                    progress_state = st.session_state[progress_key]
                    if result:
                        progress_state["status"] = "completed"
                        progress_state["progress"] = 100
                        progress_state["current_step"] = f"{data_name}下载完成"
                    else:
                        progress_state["status"] = "error"
                        progress_state["current_step"] = f"{data_name}下载失败"
                
                # 记录完成审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="threaded_download_completed",
                    data={
                        "success": bool(result)
                    },
                    trace_id=trace_id,
                )
                
            except Exception as e:
                # 更新错误状态
                if progress_key in st.session_state:
                    progress_state = st.session_state[progress_key]
                    progress_state["status"] = "error"
                    progress_state["current_step"] = f"错误: {str(e)}"
                    progress_state["errors"].append(str(e))
                
                # 记录错误审计日志
                audit_logger.log(
                    stage="download_entry",
                    event="threaded_download_failed",
                    data={"error": str(e)},
                    trace_id=trace_id,
                )
        
        thread = threading.Thread(target=download_worker)
        thread.daemon = True
        thread.start()
        return thread

    @staticmethod
    def render_download_confirmation(
        title: str,
        download_items: List[str],
        button_text: str = "🚀 开始下载",
        button_key: str = "confirm_download"
    ) -> bool:
        """
        渲染下载确认界面
        
        Args:
            title: 标题
            download_items: 下载项目列表
            button_text: 按钮文本
            button_key: 按钮键
            
        Returns:
            bool: 是否确认下载
        """
        st.markdown(f"### {title}")
        
        if download_items:
            info_text = f"将下载: {', '.join(download_items)}"
            st.info(info_text)
        
        return st.button(button_text, key=button_key, type="primary")

    @staticmethod
    def update_download_history(
        history_key: str,
        record: Dict[str, Any],
        max_records: int = 10
    ) -> None:
        """
        更新下载历史记录
        
        Args:
            history_key: 历史记录键
            record: 记录数据
            max_records: 最大记录数
        """
        if history_key not in st.session_state:
            st.session_state[history_key] = []
        
        # 添加时间戳
        if "time" not in record:
            record["time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        st.session_state[history_key].append(record)
        
        # 保持最大记录数限制
        if len(st.session_state[history_key]) > max_records:
            st.session_state[history_key] = st.session_state[history_key][-max_records:]

    @staticmethod
    def check_download_timeout(
        progress_key: str,
        timeout_seconds: int = 300
    ) -> bool:
        """
        检查下载是否超时
        
        Args:
            progress_key: 进度状态键
            timeout_seconds: 超时秒数
            
        Returns:
            bool: 是否超时
        """
        if progress_key not in st.session_state:
            return False
            
        progress_state = st.session_state[progress_key]
        started_at = progress_state.get("started_at", time.time())
        
        if time.time() - started_at >= timeout_seconds:
            progress_state["status"] = "timeout"
            progress_state["current_step"] = "下载超时，请稍后重试"
            return True
            
        return False

    @staticmethod
    def handle_download_retry(
        progress_key: str,
        download_func: Callable[[], Any],
        data_name: str,
        max_retries: int = 3,
        retry_interval: int = 30
    ) -> bool:
        """
        处理下载重试逻辑
        
        Args:
            progress_key: 进度状态键
            download_func: 下载函数
            data_name: 数据名称
            max_retries: 最大重试次数
            retry_interval: 重试间隔（秒）
            
        Returns:
            bool: 是否成功或需要等待
        """
        progress_state = st.session_state.get(progress_key, {})
        next_retry_at = progress_state.get("next_retry_at")
        
        # 检查是否还在等待重试
        if next_retry_at and time.time() < next_retry_at:
            return False
        
        retry_count = progress_state.get("retry_count", 0)
        
        if retry_count >= max_retries:
            # 尝试容错模式
            progress_state["status"] = "tolerance_mode"
            progress_state["current_step"] = "进入容错模式下载..."
            return False
        
        try:
            # 更新重试状态
            progress_state["status"] = "retrying" if retry_count > 0 else "running"
            progress_state["retry_count"] = retry_count
            progress_state["current_step"] = (
                f"第 {retry_count} 次重试: {data_name}" if retry_count > 0 
                else f"{data_name} 下载中..."
            )
            
            # 执行下载
            result = download_func()
            
            if result:
                progress_state["status"] = "completed"
                progress_state["progress"] = 100
                progress_state["current_step"] = f"{data_name} 下载完成"
                progress_state.pop("next_retry_at", None)
                return True
            else:
                raise Exception(f"{data_name} 下载失败")
                
        except Exception as e:
            if retry_count < max_retries:
                progress_state["retry_count"] = retry_count + 1
                progress_state["status"] = "retrying"
                progress_state["current_step"] = f"准备重试: {str(e)}"
                progress_state["next_retry_at"] = time.time() + retry_interval
                return False
            else:
                progress_state["status"] = "error"
                progress_state["current_step"] = f"重试失败: {str(e)}"
                return False