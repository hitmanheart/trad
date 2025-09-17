#!/usr/bin/env python3
"""
迁移后基金数据处理器的单元测试

测试MigratedFundDataHandler的功能正确性和向后兼容性。
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_validation_framework import ValidationLevel
from services.handlers.migrated_fund_data_handler import (
    MigratedFundDataHandler,
    create_migrated_fund_handler,
)


class TestMigratedFundDataHandler:
    """迁移后基金数据处理器测试类"""

    @pytest.fixture
    def handler(self):
        """创建测试用的处理器实例"""
        return MigratedFundDataHandler(
            validation_level=ValidationLevel.NORMAL, integrity_level=IntegrityLevel.STANDARD
        )

    @pytest.fixture
    def sample_symbols(self):
        """测试用股票代码"""
        return ["000001.SZ", "000002.SZ", "600000.SH"]

    @pytest.fixture
    def sample_date_range(self):
        """测试用日期范围"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)
        return start_date, end_date

    def test_handler_initialization(self, handler):
        """测试处理器初始化"""
        assert handler is not None
        assert handler.adapter is not None
        assert handler.fund_data_dir is not None
        assert hasattr(handler, "logger")
        assert hasattr(handler, "fund_data_types")

        # 检查基金数据类型
        expected_types = ["moneyflow", "margin", "block_trade", "hsgt_flow"]
        for fund_type in expected_types:
            assert fund_type in handler.fund_data_types

    def test_factory_function(self):
        """测试工厂函数"""
        handler = create_migrated_fund_handler(
            validation_level=ValidationLevel.STRICT, integrity_level=IntegrityLevel.STRICT
        )
        assert isinstance(handler, MigratedFundDataHandler)
        assert handler.adapter is not None

    def test_get_supported_fund_types(self, handler):
        """测试获取支持的基金数据类型"""
        fund_types = handler.get_supported_fund_types()

        assert isinstance(fund_types, dict)
        assert "moneyflow" in fund_types
        assert "margin" in fund_types
        assert "block_trade" in fund_types
        assert "hsgt_flow" in fund_types

        # 确保返回的是副本，不会影响原始数据
        fund_types["test"] = "test"
        assert "test" not in handler.fund_data_types

    @pytest.mark.asyncio
    async def test_download_data_success(self, handler, sample_symbols, sample_date_range):
        """测试数据下载成功"""
        start_date, end_date = sample_date_range

        # 模拟适配器的下载方法
        mock_result = {
            "status": "success",
            "downloaded_count": 3,
            "failed_count": 0,
            "total_files": 120,  # 4种类型 * 3只股票 * 10天
            "data_size_mb": 25.6,
        }

        with patch.object(
            handler.adapter, "download_data", new_callable=AsyncMock
        ) as mock_download:
            mock_download.return_value = mock_result

            result = await handler.download_data(sample_symbols, start_date, end_date)

            assert result["status"] == "success"
            assert result["downloaded_count"] == 3
            mock_download.assert_called_once_with(sample_symbols, start_date, end_date)

    @pytest.mark.asyncio
    async def test_download_data_with_fund_types(self, handler, sample_symbols, sample_date_range):
        """测试指定基金类型的数据下载"""
        start_date, end_date = sample_date_range
        fund_types = ["moneyflow", "margin"]

        mock_result = {"status": "success"}

        with patch.object(
            handler.adapter, "download_data", new_callable=AsyncMock
        ) as mock_download:
            mock_download.return_value = mock_result

            await handler.download_data(
                sample_symbols, start_date, end_date, fund_types=fund_types, force_update=True
            )

            mock_download.assert_called_once_with(
                sample_symbols, start_date, end_date, fund_types=fund_types, force_update=True
            )

    @pytest.mark.asyncio
    async def test_download_data_failure(self, handler, sample_symbols, sample_date_range):
        """测试数据下载失败"""
        start_date, end_date = sample_date_range

        with patch.object(
            handler.adapter, "download_data", new_callable=AsyncMock
        ) as mock_download:
            mock_download.side_effect = Exception("数据源连接失败")

            with pytest.raises(Exception, match="数据源连接失败"):
                await handler.download_data(sample_symbols, start_date, end_date)

    def test_validate_data_success(self, handler):
        """测试数据验证成功"""
        mock_result = {
            "total_files": 80,
            "passed_files": 75,
            "warning_files": 3,
            "error_files": 2,
            "success_rate": 0.9375,
            "has_errors": True,
            "has_warnings": True,
            "is_valid": True,
            "quality_score": 0.91,
            "issues": [],
            "summary": {"status": "mostly_valid"},
        }

        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.return_value = mock_result

            result = handler.validate_data()

            assert result["success_rate"] == 0.9375
            assert result["is_valid"] is True
            mock_validate.assert_called_once_with("")

    def test_validate_data_with_path(self, handler):
        """测试指定路径的数据验证"""
        test_path = "/test/fund/data/path"
        mock_result = {"success_rate": 1.0, "is_valid": True}

        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.return_value = mock_result

            result = handler.validate_data(test_path)

            assert result["is_valid"] is True
            mock_validate.assert_called_once_with(test_path)

    def test_validate_data_failure(self, handler):
        """测试数据验证失败"""
        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.side_effect = Exception("验证框架错误")

            result = handler.validate_data()

            assert result["success_rate"] == 0.0
            assert result["is_valid"] is False
            assert result["has_errors"] is True
            assert len(result["issues"]) == 1
            assert "验证过程失败" in result["issues"][0]["message"]

    def test_get_data_gaps_success(self, handler, sample_symbols, sample_date_range):
        """测试获取数据缺口成功"""
        start_date, end_date = sample_date_range

        mock_gap_plans = [
            {
                "symbol": "000001.SZ",
                "gaps": [
                    {"start_date": datetime(2024, 1, 1), "end_date": datetime(2024, 1, 3)},
                    {"start_date": datetime(2024, 1, 8), "end_date": datetime(2024, 1, 10)},
                ],
            },
            {"symbol": "000002.SZ", "gaps": []},
            {
                "symbol": "600000.SH",
                "gaps": [{"start_date": datetime(2024, 1, 5), "end_date": datetime(2024, 1, 5)}],
            },
        ]

        with patch.object(handler.adapter, "get_data_gaps") as mock_gaps:
            mock_gaps.return_value = mock_gap_plans

            result = handler.get_data_gaps(sample_symbols, start_date, end_date)

            assert len(result) == 3
            assert len(result["000001.SZ"]) == 2
            assert len(result["000002.SZ"]) == 0
            assert len(result["600000.SH"]) == 1

            # 检查缺口格式
            gap = result["000001.SZ"][0]
            assert isinstance(gap, tuple)
            assert len(gap) == 2
            assert isinstance(gap[0], datetime)
            assert isinstance(gap[1], datetime)

    def test_get_data_gaps_failure(self, handler, sample_symbols, sample_date_range):
        """测试获取数据缺口失败"""
        start_date, end_date = sample_date_range

        with patch.object(handler.adapter, "get_data_gaps") as mock_gaps:
            mock_gaps.side_effect = Exception("缺口分析服务异常")

            result = handler.get_data_gaps(sample_symbols, start_date, end_date)

            # 应该返回空缺口
            assert len(result) == 3
            for symbol in sample_symbols:
                assert result[symbol] == []

    def test_get_coverage_status_success(self, handler, sample_symbols, sample_date_range):
        """测试获取覆盖状态成功"""
        start_date, end_date = sample_date_range

        mock_coverage = {
            "000001.SZ": {
                "has_data": True,
                "coverage_days": 28,
                "total_trading_days": 30,
                "coverage_rate": 0.933,
                "first_date": start_date,
                "last_date": end_date,
                "gaps_count": 1,
            },
            "000002.SZ": {
                "has_data": True,
                "coverage_days": 30,
                "total_trading_days": 30,
                "coverage_rate": 1.0,
                "first_date": start_date,
                "last_date": end_date,
                "gaps_count": 0,
            },
        }

        with patch.object(handler.adapter, "get_coverage_status") as mock_coverage_status:
            mock_coverage_status.return_value = mock_coverage

            result = handler.get_coverage_status(sample_symbols, start_date, end_date, "moneyflow")

            assert len(result) == 2
            assert result["000001.SZ"]["coverage_rate"] == 0.933
            assert result["000002.SZ"]["coverage_rate"] == 1.0

            # 检查fund_type字段是否添加
            assert result["000001.SZ"]["fund_type"] == "moneyflow"
            assert result["000002.SZ"]["fund_type"] == "moneyflow"

    def test_get_coverage_status_with_different_fund_type(
        self, handler, sample_symbols, sample_date_range
    ):
        """测试不同基金类型的覆盖状态"""
        start_date, end_date = sample_date_range

        mock_coverage = {
            "000001.SZ": {
                "has_data": True,
                "coverage_days": 25,
                "total_trading_days": 30,
                "coverage_rate": 0.833,
                "first_date": start_date,
                "last_date": end_date,
                "gaps_count": 2,
            }
        }

        with patch.object(handler.adapter, "get_coverage_status") as mock_coverage_status:
            mock_coverage_status.return_value = mock_coverage

            result = handler.get_coverage_status(sample_symbols, start_date, end_date, "margin")

            assert result["000001.SZ"]["fund_type"] == "margin"

    def test_get_coverage_status_failure(self, handler, sample_symbols, sample_date_range):
        """测试获取覆盖状态失败"""
        start_date, end_date = sample_date_range

        with patch.object(handler.adapter, "get_coverage_status") as mock_coverage_status:
            mock_coverage_status.side_effect = Exception("覆盖状态服务异常")

            result = handler.get_coverage_status(sample_symbols, start_date, end_date, "hsgt_flow")

            # 应该返回默认状态
            assert len(result) == 3
            for symbol in sample_symbols:
                assert result[symbol]["has_data"] is False
                assert result[symbol]["coverage_rate"] == 0.0
                assert result[symbol]["fund_type"] == "hsgt_flow"

    def test_get_data_summary_success(self, handler):
        """测试获取数据概要成功"""
        mock_summary = {
            "total_files": 2000,
            "total_symbols": 100,
            "data_size": 209715200,  # bytes
            "data_size_mb": 200.0,
            "latest_date": datetime(2024, 1, 15),
            "earliest_date": datetime(2023, 1, 1),
            "status": "healthy",
            "fund_types": {
                "moneyflow": {"files": 500, "symbols": 100, "size": 52428800, "size_mb": 50.0},
                "margin": {"files": 500, "symbols": 100, "size": 52428800, "size_mb": 50.0},
                "block_trade": {"files": 500, "symbols": 100, "size": 52428800, "size_mb": 50.0},
                "hsgt_flow": {"files": 500, "symbols": 100, "size": 52428800, "size_mb": 50.0},
            },
        }

        with patch.object(handler.adapter, "get_data_summary") as mock_summary_method:
            mock_summary_method.return_value = mock_summary

            result = handler.get_data_summary()

            assert result["total_files"] == 2000
            assert result["data_size_mb"] == 200.0
            assert result["status"] == "healthy"
            assert "fund_types" in result
            assert len(result["fund_types"]) == 4

    def test_get_data_summary_without_fund_types(self, handler):
        """测试获取数据概要时没有fund_types字段"""
        mock_summary = {
            "total_files": 1000,
            "total_symbols": 50,
            "data_size_mb": 100.0,
            "status": "healthy",
        }

        with patch.object(handler.adapter, "get_data_summary") as mock_summary_method:
            mock_summary_method.return_value = mock_summary

            result = handler.get_data_summary()

            # 应该自动添加fund_types字段
            assert "fund_types" in result
            assert len(result["fund_types"]) == 4
            for fund_type in handler.fund_data_types.keys():
                assert fund_type in result["fund_types"]
                assert result["fund_types"][fund_type]["files"] == 0

    def test_get_data_summary_failure(self, handler):
        """测试获取数据概要失败"""
        with patch.object(handler.adapter, "get_data_summary") as mock_summary_method:
            mock_summary_method.side_effect = Exception("概要服务异常")

            result = handler.get_data_summary()

            assert result["total_files"] == 0
            assert result["data_size_mb"] == 0
            assert result["status"] == "error"
            assert "概要服务异常" in result["error"]
            assert "fund_types" in result
            assert len(result["fund_types"]) == 4

    # 测试向后兼容的别名方法
    @pytest.mark.asyncio
    async def test_alias_methods(self, handler, sample_symbols, sample_date_range):
        """测试别名方法的向后兼容性"""
        start_date, end_date = sample_date_range

        # 模拟适配器方法
        with (
            patch.object(handler.adapter, "download_data", new_callable=AsyncMock) as mock_download,
            patch.object(handler.adapter, "validate_data") as mock_validate,
            patch.object(handler.adapter, "get_data_gaps") as mock_gaps,
            patch.object(handler.adapter, "get_coverage_status") as mock_coverage,
            patch.object(handler.adapter, "get_data_summary") as mock_summary,
        ):
            mock_download.return_value = {"status": "success"}
            mock_validate.return_value = {"is_valid": True}
            mock_gaps.return_value = []
            mock_coverage.return_value = {}
            mock_summary.return_value = {"total_files": 0}

            # 测试别名方法
            await handler.download_fund_data(sample_symbols, start_date, end_date)
            handler.validate_fund_data()
            handler.analyze_fund_gaps(sample_symbols, start_date, end_date)
            handler.get_fund_coverage_status(sample_symbols, start_date, end_date)
            handler.get_fund_data_summary()

            # 验证底层方法被调用
            mock_download.assert_called_once()
            mock_validate.assert_called_once()
            mock_gaps.assert_called_once()
            mock_coverage.assert_called_once()
            mock_summary.assert_called_once()

    def test_get_adapter(self, handler):
        """测试获取适配器"""
        adapter = handler.get_adapter()
        assert adapter is handler.adapter

    def test_get_coordinator(self, handler):
        """测试获取协调器"""
        coordinator = handler.get_coordinator()
        assert coordinator is handler.adapter.coordinator

    def test_fund_data_dir_compatibility(self, handler):
        """测试fund_data_dir属性的兼容性"""
        # 确保fund_data_dir属性存在且与适配器的data_dir一致
        assert hasattr(handler, "fund_data_dir")
        assert handler.fund_data_dir == handler.adapter.data_dir


