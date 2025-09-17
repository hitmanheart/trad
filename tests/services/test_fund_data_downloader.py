#!/usr/bin/env python3
"""
资金数据下载器测试模块

测试资金数据下载器的核心功能，包括：
- 增量下载逻辑
- 缺口分析集成
- 数据验证和保存
- 错误处理
"""

import sys
from unittest.mock import Mock, patch

import pandas as pd
import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.unified_data_downloader import UnifiedDataDownloader


@pytest.fixture
def mock_config_manager():
    """模拟配置管理器"""
    config_manager = Mock()
    config_manager.get_config_value.side_effect = lambda key, default=None: {
        "data_dir": "/app/data",
        "fund_data.fund_data_types": ["margin", "block_trade", "moneyflow", "hsgt_flow"],
    }.get(key, default)
    # 添加get_config方法返回完整配置字典
    config_manager.get_config.return_value = {
        "data_dir": "/app/data",
        "fund_data": {"fund_data_types": ["margin", "block_trade", "moneyflow", "hsgt_flow"]},
    }
    return config_manager


@pytest.fixture
def fund_downloader(mock_config_manager):
    """创建统一数据下载器实例"""
    with (
        patch("services.unified_data_downloader.get_unified_data_manager") as mock_get_dsm,
        patch("services.unified_data_downloader.StockPoolManager"),
        patch("core.data_manager_factory.get_loader"),
        patch("services.unified_data_downloader.GapAnalysisService") as mock_gap_service_class,
        patch("trad_data.metadata.fund_data_meta_manager.FundDataMetaManager"),
    ):
        # 创建mock的dsm实例
        mock_dsm = Mock()
        mock_dsm.get_fund_data.return_value = {
            "margin": pd.DataFrame({"date": ["2023-01-01"], "value": [100]}),
            "moneyflow": pd.DataFrame({"date": ["2023-01-01"], "amount": [1000]}),
        }
        mock_get_dsm.return_value = mock_dsm

        # 创建mock的gap_analysis_service实例
        mock_gap_service = Mock()
        # 默认返回空列表，测试中可以通过patch.object覆盖
        mock_gap_service.analyze_gaps.return_value = Mock(gaps=[])
        mock_gap_service_class.return_value = mock_gap_service

        downloader = UnifiedDataDownloader(mock_config_manager)
        # 手动设置dsm和data_gap_planner以确保测试中可用
        downloader.dsm = mock_dsm
        downloader.gap_analysis_service = mock_gap_service
        return downloader


def test_fund_downloader_initialization(fund_downloader):
    """测试统一数据下载器初始化"""
    assert fund_downloader is not None
    assert hasattr(fund_downloader, "fund_data_types")
    assert hasattr(fund_downloader, "fund_data_dir")


def test_analyze_fund_data_gaps_empty_symbols(fund_downloader):
    """测试空股票列表的缺口分析"""
    with patch.object(fund_downloader.spm, "get_stock_pool") as mock_get_pool:
        mock_get_pool.return_value = pd.DataFrame()  # 空DataFrame

        result = fund_downloader.analyze_data_gaps([], data_type="fund")

        assert result["gaps"] == []
        assert result["total_gaps"] == 0
        assert result["total_symbols"] == 0  # analyze_data_gaps方法返回total_symbols
        assert "estimated_time" in result


def test_analyze_fund_data_gaps_with_symbols(fund_downloader):
    """测试有股票列表的缺口分析"""
    symbols = ["000001", "000002"]
    mock_gaps = [
        {"symbol": "000001", "date_range": {"start": "2023-01-01", "end": "2023-12-31"}},
        {"symbol": "000002", "date_range": {"start": "2023-06-01", "end": "2023-12-31"}},
    ]

    # 模拟股票池管理器返回DataFrame格式
    import pandas as pd

    mock_df = pd.DataFrame({"symbol": symbols})

    with (
        patch.object(fund_downloader.gap_analysis_service, "analyze_gaps") as mock_analyze,
        patch.object(fund_downloader, "_estimate_download_time_from_gaps") as mock_time,
        patch.object(fund_downloader, "_estimate_data_volume_from_gaps") as mock_volume,
        patch.object(fund_downloader.spm, "get_all_stocks_full") as mock_spm,
    ):
        mock_analyze.return_value = Mock(gaps=mock_gaps)
        mock_time.return_value = 5.0
        mock_volume.return_value = 10
        mock_spm.return_value = mock_df  # 对于fund类型，会使用全量股票池

        result = fund_downloader.analyze_data_gaps(symbols, data_type="fund")

        assert result["gaps"] == mock_gaps
        assert result["total_gaps"] == 2
        assert result["total_symbols"] == 2  # analyze_data_gaps方法返回total_symbols
        assert result["estimated_time"] > 0
        assert result["estimated_volume"] > 0


