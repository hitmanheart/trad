#!/usr/bin/env python3
"""
数据服务协调器测试

测试DataServiceCoordinator的统一数据服务功能，包括：
- 数据类型处理器注册和管理
- 数据下载、验证、缺口分析、覆盖状态检查
- 多种数据类型的统一接口
- 错误处理和异常情况
"""

from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_service_coordinator import (
    DataServiceConfig,
    DataServiceCoordinator,
    DataServiceResult,
    DataType,
    FundDataTypeHandler,
    IDataTypeHandler,
    StockDataTypeHandler,
)
from core.data.data_validation_framework import ValidationLevel


class MockDataTypeHandler(IDataTypeHandler):
    """模拟数据类型处理器"""

    def __init__(self, config: DataServiceConfig):
        self.config = config
        self.download_called = False
        self.validate_called = False
        self.gaps_called = False
        self.coverage_called = False
        self.summary_called = False

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        self.download_called = True
        return {
            "status": "success",
            "symbols": symbols,
            "downloaded_count": len(symbols),
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
        }

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        self.validate_called = True
        return {
            "total_files": 10,
            "passed_files": 8,
            "warning_files": 1,
            "error_files": 1,
            "success_rate": 0.8,
            "has_errors": True,
            "has_warnings": True,
            "is_valid": False,
            "quality_score": 0.85,
            "issues": [
                {
                    "level": "warning",
                    "category": "data_quality",
                    "message": "Missing data points",
                    "file_path": "/test/file1.csv",
                    "details": None,
                }
            ],
            "summary": {"total_issues": 2},
        }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        self.gaps_called = True
        return {
            symbols[0]: [(datetime(2024, 1, 1), datetime(2024, 1, 5))],
            symbols[1]: [] if len(symbols) > 1 else [],
        }

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, dict[str, Any]]:
        self.coverage_called = True
        return {
            symbol: {
                "has_data": True,
                "coverage_days": 200,
                "total_trading_days": 250,
                "coverage_rate": 0.8,
                "first_date": "2024-01-01",
                "last_date": "2024-12-31",
                "gaps_count": 1,
            }
            for symbol in symbols
        }

    def get_data_summary(self) -> dict[str, Any]:
        self.summary_called = True
        return {
            "total_files": 100,
            "total_symbols": 50,
            "data_size": 1024 * 1024 * 100,  # 100MB
            "data_size_mb": 100.0,
            "latest_date": "2024-12-31",
            "earliest_date": "2024-01-01",
            "status": "available",
        }


