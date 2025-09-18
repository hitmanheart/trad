"""测试数据管理页面的功能"""

import json
from unittest.mock import MagicMock, mock_open, patch

import streamlit as st

from ui.pages.data_management_page import DataManagementPage


# 测试数据管理页面初始化
def test_data_management_page_init():
    """测试数据管理页面初始化"""
    with patch(
        "config.unified_config.UnifiedConfigManager.get_config",
        return_value={"data_dir": "/app/data"},
    ):
        page = DataManagementPage()
        assert page.page_id == "data_management"
        assert page.title == "🗃️ 数据管理"
        assert page.data_dir == "/app/data"
        assert hasattr(page, "config_manager")
        assert hasattr(page, "system_status")
        assert hasattr(page, "data_status_checker")


# 测试数据管理页面渲染
def test_data_management_page_render():
    """测试数据管理页面渲染"""
    with (
        patch("streamlit.title"),
        patch("streamlit.tabs", return_value=[MagicMock(), MagicMock(), MagicMock()]),
    ):
        page = DataManagementPage()
        # 模拟子渲染方法，避免实际渲染
        with (
            patch.object(page, "_render_data_overview"),
            patch.object(page, "_render_data_operations"),
            patch.object(page, "_render_data_statistics"),
        ):
            page.render()
            # 验证子渲染方法被调用
            page._render_data_overview.assert_called_once()
            page._render_data_operations.assert_called_once()
            page._render_data_statistics.assert_called_once()


# 测试数据概览渲染
def test_render_data_overview():
    """测试数据概览渲染"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.warning"),
        patch("streamlit.metric"),
        patch("streamlit.info"),
        patch("streamlit.dataframe"),
        patch("os.path.exists", return_value=False),
    ):
        page = DataManagementPage()
        page._render_data_overview()
        # 如果数据目录不存在，应显示警告
        st.warning.assert_called_once()


# 测试数据操作渲染
def test_render_data_operations():
    """测试数据操作渲染"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.tabs", return_value=[MagicMock(), MagicMock(), MagicMock()]),
        patch.object(DataManagementPage, "_render_stock_data_operations"),
        patch.object(DataManagementPage, "_render_news_data_operations"),
        patch.object(DataManagementPage, "_render_policy_data_operations"),
    ):
        page = DataManagementPage()
        page._render_data_operations()
        # 验证子标签页被创建
        st.tabs.assert_called_once_with(["📈 股票数据", "📰 新闻数据", "📜 政策数据"])


# 测试股票数据操作渲染
def test_render_stock_data_operations():
    """测试股票数据操作渲染"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.radio", return_value="🔍 查询单只股票"),
        patch.object(DataManagementPage, "_render_single_stock_query"),
    ):
        page = DataManagementPage()
        page._render_stock_data_operations()
        # 验证单只股票查询被调用
        page._render_single_stock_query.assert_called_once()


# 测试统一股票数据下载按钮
def test_unified_stock_data_download_button():
    """测试统一的'获取股票数据'按钮功能"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.button", return_value=False),
        patch("streamlit.success"),
        patch("streamlit.rerun"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]),
        patch("streamlit.write"),
        patch("streamlit.spinner"),
        patch("streamlit.error"),
        patch("streamlit.info"),
        patch(
            "services.unified_data_download_service.UnifiedDataDownloadService"
        ) as _mock_service_class,
    ):
        # 创建模拟的服务实例
        mock_service = MagicMock()
        _mock_service_class.return_value = mock_service

        # 创建模拟的适配器类和实例
        mock_adapter_class = MagicMock()
        mock_adapter = MagicMock()
        mock_adapter_class.return_value = mock_adapter

        # 模拟数据适配器的返回值 - 包含gap_analysis结构
        mock_adapter.trigger_unified_download.return_value = {
            "success": True,
            "message": "下载成功",
            "estimated_time": "5分钟",
            "estimated_volume": "10",
            "data_volume": "5MB",
            "gap_analysis": {
                "gaps": ["2024-01-01"]  # 有缺口，需要下载
            },
        }

        # 模拟get_task_status返回值
        mock_adapter.get_task_status.return_value = {"status": "idle"}

        # 创建页面实例（这会触发_init_downloader）
        page = DataManagementPage()

        # 确保mock的adapter被设置到页面实例
        page.data_adapter = mock_adapter

        # 模拟unified_data_status_service的analyze_data_status_and_gaps方法
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service.analyze_data_status_and_gaps"
            ) as mock_analyze,
            patch(
                "ui.pages.data_management_page.unified_status_service.is_any_download_running"
            ) as mock_is_running,
        ):
            from datetime import datetime

            from services.unified_data_status_service import (
                DataStatusInfo,
                DataStatusLevel,
                UnifiedGapAnalysisResult,
            )

            # 创建模拟的返回结果
            mock_status_info = DataStatusInfo(
                status_level=DataStatusLevel.WARNING,
                message="发现数据缺口",
                gaps=[],
                total_symbols=1,
                symbols_with_gaps=1,
                total_missing_days=5,
                last_check_time=datetime.now(),
            )

            # 创建一个模拟的缺口对象
            from services.unified_data_status_service import DataGapInfo

            mock_gap = DataGapInfo(
                symbol="000001.SZ", start_date="2024-01-01", end_date="2024-01-02", missing_days=2
            )

            mock_result = UnifiedGapAnalysisResult(
                status_info=mock_status_info,
                gaps=[mock_gap],  # 添加一个缺口，使total_gaps > 0
                analysis_time=datetime.now(),
                trace_id="test-trace-id",
            )

            mock_analyze.return_value = mock_result
            mock_is_running.return_value = False  # 模拟没有正在运行的任务

            # Mock股票池和指数获取方法，确保它们返回非空列表
            with (
                patch.object(
                    page, "_get_stock_symbols_for_download", return_value=["000001.SZ", "000002.SZ"]
                ),
                patch.object(
                    page, "_get_index_symbols_for_download", return_value=["000001.SH", "399001.SZ"]
                ),
                patch("streamlit.subheader"),
                patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
                patch("streamlit.write"),
                patch.object(page, "_display_analysis_summary"),
                patch.object(page, "_render_download_confirmation"),
            ):
                # 调用统一下载方法
                page._download_unified_data()

            # 验证analyze_data_status_and_gaps被调用3次（股票、资金、指数）
            assert mock_analyze.call_count == 3

            # 验证is_any_download_running被调用
            mock_is_running.assert_called_once()