def test_analyze_fund_data_gaps_exception(fund_downloader):
    """测试缺口分析异常处理"""
    symbols = ["000001"]

    with patch.object(fund_downloader.gap_analysis_service, "analyze_gaps") as mock_analyze:
        mock_analyze.side_effect = Exception("分析失败")

        result = fund_downloader.analyze_data_gaps(symbols, data_type="fund")

        assert result["gaps"] == []
        assert result["total_gaps"] == 0
        assert result["total_symbols"] == 0
        assert "estimated_time" in result
        assert "estimated_volume" in result


def test_trigger_incremental_download_dry_run(fund_downloader):
    """测试增量下载的dry-run模式"""
    symbols = ["000001", "000002"]

    with patch.object(fund_downloader, "analyze_data_gaps") as mock_analyze:
        mock_analyze.return_value = {
            "gaps": [
                {"symbol": "000001", "date_range": {"start": "2023-01-01", "end": "2023-12-31"}}
            ],
            "total_gaps": 1,
            "total_symbols": 1,  # dry_run调用analyze_data_gaps
            "estimated_time": 0.5,
            "estimated_volume": 2,
            "message": "发现 1 个资金数据缺口",
        }

        result = fund_downloader.trigger_unified_download(symbols, data_type="fund", dry_run=True)

        assert isinstance(result, dict)
        assert "gap_analysis" in result
        assert "gaps" in result["gap_analysis"]
        assert result["gap_analysis"]["total_gaps"] == 1
        assert result["gap_analysis"]["total_symbols"] == 1  # dry_run调用analyze_data_gaps


def test_trigger_incremental_download_no_gaps(fund_downloader):
    """测试无缺口的增量下载"""
    symbols = ["000001"]

    with patch.object(fund_downloader, "analyze_data_gaps") as mock_analyze:
        mock_analyze.return_value = {
            "gaps": [],
            "total_gaps": 0,
            "total_symbols": 0,  # dry_run调用analyze_data_gaps
            "estimated_time": 0,
            "estimated_volume": 0,
            "message": "无缺口",
        }

        result = fund_downloader.trigger_unified_download(symbols, data_type="fund", dry_run=False)

        assert result is True


def test_trigger_incremental_download_with_gaps(fund_downloader):
    """测试有缺口的增量下载"""
    symbols = ["000001"]
    gaps = [{"symbol": "000001", "date_range": {"start": "2023-01-01", "end": "2023-12-31"}}]

    with (
        patch.object(fund_downloader, "analyze_data_gaps") as mock_analyze,
        patch.object(fund_downloader, "trigger_fund_gap_based_download") as mock_execute,
    ):
        mock_analyze.return_value = {
            "gaps": gaps,
            "total_gaps": 1,
            "total_symbols": 1,  # dry_run调用analyze_data_gaps
            "estimated_time": 0.5,
            "estimated_volume": 2,
            "message": "发现 1 个资金数据缺口",
        }
        mock_execute.return_value = True

        result = fund_downloader.trigger_unified_download(symbols, data_type="fund", dry_run=False)

        assert result is True
        mock_execute.assert_called_once_with(gaps)


def test_trigger_fund_gap_based_download_empty_gaps(fund_downloader):
    """测试空缺口列表的下载"""
    result = fund_downloader.trigger_fund_gap_based_download([])
    assert result is True


def test_trigger_fund_gap_based_download_success(fund_downloader):
    """测试成功的缺口下载"""
    gaps = [
        {"symbol": "000001", "date_range": {"start": "2023-01-01", "end": "2023-12-31"}},
        {"symbol": "000002", "date_range": {"start": "2023-06-01", "end": "2023-12-31"}},
    ]

    mock_fund_data = {
        "margin": pd.DataFrame({"date": ["2023-01-01"], "value": [100]}),
        "moneyflow": pd.DataFrame({"date": ["2023-01-01"], "amount": [1000]}),
    }

    with (
        patch.object(fund_downloader.dsm, "get_fund_data") as mock_get_data,
        patch.object(fund_downloader, "_validate_and_save_fund_data") as mock_validate,
    ):
        mock_get_data.return_value = mock_fund_data
        mock_validate.return_value = True

        result = fund_downloader.trigger_fund_gap_based_download(gaps)

        assert result is True
        assert mock_get_data.call_count == 2
        assert mock_validate.call_count == 2


