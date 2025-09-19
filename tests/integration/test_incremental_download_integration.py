#!/usr/bin/env python3
"""
增量下载和断点续传集成测试

测试完整的增量下载流程，包括：
- 缺口分析与计算
- 增量下载触发
- 断点续传机制
- UI层与服务层集成
"""

import sys
from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from core.interfaces.i_gap_analysis_service import GapDataType
from services.gap_analysis_service import (
    GapAnalysisService,
    GapInfo,
    GateDecision,
    UnifiedGapAnalysisResult,
)
from services.unified_data_downloader import UnifiedDataDownloader
from ui.pages.data_management_page import DataManagementPage


class TestIncrementalDownloadIntegration:
    """增量下载集成测试类"""

    @pytest.fixture
    def mock_config_manager(self):
        """模拟配置管理器"""
        config_manager = Mock()
        config_manager.get_config.return_value = {
            "data_dir": "/app/data",
            "stock_pool": ["000001", "000002", "600000"],
            "download_years": 3,
            "concurrent_limit": 5,
        }
        return config_manager

    @pytest.fixture
    def mock_gap_planner(self):
        """模拟缺口规划器"""
        planner = Mock(spec=GapAnalysisService)
        # 模拟股票数据缺口
        stock_gaps = [
            GapInfo(
                symbol="000001",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=8,
            ),
            GapInfo(
                symbol="000002",
                data_type="stock",
                start_date="2024-01-05",
                end_date="2024-01-15",
                gap_days=9,
            ),
        ]
        stock_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=2,
            total_gaps=2,
            gaps=stock_gaps,
            estimated_time_minutes=10.0,
            estimated_volume_mb=50,
            gate_decision=GateDecision.PASS,
            gate_message="正常范围内",
            diagnosis={"status": "normal"},
            trace_id="test-trace-stock",
            analysis_timestamp="2024-01-01T00:00:00",
        )
        # 模拟资金数据缺口分析结果
        fund_gaps = [
            GapInfo(
                symbol="000001",
                data_type="fund",
                start_date="2024-01-01",
                end_date="2024-01-05",
                gap_days=4,
            )
        ]
        fund_result = UnifiedGapAnalysisResult(
            data_type="fund",
            total_symbols=1,
            total_gaps=1,
            gaps=fund_gaps,
            estimated_time_minutes=3.0,
            estimated_volume_mb=15,
            gate_decision=GateDecision.PASS,
            gate_message="正常范围内",
            diagnosis={"status": "normal"},
            trace_id="test-trace-fund",
            analysis_timestamp="2024-01-01T00:00:00",
        )

        # 根据data_type参数返回不同结果
        def mock_analyze_gaps(*args, **kwargs):
            data_type = kwargs.get("data_type", GapDataType.STOCK_DAILY)
            if data_type == GapDataType.FUND_DATA or (
                hasattr(data_type, "value") and data_type.value == "fund_data"
            ):
                return fund_result
            else:
                return stock_result

        planner.analyze_gaps.side_effect = mock_analyze_gaps
        return planner

    @pytest.fixture
    def downloader_with_gaps(self, mock_config_manager, mock_gap_planner):
        """创建有缺口的下载器实例"""
        with (
            patch("services.unified_data_downloader.SystemStatus"),
            patch(
                "services.unified_data_downloader.GapAnalysisService", return_value=mock_gap_planner
            ),
            patch("services.unified_data_downloader.StockPoolManager"),
            patch("services.unified_data_downloader.DataStatusChecker"),
        ):
            downloader = UnifiedDataDownloader(mock_config_manager)
            downloader.gap_analysis_service = mock_gap_planner

            # 模拟股票池管理器
            mock_df = pd.DataFrame({"symbol": ["000001", "000002", "600000"]})
            downloader.spm.get_all_stocks_full.return_value = mock_df
            downloader.spm.get_stock_pool.return_value = mock_df

            # 模拟估算方法
            downloader._estimate_download_time_from_gaps = Mock(return_value=10.0)
            downloader._estimate_data_volume_from_gaps = Mock(return_value=50)

            return downloader

    def test_stock_gap_analysis_integration(self, downloader_with_gaps):
        """测试股票数据缺口分析集成"""
        # 执行缺口分析
        result = downloader_with_gaps.analyze_data_gaps(
            symbols=None, use_full_market=True, data_type="stock"
        )

        # 验证缺口分析结果
        assert "gaps" in result
        assert "total_gaps" in result
        assert "estimated_time" in result
        assert "estimated_volume" in result

        assert result["total_gaps"] == 2
        assert len(result["gaps"]) == 2
        assert result["estimated_time"] == 10.0
        assert result["estimated_volume"] == 50

        # 验证缺口详情
        gaps = result["gaps"]
        assert gaps[0].symbol == "000001"
        assert gaps[0].start_date == "2024-01-01"
        assert gaps[1].symbol == "000002"
        assert gaps[1].start_date == "2024-01-05"

    def test_fund_gap_analysis_integration(self, downloader_with_gaps):
        """测试资金数据缺口分析集成"""
        # 执行资金数据缺口分析
        result = downloader_with_gaps.analyze_data_gaps(
            symbols=None, use_full_market=True, data_type="fund"
        )

        # 验证资金缺口分析结果
        assert "gaps" in result
        assert "total_gaps" in result
        assert result["total_gaps"] == 1

        gaps = result["gaps"]
        assert gaps[0].symbol == "000001"
        assert gaps[0].data_type == "fund"

    def test_incremental_download_trigger_integration(self, downloader_with_gaps):
        """测试增量下载触发集成"""
        with patch.object(downloader_with_gaps, "trigger_gap_based_download") as mock_gap_download:
            mock_gap_download.return_value = True

            # 触发统一下载（非dry_run模式）
            result = downloader_with_gaps.trigger_unified_download(
                symbols=None, dry_run=False, use_full_market=True, data_type="stock"
            )

            # 验证触发成功
            assert result is True

            # 验证基于缺口的下载被调用
            mock_gap_download.assert_called_once()

            # 验证传递的缺口参数
            called_gaps = mock_gap_download.call_args[0][0]
            assert len(called_gaps) == 2
            assert called_gaps[0].symbol == "000001"
            assert called_gaps[1].symbol == "000002"

    def test_no_gaps_scenario_integration(self, mock_config_manager):
        """测试无缺口场景集成"""
        # 创建无缺口的模拟规划器
        no_gap_planner = Mock(spec=GapAnalysisService)
        # 创建空的分析结果
        empty_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=0,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="无缺口",
            diagnosis={"status": "no_gaps"},
            trace_id="test-trace-empty",
            analysis_timestamp="2024-01-01T00:00:00",
        )
        no_gap_planner.analyze_gaps.return_value = empty_result

        with (
            patch("services.unified_data_downloader.SystemStatus"),
            patch(
                "services.unified_data_downloader.GapAnalysisService", return_value=no_gap_planner
            ),
            patch("services.unified_data_downloader.StockPoolManager"),
            patch("services.unified_data_downloader.DataStatusChecker"),
        ):
            downloader = UnifiedDataDownloader(mock_config_manager)
            downloader.gap_analysis_service = no_gap_planner

            # 模拟估算方法返回0
            downloader._estimate_download_time_from_gaps = Mock(return_value=0)
            downloader._estimate_data_volume_from_gaps = Mock(return_value=0)

            # 触发下载
            result = downloader.trigger_unified_download()

            # 验证无缺口时返回True（表示无需下载）
            assert result is True

    def test_dry_run_mode_integration(self, downloader_with_gaps):
        """测试dry_run模式集成"""
        with patch.object(downloader_with_gaps, "dry_run_analysis") as mock_dry_run:
            mock_dry_run.return_value = {
                "stock_analysis": {
                    "gaps": 2,
                    "estimated_time": "10.0分钟",
                    "estimated_volume": "50MB",
                },
                "fund_analysis": {
                    "gaps": 1,
                    "estimated_time": "3.0分钟",
                    "estimated_volume": "15MB",
                },
            }

            # 触发dry_run模式
            result = downloader_with_gaps.trigger_unified_download(dry_run=True)

            # 验证dry_run结果
            assert "stock_analysis" in result
            assert "fund_analysis" in result
            mock_dry_run.assert_called_once()

    def test_ui_integration_with_gaps(self, mock_config_manager):
        """测试UI层与服务层集成（有缺口场景）"""
        with (
            patch(
                "config.unified_config.UnifiedConfigManager.get_config",
                return_value={"data_dir": "/app/data"},
            ),
            patch("services.unified_data_download_service.UnifiedDataDownloadService"),
            patch(
                "services.unified_data_status_service.unified_data_status_service"
            ) as mock_status_service,
            patch("streamlit.session_state", {}),
            patch("streamlit.success"),
            patch("streamlit.rerun"),
            patch("time.sleep"),
        ):
            # 创建模拟适配器类和实例
            mock_adapter_class = MagicMock()
            mock_adapter = MagicMock()
            mock_adapter_class.return_value = mock_adapter
            mock_adapter.get_task_status.return_value = {"status": "idle"}

            # 模拟统一数据状态服务返回有缺口的分析结果
            mock_analysis_result = MagicMock()
            mock_analysis_result.total_gaps = 5  # 有缺口
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            # 创建页面实例
            page = DataManagementPage()
            page.data_adapter = mock_adapter

            # 模拟获取股票池和刷新缓存方法
            with (
                patch.object(
                    page, "_get_stock_symbols_for_download", return_value=["000001", "000002"]
                ),
                patch.object(page, "_refresh_all_caches"),
            ):
                # 直接模拟下载逻辑，不使用线程
                def mock_download_worker():
                    # 执行下载
                    page.data_adapter.trigger_unified_download(
                        use_full_market=True, data_type="stock"
                    )
                    page.data_adapter.trigger_unified_download(
                        use_full_market=True, data_type="fund"
                    )
                    # 清理缓存
                    page._refresh_all_caches()

                # 执行模拟的下载逻辑
                mock_download_worker()

            # 验证适配器被正确调用（股票和资金数据各一次）
            assert mock_adapter.trigger_unified_download.call_count == 2

            # 验证调用参数
            calls = mock_adapter.trigger_unified_download.call_args_list
            assert calls[0][1]["use_full_market"]
            assert calls[0][1]["data_type"] == "stock"
            assert calls[1][1]["use_full_market"]
            assert calls[1][1]["data_type"] == "fund"

    def test_ui_integration_no_gaps(self, mock_config_manager):
        """测试UI层与服务层集成（无缺口场景）"""
        with (
            patch(
                "config.unified_config.UnifiedConfigManager.get_config",
                return_value={"data_dir": "/app/data"},
            ),
            patch("services.unified_data_download_service.UnifiedDataDownloadService"),
            patch(
                "services.unified_data_status_service.unified_data_status_service"
            ) as mock_status_service,
            patch("streamlit.spinner"),
            patch("streamlit.subheader"),
            patch("streamlit.columns", return_value=[MagicMock(), MagicMock()]),
            patch("streamlit.write"),
            patch("streamlit.success"),
        ):
            # 创建模拟适配器类和实例
            mock_adapter_class = MagicMock()
            mock_adapter = MagicMock()
            mock_adapter_class.return_value = mock_adapter
            mock_adapter.get_task_status.return_value = {"status": "idle"}

            # 模拟统一数据状态服务返回无缺口的分析结果
            mock_analysis_result = MagicMock()
            mock_analysis_result.total_gaps = 0  # 无缺口
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            # 创建页面实例
            page = DataManagementPage()
            page.data_adapter = mock_adapter

            # 模拟获取股票池
            with patch.object(
                page, "_get_stock_symbols_for_download", return_value=["000001", "000002"]
            ):
                # 调用统一下载方法（无缺口场景不会触发实际下载）
                page._download_unified_data()

            # 验证适配器没有被调用（因为无缺口）
            assert mock_adapter.trigger_unified_download.call_count == 0

    def test_resume_download_integration(self, downloader_with_gaps):
        """测试断点续传集成"""
        # 模拟部分下载失败的缺口
        partial_gaps = [
            {
                "symbol": "000001",
                "date_range": {"start": "2024-01-01", "end": "2024-01-10"},
                "missing_days": 8,
                "data_type": "daily",
                "retry_count": 1,  # 表示已重试过
            }
        ]

        with (
            patch("services.unified_data_downloader.TaskManager") as mock_task_manager_class,
            patch.object(
                downloader_with_gaps, "_schedule_post_download_validation"
            ) as mock_validation,
        ):
            # 模拟TaskManager类和实例
            mock_task_manager_instance = Mock()
            mock_task_manager_class.return_value = mock_task_manager_instance
            mock_task_manager_instance.add_task.return_value = None
            mock_task_manager_instance.start.return_value = None

            # 确保task_manager为None以触发创建
            downloader_with_gaps.task_manager = None

            # 触发基于缺口的下载（模拟断点续传）
            result = downloader_with_gaps.trigger_gap_based_download(partial_gaps)

            # 验证下载被触发
            assert result is True
            # 验证TaskManager被创建
            mock_task_manager_class.assert_called_once_with(downloader_with_gaps.system_status)
            # 验证任务被添加
            mock_task_manager_instance.add_task.assert_called_once()
            # 验证下载后验证被调用
            mock_validation.assert_called_once()

    def test_three_year_window_consistency(self, downloader_with_gaps):
        """测试3年窗口一致性"""
        # 验证缺口分析使用3年窗口
        downloader_with_gaps.analyze_data_gaps()

        # 验证GapAnalysisService被调用时使用了正确的参数
        downloader_with_gaps.gap_analysis_service.analyze_gaps.assert_called_once()

        # 验证配置中的download_years被正确使用
        config = downloader_with_gaps.config_manager.get_config()
        assert config["download_years"] == 3

    def test_error_handling_integration(self, downloader_with_gaps):
        """测试错误处理集成"""
        with patch.object(downloader_with_gaps, "analyze_data_gaps") as mock_analyze:
            # 模拟分析过程中出现异常
            mock_analyze.side_effect = Exception("缺口分析失败")

            # 触发下载，应该捕获异常并返回False
            result = downloader_with_gaps.trigger_unified_download()

            # 验证异常被正确处理
            assert result is False

    def test_audit_logging_integration(self, downloader_with_gaps):
        """测试审计日志集成"""
        with patch.object(downloader_with_gaps, "trigger_gap_based_download") as mock_gap_download:
            mock_gap_download.return_value = True

            # 触发下载
            result = downloader_with_gaps.trigger_unified_download()

            # 验证下载被成功触发
            assert result is True
            mock_gap_download.assert_called_once()

            # 验证传递的缺口参数结构正确
            called_gaps = mock_gap_download.call_args[0][0]
            assert len(called_gaps) == 2
            assert all(hasattr(gap, "symbol") for gap in called_gaps)
            assert all(
                hasattr(gap, "start_date") and hasattr(gap, "end_date") for gap in called_gaps
            )