# 测试增量更新启动逻辑
def test_start_incremental_update():
    """测试启动增量更新的逻辑"""
    with (
        patch("streamlit.spinner"),
        patch("streamlit.success"),
        patch("streamlit.error"),
        patch("streamlit.info"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]),
        patch("streamlit.write"),
        patch(
            "services.unified_data_download_service.UnifiedDataDownloadService"
        ) as _mock_service_class,
    ):
        # 创建模拟的适配器类和实例
        mock_adapter_class = MagicMock()
        mock_adapter = MagicMock()
        mock_adapter_class.return_value = mock_adapter
        mock_adapter.get_task_status.return_value = {"status": "idle"}

        page = DataManagementPage()
        page.data_adapter = mock_adapter

        # 模拟unified_data_status_service的analyze_data_status_and_gaps方法
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service.analyze_data_status_and_gaps"
            ) as mock_analyze,
            patch(
                "ui.pages.data_management_page.unified_status_service.is_any_download_running"
            ) as mock_is_running,
        ):
            from datetime import datetime

            from services.unified_data_status_service import (
                DataStatusInfo,
                DataStatusLevel,
                UnifiedGapAnalysisResult,
            )

            # 创建模拟的返回结果 - 无需下载
            mock_status_info = DataStatusInfo(
                status_level=DataStatusLevel.GOOD,
                message="数据完整",
                gaps=[],
                total_symbols=0,
                symbols_with_gaps=0,
                total_missing_days=0,
                last_check_time=datetime.now(),
            )

            # 创建一个模拟的缺口对象
            from services.unified_data_status_service import DataGapInfo

            mock_gap = DataGapInfo(
                symbol="000001.SZ", start_date="2024-01-01", end_date="2024-01-02", missing_days=2
            )

            mock_result = UnifiedGapAnalysisResult(
                status_info=mock_status_info,
                gaps=[mock_gap],  # 添加一个缺口，使total_gaps > 0
                analysis_time=datetime.now(),
                trace_id="test-trace-id",
            )

            mock_analyze.return_value = mock_result
            mock_is_running.return_value = False  # 模拟没有正在运行的任务

            # Mock股票池和指数获取方法，确保它们返回非空列表
            with (
                patch.object(
                    page, "_get_stock_symbols_for_download", return_value=["000001.SZ", "000002.SZ"]
                ),
                patch.object(
                    page, "_get_index_symbols_for_download", return_value=["000001.SH", "399001.SZ"]
                ),
                patch("streamlit.subheader"),
                patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
                patch("streamlit.write"),
                patch.object(page, "_display_analysis_summary"),
                patch.object(page, "_render_download_confirmation"),
            ):
                # 调用统一下载方法（应该显示数据完整信息）
                page._download_unified_data()

            # 验证analyze_data_status_and_gaps被调用3次（股票、资金、指数）
            assert mock_analyze.call_count == 3

            # 验证is_any_download_running被调用
            mock_is_running.assert_called_once()


