"""智能页面刷新管理器

优化Streamlit页面刷新逻辑，避免不必要的重新渲染
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

import streamlit as st


class RefreshTrigger(Enum):
    """刷新触发器类型"""

    TASK_STATUS_CHANGE = "task_status_change"
    DOWNLOAD_PROGRESS = "download_progress"
    USER_ACTION = "user_action"
    ERROR_OCCURRED = "error_occurred"
    PERIODIC = "periodic"


@dataclass
class RefreshCondition:
    """刷新条件"""

    trigger: RefreshTrigger
    min_interval: float  # 最小刷新间隔（秒）
    max_interval: float  # 最大刷新间隔（秒）
    condition_func: Callable | None = None  # 自定义条件函数


class SmartRefreshManager:
    """智能页面刷新管理器

    根据不同的触发条件和状态变化，智能决定是否需要刷新页面
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # 刷新条件配置
        self.refresh_conditions = {
            RefreshTrigger.TASK_STATUS_CHANGE: RefreshCondition(
                trigger=RefreshTrigger.TASK_STATUS_CHANGE,
                min_interval=1.0,  # 任务状态变化最少1秒刷新一次
                max_interval=5.0,  # 最多5秒刷新一次
            ),
            RefreshTrigger.DOWNLOAD_PROGRESS: RefreshCondition(
                trigger=RefreshTrigger.DOWNLOAD_PROGRESS,
                min_interval=2.0,  # 下载进度最少2秒刷新一次
                max_interval=10.0,  # 最多10秒刷新一次
            ),
            RefreshTrigger.USER_ACTION: RefreshCondition(
                trigger=RefreshTrigger.USER_ACTION,
                min_interval=0.5,  # 用户操作最少0.5秒刷新一次
                max_interval=2.0,  # 最多2秒刷新一次
            ),
            RefreshTrigger.ERROR_OCCURRED: RefreshCondition(
                trigger=RefreshTrigger.ERROR_OCCURRED,
                min_interval=0.1,  # 错误发生立即刷新
                max_interval=1.0,
            ),
            RefreshTrigger.PERIODIC: RefreshCondition(
                trigger=RefreshTrigger.PERIODIC,
                min_interval=30.0,  # 定期刷新最少30秒一次
                max_interval=60.0,  # 最多60秒刷新一次
            ),
        }

        # 状态跟踪
        self._last_refresh_times: dict[RefreshTrigger, float] = {}
        self._last_states: dict[str, Any] = {}
        self._pending_refreshes: set[RefreshTrigger] = set()

        # 初始化会话状态
        self._init_session_state()

    def _init_session_state(self):
        """初始化会话状态"""
        if "smart_refresh_manager" not in st.session_state:
            st.session_state.smart_refresh_manager = {
                "last_refresh_times": {},
                "last_states": {},
                "refresh_count": 0,
            }

    def should_refresh(self, trigger: RefreshTrigger, current_state: Any = None) -> bool:
        """判断是否应该刷新页面

        Args:
            trigger: 刷新触发器
            current_state: 当前状态（用于状态变化检测）

        Returns:
            是否应该刷新
        """
        condition = self.refresh_conditions.get(trigger)
        if not condition:
            return False

        current_time = time.time()
        last_refresh_time = self._last_refresh_times.get(trigger, 0)
        time_since_last_refresh = current_time - last_refresh_time

        # 检查最小间隔
        if time_since_last_refresh < condition.min_interval:
            return False

        # 检查状态变化（如果提供了当前状态）
        if current_state is not None:
            state_key = f"{trigger.value}_state"
            last_state = self._last_states.get(state_key)

            if last_state == current_state:
                # 状态未变化，检查是否超过最大间隔
                if time_since_last_refresh < condition.max_interval:
                    return False

            # 更新状态
            self._last_states[state_key] = current_state

        # 检查自定义条件
        if condition.condition_func and not condition.condition_func():
            return False

        # 记录刷新时间
        self._last_refresh_times[trigger] = current_time
        return True

    def request_refresh(
        self, trigger: RefreshTrigger, current_state: Any = None, delay: float = 0
    ) -> bool:
        """请求页面刷新

        Args:
            trigger: 刷新触发器
            current_state: 当前状态
            delay: 延迟刷新时间（秒）

        Returns:
            是否执行了刷新
        """
        if not self.should_refresh(trigger, current_state):
            return False

        try:
            if delay > 0:
                self.logger.debug(f"Queueing refresh with delay {delay}s (executed immediately).")

            st.session_state.smart_refresh_manager["refresh_count"] += 1
            self.logger.debug(f"执行页面刷新，触发来自: {trigger.value}")
            st.experimental_rerun()
            return True

        except Exception as e:
            self.logger.error(f"页面刷新失败: {e}")
            return False

    def refresh_if_task_running(self, task_status: dict[str, Any]) -> bool:
        """如果任务正在运行则刷新页面

        Args:
            task_status: 任务状态信息

        Returns:
            是否执行了刷新
        """
        is_running = task_status.get("status") == "running"

        if is_running:
            return self.request_refresh(
                trigger=RefreshTrigger.TASK_STATUS_CHANGE,
                current_state=task_status,
                delay=1.0,  # 等待1秒后刷新
            )

        return False

    def refresh_if_download_progress_changed(self, progress_info: dict[str, Any]) -> bool:
        """如果下载进度发生变化则刷新页面

        Args:
            progress_info: 进度信息

        Returns:
            是否执行了刷新
        """
        return self.request_refresh(
            trigger=RefreshTrigger.DOWNLOAD_PROGRESS,
            current_state=progress_info,
            delay=2.0,  # 等待2秒后刷新
        )

    def refresh_on_user_action(self, action_type: str) -> bool:
        """用户操作后刷新页面

        Args:
            action_type: 操作类型

        Returns:
            是否执行了刷新
        """
        return self.request_refresh(
            trigger=RefreshTrigger.USER_ACTION,
            current_state=action_type,
            delay=0.5,  # 等待0.5秒后刷新
        )

    def refresh_on_error(self, error_info: dict[str, Any]) -> bool:
        """错误发生时刷新页面

        Args:
            error_info: 错误信息

        Returns:
            是否执行了刷新
        """
        return self.request_refresh(
            trigger=RefreshTrigger.ERROR_OCCURRED,
            current_state=error_info,
            delay=0.1,  # 几乎立即刷新
        )

    def periodic_refresh_if_needed(self) -> bool:
        """定期刷新（如果需要）

        Returns:
            是否执行了刷新
        """
        return self.request_refresh(trigger=RefreshTrigger.PERIODIC, current_state=time.time())

    def get_refresh_statistics(self) -> dict[str, Any]:
        """获取刷新统计信息"""
        session_data = st.session_state.get("smart_refresh_manager", {})

        return {
            "total_refreshes": session_data.get("refresh_count", 0),
            "last_refresh_times": dict(self._last_refresh_times),
            "pending_refreshes": list(self._pending_refreshes),
            "refresh_conditions": {
                trigger.value: {
                    "min_interval": condition.min_interval,
                    "max_interval": condition.max_interval,
                }
                for trigger, condition in self.refresh_conditions.items()
            },
        }

    def reset_refresh_state(self) -> None:
        """重置刷新状态"""
        self._last_refresh_times.clear()
        self._last_states.clear()
        self._pending_refreshes.clear()

        if "smart_refresh_manager" in st.session_state:
            st.session_state.smart_refresh_manager = {
                "last_refresh_times": {},
                "last_states": {},
                "refresh_count": 0,
            }


# 全局刷新管理器实例
_global_refresh_manager = None


def get_smart_refresh_manager() -> SmartRefreshManager:
    """获取全局智能刷新管理器实例"""
    global _global_refresh_manager
    if _global_refresh_manager is None:
        _global_refresh_manager = SmartRefreshManager()
    return _global_refresh_manager
