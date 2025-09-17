#!/usr/bin/env python3
"""
数据服务适配器测试

测试DataServiceAdapter及其子类的功能，确保向后兼容性。
"""

from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_service_adapter import (
    DataServiceAdapter,
    FundDataServiceAdapter,
    LegacyDataHandlerFactory,
    StockDataServiceAdapter,
    get_fund_data_adapter,
    get_stock_data_adapter,
)
from core.data.data_service_coordinator import DataServiceResult, DataType
from core.data.data_validation_framework import ValidationLevel


class TestDataServiceAdapter:
    """数据服务适配器基类测试"""

    def setup_method(self):
        """测试前准备"""
        self.test_data_dir = Path("/tmp/test_data")
        self.test_symbols = ["000001", "000002"]
        self.start_date = datetime(2024, 1, 1)
        self.end_date = datetime(2024, 1, 31)

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_adapter_initialization(self, mock_coordinator):
        """测试适配器初始化"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        # 创建适配器
        adapter = DataServiceAdapter(
            data_type=DataType.STOCK,
            data_dir=self.test_data_dir,
            validation_level=ValidationLevel.NORMAL,
            integrity_level=IntegrityLevel.STANDARD,
        )

        # 验证初始化
        assert adapter.data_type == DataType.STOCK
        assert adapter.data_dir == self.test_data_dir
        mock_coordinator.register_data_type.assert_called_once()

    @patch("core.data.data_service_adapter.data_service_coordinator")
    @pytest.mark.asyncio
    async def test_download_data_success(self, mock_coordinator):
        """测试下载数据成功"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="download_data",
            result={"downloaded_files": 10, "total_records": 1000},
            error=None,
        )
        mock_coordinator.download_data = AsyncMock(return_value=mock_result)

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试下载
        result = await adapter.download_data(self.test_symbols, self.start_date, self.end_date)

        # 验证结果
        assert result == {"downloaded_files": 10, "total_records": 1000}
        mock_coordinator.download_data.assert_called_once_with(
            DataType.STOCK, self.test_symbols, self.start_date, self.end_date
        )

    @patch("core.data.data_service_adapter.data_service_coordinator")
    @pytest.mark.asyncio
    async def test_download_data_failure(self, mock_coordinator):
        """测试下载数据失败"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=False,
            data_type=DataType.STOCK,
            operation="download_data",
            result=None,
            error="下载失败",
        )
        mock_coordinator.download_data = AsyncMock(return_value=mock_result)

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试下载失败
        with pytest.raises(Exception, match="下载失败"):
            await adapter.download_data(self.test_symbols, self.start_date, self.end_date)

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_validate_data_success(self, mock_coordinator):
        """测试数据验证成功"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="validate_data",
            result={
                "total_files": 10,
                "passed_files": 9,
                "warning_files": 1,
                "error_files": 0,
                "success_rate": 0.9,
                "has_errors": False,
                "has_warnings": True,
                "is_valid": True,
                "quality_score": 0.95,
            },
            error=None,
        )
        mock_coordinator.validate_data = Mock(return_value=mock_result)

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试验证
        result = adapter.validate_data()

        # 验证结果
        assert result["total_files"] == 10
        assert result["success_rate"] == 0.9
        assert result["is_valid"] is True

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_validate_data_failure(self, mock_coordinator):
        """测试数据验证失败"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_coordinator.validate_data = Mock(side_effect=Exception("验证失败"))

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试验证失败
        result = adapter.validate_data()

        # 验证错误格式
        assert result["total_files"] == 0
        assert result["has_errors"] is True
        assert result["is_valid"] is False
        assert len(result["issues"]) == 1
        assert result["issues"][0]["message"] == "验证失败"

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_data_gaps_success(self, mock_coordinator):
        """测试获取数据缺口成功"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="get_data_gaps",
            result={
                "gaps": {
                    "000001": [(datetime(2024, 1, 5), datetime(2024, 1, 7))],
                    "000002": [(datetime(2024, 1, 10), datetime(2024, 1, 12))],
                }
            },
            error=None,
        )
        mock_coordinator.get_data_gaps = Mock(return_value=mock_result)

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试获取缺口
        result = adapter.get_data_gaps(self.test_symbols, self.start_date, self.end_date)

        # 验证结果格式转换
        assert len(result) == 2
        assert result[0]["symbol"] == "000001"
        assert len(result[0]["gaps"]) == 1
        assert result[0]["gaps"][0]["start_date"] == datetime(2024, 1, 5)
        assert result[0]["gaps"][0]["end_date"] == datetime(2024, 1, 7)

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_coverage_status_success(self, mock_coordinator):
        """测试获取覆盖状态成功"""
        # 模拟协调器
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="get_coverage_status",
            result={
                "coverage_status": {
                    "000001": {
                        "has_data": True,
                        "coverage_days": 20,
                        "total_trading_days": 22,
                        "coverage_rate": 0.909,
                        "first_date": datetime(2024, 1, 2),
                        "last_date": datetime(2024, 1, 30),
                        "gaps_count": 1,
                    }
                }
            },
            error=None,
        )
        mock_coordinator.get_coverage_status = Mock(return_value=mock_result)

        # 创建适配器
        adapter = DataServiceAdapter(data_type=DataType.STOCK, data_dir=self.test_data_dir)

        # 测试获取覆盖状态
        result = adapter.get_coverage_status(["000001"], self.start_date, self.end_date)

        # 验证结果
        assert "000001" in result
        assert result["000001"]["has_data"] is True
        assert result["000001"]["coverage_rate"] == 0.909