# 测试增量更新任务执行
def test_run_incremental_update_task():
    """测试增量更新任务的执行逻辑"""
    # 创建模拟的适配器类
    mock_adapter_class = MagicMock()

    with (
        patch("streamlit.spinner"),
        patch("streamlit.success"),
        patch("streamlit.error"),
        patch("streamlit.info"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
        patch("streamlit.write"),
        patch("streamlit.button", return_value=False),
        patch(
            "services.unified_data_download_service.UnifiedDataDownloadService"
        ) as _mock_service_class,
    ):
        # 创建模拟的适配器实例
        mock_adapter = MagicMock()
        mock_adapter_class.return_value = mock_adapter
        mock_adapter.get_task_status.return_value = {"status": "idle"}

        page = DataManagementPage()
        page.data_adapter = mock_adapter

        # 模拟unified_data_status_service的analyze_data_status_and_gaps方法
        with (
            patch(
                "services.unified_data_status_service.unified_data_status_service.analyze_data_status_and_gaps"
            ) as mock_analyze,
            patch(
                "ui.pages.data_management_page.unified_status_service.is_any_download_running"
            ) as mock_is_running,
        ):
            from datetime import datetime

            from services.unified_data_status_service import (
                DataGapInfo,
                DataStatusInfo,
                DataStatusLevel,
                UnifiedGapAnalysisResult,
            )

            # 创建一个模拟的缺口对象
            mock_gap = DataGapInfo(
                symbol="000001.SZ", start_date="2024-01-01", end_date="2024-01-02", missing_days=2
            )

            # 创建模拟的返回结果 - 有缺口需要下载
            mock_status_info = DataStatusInfo(
                status_level=DataStatusLevel.WARNING,
                message="发现数据缺口",
                gaps=[],
                total_symbols=1,
                symbols_with_gaps=1,
                total_missing_days=5,
                last_check_time=datetime.now(),
            )

            mock_result = UnifiedGapAnalysisResult(
                status_info=mock_status_info,
                gaps=[mock_gap],  # 添加一个缺口，使total_gaps > 0
                analysis_time=datetime.now(),
                trace_id="test-trace-id",
            )

            mock_analyze.return_value = mock_result
            mock_is_running.return_value = False  # 模拟没有正在运行的任务

            # Mock股票池和指数获取方法，确保它们返回非空列表
            with (
                patch.object(
                    page, "_get_stock_symbols_for_download", return_value=["000001.SZ", "000002.SZ"]
                ),
                patch.object(
                    page, "_get_index_symbols_for_download", return_value=["000001.SH", "399001.SZ"]
                ),
                patch("streamlit.subheader"),
                patch.object(page, "_display_analysis_summary"),
                patch.object(page, "_render_download_confirmation"),
            ):
                # 调用统一下载方法（会显示缺口信息和下载按钮）
                page._download_unified_data()

                # 验证analyze_data_status_and_gaps被调用3次（股票、资金、指数）
                assert mock_analyze.call_count == 3

                # 验证is_any_download_running被调用
                mock_is_running.assert_called_once()


# 测试单只股票查询功能
def test_render_single_stock_query():
    """测试单只股票查询功能"""
    with (
        patch("streamlit.selectbox", return_value="股票日线数据"),
        patch("streamlit.text_input", return_value="000001"),
        patch("os.path.exists", return_value=True),
        patch("os.listdir", return_value=["000001_daily.csv"]),
        patch("pandas.read_csv") as mock_read_csv,
        patch("streamlit.success"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
        patch("streamlit.metric"),
        patch("streamlit.subheader"),
        patch("streamlit.dataframe"),
        patch("streamlit.download_button"),
    ):
        # 模拟DataFrame - 需要包含date列
        import pandas as pd

        mock_df = pd.DataFrame(
            {
                "date": ["2023-01-01", "2023-01-02", "2023-01-03"],
                "close": [10.0, 10.5, 11.0],
                "volume": [1000, 1100, 1200],
            }
        )
        mock_read_csv.return_value = mock_df

        page = DataManagementPage()
        page._render_single_stock_query()

        # 验证文件读取
        mock_read_csv.assert_called_once()
        # 验证成功消息
        st.success.assert_called_once()
        # 验证下载按钮
        st.download_button.assert_called_once()


# 测试数据统计渲染
def test_render_data_statistics():
    """测试数据统计渲染"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]),
        patch("streamlit.metric"),
        patch("streamlit.info"),
        patch("streamlit.button", return_value=False),
        patch("os.path.exists", return_value=True),
        patch("os.listdir", return_value=["test.csv"]),
        patch.object(DataManagementPage, "_count_files_in_subdirs", return_value=5),
    ):
        page = DataManagementPage()
        page._render_data_statistics()
        # 验证指标显示
        assert st.metric.call_count >= 4  # 至少显示4个数据类型的指标


# 测试索引信息渲染
def test_render_index_info():
    """测试索引信息渲染"""
    mock_index_data = {
        "symbols": {"000001": {}, "000002": {}},
        "date_ranges": {"2023": {}},
        "last_updated": "2023-12-31",
    }

    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=json.dumps(mock_index_data))),
        patch("streamlit.subheader"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
        patch("streamlit.metric"),
        patch("streamlit.expander") as mock_expander,
        patch("streamlit.json"),
    ):
        mock_expander.return_value.__enter__ = MagicMock()
        mock_expander.return_value.__exit__ = MagicMock()

        page = DataManagementPage()
        page._render_index_info()

        # 验证指标显示
        assert st.metric.call_count == 3
        # 验证可折叠详细信息
        mock_expander.assert_called_once_with("🔍 查看详细索引信息", expanded=False)


# 测试批量更新渲染
def test_render_batch_update():
    """测试批量更新渲染"""
    with (
        patch("streamlit.subheader"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]),
        patch.object(DataManagementPage, "_render_task_status"),
    ):
        # 模拟data_status_checker.check方法
        mock_checker = MagicMock()
        mock_checker.check.return_value = {
            "message": "数据是最新的",
            "latest_date": "2023-01-01",
            "has_data": True,
        }

        page = DataManagementPage()
        page.data_status_checker = mock_checker

        with (
            patch("streamlit.info"),
            patch("streamlit.radio", return_value="更新所有股票"),
            patch("streamlit.button", return_value=False),
        ):
            page._render_batch_update()
            # 验证状态检查被调用
            mock_checker.check.assert_called_once()
            # 验证任务状态渲染被调用
            page._render_task_status.assert_called_once()


# 测试获取近3年股票按钮功能
def test_trigger_full_load_async():
    """测试获取近3年股票按钮功能（基于新的统一下载接口）"""
    # 创建模拟的UnifiedDataDownloadService
    mock_data_service = MagicMock()
    # 创建模拟的数据适配器
    mock_data_adapter = MagicMock()

    # 模拟所有可能的初始化依赖
    with (
        patch(
            "config.unified_config.UnifiedConfigManager.get_config",
            return_value={"data_dir": "/app/data"},
        ),
        patch.object(DataManagementPage, "_init_downloader"),
        patch.object(DataManagementPage, "_initialize_meta_managers", return_value={}),
        patch(
            "services.unified_data_download_service.UnifiedDataDownloadService",
            return_value=mock_data_service,
        ),
    ):
        # 创建页面实例
        page = DataManagementPage()

        # 确保使用我们的mock适配器
        page.data_adapter = mock_data_adapter

        # 测试成功情况
        mock_data_adapter.trigger_unified_download.return_value = {
            "success": True,
            "message": "下载成功",
        }

        result = page._trigger_full_load_async()
        assert result is True
        mock_data_adapter.trigger_unified_download.assert_called_once_with(data_type="stock")

        # 测试失败情况
        mock_data_adapter.reset_mock()
        mock_data_adapter.trigger_unified_download.return_value = {
            "success": False,
            "message": "下载失败",
        }
        result = page._trigger_full_load_async()
        assert result is False

        # 测试返回非字典情况
        mock_data_adapter.reset_mock()
        mock_data_adapter.trigger_unified_download.return_value = True
        result = page._trigger_full_load_async()
        assert result is True

        # 测试异常情况
        mock_data_adapter.reset_mock()
        mock_data_adapter.trigger_unified_download.side_effect = Exception("测试异常")
        with patch("streamlit.error"):
            result = page._trigger_full_load_async()
            assert result is False


# 测试任务状态渲染
def test_render_task_status():
    """测试任务状态渲染"""
    # 模拟系统状态
    mock_system_status = MagicMock()
    mock_system_status.get_data_loading_status.return_value = {
        "status": "running",
        "progress": 50,
        "total_stocks": 100,
        "completed_stocks": 50,
        "current_stock": "000001",
        "start_date": "2020-01-01",
        "end_date": "2023-01-01",
    }

    with (
        patch("streamlit.subheader"),
        patch("streamlit.progress"),
        patch("streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]),
        patch("streamlit.metric"),
        patch("streamlit.info"),
    ):
        page = DataManagementPage()
        page.system_status = mock_system_status

        page._render_task_status()

        # 验证状态获取
        mock_system_status.get_data_loading_status.assert_called_once()
        # 验证进度条创建
        st.progress.assert_called_once()
        # 验证指标显示
        assert st.metric.call_count == 3