class TestMigratedFundDataHandlerIntegration:
    """迁移后基金数据处理器集成测试"""

    def test_end_to_end_workflow(self):
        """测试端到端工作流程"""
        handler = create_migrated_fund_handler()

        # 模拟完整的工作流程
        with (
            patch.object(handler.adapter, "get_data_summary") as mock_summary,
            patch.object(handler.adapter, "validate_data") as mock_validate,
        ):
            mock_summary.return_value = {
                "total_files": 400,
                "total_symbols": 20,
                "data_size_mb": 80.0,
                "status": "healthy",
                "fund_types": {
                    "moneyflow": {"files": 100, "symbols": 20, "size_mb": 20.0},
                    "margin": {"files": 100, "symbols": 20, "size_mb": 20.0},
                    "block_trade": {"files": 100, "symbols": 20, "size_mb": 20.0},
                    "hsgt_flow": {"files": 100, "symbols": 20, "size_mb": 20.0},
                },
            }

            mock_validate.return_value = {
                "success_rate": 0.96,
                "is_valid": True,
                "has_errors": False,
            }

            # 1. 获取支持的基金类型
            fund_types = handler.get_supported_fund_types()
            assert len(fund_types) == 4

            # 2. 获取数据概要
            summary = handler.get_data_summary()
            assert summary["status"] == "healthy"
            assert "fund_types" in summary

            # 3. 验证数据
            validation = handler.validate_data()
            assert validation["is_valid"] is True

            # 验证方法调用
            mock_summary.assert_called_once()
            mock_validate.assert_called_once()

    def test_fund_type_specific_operations(self):
        """测试基金类型特定的操作"""
        handler = create_migrated_fund_handler()
        symbols = ["000001.SZ", "000002.SZ"]
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)

        # 测试不同基金类型的覆盖状态检查
        with patch.object(handler.adapter, "get_coverage_status") as mock_coverage:
            mock_coverage.return_value = {
                "000001.SZ": {"has_data": True, "coverage_rate": 0.9},
                "000002.SZ": {"has_data": True, "coverage_rate": 0.8},
            }

            # 测试不同基金类型
            for fund_type in handler.fund_data_types.keys():
                result = handler.get_coverage_status(symbols, start_date, end_date, fund_type)

                for symbol in symbols:
                    assert result[symbol]["fund_type"] == fund_type

    def test_error_handling_consistency(self):
        """测试错误处理的一致性"""
        handler = create_migrated_fund_handler()

        # 测试各种错误情况下的返回格式一致性
        with (
            patch.object(handler.adapter, "validate_data") as mock_validate,
            patch.object(handler.adapter, "get_data_summary") as mock_summary,
        ):
            # 模拟验证失败
            mock_validate.side_effect = Exception("验证错误")
            validation_result = handler.validate_data()

            # 检查错误格式
            assert "success_rate" in validation_result
            assert "is_valid" in validation_result
            assert "issues" in validation_result
            assert validation_result["is_valid"] is False

            # 模拟概要获取失败
            mock_summary.side_effect = Exception("概要错误")
            summary_result = handler.get_data_summary()

            # 检查错误格式
            assert "total_files" in summary_result
            assert "status" in summary_result
            assert "error" in summary_result
            assert "fund_types" in summary_result
            assert summary_result["status"] == "error"
            assert len(summary_result["fund_types"]) == 4


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