class TestDataServiceCoordinator:
    """数据服务协调器测试类"""

    def setup_method(self):
        """测试前准备"""
        self.coordinator = DataServiceCoordinator()
        self.test_symbols = ["000001", "000002", "600000"]
        self.start_date = datetime(2024, 1, 1)
        self.end_date = datetime(2024, 12, 31)

    def test_coordinator_initialization(self):
        """测试协调器初始化"""
        coordinator = DataServiceCoordinator()

        # 检查初始状态
        assert len(coordinator.get_supported_data_types()) == 0
        assert coordinator._handlers == {}
        assert coordinator._configs == {}

        # 检查默认配置
        assert DataType.STOCK in coordinator._default_configs
        assert DataType.FUND_DATA in coordinator._default_configs

    def test_register_data_type_with_custom_handler(self):
        """测试注册自定义数据类型处理器"""
        config = DataServiceConfig(
            data_type=DataType.STOCK,
            data_dir=Path("/test/stock"),
            validation_level=ValidationLevel.STRICT,
        )

        # 注册自定义处理器
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 验证注册结果
        assert DataType.STOCK in self.coordinator.get_supported_data_types()
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert isinstance(handler, MockDataTypeHandler)
        assert handler.config == config

    def test_register_data_type_with_builtin_handler(self):
        """测试注册内置数据类型处理器"""
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))

        with patch("core.data.data_service_coordinator.StockDataTypeHandler") as mock_handler:
            mock_instance = Mock()
            mock_handler.return_value = mock_instance

            # 注册内置处理器
            self.coordinator.register_data_type(DataType.STOCK, config)

            # 验证调用
            mock_handler.assert_called_once_with(config)
            assert self.coordinator._handlers[DataType.STOCK] == mock_instance

    def test_register_unsupported_data_type(self):
        """测试注册不支持的数据类型"""
        config = DataServiceConfig(
            data_type=DataType.NEWS,  # 不支持的类型
            data_dir=Path("/test/news"),
        )

        with pytest.raises(ValueError, match="不支持的数据类型"):
            self.coordinator.register_data_type(DataType.NEWS, config)

    def test_auto_register_default_config(self):
        """测试自动注册默认配置"""
        with patch("core.data.data_service_coordinator.StockDataTypeHandler") as mock_handler:
            mock_instance = Mock()
            mock_handler.return_value = mock_instance

            # 获取未注册的处理器，应该自动注册
            handler = self.coordinator._get_handler(DataType.STOCK)

            # 验证自动注册
            assert DataType.STOCK in self.coordinator._handlers
            assert handler == mock_instance
            mock_handler.assert_called_once()

    def test_get_handler_unregistered_unsupported_type(self):
        """测试获取未注册且不支持的处理器"""
        with pytest.raises(ValueError, match="未注册的数据类型"):
            self.coordinator._get_handler(DataType.NEWS)

    @pytest.mark.asyncio
    async def test_download_data_success(self):
        """测试成功下载数据"""
        # 注册模拟处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 执行下载
        result = await self.coordinator.download_data(
            DataType.STOCK, self.test_symbols, self.start_date, self.end_date
        )

        # 验证结果
        assert isinstance(result, DataServiceResult)
        assert result.success is True
        assert result.data_type == DataType.STOCK
        assert result.operation == "download_data"
        assert result.error is None
        assert result.execution_time is not None

        # 验证返回数据
        assert result.result["status"] == "success"
        assert result.result["symbols"] == self.test_symbols
        assert result.result["downloaded_count"] == len(self.test_symbols)

        # 验证处理器被调用
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert handler.download_called is True

    @pytest.mark.asyncio
    async def test_download_data_failure(self):
        """测试下载数据失败"""
        # 注册会抛出异常的处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))

        mock_handler = MockDataTypeHandler(config)
        mock_handler.download_data = AsyncMock(side_effect=Exception("下载失败"))

        self.coordinator._handlers[DataType.STOCK] = mock_handler
        self.coordinator._configs[DataType.STOCK] = config

        # 执行下载
        result = await self.coordinator.download_data(
            DataType.STOCK, self.test_symbols, self.start_date, self.end_date
        )

        # 验证失败结果
        assert result.success is False
        assert result.error == "下载失败"
        assert result.result == {}

    def test_validate_data_success(self):
        """测试成功验证数据"""
        # 注册模拟处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 执行验证
        result = self.coordinator.validate_data(DataType.STOCK, "/test/path")

        # 验证结果
        assert isinstance(result, DataServiceResult)
        assert result.success is False  # MockHandler返回is_valid=False
        assert result.data_type == DataType.STOCK
        assert result.operation == "validate_data"
        assert len(result.warnings) == 1
        assert result.warnings[0] == "Missing data points"

        # 验证返回数据
        assert result.result["total_files"] == 10
        assert result.result["success_rate"] == 0.8
        assert result.result["quality_score"] == 0.85

        # 验证处理器被调用
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert handler.validate_called is True

    def test_validate_data_failure(self):
        """测试验证数据失败"""
        # 注册会抛出异常的处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))

        mock_handler = MockDataTypeHandler(config)
        mock_handler.validate_data = Mock(side_effect=Exception("验证失败"))

        self.coordinator._handlers[DataType.STOCK] = mock_handler
        self.coordinator._configs[DataType.STOCK] = config

        # 执行验证
        result = self.coordinator.validate_data(DataType.STOCK)

        # 验证失败结果
        assert result.success is False
        assert result.error == "验证失败"
        assert result.result == {}

    def test_get_data_gaps_success(self):
        """测试成功获取数据缺口"""
        # 注册模拟处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 执行缺口分析
        result = self.coordinator.get_data_gaps(
            DataType.STOCK, self.test_symbols, self.start_date, self.end_date
        )

        # 验证结果
        assert result.success is True
        assert result.data_type == DataType.STOCK
        assert result.operation == "get_data_gaps"

        # 验证返回数据
        gaps = result.result["gaps"]
        summary = result.result["summary"]

        assert len(gaps) == 2  # MockHandler返回前两个symbol的缺口
        assert len(gaps[self.test_symbols[0]]) == 1  # 第一个symbol有1个缺口
        assert len(gaps[self.test_symbols[1]]) == 0  # 第二个symbol无缺口

        assert summary["total_symbols"] == len(self.test_symbols)
        assert summary["symbols_with_gaps"] == 1
        assert summary["total_gaps"] == 1

        # 验证处理器被调用
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert handler.gaps_called is True

    def test_get_coverage_status_success(self):
        """测试成功获取覆盖状态"""
        # 注册模拟处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 执行覆盖状态检查
        result = self.coordinator.get_coverage_status(
            DataType.STOCK, self.test_symbols, self.start_date, self.end_date
        )

        # 验证结果
        assert result.success is True
        assert result.data_type == DataType.STOCK
        assert result.operation == "get_coverage_status"

        # 验证返回数据
        coverage_status = result.result["coverage_status"]
        summary = result.result["summary"]

        assert len(coverage_status) == len(self.test_symbols)
        for symbol in self.test_symbols:
            status = coverage_status[symbol]
            assert status["has_data"] is True
            assert status["coverage_rate"] == 0.8
            assert status["coverage_days"] == 200

        assert summary["total_symbols"] == len(self.test_symbols)
        assert summary["symbols_with_data"] == len(self.test_symbols)
        assert summary["data_availability_rate"] == 1.0
        assert abs(summary["avg_coverage_rate"] - 0.8) < 0.001  # 处理浮点数精度问题

        # 验证处理器被调用
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert handler.coverage_called is True

    def test_get_data_summary_success(self):
        """测试成功获取数据概要"""
        # 注册模拟处理器
        config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 执行数据概要获取
        result = self.coordinator.get_data_summary(DataType.STOCK)

        # 验证结果
        assert result.success is True
        assert result.data_type == DataType.STOCK
        assert result.operation == "get_data_summary"

        # 验证返回数据
        summary = result.result
        assert summary["total_files"] == 100
        assert summary["total_symbols"] == 50
        assert summary["data_size_mb"] == 100.0
        assert summary["status"] == "available"

        # 验证处理器被调用
        handler = self.coordinator._get_handler(DataType.STOCK)
        assert handler.summary_called is True

    def test_get_handler_info(self):
        """测试获取处理器信息"""
        # 测试未注册的处理器
        info = self.coordinator.get_handler_info(DataType.NEWS)
        assert info == {"registered": False}

        # 注册股票处理器
        config = DataServiceConfig(
            data_type=DataType.STOCK,
            data_dir=Path("/test/stock"),
            validation_level=ValidationLevel.STRICT,
            integrity_level=IntegrityLevel.STRICT,
            enable_cache=False,
            cache_ttl=7200,
        )
        self.coordinator.register_data_type(DataType.STOCK, config, MockDataTypeHandler)

        # 获取处理器信息
        info = self.coordinator.get_handler_info(DataType.STOCK)

        assert info["registered"] is True
        assert info["handler_class"] == "MockDataTypeHandler"
        assert info["data_dir"] == "/test/stock"
        assert info["validation_level"] == "strict"
        assert info["integrity_level"] == "strict"
        assert info["enable_cache"] is False
        assert info["cache_ttl"] == 7200

    def test_get_handler_info_fund_type(self):
        """测试获取资金类型处理器信息"""
        config = DataServiceConfig(data_type=DataType.FUND_DATA, data_dir=Path("/test/fund"))

        # 创建模拟的资金处理器
        mock_handler = Mock(spec=FundDataTypeHandler)
        mock_handler.get_supported_fund_types.return_value = {
            "moneyflow": "moneyflow",
            "margin": "margin",
        }

        self.coordinator._handlers[DataType.FUND_DATA] = mock_handler
        self.coordinator._configs[DataType.FUND_DATA] = config

        # 获取处理器信息
        info = self.coordinator.get_handler_info(DataType.FUND_DATA)

        assert "supported_fund_types" in info
        assert info["supported_fund_types"]["moneyflow"] == "moneyflow"
        assert info["supported_fund_types"]["margin"] == "margin"


