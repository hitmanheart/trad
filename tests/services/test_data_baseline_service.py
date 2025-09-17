#!/usr/bin/env python3
"""
DataBaselineService 单元测试

测试数据基准服务的核心功能：
1. 股票生命周期管理
2. 交易日历集成
3. 数据基准计算
4. 状态过滤逻辑
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from services.data_baseline_service import (
    DataBaseline,
    DataBaselineService,
    DataType,
    StockLifecycle,
    StockStatus,
)
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager


class TestStockLifecycle:
    """测试StockLifecycle类"""

    def test_is_active_on_date_normal_stock(self):
        """测试正常股票的活跃状态判断"""
        lifecycle = StockLifecycle(
            symbol="000001.SZ",
            name="平安银行",
            list_date="2010-01-01",
            delist_date=None,
            status=StockStatus.LISTED,
            exchange="SZSE",
        )

        # 上市前
        assert not lifecycle.is_active_on_date("2009-12-31")

        # 上市后
        assert lifecycle.is_active_on_date("2010-01-01")
        assert lifecycle.is_active_on_date("2023-01-01")

    def test_is_active_on_date_delisted_stock(self):
        """测试退市股票的活跃状态判断"""
        # 测试有退市日期但状态正常的股票
        lifecycle = StockLifecycle(
            symbol="000002.SZ",
            name="已退市股票",
            list_date="2010-01-01",
            delist_date="2020-12-31",
            status=StockStatus.LISTED,
            exchange="SZSE",
        )

        # 上市期间（退市日期之前）
        assert lifecycle.is_active_on_date("2015-06-01")

        # 退市后
        assert not lifecycle.is_active_on_date("2021-01-01")

        # 测试状态为退市的股票（即使有退市日期也不活跃）
        lifecycle.status = StockStatus.DELISTED
        assert not lifecycle.is_active_on_date("2015-06-01")

    def test_is_active_on_date_suspended_stock(self):
        """测试停牌股票的活跃状态判断"""
        lifecycle = StockLifecycle(
            symbol="000003.SZ",
            name="停牌股票",
            list_date="2010-01-01",
            delist_date=None,
            status=StockStatus.SUSPENDED,
            exchange="SZSE",
        )

        # 停牌股票仍然被认为是活跃的（可能恢复交易）
        assert lifecycle.is_active_on_date("2023-01-01")


class TestDataBaselineService:
    """测试DataBaselineService类"""

    @pytest.fixture
    def mock_stock_pool_manager(self):
        """模拟StockPoolManager"""
        manager = Mock(spec=StockPoolManager)

        # 模拟股票数据
        stock_data = pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "平安银行",
                    "list_date": "2010-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                },
                {
                    "symbol": "000002.SZ",
                    "name": "万科A",
                    "list_date": "2008-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                },
                {
                    "symbol": "000003.SZ",
                    "name": "退市股票",
                    "list_date": "2005-01-01",
                    "delist_date": "2020-12-31",
                    "status": "0",
                    "exchange": "SZSE",
                },
            ]
        )

        manager.get_all_stocks_full.return_value = stock_data
        return manager

    @pytest.fixture
    def mock_data_loader(self):
        """模拟DataLoader"""
        return Mock(spec=DataLoader)

    @pytest.fixture
    def service(self, mock_stock_pool_manager, mock_data_loader):
        """创建测试用的DataBaselineService实例"""
        service = DataBaselineService(
            stock_pool_manager=mock_stock_pool_manager, data_loader=mock_data_loader
        )

        # 模拟文件缓存为空，确保使用模拟的stock_pool_manager
        service._stock_pool_file_cache.get_cached_stock_pool = Mock(return_value=None)

        return service

    def test_init(self, service):
        """测试服务初始化"""
        assert service.stock_pool_manager is not None
        assert service.data_loader is not None
        assert isinstance(service._stock_lifecycle_cache, dict)
        assert isinstance(service._trading_days_cache, dict)

    def test_get_all_stocks_with_lifecycle(self, service):
        """测试获取股票生命周期信息"""
        stocks = service._get_all_stocks_with_lifecycle()

        assert len(stocks) == 3
        assert "000001.SZ" in stocks
        assert "000002.SZ" in stocks
        assert "000003.SZ" in stocks

        # 检查生命周期对象
        stock1 = stocks["000001.SZ"]
        assert stock1.symbol == "000001.SZ"
        assert stock1.name == "平安银行"
        assert stock1.list_date == "2010-01-01"
        assert stock1.delist_date is None
        assert stock1.status == StockStatus.LISTED
        assert stock1.exchange == "SZSE"

        # 检查退市股票
        stock3 = stocks["000003.SZ"]
        assert stock3.status == StockStatus.DELISTED
        assert stock3.delist_date == "2020-12-31"

    def test_get_trading_days(self, service):
        """测试获取交易日列表"""
        trading_days = service._get_trading_days("2023-01-01", "2023-01-31")

        assert len(trading_days) > 0
        assert all(isinstance(day, str) for day in trading_days)
        assert all(len(day) == 10 for day in trading_days)  # YYYY-MM-DD格式

        # 验证日期范围
        assert trading_days[0] >= "2023-01-01"
        assert trading_days[-1] <= "2023-01-31"

        # 测试缓存
        trading_days2 = service._get_trading_days("2023-01-01", "2023-01-31")
        assert trading_days == trading_days2

    def test_filter_stocks_by_status(self, service):
        """测试股票状态过滤"""
        # 直接构造模拟的股票生命周期数据，避免调用真实的股票池管理器
        from services.data_baseline_service import StockLifecycle, StockStatus

        all_stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="平安银行",
                list_date="2010-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZSE",
            ),
            "000002.SZ": StockLifecycle(
                symbol="000002.SZ",
                name="万科A",
                list_date="2008-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZSE",
            ),
            "000003.SZ": StockLifecycle(
                symbol="000003.SZ",
                name="退市股票",
                list_date="2005-01-01",
                delist_date="2020-12-31",
                status=StockStatus.DELISTED,
                exchange="SZSE",
            ),
        }

        # 不包含退市股票
        filtered1 = service._filter_stocks_by_status(
            all_stocks, include_delisted=False, include_suspended=True
        )
        assert len(filtered1) == 2  # 排除了退市股票
        assert "000003.SZ" not in filtered1

        # 包含退市股票
        filtered2 = service._filter_stocks_by_status(
            all_stocks, include_delisted=True, include_suspended=True
        )
        assert len(filtered2) == 3  # 包含所有股票
        assert "000003.SZ" in filtered2

    def test_get_active_trading_days(self, service):
        """测试获取股票活跃交易日"""
        lifecycle = StockLifecycle(
            symbol="000001.SZ",
            name="平安银行",
            list_date="2023-01-15",  # 月中上市
            delist_date=None,
            status=StockStatus.LISTED,
            exchange="SZSE",
        )

        trading_days = ["2023-01-01", "2023-01-15", "2023-01-16", "2023-01-31"]
        active_days = service._get_active_trading_days(lifecycle, trading_days)

        # 应该排除上市前的日期
        assert "2023-01-01" not in active_days
        assert "2023-01-15" in active_days
        assert "2023-01-16" in active_days
        assert "2023-01-31" in active_days

    def test_calculate_expected_count_for_stock(self, service):
        """测试计算单只股票预期记录数"""
        active_days = ["2023-01-01", "2023-01-02", "2023-01-03"]

        # 股票日线数据
        count1 = service._calculate_expected_count_for_stock(
            DataType.STOCK_DAILY, "000001.SZ", active_days
        )
        assert count1 == 3  # 每天一条记录

        # 资金数据
        count2 = service._calculate_expected_count_for_stock(
            DataType.FUND_DATA, "000001.SZ", active_days
        )
        assert count2 == 15  # 每天5种资金类型

        # 股票基本信息
        count3 = service._calculate_expected_count_for_stock(
            DataType.STOCK_BASIC, "000001.SZ", active_days
        )
        assert count3 == 1  # 每只股票一条记录

        # 空活跃日期
        count4 = service._calculate_expected_count_for_stock(DataType.STOCK_DAILY, "000001.SZ", [])
        assert count4 == 0

    def test_normalize_date(self, service):
        """测试日期标准化"""
        # 正常格式
        assert service._normalize_date("2023-01-01") == "2023-01-01"
        assert service._normalize_date("20230101") == "2023-01-01"
        assert service._normalize_date("2023/01/01") == "2023-01-01"

        # 空值处理
        assert service._normalize_date(None) is None
        assert service._normalize_date("") is None
        assert service._normalize_date("nan") is None
        assert service._normalize_date(pd.NaT) is None

        # 无效格式
        assert service._normalize_date("invalid") is None

    @patch("services.data_baseline_service.audit_logger")
    def test_calculate_baseline(self, mock_audit_logger, service):
        """测试数据基准计算"""
        # 执行基准计算
        baseline = service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-31",
            include_delisted=False,
            include_suspended=True,
            trace_id="test_trace_id",
        )

        # 验证结果
        assert isinstance(baseline, DataBaseline)
        assert baseline.data_type == DataType.STOCK_DAILY
        assert baseline.total_stocks == 3
        assert baseline.active_stocks <= baseline.total_stocks
        assert baseline.expected_records >= 0
        assert baseline.start_date == "2023-01-01"
        assert baseline.end_date == "2023-01-31"
        assert isinstance(baseline.calculation_time, datetime)
        assert isinstance(baseline.stock_details, dict)
        assert isinstance(baseline.trading_days, list)

        # 验证审计日志被调用
        mock_audit_logger.log.assert_called()

    def test_get_baseline_summary(self, service):
        """测试获取基准摘要"""
        # 创建测试基准
        baseline = DataBaseline(
            data_type=DataType.STOCK_DAILY,
            total_stocks=100,
            active_stocks=80,
            total_trading_days=20,
            expected_records=1600,
            start_date="2023-01-01",
            end_date="2023-01-31",
            calculation_time=datetime.now(),
            stock_details={},
            trading_days=[],
        )

        summary = service.get_baseline_summary(baseline)

        assert summary["data_type"] == "stock_daily"
        assert summary["total_stocks"] == 100
        assert summary["active_stocks"] == 80
        assert summary["expected_records"] == 1600
        assert summary["average_records_per_stock"] == 20.0
        assert summary["coverage_rate"] == 0.8

    def test_clear_cache(self, service):
        """测试清空缓存"""
        # 添加一些缓存数据
        service._stock_lifecycle_cache["test"] = Mock()
        service._trading_days_cache[("2023-01-01", "2023-01-31")] = ["2023-01-01"]

        # 清空缓存
        service.clear_cache()

        assert len(service._stock_lifecycle_cache) == 0
        assert len(service._trading_days_cache) == 0


class TestDataBaselineServiceIntegration:
    """集成测试"""

    def test_service_singleton(self):
        """测试服务单例模式"""
        from services.data_baseline_service import (
            get_data_baseline_service,
            set_data_baseline_service,
        )

        # 获取默认实例
        service1 = get_data_baseline_service()
        service2 = get_data_baseline_service()
        assert service1 is service2

        # 设置自定义实例
        custom_service = DataBaselineService()
        set_data_baseline_service(custom_service)
        service3 = get_data_baseline_service()
        assert service3 is custom_service

    @patch("services.data_baseline_service.StockPoolManager")
    @patch("services.data_baseline_service.DataLoader")
    def test_end_to_end_calculation(self, mock_data_loader_class, mock_stock_pool_manager_class):
        """端到端测试数据基准计算"""
        # 设置模拟数据
        mock_stock_pool_manager = Mock()
        mock_data_loader = Mock()
        mock_stock_pool_manager_class.return_value = mock_stock_pool_manager
        mock_data_loader_class.return_value = mock_data_loader

        # 模拟股票数据
        stock_data = pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "平安银行",
                    "list_date": "2020-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                }
            ]
        )
        mock_stock_pool_manager.get_all_stocks_full.return_value = stock_data

        # 创建服务并计算基准
        service = DataBaselineService()
        # 模拟文件缓存为空，确保使用模拟的股票池管理器
        service._stock_pool_file_cache.get_cached_stock_pool = Mock(return_value=None)
        # 模拟基准结果缓存为空，确保重新计算
        service._baseline_cache.get_cached_baseline = Mock(return_value=None)

        baseline = service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-10",
            trace_id="test_trace_id",
        )

        # 验证结果
        assert baseline.total_stocks == 1
        assert baseline.active_stocks == 1
        assert baseline.expected_records > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
