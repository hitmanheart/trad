"""
ProgressRenderer 契约测试

验证 ProgressRenderer 组件是否符合契约定义。
"""
import pytest
import streamlit as st
from unittest.mock import patch, MagicMock

from ui.components.progress_renderer import ProgressRenderer
from contracts.progress_renderer_contract import ProgressInfo


class TestProgressRendererContract:
    """ProgressRenderer 契约测试"""

    def setup_method(self):
        """测试前准备"""
        # 清理 session_state
        if hasattr(st, 'session_state'):
            st.session_state.clear()

    @patch('streamlit.progress')
    @patch('streamlit.info')
    @patch('streamlit.success')
    @patch('streamlit.error')
    @patch('streamlit.warning')
    @patch('streamlit.write')
    @patch('streamlit.button')
    @patch('streamlit.columns')
    def test_render_single_progress_contract_compliance(
        self, mock_columns, mock_button, mock_write, mock_warning,
        mock_error, mock_success, mock_info, mock_progress
    ):
        """测试 render_single_progress 方法契约合规性"""
        
        # 准备测试数据
        progress_data: ProgressInfo = {
            "status": "running",
            "current_step": "下载中",
            "progress": 50,
            "downloaded": 100,
            "total": 200,
            "retry_count": 0,
            "max_retries": 3
        }
        
        st.session_state["test_progress"] = progress_data
        
        # 测试方法存在性
        assert hasattr(ProgressRenderer, 'render_single_progress')
        assert callable(getattr(ProgressRenderer, 'render_single_progress'))
        
        # 测试方法签名
        import inspect
        sig = inspect.signature(ProgressRenderer.render_single_progress)
        params = list(sig.parameters.keys())
        
        expected_params = ['progress_key', 'data_name', 'show_clear_button', 'clear_button_key']
        assert all(param in params for param in expected_params)
        
        # 测试正常调用
        ProgressRenderer.render_single_progress(
            progress_key="test_progress",
            data_name="测试数据",
            show_clear_button=True,
            clear_button_key="test_clear"
        )
        
        # 验证渲染组件被调用（由于内部实现调用了辅助方法，这里验证核心组件）
        # 注意：实际的渲染逻辑在辅助方法中，这里主要验证方法能正常执行

    @patch('streamlit.columns')
    @patch('streamlit.subheader')
    def test_render_dual_progress_contract_compliance(
        self, mock_subheader, mock_columns
    ):
        """测试 render_dual_progress 方法契约合规性"""
        
        # 模拟两列布局
        mock_col1 = MagicMock()
        mock_col2 = MagicMock()
        mock_columns.return_value = [mock_col1, mock_col2]
        
        # 测试方法存在性
        assert hasattr(ProgressRenderer, 'render_dual_progress')
        assert callable(getattr(ProgressRenderer, 'render_dual_progress'))
        
        # 测试方法签名
        import inspect
        sig = inspect.signature(ProgressRenderer.render_dual_progress)
        params = list(sig.parameters.keys())
        
        expected_params = ['stock_progress_key', 'fund_progress_key', 'clear_button_key']
        assert all(param in params for param in expected_params)
        
        # 测试正常调用
        ProgressRenderer.render_dual_progress(
            stock_progress_key="stock_progress",
            fund_progress_key="fund_progress",
            clear_button_key="clear_dual"
        )
        
        # 验证两列布局被创建
        mock_columns.assert_called_with(2)

    @patch('streamlit.columns')
    @patch('streamlit.write')
    @patch('streamlit.progress')
    @patch('streamlit.info')
    @patch('streamlit.success')
    @patch('streamlit.error')
    @patch('streamlit.button')
    @patch('streamlit.rerun')  # 使用 st.rerun 而不是 st.experimental_rerun
    def test_render_news_progress_contract_compliance(
        self, mock_rerun, mock_button, mock_error, mock_success, 
        mock_info, mock_progress, mock_write, mock_columns
    ):
        """测试 render_news_progress 方法契约合规性"""
        
        # 模拟三列布局
        mock_col1 = MagicMock()
        mock_col2 = MagicMock()
        mock_col3 = MagicMock()
        mock_columns.return_value = [mock_col1, mock_col2, mock_col3]
        
        # 准备测试数据
        progress_data = {
            "status": "running",
            "progress": 75,
            "downloaded": 150,
            "current_step": "正在下载新闻数据"
        }
        st.session_state["news_progress"] = progress_data
        
        # 测试方法存在性
        assert hasattr(ProgressRenderer, 'render_news_progress')
        assert callable(getattr(ProgressRenderer, 'render_news_progress'))
        
        # 测试方法签名
        import inspect
        sig = inspect.signature(ProgressRenderer.render_news_progress)
        params = list(sig.parameters.keys())
        
        expected_params = ['progress_key', 'clear_button_key']
        assert all(param in params for param in expected_params)
        
        # 测试正常调用
        ProgressRenderer.render_news_progress(
            progress_key="news_progress",
            clear_button_key="clear_news"
        )
        
        # 验证三列布局被创建
        mock_columns.assert_called_with(3)

    def test_progress_key_not_exists_handling(self):
        """测试进度键不存在时的处理"""
        
        # 确保 session_state 中没有对应键
        if "non_existent_key" in st.session_state:
            del st.session_state["non_existent_key"]
        
        # 应该静默返回，不抛出异常
        try:
            ProgressRenderer.render_single_progress(
                progress_key="non_existent_key",
                data_name="测试数据"
            )
        except Exception as e:
            pytest.fail(f"应该静默处理不存在的进度键，但抛出了异常: {e}")

    def test_clear_button_contract_validation(self):
        """测试清除按钮契约验证"""
        
        # show_clear_button=True 时，clear_button_key 不能为 None
        with pytest.raises((ValueError, TypeError, AssertionError)):
            ProgressRenderer.render_single_progress(
                progress_key="test_key",
                data_name="测试数据",
                show_clear_button=True,
                clear_button_key=None
            )

    def test_data_name_not_empty_validation(self):
        """测试数据名称不能为空的验证"""
        
        # data_name 不能为空
        with pytest.raises((ValueError, AssertionError)):
            ProgressRenderer.render_single_progress(
                progress_key="test_key",
                data_name=""
            )

    def test_return_type_compliance(self):
        """测试返回类型合规性"""
        
        # 所有渲染方法都应该返回 None
        result1 = ProgressRenderer.render_single_progress(
            progress_key="test_key",
            data_name="测试数据"
        )
        assert result1 is None
        
        result2 = ProgressRenderer.render_dual_progress()
        assert result2 is None
        
        result3 = ProgressRenderer.render_news_progress()
        assert result3 is None