def test_trigger_fund_gap_based_download_partial_failure(fund_downloader):
    """测试部分失败的缺口下载"""
    gaps = [
        {"symbol": "000001", "date_range": {"start": "2023-01-01", "end": "2023-12-31"}},
        {"symbol": "000002", "date_range": {"start": "2023-06-01", "end": "2023-12-31"}},
    ]

    mock_fund_data = {"margin": pd.DataFrame({"date": ["2023-01-01"], "value": [100]})}

    with (
        patch.object(fund_downloader.dsm, "get_fund_data") as mock_get_data,
        patch.object(fund_downloader, "_validate_and_save_fund_data") as mock_validate,
    ):
        # 第一个成功，第二个失败
        mock_get_data.side_effect = [mock_fund_data, Exception("网络错误")]
        mock_validate.return_value = True

        result = fund_downloader.trigger_fund_gap_based_download(gaps)

        assert result is True  # 有成功的就返回True
        assert mock_get_data.call_count == 2
        assert mock_validate.call_count == 1


def test_validate_and_save_fund_data_valid(fund_downloader):
    """测试有效资金数据的验证和保存"""
    symbol = "000001"
    fund_data = {
        "margin": pd.DataFrame({"date": ["2023-01-01"], "value": [100]}),
        "moneyflow": pd.DataFrame({"date": ["2023-01-01"], "amount": [1000]}),
    }

    with patch.object(fund_downloader, "_save_fund_data_to_files_enhanced") as mock_save:
        result = fund_downloader._validate_and_save_fund_data(
            symbol, fund_data, "2023-01-01", "2023-12-31"
        )

        assert result is True
        mock_save.assert_called_once_with(symbol, fund_data, "2023-01-01", "2023-12-31")


def test_validate_and_save_fund_data_invalid(fund_downloader):
    """测试无效资金数据的验证"""
    symbol = "000001"

    # 测试None数据
    result = fund_downloader._validate_and_save_fund_data(symbol, None, "2023-01-01", "2023-12-31")
    assert result is False

    # 测试空字典
    result = fund_downloader._validate_and_save_fund_data(symbol, {}, "2023-01-01", "2023-12-31")
    assert result is False

    # 测试空DataFrame
    fund_data = {"margin": pd.DataFrame(), "moneyflow": pd.DataFrame()}
    result = fund_downloader._validate_and_save_fund_data(
        symbol, fund_data, "2023-01-01", "2023-12-31"
    )
    assert result is False


def test_save_fund_data_to_files(fund_downloader):
    """测试资金数据文件保存"""
    symbol = "000001"
    fund_data = {
        "margin": pd.DataFrame({"date": ["2023-01-01"], "value": [100]}),
        "moneyflow": pd.DataFrame({"date": ["2023-01-01"], "amount": [1000]}),
    }

    with patch("pathlib.Path.mkdir") as mock_mkdir, patch("pandas.DataFrame.to_csv") as mock_to_csv:
        fund_downloader._save_fund_data_to_files_enhanced(
            symbol, fund_data, "2023-01-01", "2023-12-31"
        )

        # 验证目录创建
        mock_mkdir.assert_called_once_with(parents=True, exist_ok=True)

        # 验证CSV保存
        assert mock_to_csv.call_count == 2  # 两种数据类型


def test_download_specific_symbols_with_dates(fund_downloader):
    """测试指定日期范围的股票下载"""
    symbols = ["000001", "000002"]
    start_date = "2023-01-01"
    end_date = "2023-12-31"

    with patch.object(fund_downloader, "trigger_fund_gap_based_download") as mock_execute:
        mock_execute.return_value = True

        result = fund_downloader.download_specific_fund_data(symbols, start_date, end_date)

        assert result is True

        # 验证调用参数
        call_args = mock_execute.call_args[0][0]
        assert len(call_args) == 2
        assert call_args[0]["symbol"] == "000001"
        assert call_args[0]["date_range"]["start"] == start_date
        assert call_args[0]["date_range"]["end"] == end_date


def test_download_specific_symbols_without_dates(fund_downloader):
    """测试不指定日期的股票下载（使用缺口分析）"""
    symbols = ["000001", "000002"]

    with patch.object(fund_downloader, "trigger_unified_download") as mock_trigger:
        mock_trigger.return_value = True

        result = fund_downloader.download_specific_fund_data(symbols)

        assert result is True
        mock_trigger.assert_called_once_with(symbols, data_type="fund")


def test_get_fund_data_summary(fund_downloader):
    """测试获取资金数据概览"""
    # 测试fund_data_types属性是否正确配置
    assert hasattr(fund_downloader, "fund_data_types")
    assert isinstance(fund_downloader.fund_data_types, list)
    assert len(fund_downloader.fund_data_types) > 0

    # 测试fund_data_dir属性是否正确配置
    assert hasattr(fund_downloader, "fund_data_dir")
    assert fund_downloader.fund_data_dir is not None


def test_fund_data_directory_creation(fund_downloader):
    """测试资金数据目录创建"""
    # 验证资金数据目录属性存在
    assert hasattr(fund_downloader, "fund_data_dir")

    # 验证目录路径包含预期的结构
    fund_data_dir_str = str(fund_downloader.fund_data_dir)
    assert "fund" in fund_data_dir_str


if __name__ == "__main__":
    pytest.main([__file__])