class TestStockDataServiceAdapter:
    """股票数据服务适配器测试"""

    def setup_method(self):
        """测试前准备"""
        self.test_symbols = ["000001", "000002"]
        self.start_date = datetime(2024, 1, 1)
        self.end_date = datetime(2024, 1, 31)

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_stock_adapter_initialization(self, mock_coordinator):
        """测试股票适配器初始化"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        adapter = StockDataServiceAdapter()

        assert adapter.data_type == DataType.STOCK
        # 更新为统一路径规范：/app/data/trad_data/unified/raw/stock/daily
        assert str(adapter.data_dir) == "/app/data/trad_data/unified/raw/stock/daily"

    @patch("core.data.data_service_adapter.data_service_coordinator")
    @pytest.mark.asyncio
    async def test_download_stock_data(self, mock_coordinator):
        """测试下载股票数据方法"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="download_data",
            result={"downloaded_files": 5},
            error=None,
        )
        mock_coordinator.download_data = AsyncMock(return_value=mock_result)

        adapter = StockDataServiceAdapter()
        result = await adapter.download_stock_data(
            self.test_symbols, self.start_date, self.end_date
        )

        assert result == {"downloaded_files": 5}

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_analyze_stock_gaps(self, mock_coordinator):
        """测试分析股票数据缺口方法"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.STOCK]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="get_data_gaps",
            result={"gaps": {"000001": [(datetime(2024, 1, 5), datetime(2024, 1, 7))]}},
            error=None,
        )
        mock_coordinator.get_data_gaps = Mock(return_value=mock_result)

        adapter = StockDataServiceAdapter()
        result = adapter.analyze_stock_gaps(self.test_symbols, self.start_date, self.end_date)

        assert len(result) >= 1
        assert result[0]["symbol"] == "000001"


class TestFundDataServiceAdapter:
    """资金数据服务适配器测试"""

    def setup_method(self):
        """测试前准备"""
        self.test_symbols = ["000001", "000002"]
        self.start_date = datetime(2024, 1, 1)
        self.end_date = datetime(2024, 1, 31)

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_fund_adapter_initialization(self, mock_coordinator):
        """测试资金适配器初始化"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        adapter = FundDataServiceAdapter()

        assert adapter.data_type == DataType.FUND_DATA
        # 更新为统一路径规范：/app/data/trad_data/unified/raw/fund
        assert str(adapter.data_dir) == "/app/data/trad_data/unified/raw/fund"

    @patch("core.data.data_service_adapter.data_service_coordinator")
    @pytest.mark.asyncio
    async def test_download_fund_data_with_types(self, mock_coordinator):
        """测试下载资金数据（带类型参数）"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.FUND_DATA]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.FUND_DATA,
            operation="download_data",
            result={"downloaded_files": 3},
            error=None,
        )
        mock_coordinator.download_data = AsyncMock(return_value=mock_result)

        adapter = FundDataServiceAdapter()
        result = await adapter.download_fund_data(
            self.test_symbols, self.start_date, self.end_date, fund_types=["moneyflow", "margin"]
        )

        assert result == {"downloaded_files": 3}
        # 验证fund_types参数传递
        mock_coordinator.download_data.assert_called_once()
        call_args = mock_coordinator.download_data.call_args
        assert "fund_types" in call_args.kwargs
        assert call_args.kwargs["fund_types"] == ["moneyflow", "margin"]

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_fund_coverage_status_with_type(self, mock_coordinator):
        """测试获取资金覆盖状态（带类型参数）"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.FUND_DATA]
        mock_result = DataServiceResult(
            success=True,
            data_type=DataType.FUND_DATA,
            operation="get_coverage_status",
            result={
                "coverage_status": {
                    "000001": {"has_data": True, "coverage_rate": 0.95, "fund_type": "moneyflow"}
                }
            },
            error=None,
        )
        mock_coordinator.get_coverage_status = Mock(return_value=mock_result)

        adapter = FundDataServiceAdapter()
        result = adapter.get_fund_coverage_status(
            ["000001"], self.start_date, self.end_date, fund_type="moneyflow"
        )

        assert "000001" in result
        assert result["000001"]["has_data"] is True
        # 验证fund_type参数传递
        mock_coordinator.get_coverage_status.assert_called_once()
        call_args = mock_coordinator.get_coverage_status.call_args
        assert "fund_type" in call_args.kwargs
        assert call_args.kwargs["fund_type"] == "moneyflow"

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_supported_fund_types(self, mock_coordinator):
        """测试获取支持的资金数据类型"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.FUND_DATA]
        mock_coordinator.get_handler_info.return_value = {
            "registered": True,
            "supported_fund_types": {"moneyflow": "moneyflow", "margin": "margin"},
        }

        adapter = FundDataServiceAdapter()
        result = adapter.get_supported_fund_types()

        assert "moneyflow" in result
        assert "margin" in result
        assert result["moneyflow"] == "moneyflow"

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_supported_fund_types_fallback(self, mock_coordinator):
        """测试获取支持的资金数据类型（回退到默认值）"""
        mock_coordinator.get_supported_data_types.return_value = [DataType.FUND_DATA]
        mock_coordinator.get_handler_info.return_value = {"registered": False}

        adapter = FundDataServiceAdapter()
        result = adapter.get_supported_fund_types()

        # 验证默认类型
        expected_types = ["moneyflow", "margin", "block_trade", "hsgt_flow"]
        for fund_type in expected_types:
            assert fund_type in result


class TestLegacyDataHandlerFactory:
    """遗留数据处理器工厂测试"""

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_create_stock_handler(self, mock_coordinator):
        """测试创建股票处理器"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        handler = LegacyDataHandlerFactory.create_stock_handler()

        assert isinstance(handler, StockDataServiceAdapter)
        assert handler.data_type == DataType.STOCK

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_create_fund_handler(self, mock_coordinator):
        """测试创建资金处理器"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        handler = LegacyDataHandlerFactory.create_fund_handler()

        assert isinstance(handler, FundDataServiceAdapter)
        assert handler.data_type == DataType.FUND_DATA

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_coordinator(self, mock_coordinator):
        """测试获取协调器"""
        coordinator = LegacyDataHandlerFactory.get_coordinator()

        assert coordinator is mock_coordinator


class TestGlobalAdapterInstances:
    """全局适配器实例测试"""

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_stock_data_adapter_singleton(self, mock_coordinator):
        """测试股票数据适配器单例模式"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        # 第一次获取
        adapter1 = get_stock_data_adapter()
        # 第二次获取
        adapter2 = get_stock_data_adapter()

        # 验证是同一个实例
        assert adapter1 is adapter2

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_get_fund_data_adapter_singleton(self, mock_coordinator):
        """测试资金数据适配器单例模式"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        # 第一次获取
        adapter1 = get_fund_data_adapter()
        # 第二次获取
        adapter2 = get_fund_data_adapter()

        # 验证是同一个实例
        assert adapter1 is adapter2

    @patch("core.data.data_service_adapter.data_service_coordinator")
    def test_adapter_recreation_with_different_path(self, mock_coordinator):
        """测试不同路径时重新创建适配器"""
        mock_coordinator.get_supported_data_types.return_value = []
        mock_coordinator.register_data_type = Mock()

        # 使用默认路径
        adapter1 = get_stock_data_adapter()

        # 使用不同路径
        custom_path = Path("/custom/path")
        adapter2 = get_stock_data_adapter(custom_path)

        # 验证是不同的实例
        assert adapter1 is not adapter2
        assert adapter2.data_dir == custom_path


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
