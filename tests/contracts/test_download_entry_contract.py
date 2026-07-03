#!/usr/bin/env python3
"""下载入口契约测试"""
from unittest.mock import MagicMock, Mock, patch

import pytest
import streamlit as st

from tests.base.base_test_case import BaseTestCase
from zui.components.download_entry import DownloadEntry


class TestDownloadEntryContract(BaseTestCase):
    """下载入口契约测试类"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)
        # 清理session_state
        if hasattr(st, "session_state"):
            st.session_state.clear()

    def teardown_method(self, method: object | None = None) -> None:
        """测试后清理"""
        super().teardown_method(method)
        # 清理session_state
        if hasattr(st, "session_state"):
            st.session_state.clear()

    @patch("streamlit.button")
    def test_render_download_button_contract_compliance(self, mock_button: MagicMock) -> None:
        """测试render_download_button方法契约合规性"""
        mock_button.return_value = True
        mock_callback = MagicMock()

        # 测试方法存在性和签名
        result = DownloadEntry.render_download_button(
            button_text="测试按钮",
            button_key="test_button",
            download_config={"test": "config"},
            on_confirm=mock_callback,
            disabled=False,
            button_type="primary",
        )

        # 验证返回类型
        self.assertIsInstance(result, bool)

        # 验证回调被调用
        mock_callback.assert_called_once()

        # 验证streamlit按钮被调用
        mock_button.assert_called_once()

    def test_initialize_progress_state_contract_compliance(self) -> None:
        """测试initialize_progress_state方法契约合规性"""
        progress_key = "test_progress"
        data_name = "测试数据"
        initial_step = "测试步骤"

        # 测试方法存在性和签名
        result = DownloadEntry.initialize_progress_state(
            progress_key=progress_key, data_name=data_name, initial_step=initial_step
        )

        # 验证返回类型
        self.assertIsInstance(result, dict)

        # 验证必需字段存在
        required_fields = [
            "status",
            "progress",
            "current_step",
            "downloaded",
            "total",
            "data_name",
            "started_at",
            "retry_count",
            "max_retries",
            "errors",
        ]
        for field in required_fields:
            self.assertIn(field, result)

        # 验证字段类型
        self.assertIsInstance(result["status"], str)
        self.assertIsInstance(result["progress"], int)
        self.assertIsInstance(result["current_step"], str)
        self.assertIsInstance(result["downloaded"], int)
        self.assertIsInstance(result["total"], int)
        self.assertIsInstance(result["data_name"], str)
        self.assertIsInstance(result["started_at"], float)
        self.assertIsInstance(result["retry_count"], int)
        self.assertIsInstance(result["max_retries"], int)
        self.assertIsInstance(result["errors"], list)

        # 验证session_state被更新
        self.assertIn(progress_key, st.session_state)
        self.assertEqual(st.session_state[progress_key], result)

    @patch("zui.components.download_entry.submit_background_task")
    @patch("zui.components.download_entry.audit_logger")
    @patch("zui.components.download_entry.generate_trace_id")
    def test_start_background_download_contract_compliance(
        self,
        mock_trace_id: MagicMock,
        mock_audit_logger: MagicMock,
        mock_submit_task: MagicMock,
    ) -> None:
        """测试start_background_download方法契约合规性"""
        mock_trace_id.return_value = "test_trace_id"
        mock_download_func = MagicMock(return_value=True)
        _ = mock_audit_logger
        mock_future = MagicMock()
        mock_submit_task.return_value = mock_future

        # 初始化进度状态
        progress_key = "test_progress"
        DownloadEntry.initialize_progress_state(progress_key, "测试数据")

        # 测试方法存在性和签名
        DownloadEntry.start_background_download(
            task_name="test_task",
            download_func=mock_download_func,
            progress_key=progress_key,
            data_name="测试数据",
            trace_id="custom_trace_id",
        )

        # 验证任务被提交
        mock_submit_task.assert_called_once()

        # 验证方法执行完成（不验证审计日志，因为它在worker函数内部）
        # 审计日志会在实际执行下载任务时被调用

    @patch("threading.Thread")
    @patch("zinfra.base.audit.audit_logger.log")
    @patch("zinfra.base.audit.generate_trace_id")
    def test_start_threaded_download_contract_compliance(
        self,
        mock_trace_id: MagicMock,
        mock_audit_log: MagicMock,
        mock_thread: MagicMock,
    ) -> None:
        """测试start_threaded_download方法契约合规性"""
        mock_trace_id.return_value = "test_trace_id"
        _ = mock_audit_log
        mock_download_func = MagicMock(return_value=True)
        mock_thread_instance = MagicMock()
        mock_thread.return_value = mock_thread_instance

        # 初始化进度状态
        progress_key = "test_progress"
        DownloadEntry.initialize_progress_state(progress_key, "测试数据")

        # 测试方法存在性和签名
        result = DownloadEntry.start_threaded_download(
            download_func=mock_download_func,
            progress_key=progress_key,
            data_name="测试数据",
            trace_id="custom_trace_id",
        )

        # 验证返回类型
        self.assertEqual(result, mock_thread_instance)

        # 验证线程被创建和启动
        mock_thread.assert_called_once()
        mock_thread_instance.start.assert_called_once()

    @patch("streamlit.markdown")
    @patch("streamlit.info")
    @patch("streamlit.button")
    def test_render_download_confirmation_contract_compliance(
        self,
        mock_button: MagicMock,
        mock_info: MagicMock,
        mock_markdown: MagicMock,
    ) -> None:
        """测试render_download_confirmation方法契约合规性"""
        mock_button.return_value = True

        # 测试方法存在性和签名
        result = DownloadEntry.render_download_confirmation(
            title="测试下载",
            download_items=["项目1", "项目2"],
            button_text="开始下载",
            button_key="test_confirm",
        )

        # 验证返回类型
        self.assertIsInstance(result, bool)

        # 验证UI组件被调用
        mock_markdown.assert_called_once()
        mock_info.assert_called_once()
        mock_button.assert_called_once()

    def test_update_download_history_contract_compliance(self) -> None:
        """测试update_download_history方法契约合规性"""
        history_key = "test_history"
        record = {"source": "测试", "count": 100, "status": "成功"}

        # 测试方法存在性和签名
        DownloadEntry.update_download_history(history_key=history_key, record=record, max_records=5)

        # 验证历史记录被创建
        self.assertIn(history_key, st.session_state)
        self.assertIsInstance(st.session_state[history_key], list)

        # 验证记录被添加
        self.assertEqual(len(st.session_state[history_key]), 1)

        # 验证时间戳被添加
        added_record = st.session_state[history_key][0]
        self.assertIn("time", added_record)
        self.assertIn("source", added_record)
        self.assertIn("count", added_record)
        self.assertIn("status", added_record)

    def test_check_download_timeout_contract_compliance(self) -> None:
        """测试check_download_timeout方法契约合规性"""
        progress_key = "test_progress"

        # 测试不存在的进度键
        result = DownloadEntry.check_download_timeout(progress_key, 300)
        self.assertIsInstance(result, bool)
        self.assertFalse(result)

        # 初始化进度状态
        DownloadEntry.initialize_progress_state(progress_key, "测试数据")

        # 测试未超时情况
        result = DownloadEntry.check_download_timeout(progress_key, 300)
        self.assertIsInstance(result, bool)
        self.assertFalse(result)

    def test_handle_download_retry_contract_compliance(self) -> None:
        """测试handle_download_retry方法契约合规性"""
        progress_key = "test_progress"
        mock_download_func = MagicMock(return_value=True)

        # 初始化进度状态
        DownloadEntry.initialize_progress_state(progress_key, "测试数据")

        # 测试方法存在性和签名
        result = DownloadEntry.handle_download_retry(
            progress_key=progress_key,
            download_func=mock_download_func,
            data_name="测试数据",
            max_retries=3,
            retry_interval=30,
        )

        # 验证返回类型
        self.assertIsInstance(result, bool)

        # 验证下载函数被调用
        mock_download_func.assert_called_once()

    def test_progress_key_not_empty_validation(self) -> None:
        """测试progress_key不能为空的验证"""
        with self.assertRaises((ValueError, TypeError)):
            DownloadEntry.initialize_progress_state("", "测试数据")

    def test_return_type_compliance(self) -> None:
        """测试所有方法的返回类型合规性"""
        # render_download_button 返回 bool
        with patch("streamlit.button", return_value=False):
            button_result = DownloadEntry.render_download_button(button_text="测试", button_key="test")
            self.assertIsInstance(button_result, bool)

        # initialize_progress_state 返回 dict
        state_result = DownloadEntry.initialize_progress_state("test_key", "测试数据")
        self.assertIsInstance(state_result, dict)

        # start_background_download 返回 None
        with patch("zui.components.download_entry.submit_background_task"):
            background_result = DownloadEntry.start_background_download(
                task_name="test", download_func=lambda: None, progress_key="test"
            )
            self.assertIsNone(background_result)

        # start_threaded_download 返回 Thread
        with patch("threading.Thread") as mock_thread:
            mock_thread_instance = Mock()
            mock_thread.return_value = mock_thread_instance
            thread_result = DownloadEntry.start_threaded_download(
                download_func=lambda: None, progress_key="test"
            )
            self.assertEqual(thread_result, mock_thread_instance)

        # render_download_confirmation 返回 bool
        with patch("streamlit.button", return_value=True):
            confirmation_result = DownloadEntry.render_download_confirmation(
                title="测试", download_items=[], button_key="test"
            )
            self.assertIsInstance(confirmation_result, bool)

        # update_download_history 返回 None
        history_result = DownloadEntry.update_download_history("test_key", {})
        self.assertIsNone(history_result)

        # check_download_timeout 返回 bool
        timeout_result = DownloadEntry.check_download_timeout("test_key", 300)
        self.assertIsInstance(timeout_result, bool)

        # handle_download_retry 返回 bool
        with patch("time.sleep"):  # 避免实际等待
            retry_result = DownloadEntry.handle_download_retry("test_key", lambda: True, "测试数据")
            self.assertIsInstance(retry_result, bool)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
