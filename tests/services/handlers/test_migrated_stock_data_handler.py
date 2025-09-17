#!/usr/bin/env python3
"""
迁移后股票数据处理器的单元测试

测试MigratedStockDataHandler的功能正确性和向后兼容性。
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_validation_framework import ValidationLevel
from services.handlers.migrated_stock_data_handler import (
    MigratedStockDataHandler,
    create_migrated_stock_handler,
)


class TestMigratedStockDataHandler:
    """迁移后股票数据处理器测试类"""

    @pytest.fixture
    def handler(self):
        """创建测试用的处理器实例"""
        return MigratedStockDataHandler(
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
        assert handler.stock_data_dir is not None
        assert hasattr(handler, "logger")

    def test_factory_function(self):
        """测试工厂函数"""
        handler = create_migrated_stock_handler(
            validation_level=ValidationLevel.STRICT, integrity_level=IntegrityLevel.STRICT
        )
        assert isinstance(handler, MigratedStockDataHandler)
        assert handler.adapter is not None

    @pytest.mark.asyncio
    async def test_download_data_success(self, handler, sample_symbols, sample_date_range):
        """测试数据下载成功"""
        start_date, end_date = sample_date_range

        # 模拟适配器的下载方法
        mock_result = {
            "status": "success",
            "downloaded_count": 3,
            "failed_count": 0,
            "total_files": 90,
            "data_size_mb": 15.2,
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
    async def test_download_data_with_kwargs(self, handler, sample_symbols, sample_date_range):
        """测试带额外参数的数据下载"""
        start_date, end_date = sample_date_range

        mock_result = {"status": "success"}

        with patch.object(
            handler.adapter, "download_data", new_callable=AsyncMock
        ) as mock_download:
            mock_download.return_value = mock_result

            await handler.download_data(
                sample_symbols, start_date, end_date, force_update=True, batch_size=10
            )

            mock_download.assert_called_once_with(
                sample_symbols, start_date, end_date, force_update=True, batch_size=10
            )

    @pytest.mark.asyncio
    async def test_download_data_failure(self, handler, sample_symbols, sample_date_range):
        """测试数据下载失败"""
        start_date, end_date = sample_date_range

        with patch.object(
            handler.adapter, "download_data", new_callable=AsyncMock
        ) as mock_download:
            mock_download.side_effect = Exception("网络连接失败")

            with pytest.raises(Exception, match="网络连接失败"):
                await handler.download_data(sample_symbols, start_date, end_date)

    def test_validate_data_success(self, handler):
        """测试数据验证成功"""
        mock_result = {
            "total_files": 100,
            "passed_files": 95,
            "warning_files": 3,
            "error_files": 2,
            "success_rate": 0.95,
            "has_errors": True,
            "has_warnings": True,
            "is_valid": True,
            "quality_score": 0.92,
            "issues": [],
            "summary": {"status": "mostly_valid"},
        }

        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.return_value = mock_result

            result = handler.validate_data()

            assert result["success_rate"] == 0.95
            assert result["is_valid"] is True
            mock_validate.assert_called_once_with("")

    def test_validate_data_with_path(self, handler):
        """测试指定路径的数据验证"""
        test_path = "/test/data/path"
        mock_result = {"success_rate": 1.0, "is_valid": True}

        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.return_value = mock_result

            result = handler.validate_data(test_path)

            assert result["is_valid"] is True
            mock_validate.assert_called_once_with(test_path)

    def test_validate_data_failure(self, handler):
        """测试数据验证失败"""
        with patch.object(handler.adapter, "validate_data") as mock_validate:
            mock_validate.side_effect = Exception("验证过程出错")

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
                    {"start_date": datetime(2024, 1, 1), "end_date": datetime(2024, 1, 5)},
                    {"start_date": datetime(2024, 1, 10), "end_date": datetime(2024, 1, 12)},
                ],
            },
            {"symbol": "000002.SZ", "gaps": []},
            {
                "symbol": "600000.SH",
                "gaps": [{"start_date": datetime(2024, 1, 3), "end_date": datetime(2024, 1, 3)}],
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
            mock_gaps.side_effect = Exception("缺口分析失败")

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
                "coverage_days": 25,
                "total_trading_days": 30,
                "coverage_rate": 0.833,
                "first_date": start_date,
                "last_date": end_date,
                "gaps_count": 2,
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

            result = handler.get_coverage_status(sample_symbols, start_date, end_date)

            assert len(result) == 2
            assert result["000001.SZ"]["coverage_rate"] == 0.833
            assert result["000002.SZ"]["coverage_rate"] == 1.0

    def test_get_coverage_status_failure(self, handler, sample_symbols, sample_date_range):
        """测试获取覆盖状态失败"""
        start_date, end_date = sample_date_range

        with patch.object(handler.adapter, "get_coverage_status") as mock_coverage_status:
            mock_coverage_status.side_effect = Exception("覆盖状态检查失败")

            result = handler.get_coverage_status(sample_symbols, start_date, end_date)

            # 应该返回默认状态
            assert len(result) == 3
            for symbol in sample_symbols:
                assert result[symbol]["has_data"] is False
                assert result[symbol]["coverage_rate"] == 0.0

    def test_get_data_summary_success(self, handler):
        """测试获取数据概要成功"""
        mock_summary = {
            "total_files": 1500,
            "total_symbols": 50,
            "data_size": 157286400,  # bytes
            "data_size_mb": 150.0,
            "latest_date": datetime(2024, 1, 15),
            "earliest_date": datetime(2023, 1, 1),
            "status": "healthy",
        }

        with patch.object(handler.adapter, "get_data_summary") as mock_summary_method:
            mock_summary_method.return_value = mock_summary

            result = handler.get_data_summary()

            assert result["total_files"] == 1500
            assert result["data_size_mb"] == 150.0
            assert result["status"] == "healthy"

    def test_get_data_summary_failure(self, handler):
        """测试获取数据概要失败"""
        with patch.object(handler.adapter, "get_data_summary") as mock_summary_method:
            mock_summary_method.side_effect = Exception("概要获取失败")

            result = handler.get_data_summary()

            assert result["total_files"] == 0
            assert result["data_size_mb"] == 0
            assert result["status"] == "error"
            assert "概要获取失败" in result["error"]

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
            await handler.download_stock_data(sample_symbols, start_date, end_date)
            handler.validate_stock_data()
            handler.analyze_stock_gaps(sample_symbols, start_date, end_date)
            handler.get_stock_coverage_status(sample_symbols, start_date, end_date)
            handler.get_stock_data_summary()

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

    def test_stock_data_dir_compatibility(self, handler):
        """测试stock_data_dir属性的兼容性"""
        # 确保stock_data_dir属性存在且与适配器的data_dir一致
        assert hasattr(handler, "stock_data_dir")
        assert handler.stock_data_dir == handler.adapter.data_dir


class TestMigratedStockDataHandlerIntegration:
    """迁移后股票数据处理器集成测试"""

    def test_end_to_end_workflow(self):
        """测试端到端工作流程"""
        handler = create_migrated_stock_handler()

        # 模拟完整的工作流程
        with (
            patch.object(handler.adapter, "get_data_summary") as mock_summary,
            patch.object(handler.adapter, "validate_data") as mock_validate,
        ):
            mock_summary.return_value = {
                "total_files": 100,
                "total_symbols": 10,
                "data_size_mb": 50.0,
                "status": "healthy",
            }

            mock_validate.return_value = {
                "success_rate": 0.98,
                "is_valid": True,
                "has_errors": False,
            }

            # 1. 获取数据概要
            summary = handler.get_data_summary()
            assert summary["status"] == "healthy"

            # 2. 验证数据
            validation = handler.validate_data()
            assert validation["is_valid"] is True

            # 验证方法调用
            mock_summary.assert_called_once()
            mock_validate.assert_called_once()

    def test_error_handling_consistency(self):
        """测试错误处理的一致性"""
        handler = create_migrated_stock_handler()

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
            assert summary_result["status"] == "error"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
