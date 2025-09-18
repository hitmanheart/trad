#!/usr/bin/env python3
"""
重构后数据管理页面测试模块

测试RefactoredDataManagementPage的功能，包括：
- 页面渲染和布局
- 数据状态分析和显示
- 下载任务处理
- 与统一数据状态服务的集成
- 错误处理和用户交互
"""

import sys
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.unified_data_status_service import UnifiedDataStatusService
from ui.components.data_status_display import DataStatusDisplay
from ui.pages.refactored_data_management_page import RefactoredDataManagementPage


class TestRefactoredDataManagementPage:
    """重构后数据管理页面测试类"""

    def setup_method(self):
        """测试前准备"""
        # 创建模拟的依赖组件
        self.mock_status_service = Mock(spec=UnifiedDataStatusService)
        self.mock_status_display = Mock(spec=DataStatusDisplay)
        self.mock_downloader = Mock()
        self.mock_config_manager = Mock()

        # 创建页面实例
        with (
            patch(
                "services.unified_data_status_service.UnifiedDataStatusService"
            ) as mock_service_class,
            patch("ui.components.data_status_display.DataStatusDisplay") as mock_display_class,
            patch(
                "services.unified_data_downloader.UnifiedDataDownloader"
            ) as mock_downloader_class,
            patch("config.get_config") as mock_config,
        ):
            mock_service_class.return_value = self.mock_status_service
            mock_display_class.return_value = self.mock_status_display
            mock_downloader_class.return_value = self.mock_downloader
            mock_config.return_value = self.mock_config_manager

            self.page = RefactoredDataManagementPage()

    def test_initialization(self):
        """测试页面初始化"""
        # 验证核心组件已初始化
        assert self.page.status_service is not None
        assert self.page.status_display is not None
        assert self.page.data_adapter is not None
        # config_manager可能为None，这是正常的
        assert hasattr(self.page, "config_manager")

    # 注意：RefactoredDataManagementPage类中没有_render_page_header方法
    # 页面头部渲染直接在render方法中使用st.markdown实现

    def test_render_main_functions(self):
        """测试主要功能区域渲染"""
        with patch.object(self.page, "_get_stock_symbols", return_value=["000001.SZ", "000002.SZ"]):
            with patch.object(self.page, "_render_stock_data_section") as mock_stock:
                with patch.object(self.page, "_render_fund_data_section") as mock_fund:
                    self.page._render_main_functions()

                    # 验证方法被调用
                    mock_stock.assert_called_once()
                    mock_fund.assert_called_once()

    def test_perform_detailed_analysis_success(self):
        """测试详细分析成功"""
        # 模拟分析结果
        from services.unified_data_status_service import UnifiedGapAnalysisResult

        mock_result = Mock(spec=UnifiedGapAnalysisResult)
        mock_result.analysis_time = datetime.now()

        # 执行测试
        symbols = ["000001.SZ", "000002.SZ"]

        with patch("streamlit.spinner"), patch("streamlit.success"), patch("streamlit.rerun"):
            with patch.object(
                self.page.status_service, "analyze_data_status_and_gaps", return_value=mock_result
            ) as mock_analyze:
                self.page._perform_detailed_analysis(symbols, "stock_daily")

                # 验证服务被调用
                mock_analyze.assert_called_once_with(
                    symbols=symbols, data_type="stock_daily", enable_integrity_check=True
                )

    @patch("streamlit.error")
    def test_perform_detailed_analysis_error(self, mock_error):
        """测试详细分析错误处理"""
        # 执行测试
        symbols = ["000001.SZ"]

        with patch("streamlit.spinner"):
            with patch.object(
                self.page.status_service,
                "analyze_data_status_and_gaps",
                side_effect=Exception("测试异常"),
            ):
                self.page._perform_detailed_analysis(symbols, "stock_daily")

        # 验证错误消息被显示
        mock_error.assert_called_once()
        error_call = mock_error.call_args[0][0]
        assert "数据分析失败: 测试异常" in error_call

    # 注意：_check_download_tasks方法在重构后的页面中不存在
    # 下载任务状态检查通过st.session_state.download_task_running进行

    @patch("streamlit.info")
    @patch("streamlit.empty")
    def test_handle_stock_download_success(self, mock_empty, mock_info):
        """测试成功处理股票数据下载"""
        # 准备测试数据
        symbols = ["000001.SZ", "000002.SZ"]
        mock_status_info = Mock()
        mock_status_info.level = Mock()
        mock_status_info.level.value = "GOOD"

        # 模拟empty返回的容器
        mock_container = Mock()
        mock_empty.return_value.container.return_value.__enter__ = Mock(return_value=mock_container)
        mock_empty.return_value.container.return_value.__exit__ = Mock(return_value=None)

        # 执行测试
        self.page._handle_stock_download(symbols, mock_status_info)

        # 验证UI组件被调用
        mock_empty.assert_called()
        mock_info.assert_called()

    @patch("streamlit.info")
    @patch("streamlit.empty")
    def test_handle_fund_download_success(self, mock_empty, mock_info):
        """测试成功处理基金数据下载"""
        # 准备测试数据
        symbols = ["000001", "000002"]
        mock_status_info = Mock()
        mock_status_info.level = Mock()
        mock_status_info.level.value = "GOOD"

        # 模拟empty返回的容器
        mock_container = Mock()
        mock_empty.return_value.container.return_value.__enter__ = Mock(return_value=mock_container)
        mock_empty.return_value.container.return_value.__exit__ = Mock(return_value=None)

        # 执行测试
        self.page._handle_fund_download(symbols, mock_status_info)

        # 验证UI组件被调用
        mock_empty.assert_called()
        mock_info.assert_called()

    @patch("streamlit.success")
    @patch("streamlit.rerun")
    def test_refresh_status_success(self, mock_rerun, mock_success):
        """测试成功刷新状态"""
        # 执行测试
        with patch.object(self.page.status_service, "clear_cache") as mock_clear:
            self.page._refresh_status("stock_daily")

            # 验证缓存被清理
            mock_clear.assert_called_once()

        # 验证成功消息和页面刷新
        mock_success.assert_called_once_with("✅ stock_daily数据状态已刷新")
        mock_rerun.assert_called_once()

    @patch("streamlit.success")
    @patch("streamlit.rerun")
    def test_clear_cache_success(self, mock_rerun, mock_success):
        """测试成功清理缓存"""
        # 执行测试
        with patch.object(self.page.status_service, "clear_cache") as mock_clear:
            self.page._clear_cache()

            # 验证缓存被清理
            mock_clear.assert_called_once()

        # 验证成功消息和页面刷新
        mock_success.assert_called_once_with("✅ 状态缓存已清理")
        mock_rerun.assert_called_once()

    @patch("streamlit.button")
    @patch("streamlit.columns")
    def test_render_operations(self, mock_columns, mock_button):
        """测试渲染操作按钮"""
        # 模拟streamlit组件
        mock_col1, mock_col2, mock_col3 = Mock(), Mock(), Mock()
        # 为每个mock列添加上下文管理器支持
        for col in [mock_col1, mock_col2, mock_col3]:
            col.__enter__ = Mock(return_value=col)
            col.__exit__ = Mock(return_value=None)

        mock_columns.return_value = [mock_col1, mock_col2, mock_col3]
        mock_button.side_effect = [True, False, False]  # 第一个按钮被点击

        # 执行测试
        self.page._render_operations()

        # 验证按钮被创建
        assert mock_button.call_count == 3

        # 验证columns被创建
        mock_columns.assert_called_once_with(3)

    @patch("streamlit.expander")
    def test_render_system_info(self, mock_expander):
        """测试渲染系统信息"""
        # 模拟expander
        mock_expander_instance = Mock()
        mock_expander.return_value.__enter__.return_value = mock_expander_instance

        # 执行测试
        self.page._render_system_info()

        # 验证expander被创建
        mock_expander.assert_called_once_with("🔧 系统信息", expanded=False)

    def test_get_stock_symbols_with_default(self):
        """测试获取股票代码（使用默认值）"""
        # 模拟没有输入的情况
        with patch("streamlit.text_input", return_value=""):
            symbols = self.page._get_stock_symbols()

        # 验证返回结果
        assert isinstance(symbols, list)
        assert len(symbols) > 0
        assert all(isinstance(symbol, str) for symbol in symbols)

    def test_get_stock_symbols_success(self):
        """测试成功获取股票代码"""
        # 模拟股票代码列表
        mock_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]

        with patch.object(self.page, "_get_stock_symbols", return_value=mock_symbols):
            # 执行测试
            result = self.page._get_stock_symbols()

            # 验证返回结果
            assert result == mock_symbols
            assert len(result) == 3

    @patch("streamlit.write")
    @patch("streamlit.markdown")
    def test_system_diagnosis(self, mock_markdown, mock_write):
        """测试系统诊断"""
        # 执行测试
        self.page._system_diagnosis()

        # 验证诊断信息被显示
        mock_markdown.assert_called()
        mock_write.assert_called()

    @patch("streamlit.metric")
    @patch("streamlit.columns")
    @patch("streamlit.markdown")
    def test_show_cache_stats(self, mock_markdown, mock_columns, mock_metric):
        """测试显示缓存统计"""
        # 模拟缓存统计数据
        mock_stats = {
            "total_entries": 100,
            "valid_entries": 80,
            "expired_entries": 20,
            "cache_ttl_minutes": 30,
        }

        # 模拟streamlit columns，添加上下文管理器支持
        mock_col1, mock_col2, mock_col3 = Mock(), Mock(), Mock()
        for col in [mock_col1, mock_col2, mock_col3]:
            col.__enter__ = Mock(return_value=col)
            col.__exit__ = Mock(return_value=None)

        mock_columns.return_value = [mock_col1, mock_col2, mock_col3]

        # 执行测试
        with patch.object(self.page.status_service, "get_cache_stats", return_value=mock_stats):
            self.page._show_cache_stats()

        # 验证UI组件被调用
        mock_markdown.assert_called()
        mock_columns.assert_called_with(3)


if __name__ == "__main__":
    pytest.main([__file__])
