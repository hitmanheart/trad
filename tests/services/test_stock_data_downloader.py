#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
StockDataDownloader 测试模块

测试股票数据下载器的核心功能，包括：
- DataGapPlanner 集成
- 缺口分析功能
- 统一下载逻辑
- 错误处理机制
"""

import sys

from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from config.config_manager import ConfigManager
from core.data.data_gap_planner import DataGapPlanner
from core.system_status import SystemStatus, TaskManager
from services.stock_data_downloader import StockDataDownloader


class TestStockDataDownloader:
    """StockDataDownloader 测试类"""

    @pytest.fixture
    def mock_config_manager(self):
        """模拟配置管理器"""
        config_manager = Mock(spec=ConfigManager)
        config_manager.get_config.return_value = {
            "data_dir": "/app/data",
            "stock_pool": ["000001", "000002", "600000"],
            "download_years": 3,
            "concurrent_limit": 5,
        }
        return config_manager

    @pytest.fixture
    def mock_system_status(self):
        """模拟系统状态"""
        return Mock(spec=SystemStatus)

    @pytest.fixture
    def mock_task_manager(self):
        """模拟任务管理器"""
        return Mock(spec=TaskManager)

    @pytest.fixture
    def mock_data_gap_planner(self):
        """模拟数据缺口规划器"""
        planner = Mock(spec=DataGapPlanner)
        # 模拟缺口分析结果
        planner.analyze_gaps.return_value = [
            {"symbol": "000001", "date_range": {"start": "2024-01-01", "end": "2024-01-10"}},
            {"symbol": "000002", "date_range": {"start": "2024-01-05", "end": "2024-01-15"}},
        ]
        return planner

    @pytest.fixture
    def downloader(self, mock_config_manager):
        """创建StockDataDownloader实例"""
        with patch("services.stock_data_downloader.SystemStatus"), patch(
            "services.stock_data_downloader.DataGapPlanner"
        ), patch("services.stock_data_downloader.StockPoolManager"), patch(
            "services.stock_data_downloader.DataStatusChecker"
        ):
            return StockDataDownloader(mock_config_manager)

    def test_init(self, mock_config_manager):
        """测试初始化"""
        with patch("services.stock_data_downloader.SystemStatus") as mock_status, patch(
            "services.stock_data_downloader.DataGapPlanner"
        ) as mock_planner, patch("services.stock_data_downloader.StockPoolManager") as mock_pool, patch(
            "services.stock_data_downloader.DataStatusChecker"
        ) as mock_checker:
            downloader = StockDataDownloader(mock_config_manager)

            # 验证初始化调用
            mock_status.assert_called_once()
            mock_planner.assert_called_once()
            mock_pool.assert_called_once()
            mock_checker.assert_called_once()

            # 验证配置管理器设置
            assert downloader.config_manager == mock_config_manager

    def test_analyze_data_gaps_with_symbols(self, downloader, mock_data_gap_planner):
        """测试指定股票的缺口分析"""
        # 设置模拟对象
        downloader.data_gap_planner = mock_data_gap_planner

        # 添加估算方法的mock
        downloader._estimate_download_time_from_gaps = Mock(return_value=5.0)
        downloader._estimate_data_volume_from_gaps = Mock(return_value=10)

        symbols = ["000001", "000002"]
        result = downloader.analyze_data_gaps(symbols)

        # 验证调用 - analyze_gaps只接受symbols参数
        mock_data_gap_planner.analyze_gaps.assert_called_once_with(symbols)

        # 验证结果结构
        assert "gaps" in result
        assert "total_gaps" in result
        assert "estimated_time" in result
        assert "estimated_volume" in result
        assert result["total_gaps"] == 2

    def test_analyze_data_gaps_without_symbols(self, downloader, mock_data_gap_planner):
        """测试使用默认股票池的缺口分析"""
        # 设置模拟对象
        downloader.data_gap_planner = mock_data_gap_planner

        # 模拟股票池管理器返回DataFrame格式
        import pandas as pd

        mock_df = pd.DataFrame({"symbol": ["000001", "000002", "600000"]})
        downloader.spm.get_stock_pool.return_value = mock_df

        # 添加估算方法的mock
        downloader._estimate_download_time_from_gaps = Mock(return_value=5.0)
        downloader._estimate_data_volume_from_gaps = Mock(return_value=10)

        result = downloader.analyze_data_gaps()

        # 验证使用默认股票池
        downloader.spm.get_stock_pool.assert_called_once()
        mock_data_gap_planner.analyze_gaps.assert_called_once()

        # 验证结果
        assert result["total_gaps"] == 2

    def test_analyze_data_gaps_no_gaps(self, downloader, mock_data_gap_planner):
        """测试无缺口情况"""
        # 设置无缺口返回
        mock_data_gap_planner.analyze_gaps.return_value = []
        downloader.data_gap_planner = mock_data_gap_planner

        # 添加估算方法的mock
        downloader._estimate_download_time_from_gaps = Mock(return_value=0)
        downloader._estimate_data_volume_from_gaps = Mock(return_value=0)

        result = downloader.analyze_data_gaps(["000001"])

        # 验证无缺口结果
        assert result["total_gaps"] == 0
        assert result["gaps"] == []
        assert result["estimated_time"] == 0
        assert result["estimated_volume"] == 0

    def test_trigger_unified_download_no_gaps(self, downloader):
        """测试统一下载 - 无缺口情况"""
        with patch.object(downloader, "analyze_data_gaps") as mock_analyze:
            mock_analyze.return_value = {"gaps": [], "total_gaps": 0, "estimated_time": 0, "estimated_volume": 0}

            result = downloader.trigger_unified_download()

            # 验证无缺口时返回True
            assert result is True
            mock_analyze.assert_called_once_with(None, use_full_market=False)

    def test_trigger_unified_download_with_gaps(self, downloader, mock_data_gap_planner):
        """测试统一下载 - 有缺口情况"""
        gaps = [{"symbol": "000001", "date_range": {"start": "2024-01-01", "end": "2024-01-10"}}]

        with patch.object(downloader, "analyze_data_gaps") as mock_analyze, patch.object(
            downloader, "trigger_gap_based_download"
        ) as mock_trigger:
            mock_analyze.return_value = {"gaps": gaps, "total_gaps": 1, "estimated_time": 5.0, "estimated_volume": 10}
            mock_trigger.return_value = True

            result = downloader.trigger_unified_download()

            # 验证调用链
            mock_analyze.assert_called_once_with(None, use_full_market=False)
            mock_trigger.assert_called_once_with(gaps)
            assert result is True

    def test_trigger_unified_download_dry_run(self, downloader):
        """测试统一下载 - dry run模式"""
        with patch.object(downloader, "dry_run_analysis") as mock_dry_run:
            mock_dry_run.return_value = {"analysis": "result"}

            result = downloader.trigger_unified_download(dry_run=True)

            # 验证dry run调用
            mock_dry_run.assert_called_once()
            assert result == {"analysis": "result"}

    def test_trigger_full_market_download(self, downloader):
        """测试全量市场下载"""
        with patch.object(downloader, "trigger_unified_download") as mock_unified:
            mock_unified.return_value = True

            result = downloader.trigger_full_market_download()

            # 验证调用参数
            mock_unified.assert_called_once_with(symbols=None, dry_run=False, use_full_market=True)
            assert result is True

    def test_analyze_data_gaps_full_market(self, downloader, mock_data_gap_planner):
        """测试全量市场缺口分析"""
        # 设置模拟对象
        downloader.data_gap_planner = mock_data_gap_planner

        # 模拟全量股票数据
        import pandas as pd

        mock_df = pd.DataFrame({"symbol": ["000001", "000002", "600000", "300001"]})
        downloader.spm.get_all_stocks_full.return_value = mock_df

        # 添加估算方法的mock
        downloader._estimate_download_time_from_gaps = Mock(return_value=10.0)
        downloader._estimate_data_volume_from_gaps = Mock(return_value=50)

        result = downloader.analyze_data_gaps(use_full_market=True)

        # 验证使用全量市场数据
        downloader.spm.get_all_stocks_full.assert_called_once()
        mock_data_gap_planner.analyze_gaps.assert_called_once()

        # 验证结果
        assert result["total_gaps"] == 2

    def test_download_specific_stocks_with_dates(self, downloader):
        """测试下载指定股票 - 指定日期范围"""
        symbols = ["000001", "000002"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        with patch.object(downloader, "trigger_gap_based_download") as mock_trigger:
            mock_trigger.return_value = True

            result = downloader.download_specific_stocks(symbols, start_date, end_date)

            # 验证调用参数
            mock_trigger.assert_called_once()
            gaps = mock_trigger.call_args[0][0]

            assert len(gaps) == 2
            assert gaps[0]["symbol"] == "000001"
            assert gaps[0]["date_range"]["start"] == start_date
            assert gaps[0]["date_range"]["end"] == end_date
            assert result is True

    def test_download_specific_stocks_without_dates(self, downloader):
        """测试下载指定股票 - 基于缺口分析"""
        symbols = ["000001", "000002"]

        with patch.object(downloader, "trigger_unified_download") as mock_trigger:
            mock_trigger.return_value = True

            result = downloader.download_specific_stocks(symbols)

            # 验证调用
            mock_trigger.assert_called_once_with(symbols)
            assert result is True

    def test_download_specific_stocks_empty_symbols(self, downloader):
        """测试下载指定股票 - 空股票列表"""
        result = downloader.download_specific_stocks([])
        assert result is False

    def test_get_task_status(self, downloader):
        """测试获取任务状态"""
        # 模拟系统状态返回
        downloader.system_status.get_data_loading_status.return_value = {
            "status": "running",
            "progress": 50,
            "total_stocks": 10,
            "completed_stocks": 5,
            "current_stock": "000001",
        }

        result = downloader.get_task_status()

        # 验证状态信息
        assert result["status"] == "running"
        assert result["progress"] == 50
        assert result["total_stocks"] == 10
        assert result["completed_stocks"] == 5
        assert result["current_stock"] == "000001"
        assert result["message"] == "任务正在运行"

    def test_get_task_status_no_task(self, downloader):
        """测试获取任务状态 - 无任务运行"""
        downloader.system_status.get_data_loading_status.return_value = None

        result = downloader.get_task_status()

        assert result["message"] == "未找到正在运行的数据加载任务"

    def test_stop_current_task(self, downloader, mock_task_manager):
        """测试停止当前任务"""
        downloader.task_manager = mock_task_manager

        result = downloader.stop_current_task()

        mock_task_manager.stop.assert_called_once()
        assert result is True

    def test_stop_current_task_no_manager(self, downloader):
        """测试停止当前任务 - 无任务管理器"""
        downloader.task_manager = None

        result = downloader.stop_current_task()

        assert result is False

    def test_cleanup(self, downloader, mock_task_manager):
        """测试清理资源"""
        downloader.task_manager = mock_task_manager

        downloader.cleanup()

        mock_task_manager.stop.assert_called_once()
        assert downloader.task_manager is None


class TestLegacyFunctions:
    """测试向后兼容函数"""

    def test_trigger_unified_download_legacy(self):
        """测试向后兼容的统一触发函数"""
        from services.stock_data_downloader import trigger_unified_download_legacy

        mock_config = Mock(spec=ConfigManager)
        mock_task_manager = Mock(spec=TaskManager)

        with patch("services.stock_data_downloader.StockDataDownloader") as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader.trigger_unified_download.return_value = True
            mock_downloader_class.return_value = mock_downloader

            result = trigger_unified_download_legacy(mock_config, mock_task_manager)

            # 验证调用
            mock_downloader_class.assert_called_once_with(mock_config)
            mock_downloader.trigger_unified_download.assert_called_once()
            assert mock_downloader.task_manager == mock_task_manager
            assert result is True

    def test_check_task_status_legacy(self):
        """测试向后兼容的状态检查函数"""
        from services.stock_data_downloader import check_task_status_legacy

        with patch("services.stock_data_downloader.StockDataDownloader") as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader.get_task_status.return_value = {"status": "running"}
            mock_downloader_class.return_value = mock_downloader

            result = check_task_status_legacy()

            # 验证调用
            mock_downloader_class.assert_called_once_with()
            mock_downloader.get_task_status.assert_called_once()
            assert result == {"status": "running"}