class TestStockDataTypeHandler:
    """股票数据类型处理器测试类"""

    def setup_method(self):
        """测试前准备"""
        self.config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("/test/stock"))

        # 模拟依赖组件
        with (
            patch("core.data.data_service_coordinator.UnifiedDataDownloader"),
            patch("core.data.data_service_coordinator.get_gap_analysis_service"),
            patch("core.data.data_service_coordinator.DataValidationFramework"),
            patch("core.data.data_service_coordinator.DataIntegrityService"),
        ):
            self.handler = StockDataTypeHandler(self.config)

    def test_handler_initialization(self):
        """测试处理器初始化"""
        assert self.handler.config == self.config
        assert hasattr(self.handler, "downloader")
        assert hasattr(self.handler, "gap_analysis_service")
        assert hasattr(self.handler, "validation_framework")
        assert hasattr(self.handler, "integrity_service")

    def test_convert_validation_result(self):
        """测试验证结果转换"""
        # 创建模拟验证报告
        mock_report = Mock()
        mock_report.total_files = 10
        mock_report.passed_files = 8
        mock_report.warning_files = 1
        mock_report.error_files = 1
        mock_report.success_rate = 0.8
        mock_report.has_errors = True
        mock_report.has_warnings = True
        mock_report.is_valid = False
        mock_report.quality_score = 0.85
        mock_report.summary = {"test": "summary"}

        # 创建模拟问题
        mock_issue = Mock()
        mock_issue.level.value = "warning"
        mock_issue.category = "data_quality"
        mock_issue.message = "Test issue"
        mock_issue.file_path = "/test/file.csv"
        mock_issue.details = None
        mock_report.issues = [mock_issue]

        # 转换结果
        result = self.handler._convert_validation_result(mock_report)

        # 验证转换结果
        assert result["total_files"] == 10
        assert result["success_rate"] == 0.8
        assert result["quality_score"] == 0.85
        assert len(result["issues"]) == 1
        assert result["issues"][0]["level"] == "warning"
        assert result["issues"][0]["message"] == "Test issue"

    def test_create_error_result(self):
        """测试创建错误结果"""
        error_msg = "测试错误"
        result = self.handler._create_error_result(error_msg)

        assert result["total_files"] == 0
        assert result["success_rate"] == 0.0
        assert result["has_errors"] is True
        assert result["is_valid"] is False
        assert result["quality_score"] == 0.0
        assert len(result["issues"]) == 1
        assert result["issues"][0]["message"] == error_msg

    def test_create_empty_coverage_status(self):
        """测试创建空覆盖状态"""
        symbols = ["000001", "000002"]
        result = self.handler._create_empty_coverage_status(symbols, test_field="test_value")

        assert len(result) == 2
        for symbol in symbols:
            status = result[symbol]
            assert status["has_data"] is False
            assert status["coverage_rate"] == 0.0
            assert status["gaps_count"] == 0
            assert status["test_field"] == "test_value"  # 额外字段


