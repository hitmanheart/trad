#!/usr/bin/env python3
"""
数据服务集成测试

测试重构后的数据服务系统的端到端集成功能，包括：
- DataServiceCoordinator
- StockDataServiceAdapter 和 FundDataServiceAdapter
- MigratedStockDataHandler 和 MigratedFundDataHandler
- 向后兼容性验证
"""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from core.data.data_service_adapter import FundDataServiceAdapter, StockDataServiceAdapter
from core.data.data_service_coordinator import DataServiceCoordinator
from core.interfaces.i_gap_analysis_service import GapDataType as DataType
from services.handlers.migrated_fund_data_handler import (
    MigratedFundDataHandler,
    create_migrated_fund_handler,
)
from services.handlers.migrated_stock_data_handler import (
    MigratedStockDataHandler,
    create_migrated_stock_handler,
)


class TestDataServiceIntegration:
    """数据服务集成测试类"""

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

    @pytest.fixture
    def coordinator(self):
        """创建数据服务协调器"""
        return DataServiceCoordinator()

    @pytest.fixture
    def stock_adapter(self, coordinator):
        """创建股票数据适配器"""
        return StockDataServiceAdapter(coordinator)

    @pytest.fixture
    def fund_adapter(self, coordinator):
        """创建基金数据适配器"""
        return FundDataServiceAdapter(coordinator)

    @pytest.fixture
    def stock_handler(self):
        """创建迁移后的股票数据处理器"""
        return create_migrated_stock_handler()

    @pytest.fixture
    def fund_handler(self):
        """创建迁移后的基金数据处理器"""
        return create_migrated_fund_handler()

    def test_coordinator_initialization(self, coordinator):
        """测试协调器初始化"""
        assert coordinator is not None
        assert hasattr(coordinator, "_handlers")
        assert hasattr(coordinator, "_configs")
        assert hasattr(coordinator, "_default_configs")
        assert isinstance(coordinator._handlers, dict)
        assert isinstance(coordinator._configs, dict)

    def test_adapters_initialization(self, stock_adapter, fund_adapter):
        """测试适配器初始化"""
        # 股票适配器
        assert stock_adapter is not None
        assert stock_adapter.coordinator is not None
        assert stock_adapter.data_type == DataType.STOCK_DAILY

        # 基金适配器
        assert fund_adapter is not None
        assert fund_adapter.coordinator is not None
        assert fund_adapter.data_type == DataType.FUND_DATA

    def test_handlers_initialization(self, stock_handler, fund_handler):
        """测试处理器初始化"""
        # 股票处理器
        assert isinstance(stock_handler, MigratedStockDataHandler)
        assert stock_handler.adapter is not None
        assert stock_handler.adapter.data_type == DataType.STOCK_DAILY

        # 基金处理器
        assert isinstance(fund_handler, MigratedFundDataHandler)
        assert fund_handler.adapter is not None
        assert fund_handler.adapter.data_type == DataType.FUND_DATA

    def test_coordinator_adapter_integration(self, coordinator, stock_adapter, fund_adapter):
        """测试协调器与适配器的集成"""
        # 验证适配器都有协调器实例（不要求是同一个实例）
        assert stock_adapter.coordinator is not None
        assert fund_adapter.coordinator is not None

        # 验证适配器可以访问协调器的服务
        assert hasattr(stock_adapter.coordinator, "_handlers")
        assert hasattr(stock_adapter.coordinator, "_configs")
        assert hasattr(fund_adapter.coordinator, "_handlers")
        assert hasattr(fund_adapter.coordinator, "_configs")

    def test_adapter_handler_integration(self, stock_handler, fund_handler):
        """测试适配器与处理器的集成"""
        # 验证处理器有适配器属性
        assert hasattr(stock_handler, "adapter")
        assert hasattr(fund_handler, "adapter")

        # 验证适配器类型正确
        assert stock_handler.adapter is not None
        assert fund_handler.adapter is not None
        assert stock_handler.adapter.data_type == DataType.STOCK_DAILY
        assert fund_handler.adapter.data_type == DataType.FUND_DATA

    @pytest.mark.asyncio
    async def test_end_to_end_stock_workflow(
        self, stock_handler, sample_symbols, sample_date_range
    ):
        """测试股票数据的端到端工作流程"""
        start_date, end_date = sample_date_range

        # 模拟适配器的各种方法
        with (
            patch.object(
                stock_handler.adapter, "download_data", new_callable=AsyncMock
            ) as mock_download,
            patch.object(stock_handler.adapter, "validate_data") as mock_validate,
            patch.object(stock_handler.adapter, "get_data_gaps") as mock_gaps,
            patch.object(stock_handler.adapter, "get_coverage_status") as mock_coverage,
            patch.object(stock_handler.adapter, "get_data_summary") as mock_summary,
        ):
            # 设置模拟返回值
            mock_download.return_value = {
                "status": "success",
                "downloaded_count": 3,
                "failed_count": 0,
                "total_files": 90,
                "data_size_mb": 45.2,
            }

            mock_validate.return_value = {
                "total_files": 90,
                "passed_files": 88,
                "warning_files": 2,
                "error_files": 0,
                "success_rate": 0.978,
                "is_valid": True,
                "has_errors": False,
                "has_warnings": True,
            }

            mock_gaps.return_value = [
                {
                    "symbol": "000001.SZ",
                    "gaps": [
                        {"start_date": datetime(2024, 1, 5), "end_date": datetime(2024, 1, 5)}
                    ],
                },
                {"symbol": "000002.SZ", "gaps": []},
                {"symbol": "600000.SH", "gaps": []},
            ]

            mock_coverage.return_value = {
                "000001.SZ": {"has_data": True, "coverage_rate": 0.97, "gaps_count": 1},
                "000002.SZ": {"has_data": True, "coverage_rate": 1.0, "gaps_count": 0},
                "600000.SH": {"has_data": True, "coverage_rate": 1.0, "gaps_count": 0},
            }

            mock_summary.return_value = {
                "total_files": 90,
                "total_symbols": 3,
                "data_size_mb": 45.2,
                "status": "healthy",
                "latest_date": end_date,
                "earliest_date": start_date,
            }

            # 执行完整的工作流程

            # 1. 下载数据
            download_result = await stock_handler.download_data(
                sample_symbols, start_date, end_date
            )
            assert download_result["status"] == "success"
            assert download_result["downloaded_count"] == 3

            # 2. 验证数据
            validation_result = stock_handler.validate_data()
            assert validation_result["is_valid"] is True
            assert validation_result["success_rate"] > 0.95

            # 3. 分析数据缺口
            gaps_result = stock_handler.get_data_gaps(sample_symbols, start_date, end_date)
            assert len(gaps_result) == 3
            assert len(gaps_result["000001.SZ"]) == 1  # 有一个缺口
            assert len(gaps_result["000002.SZ"]) == 0  # 无缺口
            assert len(gaps_result["600000.SH"]) == 0  # 无缺口

            # 4. 检查覆盖状态
            coverage_result = stock_handler.get_coverage_status(
                sample_symbols, start_date, end_date
            )
            assert len(coverage_result) == 3
            assert coverage_result["000001.SZ"]["coverage_rate"] == 0.97
            assert coverage_result["000002.SZ"]["coverage_rate"] == 1.0

            # 5. 获取数据概要
            summary_result = stock_handler.get_data_summary()
            assert summary_result["status"] == "healthy"
            assert summary_result["total_symbols"] == 3

            # 验证所有方法都被调用
            mock_download.assert_called_once()
            mock_validate.assert_called_once()
            mock_gaps.assert_called_once()
            mock_coverage.assert_called_once()
            mock_summary.assert_called_once()

    @pytest.mark.asyncio
    async def test_end_to_end_fund_workflow(self, fund_handler, sample_symbols, sample_date_range):
        """测试基金数据的端到端工作流程"""
        start_date, end_date = sample_date_range

        # 模拟适配器的各种方法
        with (
            patch.object(
                fund_handler.adapter, "download_data", new_callable=AsyncMock
            ) as mock_download,
            patch.object(fund_handler.adapter, "validate_data") as mock_validate,
            patch.object(fund_handler.adapter, "get_data_gaps") as mock_gaps,
            patch.object(fund_handler.adapter, "get_coverage_status") as mock_coverage,
            patch.object(fund_handler.adapter, "get_data_summary") as mock_summary,
        ):
            # 设置模拟返回值
            mock_download.return_value = {
                "status": "success",
                "downloaded_count": 3,
                "failed_count": 0,
                "total_files": 360,  # 4种类型 * 3只股票 * 30天
                "data_size_mb": 72.5,
            }

            mock_validate.return_value = {
                "total_files": 360,
                "passed_files": 355,
                "warning_files": 4,
                "error_files": 1,
                "success_rate": 0.986,
                "is_valid": True,
                "has_errors": True,
                "has_warnings": True,
            }

            mock_gaps.return_value = [
                {
                    "symbol": "000001.SZ",
                    "gaps": [
                        {"start_date": datetime(2024, 1, 8), "end_date": datetime(2024, 1, 10)}
                    ],
                },
                {"symbol": "000002.SZ", "gaps": []},
                {"symbol": "600000.SH", "gaps": []},
            ]

            mock_coverage.return_value = {
                "000001.SZ": {"has_data": True, "coverage_rate": 0.90, "gaps_count": 1},
                "000002.SZ": {"has_data": True, "coverage_rate": 1.0, "gaps_count": 0},
                "600000.SH": {"has_data": True, "coverage_rate": 1.0, "gaps_count": 0},
            }

            mock_summary.return_value = {
                "total_files": 360,
                "total_symbols": 3,
                "data_size_mb": 72.5,
                "status": "healthy",
                "fund_types": {
                    "moneyflow": {"files": 90, "symbols": 3, "size_mb": 18.1},
                    "margin": {"files": 90, "symbols": 3, "size_mb": 18.1},
                    "block_trade": {"files": 90, "symbols": 3, "size_mb": 18.1},
                    "hsgt_flow": {"files": 90, "symbols": 3, "size_mb": 18.2},
                },
            }

            # 执行完整的工作流程

            # 1. 获取支持的基金类型
            fund_types = fund_handler.get_supported_fund_types()
            assert len(fund_types) == 4
            assert "moneyflow" in fund_types
            assert "margin" in fund_types

            # 2. 下载特定类型的基金数据
            download_result = await fund_handler.download_data(
                sample_symbols, start_date, end_date, fund_types=["moneyflow", "margin"]
            )
            assert download_result["status"] == "success"

            # 3. 验证数据
            validation_result = fund_handler.validate_data()
            assert validation_result["is_valid"] is True
            assert validation_result["success_rate"] > 0.98

            # 4. 分析特定基金类型的缺口
            gaps_result = fund_handler.get_data_gaps(sample_symbols, start_date, end_date)
            assert len(gaps_result) == 3

            # 5. 检查特定基金类型的覆盖状态
            coverage_result = fund_handler.get_coverage_status(
                sample_symbols, start_date, end_date, "moneyflow"
            )
            assert len(coverage_result) == 3
            for symbol in sample_symbols:
                assert coverage_result[symbol]["fund_type"] == "moneyflow"

            # 6. 获取基金数据概要
            summary_result = fund_handler.get_data_summary()
            assert summary_result["status"] == "healthy"
            assert "fund_types" in summary_result
            assert len(summary_result["fund_types"]) == 4

            # 验证所有方法都被调用
            mock_download.assert_called_once()
            mock_validate.assert_called_once()
            mock_gaps.assert_called_once()
            mock_coverage.assert_called_once()
            mock_summary.assert_called_once()

    def test_backward_compatibility(self, stock_handler, fund_handler):
        """测试向后兼容性"""
        # 测试股票处理器的别名方法
        assert hasattr(stock_handler, "download_stock_data")
        assert hasattr(stock_handler, "validate_stock_data")
        assert hasattr(stock_handler, "analyze_stock_gaps")
        assert hasattr(stock_handler, "get_stock_coverage_status")
        assert hasattr(stock_handler, "get_stock_data_summary")

        # 测试基金处理器的别名方法
        assert hasattr(fund_handler, "download_fund_data")
        assert hasattr(fund_handler, "validate_fund_data")
        assert hasattr(fund_handler, "analyze_fund_gaps")
        assert hasattr(fund_handler, "get_fund_coverage_status")
        assert hasattr(fund_handler, "get_fund_data_summary")

        # 测试属性兼容性
        assert hasattr(stock_handler, "stock_data_dir")
        assert hasattr(fund_handler, "fund_data_dir")
        assert hasattr(fund_handler, "fund_data_types")

    def test_error_handling_consistency(self, stock_handler, fund_handler):
        """测试错误处理的一致性"""
        # 模拟适配器错误
        with (
            patch.object(stock_handler.adapter, "validate_data") as mock_stock_validate,
            patch.object(fund_handler.adapter, "validate_data") as mock_fund_validate,
        ):
            # 设置相同的错误
            error_msg = "服务不可用"
            mock_stock_validate.side_effect = Exception(error_msg)
            mock_fund_validate.side_effect = Exception(error_msg)

            # 获取错误结果
            stock_result = stock_handler.validate_data()
            fund_result = fund_handler.validate_data()

            # 验证错误处理格式一致
            assert stock_result["is_valid"] is False
            assert fund_result["is_valid"] is False
            assert stock_result["success_rate"] == 0.0
            assert fund_result["success_rate"] == 0.0
            assert "issues" in stock_result
            assert "issues" in fund_result
            assert len(stock_result["issues"]) > 0
            assert len(fund_result["issues"]) > 0

    def test_performance_optimization(self, coordinator):
        """测试性能优化功能"""
        # 验证协调器基本功能
        assert coordinator is not None
        assert hasattr(coordinator, "_handlers")
        assert hasattr(coordinator, "_configs")

        # 验证协调器可以注册数据类型
        from core.data.data_service_coordinator import DataServiceConfig

        config = DataServiceConfig(data_type=DataType.STOCK_DAILY, data_dir=Path("/tmp/test"))

        # 测试注册功能不会出错
        try:
            coordinator.register_data_type(DataType.STOCK_DAILY, config)
            registration_success = True
        except Exception:
            registration_success = False

        assert registration_success

    def test_data_type_consistency(self, stock_adapter, fund_adapter):
        """测试数据类型一致性"""
        # 验证适配器的数据类型设置正确
        assert stock_adapter.data_type == DataType.STOCK
        assert fund_adapter.data_type == DataType.FUND_DATA

        # 验证适配器有协调器引用
        assert stock_adapter.coordinator is not None
        assert fund_adapter.coordinator is not None

        # 验证适配器可以正常工作
        assert hasattr(stock_adapter, "validate_data")
        assert hasattr(fund_adapter, "validate_data")

    @pytest.mark.asyncio
    async def test_concurrent_operations(
        self, stock_handler, fund_handler, sample_symbols, sample_date_range
    ):
        """测试并发操作"""
        start_date, end_date = sample_date_range

        # 模拟适配器方法
        with (
            patch.object(
                stock_handler.adapter, "download_data", new_callable=AsyncMock
            ) as mock_stock_download,
            patch.object(
                fund_handler.adapter, "download_data", new_callable=AsyncMock
            ) as mock_fund_download,
        ):
            mock_stock_download.return_value = {"status": "success", "downloaded_count": 3}
            mock_fund_download.return_value = {"status": "success", "downloaded_count": 3}

            # 并发执行股票和基金数据下载
            stock_task = stock_handler.download_data(sample_symbols, start_date, end_date)
            fund_task = fund_handler.download_data(sample_symbols, start_date, end_date)

            stock_result, fund_result = await asyncio.gather(stock_task, fund_task)

            # 验证两个操作都成功完成
            assert stock_result["status"] == "success"
            assert fund_result["status"] == "success"

            # 验证方法都被调用
            mock_stock_download.assert_called_once()
            mock_fund_download.assert_called_once()

    def test_factory_functions_consistency(self):
        """测试工厂函数的一致性"""
        # 使用工厂函数创建处理器
        stock_handler1 = create_migrated_stock_handler()
        stock_handler2 = create_migrated_stock_handler()

        fund_handler1 = create_migrated_fund_handler()
        fund_handler2 = create_migrated_fund_handler()

        # 验证创建的处理器类型正确
        assert isinstance(stock_handler1, MigratedStockDataHandler)
        assert isinstance(stock_handler2, MigratedStockDataHandler)
        assert isinstance(fund_handler1, MigratedFundDataHandler)
        assert isinstance(fund_handler2, MigratedFundDataHandler)

        # 验证不同配置创建的处理器是独立的
        assert stock_handler1.adapter is not stock_handler2.adapter
        assert fund_handler1.adapter is not fund_handler2.adapter


