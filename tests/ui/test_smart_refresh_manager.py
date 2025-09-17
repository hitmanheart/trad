"""智能刷新管理器的测试用例"""

import time
from unittest.mock import MagicMock, patch

import streamlit as st

from ui.utils.smart_refresh_manager import (
    RefreshCondition,
    RefreshTrigger,
    SmartRefreshManager,
    get_smart_refresh_manager,
)


class TestSmartRefreshManager:
    """智能刷新管理器测试类"""

    def setup_method(self):
        """测试前置设置"""
        # 模拟Streamlit会话状态
        if not hasattr(st, "session_state"):
            st.session_state = MagicMock()
        st.session_state.smart_refresh_manager = {
            "last_refresh_times": {},
            "last_states": {},
            "refresh_count": 0,
        }
        self.manager = SmartRefreshManager()

    def test_should_refresh_task_progress_change(self):
        """测试任务进度变化时的刷新判断"""
        # 第一次调用应该返回True
        assert self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 50})

        # 相同进度不应该刷新（在最小间隔内）
        assert not self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 50})

        # 进度变化应该刷新
        time.sleep(2.1)  # 等待超过最小间隔
        assert self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 75})

    def test_should_refresh_status_change(self):
        """测试状态变化时的刷新判断"""
        # 第一次调用应该返回True
        assert self.manager.should_refresh(RefreshTrigger.TASK_STATUS_CHANGE, "running")

        # 相同状态不应该刷新（在最小间隔内）
        assert not self.manager.should_refresh(RefreshTrigger.TASK_STATUS_CHANGE, "running")

        # 状态变化应该刷新
        time.sleep(1.1)  # 等待超过最小间隔
        assert self.manager.should_refresh(RefreshTrigger.TASK_STATUS_CHANGE, "completed")

    def test_should_refresh_time_interval(self):
        """测试时间间隔刷新"""
        from ui.utils.smart_refresh_manager import RefreshCondition

        # 临时修改周期性刷新的配置为更短的间隔
        original_condition = self.manager.refresh_conditions[RefreshTrigger.PERIODIC]
        self.manager.refresh_conditions[RefreshTrigger.PERIODIC] = RefreshCondition(
            trigger=RefreshTrigger.PERIODIC,
            min_interval=0.5,  # 最小间隔0.5秒
            max_interval=1.0,  # 最大间隔1秒
        )

        try:
            # 第一次调用，应该刷新
            result1 = self.manager.should_refresh(RefreshTrigger.PERIODIC, {"interval_seconds": 1})
            assert result1 is True

            # 立即再次调用，不应该刷新（未超过最小间隔）
            result2 = self.manager.should_refresh(RefreshTrigger.PERIODIC, {"interval_seconds": 1})
            assert result2 is False

            # 不同状态应该立即刷新（超过最小间隔）
            time.sleep(0.6)  # 等待超过最小间隔
            result3 = self.manager.should_refresh(
                RefreshTrigger.PERIODIC,
                {"interval_seconds": 2},  # 不同的间隔参数
            )
            assert result3 is True

            # 无状态的周期性刷新测试
            time.sleep(0.6)  # 等待超过最小间隔
            result4 = self.manager.should_refresh(RefreshTrigger.PERIODIC)
            assert result4 is True

        finally:
            # 恢复原始配置
            self.manager.refresh_conditions[RefreshTrigger.PERIODIC] = original_condition

    def test_should_refresh_user_action(self):
        """测试用户操作触发的刷新判断"""
        # 用户操作应该立即刷新
        result1 = self.manager.should_refresh(
            RefreshTrigger.USER_ACTION, {"action": "button_click"}
        )
        assert result1 is True

        # 短时间内的相同操作不应该重复刷新
        result2 = self.manager.should_refresh(
            RefreshTrigger.USER_ACTION, {"action": "button_click"}
        )
        assert result2 is False

        # 等待超过最大间隔后应该可以刷新（即使状态相同）
        time.sleep(2.1)  # 等待超过用户操作的最大间隔
        result3 = self.manager.should_refresh(
            RefreshTrigger.USER_ACTION, {"action": "button_click"}
        )
        assert result3 is True

        # 不同的操作应该立即刷新
        time.sleep(0.6)  # 等待超过最小间隔
        result4 = self.manager.should_refresh(
            RefreshTrigger.USER_ACTION, {"action": "different_click"}
        )
        assert result4 is True

    def test_should_refresh_error_occurred(self):
        """测试错误发生时的刷新判断"""
        # 错误发生应该立即刷新
        result1 = self.manager.should_refresh(
            RefreshTrigger.ERROR_OCCURRED, {"error": "connection_failed"}
        )
        assert result1 is True

        # 短时间内的相同错误不应该重复刷新
        result2 = self.manager.should_refresh(
            RefreshTrigger.ERROR_OCCURRED, {"error": "connection_failed"}
        )
        assert result2 is False

        # 等待超过最大间隔后应该可以刷新（即使错误相同）
        time.sleep(5.1)  # 等待超过错误的最大间隔
        result3 = self.manager.should_refresh(
            RefreshTrigger.ERROR_OCCURRED, {"error": "connection_failed"}
        )
        assert result3 is True

        # 不同的错误应该立即刷新
        time.sleep(1.1)  # 等待超过最小间隔
        result4 = self.manager.should_refresh(
            RefreshTrigger.ERROR_OCCURRED, {"error": "timeout_error"}
        )
        assert result4 is True

    @patch("streamlit.rerun")
    def test_request_refresh(self, mock_rerun):
        """测试请求刷新功能"""
        # 模拟should_refresh返回True
        with patch.object(self.manager, "should_refresh", return_value=True):
            result = self.manager.request_refresh(RefreshTrigger.USER_ACTION, {"action": "test"})
            assert result is True
            mock_rerun.assert_called_once()

        # 模拟should_refresh返回False
        with patch.object(self.manager, "should_refresh", return_value=False):
            mock_rerun.reset_mock()
            result = self.manager.request_refresh(RefreshTrigger.USER_ACTION, {"action": "test"})
            assert result is False
            mock_rerun.assert_not_called()

    @patch("time.sleep")
    @patch("streamlit.rerun")
    def test_request_refresh_with_delay(self, mock_rerun, mock_sleep):
        """测试带延迟的刷新请求"""
        with patch.object(self.manager, "should_refresh", return_value=True):
            result = self.manager.request_refresh(
                RefreshTrigger.USER_ACTION, {"action": "test"}, delay=2.0
            )

            assert result is True
            mock_sleep.assert_called_once_with(2.0)
            mock_rerun.assert_called_once()

    def test_reset_conditions(self):
        """测试重置刷新条件"""
        # 先触发一些刷新
        self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 50})
        self.manager.should_refresh(RefreshTrigger.USER_ACTION, {"action": "click"})

        # 重置条件
        self.manager.reset_refresh_state()

        # 重置后应该可以立即刷新
        assert self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 50})
        assert self.manager.should_refresh(RefreshTrigger.USER_ACTION, {"action": "click"})

    def test_get_smart_refresh_manager_singleton(self):
        """测试单例模式"""
        manager1 = get_smart_refresh_manager()
        manager2 = get_smart_refresh_manager()

        assert manager1 is manager2

    def test_refresh_condition_creation(self):
        """测试刷新条件创建"""
        condition = RefreshCondition(
            trigger=RefreshTrigger.DOWNLOAD_PROGRESS, min_interval=1.0, max_interval=5.0
        )

        assert condition.trigger == RefreshTrigger.DOWNLOAD_PROGRESS
        assert condition.min_interval == 1.0
        assert condition.max_interval == 5.0

    def test_complex_refresh_scenario(self):
        """测试复杂的刷新场景"""
        # 模拟复杂的刷新场景

        # 1. 任务开始运行
        assert (
            self.manager.should_refresh(RefreshTrigger.TASK_STATUS_CHANGE, {"status": "running"})
            is True
        )

        # 2. 进度更新
        time.sleep(1.1)  # 等待超过最小间隔
        assert (
            self.manager.should_refresh(RefreshTrigger.DOWNLOAD_PROGRESS, {"progress": 25}) is True
        )

        # 3. 用户点击按钮
        time.sleep(0.6)  # 等待超过用户操作最小间隔
        assert self.manager.should_refresh(RefreshTrigger.USER_ACTION, {"action": "pause"}) is True