class TestFundDataTypeHandler:
    """资金数据类型处理器测试类"""

    def setup_method(self):
        """测试前准备"""
        self.config = DataServiceConfig(data_type=DataType.FUND_DATA, data_dir=Path("/test/fund"))

        # 模拟依赖组件
        with (
            patch("core.data.data_service_coordinator.UnifiedDataDownloader"),
            patch("core.data.data_service_coordinator.get_gap_analysis_service"),
            patch("core.data.data_service_coordinator.DataValidationFramework"),
            patch("core.data.data_service_coordinator.DataIntegrityService"),
        ):
            self.handler = FundDataTypeHandler(self.config)

    def test_handler_initialization(self):
        """测试处理器初始化"""
        assert self.handler.config == self.config
        assert hasattr(self.handler, "fund_data_types")

        # 验证支持的资金数据类型
        expected_types = {
            "moneyflow": "moneyflow",
            "margin": "margin",
            "block_trade": "block_trade",
            "hsgt_flow": "hsgt_flow",
        }
        assert self.handler.fund_data_types == expected_types

    def test_get_supported_fund_types(self):
        """测试获取支持的资金数据类型"""
        fund_types = self.handler.get_supported_fund_types()

        assert isinstance(fund_types, dict)
        assert "moneyflow" in fund_types
        assert "margin" in fund_types
        assert "block_trade" in fund_types
        assert "hsgt_flow" in fund_types

        # 确保返回的是副本
        fund_types["test"] = "test"
        assert "test" not in self.handler.fund_data_types


class TestDataServiceConfig:
    """数据服务配置测试类"""

    def test_config_creation(self):
        """测试配置创建"""
        config = DataServiceConfig(
            data_type=DataType.STOCK,
            data_dir=Path("/test/data"),
            validation_level=ValidationLevel.STRICT,
            integrity_level=IntegrityLevel.STRICT,
            enable_cache=False,
            cache_ttl=7200,
        )

        assert config.data_type == DataType.STOCK
        assert config.data_dir == Path("/test/data")
        assert config.validation_level == ValidationLevel.STRICT
        assert config.integrity_level == IntegrityLevel.STRICT
        assert config.enable_cache is False
        assert config.cache_ttl == 7200

    def test_config_defaults(self):
        """测试配置默认值"""
        config = DataServiceConfig(data_type=DataType.FUND_DATA, data_dir=Path("/test/fund"))

        assert config.validation_level == ValidationLevel.NORMAL
        assert config.integrity_level == IntegrityLevel.STANDARD
        assert config.enable_cache is True
        assert config.cache_ttl == 3600


class TestDataServiceResult:
    """数据服务结果测试类"""

    def test_result_creation(self):
        """测试结果创建"""
        result = DataServiceResult(
            success=True,
            data_type=DataType.STOCK,
            operation="test_operation",
            result={"test": "data"},
            error="test error",
            warnings=["warning1", "warning2"],
            execution_time=1.5,
        )

        assert result.success is True
        assert result.data_type == DataType.STOCK
        assert result.operation == "test_operation"
        assert result.result == {"test": "data"}
        assert result.error == "test error"
        assert result.warnings == ["warning1", "warning2"]
        assert result.execution_time == 1.5

    def test_result_defaults(self):
        """测试结果默认值"""
        result = DataServiceResult(
            success=False, data_type=DataType.FUND_DATA, operation="test_operation", result={}
        )

        assert result.error is None
        assert result.warnings == []  # __post_init__ 设置的默认值
        assert result.execution_time is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