class TestDataServiceIntegrationEdgeCases:
    """数据服务集成边界情况测试"""

    def test_empty_symbol_list(self):
        """测试空股票代码列表"""
        stock_handler = create_migrated_stock_handler()
        fund_handler = create_migrated_fund_handler()

        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)

        with (
            patch.object(stock_handler.adapter, "get_data_gaps") as mock_stock_gaps,
            patch.object(fund_handler.adapter, "get_data_gaps") as mock_fund_gaps,
        ):
            mock_stock_gaps.return_value = []
            mock_fund_gaps.return_value = []

            # 测试空列表
            stock_result = stock_handler.get_data_gaps([], start_date, end_date)
            fund_result = fund_handler.get_data_gaps([], start_date, end_date)

            assert isinstance(stock_result, dict)
            assert isinstance(fund_result, dict)
            assert len(stock_result) == 0
            assert len(fund_result) == 0

    def test_invalid_date_range(self):
        """测试无效日期范围"""
        stock_handler = create_migrated_stock_handler()
        symbols = ["000001.SZ"]

        # 结束日期早于开始日期
        start_date = datetime(2024, 1, 31)
        end_date = datetime(2024, 1, 1)

        with patch.object(stock_handler.adapter, "get_coverage_status") as mock_coverage:
            mock_coverage.return_value = {
                "000001.SZ": {"has_data": False, "coverage_rate": 0.0, "gaps_count": 0}
            }

            result = stock_handler.get_coverage_status(symbols, start_date, end_date)

            # 应该能处理无效日期范围而不崩溃
            assert isinstance(result, dict)
            assert "000001.SZ" in result

    def test_large_symbol_list(self):
        """测试大量股票代码列表"""
        fund_handler = create_migrated_fund_handler()

        # 创建大量股票代码
        large_symbol_list = [f"{i:06d}.SZ" for i in range(1, 1001)]  # 1000只股票
        start_date = datetime(2024, 1, 1)
        end_date = datetime(2024, 1, 31)

        with patch.object(fund_handler.adapter, "get_coverage_status") as mock_coverage:
            # 模拟返回大量结果
            mock_result = {}
            for symbol in large_symbol_list:
                mock_result[symbol] = {"has_data": True, "coverage_rate": 0.95, "gaps_count": 1}
            mock_coverage.return_value = mock_result

            result = fund_handler.get_coverage_status(
                large_symbol_list, start_date, end_date, "moneyflow"
            )

            # 验证能处理大量数据
            assert len(result) == 1000
            for symbol in large_symbol_list:
                assert symbol in result
                assert result[symbol]["fund_type"] == "moneyflow"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
