"""测试数据管理页面的功能"""

import json

from unittest.mock import MagicMock, mock_open, patch

import streamlit as st

from ui.pages.data_management_page import DataManagementPage


# 测试数据管理页面初始化
def test_data_management_page_init():
    """测试数据管理页面初始化"""
    with patch("config.unified_config.UnifiedConfigManager.get_config", return_value={"data_dir": "/app/data"}):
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
    with patch("streamlit.title"), patch("streamlit.tabs", return_value=[MagicMock(), MagicMock(), MagicMock()]):
        page = DataManagementPage()
        # 模拟子渲染方法，避免实际渲染
        with patch.object(page, "_render_data_overview"), patch.object(page, "_render_data_operations"), patch.object(
            page, "_render_data_statistics"
        ):
            page.render()
            # 验证子渲染方法被调用
            page._render_data_overview.assert_called_once()
            page._render_data_operations.assert_called_once()
            page._render_data_statistics.assert_called_once()


# 测试数据概览渲染
def test_render_data_overview():
    """测试数据概览渲染"""
    with patch("streamlit.subheader"), patch("streamlit.warning"), patch("streamlit.metric"), patch(
        "streamlit.info"
    ), patch("streamlit.dataframe"), patch("os.path.exists", return_value=False):
        page = DataManagementPage()
        page._render_data_overview()
        # 如果数据目录不存在，应显示警告
        st.warning.assert_called_once()


# 测试数据操作渲染
def test_render_data_operations():
    """测试数据操作渲染"""
    with patch("streamlit.subheader"), patch(
        "streamlit.tabs", return_value=[MagicMock(), MagicMock(), MagicMock()]
    ), patch.object(DataManagementPage, "_render_stock_data_operations"), patch.object(
        DataManagementPage, "_render_news_data_operations"
    ), patch.object(DataManagementPage, "_render_policy_data_operations"):
        page = DataManagementPage()
        page._render_data_operations()
        # 验证子标签页被创建
        st.tabs.assert_called_once_with(["📈 股票数据", "📰 新闻数据", "📜 政策数据"])


# 测试股票数据操作渲染
def test_render_stock_data_operations():
    """测试股票数据操作渲染"""
    with patch("streamlit.subheader"), patch("streamlit.radio", return_value="🔍 查询单只股票"), patch.object(
        DataManagementPage, "_render_single_stock_query"
    ):
        page = DataManagementPage()
        page._render_stock_data_operations()
        # 验证单只股票查询被调用
        page._render_single_stock_query.assert_called_once()


# 测试单只股票查询功能
def test_render_single_stock_query():
    """测试单只股票查询功能"""
    with patch("streamlit.selectbox", return_value="股票日线数据"), patch(
        "streamlit.text_input", return_value="000001"
    ), patch("os.path.exists", return_value=True), patch("os.listdir", return_value=["000001_daily.csv"]), patch(
        "pandas.read_csv"
    ) as mock_read_csv, patch("streamlit.success"), patch(
        "streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]
    ), patch("streamlit.metric"), patch("streamlit.subheader"), patch("streamlit.dataframe"), patch(
        "streamlit.download_button"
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
    with patch("streamlit.subheader"), patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]), patch(
        "streamlit.metric"
    ), patch("streamlit.info"), patch("streamlit.button", return_value=False), patch(
        "os.path.exists", return_value=True
    ), patch("os.listdir", return_value=["test.csv"]), patch.object(
        DataManagementPage, "_count_files_in_subdirs", return_value=5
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

    with patch("os.path.exists", return_value=True), patch(
        "builtins.open", mock_open(read_data=json.dumps(mock_index_data))
    ), patch("streamlit.subheader"), patch(
        "streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]
    ), patch("streamlit.metric"), patch("streamlit.expander") as mock_expander, patch("streamlit.json"):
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
    with patch("streamlit.subheader"), patch(
        "streamlit.columns", return_value=[MagicMock(), MagicMock()]
    ), patch.object(DataManagementPage, "_render_task_status"):
        # 模拟data_status_checker.check方法
        mock_checker = MagicMock()
        mock_checker.check.return_value = {"message": "数据是最新的", "latest_date": "2023-01-01", "has_data": True}

        page = DataManagementPage()
        page.data_status_checker = mock_checker

        with patch("streamlit.info"), patch("streamlit.radio", return_value="更新所有股票"), patch(
            "streamlit.button", return_value=False
        ):
            page._render_batch_update()
            # 验证状态检查被调用
            mock_checker.check.assert_called_once()
            # 验证任务状态渲染被调用
            page._render_task_status.assert_called_once()


# 测试获取近3年股票按钮功能
def test_trigger_full_load_async():
    """测试获取近3年股票按钮功能（基于新的统一下载接口）"""
    # 模拟StockDataDownloader
    mock_stock_downloader = MagicMock()
    mock_stock_downloader.trigger_unified_download.return_value = True

    # 模拟ConfigManager
    mock_config_manager = MagicMock()
    mock_config_manager.get_config.return_value = {"data_dir": "/app/data"}

    # 模拟其他依赖
    _ = MagicMock()  # mock_system_status创建但未使用
    mock_data_status_checker = MagicMock()

    # 模拟导入和实例化
    with patch("ui.pages.data_management_page.StockDataDownloader", return_value=mock_stock_downloader), patch(
        "config.unified_config.UnifiedConfigManager", return_value=mock_config_manager
    ), patch("ui.pages.data_management_page.DataStatusChecker", return_value=mock_data_status_checker):
        page = DataManagementPage()
        result = page._trigger_full_load_async()

        # 验证结果
        assert result is True
        # 验证调用了新的统一下载接口
        mock_stock_downloader.trigger_unified_download.assert_called_once()

        # 测试异常情况
        mock_stock_downloader.trigger_unified_download.side_effect = Exception("测试异常")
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

    with patch("streamlit.subheader"), patch("streamlit.progress"), patch(
        "streamlit.columns", return_value=[MagicMock(), MagicMock(), MagicMock()]
    ), patch("streamlit.metric"), patch("streamlit.info"):
        page = DataManagementPage()
        page.system_status = mock_system_status

        page._render_task_status()

        # 验证状态获取
        mock_system_status.get_data_loading_status.assert_called_once()
        # 验证进度条创建
        st.progress.assert_called_once()
        # 验证指标显示
        assert st.metric.call_count == 3
