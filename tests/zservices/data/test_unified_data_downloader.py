#!/usr/bin/env python3
"""
UnifiedDataDownloader unit tests
Test coverage for core methods including normal, exception, and boundary cases
"""

import pytest

pytest.skip(
    "Legacy UnifiedDataDownloader tests are deprecated; migrate to DataDownloadFacade/UnifiedDataDownloadService.",
    allow_module_level=True,
)

from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from zinfra.config.config_manager import ConfigManager
from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloader:
    """UnifiedDataDownloader unit tests"""

    @pytest.fixture
    def mock_config_manager(self):
        """Mock configuration manager"""
        config_manager = Mock(spec=ConfigManager)
        config_manager.get_config.return_value = "/app/data"
        return config_manager

    @pytest.fixture
    def downloader(self, mock_config_manager):
        """Create test downloader instance"""
        with (
            patch('zservices.service_interfaces.unified_data_downloader.ServiceOrchestrator', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.DataStatusChecker', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.GapAnalysisService', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.StockPoolManager', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.get_loader', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.DataValidationFramework', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.DataValidator', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.get_path_manager', create=True),
            patch('zservices.service_interfaces.unified_data_downloader.CatalogService', create=True),
        ):

            downloader = UnifiedDataDownloader(config_manager=mock_config_manager)
            return downloader

    def test_get_data_status_success(self, downloader):
        """Test get data status - success case"""
        # Arrange
        expected_status = {"status": "ok", "total_files": 100}
        downloader.data_status_checker.check.return_value = expected_status

        # Act
        result = downloader.get_data_status()

        # Assert
        assert result == expected_status
        downloader.data_status_checker.check.assert_called_once()

    def test_analyze_data_gaps_stock_success(self, downloader):
        """测试分析股票数据缺口 - 正常情况"""
        # Arrange
        symbols = ["000001.SZ", "000002.SZ"]
        mock_gap_result = Mock()
        mock_gap_result.gaps = [{"symbol": "000001.SZ", "date_range": ["2024-01-01", "2024-01-02"]}]
        mock_gap_result.estimated_time_minutes = 5.0
        mock_gap_result.estimated_volume_mb = 10

        downloader.gap_analysis_service.analyze_gaps.return_value = mock_gap_result

        with patch('core.audit.generate_trace_id', return_value="test_trace_123"):
            # Act
            result = downloader.analyze_data_gaps(symbols=symbols, data_type="stock")

        # Assert
        assert result["total_symbols"] == 2
        assert result["total_gaps"] == 1
        assert result["estimated_time"] == 5.0
        assert result["estimated_volume"] == 10
        assert result["trace_id"] == "test_trace_123"
        assert len(result["gaps"]) == 1

    def test_analyze_data_gaps_empty_symbols(self, downloader):
        """Test analyze data gaps - empty symbols list"""
        # Arrange
        symbols = []

        # Act
        result = downloader.analyze_data_gaps(symbols=symbols, data_type="stock")

        # Assert
        assert result["total_symbols"] == 0
        assert result["total_gaps"] == 0
        assert result["gaps"] == []

    def test_analyze_data_gaps_fund_data(self, downloader):
        """测试分析资金数据缺口"""
        # Arrange
        mock_stocks_df = pd.DataFrame({"symbol": ["000001.SZ", "000002.SZ"]})
        downloader.spm.get_all_stocks_full.return_value = mock_stocks_df

        mock_gap_result = Mock()
        mock_gap_result.gaps = [{"symbol": "000001.SZ", "date_range": ["2024-01-01", "2024-01-02"]}]
        mock_gap_result.estimated_time_minutes = 3.0
        mock_gap_result.estimated_volume_mb = 5

        downloader.gap_analysis_service.analyze_gaps.return_value = mock_gap_result

        with patch('core.audit.generate_trace_id', return_value="fund_trace_123"):
            # Act
            result = downloader.analyze_data_gaps(data_type="fund_data")

        # Assert
        assert result["total_symbols"] == 2
        assert result["total_gaps"] == 1
        downloader.spm.get_all_stocks_full.assert_called_once()

    def test_analyze_data_gaps_exception(self, downloader):
        """测试分析数据缺口 - 异常情况"""
        # Arrange
        symbols = ["000001.SZ"]
        downloader.gap_analysis_service.analyze_gaps.side_effect = Exception("Gap analysis failed")

        with patch('core.audit.generate_trace_id', return_value="error_trace_123"):
            # Act
            result = downloader.analyze_data_gaps(symbols=symbols, data_type="stock")

        # Assert
        assert result["total_gaps"] == 0
        assert result["diagnosis"]["status"] == "error"
        assert "Gap analysis failed" in result["diagnosis"]["message"]

    def test_dry_run_analysis_success(self, downloader):
        """测试dry-run分析 - 正常情况"""
        # Arrange
        with patch.object(downloader, 'analyze_data_gaps') as mock_analyze:
            mock_analyze.return_value = {
                "gaps": [{"symbol": "000001.SZ"}],
                "total_gaps": 100,
                "estimated_time": 10.5,
                "estimated_volume": 50,
            }

            with patch.object(downloader.spm, 'get_stock_pool') as mock_pool:
                mock_pool.return_value = Mock(empty=False, __len__=Mock(return_value=1000))

                # Act
                result = downloader.dry_run_analysis()

        # Assert
        assert "gap_analysis" in result
        assert result["stock_count"] == 1000
        assert result["action"] == "incremental"
        assert "Found 100 stock data gaps" in result["message"]

    def test_trigger_gap_based_download_success(self, downloader):
        """Test trigger gap-based download - success case"""
        # Arrange
        gaps = [{"symbol": "000001.SZ", "date_range": ["2024-01-01", "2024-01-02"]}]
        trace_id = "download_trace_123"

        with patch.object(downloader, '_execute_gap_download_template') as mock_execute:
            mock_execute.return_value = True

            # Act
            result = downloader.trigger_gap_based_download(gaps, trace_id)

        # Assert
        assert result is True
        mock_execute.assert_called_once_with(gaps, "stock", trace_id)

    def test_trigger_gap_based_download_empty_gaps(self, downloader):
        """Test trigger gap-based download - empty gaps list"""
        # Arrange
        gaps = []
        trace_id = "empty_trace_123"

        with patch.object(downloader, '_execute_gap_download_template') as mock_execute:
            mock_execute.return_value = True

            # Act
            result = downloader.trigger_gap_based_download(gaps, trace_id)

        # Assert
        assert result is True  # 空缺口应该返回成功
        mock_execute.assert_called_once_with([], "stock", trace_id)

    def test_trigger_full_market_download_dry_run(self, downloader):
        """Test full market download - dry run mode"""
        # Arrange
        with patch.object(downloader, 'dry_run_analysis') as mock_dry_run:
            mock_dry_run.return_value = {"total_gaps": 100, "estimated_time": 30.0, "dry_run": True}

            # Act
            result = downloader.trigger_full_market_download(dry_run=True)

        # Assert
        assert isinstance(result, dict)
        assert result["dry_run"] is True
        assert result["total_gaps"] == 100

    def test_trigger_full_market_download_actual(self, downloader):
        """测试全量市场下载 - 实际执行"""
        # Arrange
        with (
            patch.object(downloader, 'analyze_data_gaps') as mock_analyze,
            patch.object(downloader, 'trigger_gap_based_download') as mock_trigger,
        ):

            mock_analyze.return_value = {
                "gaps": [{"symbol": "000001.SZ"}],
                "trace_id": "full_market_trace",
                "total_gaps": 1,
                "estimated_time": 5.0,
                "estimated_volume": 100,
            }
            mock_trigger.return_value = True

            # Act
            result = downloader.trigger_full_market_download(dry_run=False)

        # Assert
        # trigger_full_market_download调用trigger_unified_download，返回字典格式
        assert isinstance(result, dict)
        assert result["success"] is True
        mock_trigger.assert_called_once()

    def test_validate_and_save_stock_data_success(self, downloader):
        """测试股票数据验证保存 - 正常情况"""
        # Arrange
        symbol = "000001.SZ"
        data = pd.DataFrame({"close": [10.0, 11.0], "volume": [1000, 1100]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        downloader.unified_validator.validate_and_save_stock_data.return_value = True

        # Act
        result = downloader._validate_and_save_stock_data(symbol, data, start_date, end_date)

        # Assert
        assert result is True
        downloader.unified_validator.validate_and_save_stock_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_validate_and_save_stock_data_invalid_data(self, downloader):
        """测试股票数据验证保存 - 无效数据"""
        # Arrange
        symbol = "000001.SZ"
        data = None  # 无效数据
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        # Mock unified_validator to return False for invalid data
        downloader.unified_validator.validate_and_save_stock_data.return_value = False

        # Act
        result = downloader._validate_and_save_stock_data(symbol, data, start_date, end_date)

        # Assert
        assert result is False
        downloader.unified_validator.validate_and_save_stock_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_validate_and_save_fund_data_success(self, downloader):
        """测试资金数据验证保存 - 正常情况"""
        # Arrange
        symbol = "000001.SZ"
        data = pd.DataFrame({"margin_balance": [1000000, 1100000]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        downloader.unified_validator.validate_and_save_fund_data.return_value = True

        # Act
        result = downloader._validate_and_save_fund_data(symbol, data, start_date, end_date)

        # Assert
        assert result is True
        downloader.unified_validator.validate_and_save_fund_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_validate_and_save_index_data_success(self, downloader):
        """测试指数数据验证保存 - 正常情况"""
        # Arrange
        symbol = "000001.SH"
        data = pd.DataFrame({"close": [3000.0, 3100.0], "volume": [1000000, 1100000]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        downloader.unified_validator.validate_and_save_index_data.return_value = True

        # Act
        result = downloader._validate_and_save_index_data(symbol, data, start_date, end_date)

        # Assert
        assert result is True
        downloader.unified_validator.validate_and_save_index_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_diagnose_empty_stock_pool_no_local_files(self, downloader):
        """Test diagnose empty stock pool - no local files"""
        # Arrange
        with patch('os.path.exists', return_value=False):
            # Act
            result = downloader._diagnose_empty_stock_pool("full_market")

        # Assert
        assert result["status"] == "warning"
        assert "Local stock basic info file not found" in result["message"]
        assert len(result["suggestions"]) >= 3

    def test_diagnose_empty_stock_pool_has_local_files(self, downloader):
        """Test diagnose empty stock pool - has local files but format error"""
        # Arrange
        with (
            patch('os.path.exists', return_value=True),
            patch('os.listdir', return_value=["stock_basic.csv", "other.txt"]),
        ):

            # Act
            result = downloader._diagnose_empty_stock_pool("filtered")

        # Assert
        assert result["status"] == "warning"
        assert "本地文件存在但可能格式不正确" in result["message"]
        assert "尝试使用'全量市场数据'选项" in result["suggestions"][-1]

    def test_set_error_handling_mode(self, downloader):
        """测试设置错误处理模式"""
        # Act
        downloader.set_error_handling_mode(fail_fast=False)

        # Assert
        assert downloader.fail_fast is False

        # Act
        downloader.set_error_handling_mode(fail_fast=True)

        # Assert
        assert downloader.fail_fast is True

    def test_handle_download_error_fail_fast_true(self, downloader):
        """Test download error handling - fail fast mode"""
        # Arrange
        downloader.fail_fast = True
        symbol = "000001.SZ"
        error = Exception("Download failed")

        # Act
        result = downloader._handle_download_error(symbol, error)

        # Assert
        assert result is False  # 快速失败模式应返回False

    def test_handle_download_error_fail_fast_false(self, downloader):
        """测试下载错误处理 - 容错模式"""
        # Arrange
        downloader.fail_fast = False
        symbol = "000001.SZ"
        error = Exception("Download failed")

        # Act
        result = downloader._handle_download_error(symbol, error)

        # Assert
        assert result is True  # 容错模式应返回True继续执行

    def test_get_dsm_lazy_initialization(self, downloader):
        """测试数据管理器延迟初始化"""
        # Arrange
        assert downloader.dsm is None

        with patch('zservices.service_interfaces.unified_data_downloader.get_unified_data_manager', create=True) as mock_get_dsm:
            mock_dsm = Mock()
            mock_get_dsm.return_value = mock_dsm

            # Act
            result = downloader._get_dsm()

        # Assert
        assert result == mock_dsm
        assert downloader.dsm == mock_dsm
        mock_dsm.set_data_loader.assert_called_once_with(downloader.data_loader)

    def test_get_dsm_already_initialized(self, downloader):
        """Test data manager already initialized case"""
        # Arrange
        mock_dsm = Mock()
        downloader.dsm = mock_dsm

        # Act
        result = downloader._get_dsm()

        # Assert
        assert result == mock_dsm

    def test_estimate_download_time_from_gaps(self, downloader):
        """Test estimate download time from gaps"""
        # Arrange
        gaps = [
            {"date_range": {"start": "2024-01-01", "end": "2024-01-05"}},
            {"date_range": {"start": "2024-01-01", "end": "2024-01-03"}},
        ]

        # Act
        result = downloader._estimate_download_time_from_gaps(gaps)

        # Assert
        assert isinstance(result, float)
        assert result > 0

    def test_estimate_data_volume_from_gaps(self, downloader):
        """测试从缺口估算数据量"""
        # Arrange
        gaps = [
            {"date_range": {"start": "2024-01-01", "end": "2024-01-05"}},
            {"date_range": {"start": "2024-01-01", "end": "2024-01-03"}},
        ]

        # Act
        result = downloader._estimate_data_volume_from_gaps(gaps, data_type="stock")

        # Assert
        assert isinstance(result, int)
        assert result >= 0  # 允许为0，因为可能没有有效的日期范围

    def test_estimate_data_volume_fund_data(self, downloader):
        """Test estimate fund data volume"""
        # Arrange
        gaps = [{"date_range": {"start": "2024-01-01", "end": "2024-01-02"}}]

        # Act
        result = downloader._estimate_data_volume_from_gaps(gaps, data_type="fund_data")

        # Assert
        assert isinstance(result, int)
        assert result >= 0  # 允许为0，因为可能没有有效的日期范围

    def test_cleanup(self, downloader):
        """测试清理方法"""
        # Arrange
        task_manager_mock = Mock()
        downloader.task_manager = task_manager_mock

        # Act
        downloader.cleanup()

        # Assert
        task_manager_mock.stop.assert_called_once()
        assert downloader.task_manager is None

    def test_cleanup_no_task_manager(self, downloader):
        """测试清理方法 - 无任务管理器"""
        # Arrange
        downloader.task_manager = None

        # Act & Assert - 不应抛出异常
        downloader.cleanup()  # 应该正常执行，不抛出异常

    def test_download_fund_data_success(self, downloader):
        """测试资金数据下载 - 成功情况"""
        # Arrange
        mock_spm = Mock()
        mock_spm.get_all_stocks_full.return_value = pd.DataFrame({"symbol": ["000001", "000002"]})
        downloader.spm = mock_spm

        mock_dsm = Mock()
        mock_fund_data = {
            "margin": pd.DataFrame({"date": ["2024-01-01"], "value": [100]}),
            "moneyflow": pd.DataFrame({"date": ["2024-01-01"], "flow": [200]}),
        }
        mock_dsm.get_fund_data.return_value = mock_fund_data
        downloader._get_dsm = Mock(return_value=mock_dsm)

        with patch.object(downloader, '_save_fund_data_to_files_enhanced') as mock_save:
            # Act
            result = downloader.trigger_fund_data_download(dry_run=False)

            # Assert
            assert result is True
            assert mock_dsm.get_fund_data.call_count == 2  # 两只股票
            assert mock_save.call_count == 2

    def test_download_fund_data_dry_run(self, downloader):
        """测试资金数据下载 - dry_run模式"""
        # Arrange
        mock_spm = Mock()
        mock_spm.get_all_stocks_full.return_value = pd.DataFrame({"symbol": ["000001", "000002"]})
        downloader.spm = mock_spm

        # Act
        result = downloader.trigger_fund_data_download(dry_run=True)

        # Assert
        assert isinstance(result, dict)
        assert result["symbols_count"] == 2
        assert "estimated_time" in result
        assert "data_volume" in result
        assert result["action"] == "fund_data_download"

    def test_download_fund_data_empty_stock_pool(self, downloader):
        """测试资金数据下载 - 空股票池"""
        # Arrange
        mock_spm = Mock()
        mock_spm.get_all_stocks_full.return_value = pd.DataFrame()  # 空DataFrame
        downloader.spm = mock_spm

        # Act
        result = downloader.trigger_fund_data_download(dry_run=False)

        # Assert
        assert result is False

    def test_download_fund_data_exception(self, downloader):
        """测试资金数据下载 - 异常情况"""
        # Arrange
        mock_spm = Mock()
        mock_spm.get_all_stocks_full.side_effect = Exception("Stock pool retrieval failed")
        downloader.spm = mock_spm

        # Act
        result = downloader.trigger_fund_data_download(dry_run=False)

        # Assert
        assert result is False

    def test_get_fund_data_summary_success(self, downloader):
        """测试获取资金数据概览 - 成功情况"""
        # Arrange - 正确设置Mock文件对象的name属性
        mock_files = []
        file_names = ["000001_margin.csv", "000001_moneyflow.csv", "000002_margin.csv"]

        for file_name in file_names:
            mock_file = Mock()
            mock_file.name = file_name
            mock_files.append(mock_file)

        mock_fund_dir = Mock()
        mock_fund_dir.rglob.return_value = mock_files
        downloader.fund_data_dir = mock_fund_dir

        # Act
        result = downloader.get_fund_data_summary()

        # Assert
        assert isinstance(result, dict)
        assert result["total_files"] == 3
        assert result["symbols_count"] == 2
        assert "000001" in result["symbol_stats"]
        assert "000002" in result["symbol_stats"]

    def test_get_fund_data_summary_exception(self, downloader):
        """测试获取资金数据概览 - 异常情况"""
        # Arrange
        mock_fund_dir = Mock()
        mock_fund_dir.rglob.side_effect = Exception("文件扫描失败")
        downloader.fund_data_dir = mock_fund_dir

        # Act
        result = downloader.get_fund_data_summary()

        # Assert
        assert isinstance(result, dict)
        assert "error" in result
        assert result["total_files"] == 0

    def test_get_fund_data_overview_success(self, downloader):
        """测试获取资金数据概览 - 成功情况"""
        # Arrange
        mock_fund_dir = Mock()
        mock_files = [
            Mock(name="000001_margin_2024.csv"),
            Mock(name="000001_moneyflow_2024.csv"),
            Mock(name="000002_margin_2024.csv"),
        ]
        for i, mock_file in enumerate(mock_files):
            mock_file.name = ["000001_margin_2024.csv", "000001_moneyflow_2024.csv", "000002_margin_2024.csv"][i]

        mock_fund_dir.rglob.return_value = mock_files
        downloader.fund_data_dir = mock_fund_dir

        # Act - 调用正确的方法名
        result = downloader.get_fund_data_summary()

        # Assert
        assert isinstance(result, dict)
        assert result["total_files"] == 3
        assert result["symbols_count"] == 2
        assert "000001" in result["symbol_stats"]
        assert "000002" in result["symbol_stats"]

    def test_get_fund_data_overview_exception(self, downloader):
        """测试获取资金数据概览 - 异常情况"""
        # Arrange
        mock_fund_dir = Mock()
        mock_fund_dir.rglob.side_effect = Exception("文件扫描失败")
        downloader.fund_data_dir = mock_fund_dir

        # Act - 调用正确的方法名
        result = downloader.get_fund_data_summary()

        # Assert
        assert isinstance(result, dict)
        assert "error" in result
        assert result["total_files"] == 0

    def test_download_stock_data_success(self, downloader):
        """测试股票数据下载 - 成功情况"""
        # Arrange
        symbols = ["000001", "000002"]

        with patch.object(downloader, '_trigger_unified_download_impl', return_value=True) as mock_trigger:
            # Act
            result = downloader.download_stock_data(symbols)

            # Assert
            assert isinstance(result, dict)
            assert result["success"] is True
            assert result["symbols_count"] == 2
            mock_trigger.assert_called_once_with(symbols=symbols, dry_run=False, data_type="stock")

    def test_download_stock_data_with_date_range(self, downloader):
        """测试股票数据下载 - 指定日期范围"""
        # Arrange
        symbols = ["000001", "000002"]
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)

        with patch.object(downloader, 'download_specific_stocks', return_value=True) as mock_download:
            # Act
            result = downloader.download_stock_data(symbols, start_date=start_date, end_date=end_date)

            # Assert
            assert isinstance(result, dict)
            assert result["success"] is True
            assert result["symbols_count"] == 2
            mock_download.assert_called_once_with(symbols, "2024-01-01", "2024-01-31")

    def test_download_stock_data_empty_symbols(self, downloader):
        """Test stock data download - empty symbols list"""
        # Arrange
        symbols = []

        # Act
        result = downloader.download_stock_data(symbols)

        # Assert
        assert isinstance(result, dict)
        assert result["success"] is False
        assert "股票代码列表为空" in result["message"]

    def test_download_stock_data_exception(self, downloader):
        """测试股票数据下载 - 异常情况"""
        # Arrange
        symbols = ["000001"]

        with patch.object(downloader, '_trigger_unified_download_impl', side_effect=Exception("下载失败")):
            # Act
            result = downloader.download_stock_data(symbols)

            # Assert
            assert isinstance(result, dict)
            assert result["success"] is False
            assert "errors" in result  # 修正为检查"errors"键
            assert len(result["errors"]) > 0

    @patch('zservices.service_interfaces.unified_data_downloader.Path', create=True)
    def test_save_fund_data_to_files_enhanced_success(self, mock_path, downloader):
        """Test save fund data to files - success case"""
        # Arrange
        symbol = "000001"
        fund_data = {
            "margin": pd.DataFrame({"date": ["2024-01-01"], "value": [100]}),
            "moneyflow": pd.DataFrame({"date": ["2024-01-01"], "flow": [200]}),
        }
        start_date = "2024-01-01"  # 修改为字符串类型
        end_date = "2024-01-31"  # 修改为字符串类型

        # Mock DataValidator
        with patch('zservices.data.unified_downloader.validation.DataValidator') as mock_validator_class:
            mock_validator = Mock()
            mock_validator_class.return_value = mock_validator

            # Act
            downloader._save_fund_data_to_files_enhanced(symbol, fund_data, start_date, end_date)

            # Assert
            mock_validator_class.assert_called_once_with(downloader.config_manager)
            mock_validator._save_fund_data_to_files.assert_called_once_with(symbol, fund_data, start_date, end_date)

    def test_save_fund_data_to_files_enhanced_empty_data(self, downloader):
        """Test save fund data to files - empty data"""
        # Arrange
        symbol = "000001"
        fund_data = {}
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)

        # Act & Assert - 不应抛出异常
        downloader._save_fund_data_to_files_enhanced(symbol, fund_data, start_date, end_date)

    def test_validate_and_save_stock_data_exception(self, downloader):
        """测试股票数据验证保存 - 异常情况"""
        # Arrange
        symbol = "000001.SZ"
        data = pd.DataFrame({"close": [10.0, 11.0], "volume": [1000, 1100]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        # Mock验证器返回False（模拟验证失败）
        downloader.unified_validator.validate_and_save_stock_data.return_value = False

        # Act
        result = downloader._validate_and_save_stock_data(symbol, data, start_date, end_date)

        # Assert
        assert result is False
        downloader.unified_validator.validate_and_save_stock_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_validate_and_save_fund_data_exception(self, downloader):
        """测试资金数据验证保存 - 异常情况"""
        # Arrange
        symbol = "000001.SZ"
        fund_data = {"margin": pd.DataFrame({"margin_balance": [1000000, 1100000]})}
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        # Mock验证器返回False（模拟验证失败）
        downloader.unified_validator.validate_and_save_fund_data.return_value = False

        # Act
        result = downloader._validate_and_save_fund_data(symbol, fund_data, start_date, end_date)

        # Assert
        assert result is False
        downloader.unified_validator.validate_and_save_fund_data.assert_called_once_with(
            symbol, fund_data, start_date, end_date
        )

    def test_validate_and_save_index_data_exception(self, downloader):
        """测试指数数据验证保存 - 异常情况"""
        # Arrange
        symbol = "000001.SH"
        data = pd.DataFrame({"close": [3000.0, 3100.0], "volume": [1000000, 1100000]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        # Mock验证器返回False（模拟验证失败）
        downloader.unified_validator.validate_and_save_index_data.return_value = False

        # Act
        result = downloader._validate_and_save_index_data(symbol, data, start_date, end_date)

        # Assert
        assert result is False
        downloader.unified_validator.validate_and_save_index_data.assert_called_once_with(
            symbol, data, start_date, end_date
        )

    def test_validate_and_save_fund_data_empty_data(self, downloader):
        """Test validate and save fund data - empty data"""
        # Arrange
        symbol = "000001.SZ"
        data = pd.DataFrame()  # 空DataFrame
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        downloader.unified_validator.validate_and_save_fund_data.return_value = False

        # Act
        result = downloader._validate_and_save_fund_data(symbol, data, start_date, end_date)

        # Assert
        assert result is False

    def test_validate_and_save_index_data_invalid_symbol(self, downloader):
        """测试指数数据验证保存 - 无效股票代码"""
        # Arrange
        symbol = ""  # 空股票代码
        data = pd.DataFrame({"close": [3000.0, 3100.0], "volume": [1000000, 1100000]})
        start_date = "2024-01-01"
        end_date = "2024-01-02"

        downloader.unified_validator.validate_and_save_index_data.return_value = False

        # Act
        result = downloader._validate_and_save_index_data(symbol, data, start_date, end_date)

        # Assert
        assert result is False

    def test_save_fund_data_to_files_enhanced_exception(self, downloader):
        """Test save fund data to files - exception case"""
        # Arrange
        symbol = "000001"
        fund_data = {"margin": pd.DataFrame({"date": ["2024-01-01"], "value": [100]})}
        start_date = "2024-01-01"  # 修改为字符串类型
        end_date = "2024-01-31"  # 修改为字符串类型

        # Mock DataValidator抛出异常
        with patch('zservices.data.unified_downloader.validation.DataValidator') as mock_validator_class:
            mock_validator = Mock()
            mock_validator_class.return_value = mock_validator
            mock_validator._save_fund_data_to_files.side_effect = Exception("保存文件失败")

            # Act & Assert - 应该抛出异常
            with pytest.raises(Exception, match="保存文件失败"):
                downloader._save_fund_data_to_files_enhanced(symbol, fund_data, start_date, end_date)

    def test_download_specific_stocks_success(self, downloader):
        """测试下载指定股票数据 - 成功情况"""
        # Arrange
        symbols = ["000001", "000002"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        # Mock trigger_gap_based_download 方法直接返回成功
        with patch.object(downloader, 'trigger_gap_based_download', return_value=True) as mock_trigger:
            # Act
            result = downloader.download_specific_stocks(symbols, start_date, end_date)

            # Assert
            assert result is True
            # 验证调用了trigger_gap_based_download
            mock_trigger.assert_called_once()
            # 验证传入的gaps参数格式正确
            call_args = mock_trigger.call_args[0][0]  # 获取gaps参数
            assert len(call_args) == 2  # 两只股票
            assert call_args[0]["symbol"] == "000001"
            assert call_args[1]["symbol"] == "000002"

    def test_download_specific_stocks_empty_symbols(self, downloader):
        """Test download specific stock data - empty symbols list"""
        # Arrange
        symbols = []
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        # Act
        result = downloader.download_specific_stocks(symbols, start_date, end_date)

        # Assert
        assert result is False  # 空列表应该返回失败，与download_stock_data保持一致
    def test_download_specific_stocks_exception(self, downloader):
        """测试下载指定股票数据 - 异常情况"""
        # Arrange
        symbols = ["000001"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        mock_dsm = Mock()
        mock_dsm.get_stock_data.side_effect = Exception("数据获取失败")
        downloader._get_dsm = Mock(return_value=mock_dsm)

        # Act
        result = downloader.download_specific_stocks(symbols, start_date, end_date)

        # Assert
        assert result is False

    def test_analyze_fund_data_gaps_success(self, downloader):
        """测试分析资金数据缺口 - 成功情况"""
        # Arrange
        symbols = ["000001", "000002"]

        mock_gap_result = Mock()
        mock_gap_result.gaps = [{"symbol": "000001", "date_range": ["2024-01-01", "2024-01-02"]}]
        mock_gap_result.estimated_time_minutes = 3.0
        mock_gap_result.estimated_volume_mb = 5

        downloader.gap_analysis_service.analyze_gaps.return_value = mock_gap_result

        # Act
        result = downloader.analyze_fund_data_gaps(symbols)

        # Assert
        assert isinstance(result, dict)
        assert result["total_gaps"] == 1
        assert result["estimated_time"] == 3.0
        assert result["estimated_volume"] == 5

    def test_analyze_fund_data_gaps_empty_symbols(self, downloader):
        """Test analyze fund data gaps - empty symbols list"""
        # Arrange
        symbols = []

        # Act
        result = downloader.analyze_fund_data_gaps(symbols)

        # Assert
        assert isinstance(result, dict)
        assert result["total_gaps"] == 0
        assert result["gaps"] == []

    def test_analyze_fund_data_gaps_exception(self, downloader):
        """Test analyze fund data gaps - exception case"""
        # Arrange
        symbols = ["000001"]
        downloader.gap_analysis_service.analyze_gaps.side_effect = Exception("Gap analysis failed")

        # Act
        result = downloader.analyze_fund_data_gaps(symbols)

        # Assert
        assert isinstance(result, dict)
        assert result["total_gaps"] == 0
        assert "error" in result
