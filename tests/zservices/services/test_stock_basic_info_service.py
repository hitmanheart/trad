#!/usr/bin/env python3
"""
股票基础信息服务测试

测试StockBasicInfoService的核心功�?
1. 股票基础信息获取
2. 双层缓存机制(内存+文件)
3. 多数据源备用策略
4. 性能监控和指标统�?5. 数据一致性验�?"""

from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd

from zservices.services.i_stock_basic_info_service import (
    CacheMetrics,
    CacheStrategy,
    StockBasicInfo,
)
from zservices.services.stock_basic_info_service import StockBasicInfoService


class TestStockBasicInfoService:
    """股票基础信息服务测试�?""

    def setup_method(self):
        """测试前置设置"""
        self.service = StockBasicInfoService()

        # 创建测试数据
        self.test_stock_data = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000002.SZ", "600000.SH"],
                "symbol": ["000001.SZ", "000002.SZ", "600000.SH"],
                "name": ["平安银行", "万科A", "浦发银行"],
                "area": ["深圳", "深圳", "上海"],
                "industry": ["银行", "房地�?, "银行"],
                "market": ["主板", "主板", "主板"],
                "exchange": ["SZSE", "SZSE", "SSE"],
                "list_status": ["L", "L", "L"],
                "list_date": ["19910403", "19910129", "19991110"],
            }
        )

    def test_initialization(self):
        """测试服务初始�?""
        service = StockBasicInfoService()

        # 验证初始化状�?        assert hasattr(service, "_memory_cache")
        assert hasattr(service, "_cache_timestamp")
        assert hasattr(service, "_metrics")
        assert isinstance(service._metrics, CacheMetrics)
        assert service._metrics.total_requests == 0
        assert service._metrics.cache_hits == 0

    @patch.object(StockBasicInfoService, "_get_from_data_source")
    def test_get_all_stocks_no_cache(self, mock_get_data):
        """测试获取所有股�?无缓�?"""
        mock_get_data.return_value = self.test_stock_data

        result = self.service.get_all_stocks(use_cache=False)

        # 验证结果
        assert isinstance(result, pd.DataFrame)
        assert len(result) == 3
        assert "ts_code" in result.columns
        mock_get_data.assert_called_once()

        # 验证指标更新
        assert self.service._metrics.total_requests == 1
        assert self.service._metrics.api_calls == 1

    @patch.object(StockBasicInfoService, "_get_from_data_source")
    def test_get_all_stocks_with_cache_miss(self, mock_get_data):
        """测试获取所有股�?缓存未命�?"""
        mock_get_data.return_value = self.test_stock_data

        result = self.service.get_all_stocks(use_cache=True)

        # 验证结果
        assert isinstance(result, pd.DataFrame)
        assert len(result) == 3
        mock_get_data.assert_called_once()

        # 验证缓存被保�?        cache_key = "all_stocks__L"
        assert cache_key in self.service._memory_cache

    def test_get_all_stocks_with_cache_hit(self):
        """测试获取所有股�?缓存命中)"""
        # 预设缓存数据
        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        with patch.object(self.service, "_get_from_data_source") as mock_get_data:
            result = self.service.get_all_stocks(use_cache=True)

            # 验证缓存命中
            assert isinstance(result, pd.DataFrame)
            assert len(result) == 3
            mock_get_data.assert_not_called()

            # 验证指标更新
            assert self.service._metrics.cache_hits == 1

    def test_get_all_stocks_force_refresh(self):
        """测试强制刷新获取所有股�?""
        # 预设缓存数据
        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        with patch.object(
            self.service, "_get_from_data_source", return_value=self.test_stock_data
        ) as mock_get_data:
            result = self.service.get_all_stocks(force_refresh=True)

            # 验证强制刷新
            assert isinstance(result, pd.DataFrame)
            mock_get_data.assert_called_once()

    def test_get_stock_info_success(self):
        """测试成功获取单个股票信息"""
        # 预设缓存数据
        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        result = self.service.get_stock_info("000001.SZ")

        # 验证结果
        assert result is not None
        assert isinstance(result, StockBasicInfo)
        assert result.symbol == "000001.SZ"
        assert result.name == "平安银行"

    def test_get_stock_info_not_found(self):
        """测试获取不存在的股票信息"""
        # 预设缓存数据
        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        result = self.service.get_stock_info("999999.SZ")

        # 验证返回None
        assert result is None

    def test_get_stocks_by_exchange(self):
        """测试按交易所获取股票"""
        # 预设缓存数据
        cache_key = "all_stocks_SZSE_L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        result = self.service.get_stocks_by_exchange("SZSE")

        # 验证结果
        assert isinstance(result, pd.DataFrame)
        assert len(result) == 2  # 深交所�?只股�?        assert all(result["exchange"] == "SZSE")

    def test_refresh_cache_memory_only(self):
        """测试刷新内存缓存"""
        # 预设一些缓存数�?        self.service._memory_cache["test_key"] = self.test_stock_data
        self.service._cache_timestamp["test_key"] = datetime.now()

        result = self.service.refresh_cache(CacheStrategy.MEMORY_ONLY)

        # 验证刷新成功
        assert result is True
        assert len(self.service._memory_cache) == 0

    def test_clear_cache_memory_only(self):
        """测试清理内存缓存"""
        # 预设缓存数据
        self.service._memory_cache["test_key"] = self.test_stock_data
        self.service._cache_timestamp["test_key"] = datetime.now()

        result = self.service.clear_cache(CacheStrategy.MEMORY_ONLY)

        # 验证清理成功
        assert result is True
        assert len(self.service._memory_cache) == 0
        assert len(self.service._cache_timestamp) == 0

    def test_get_cache_metrics(self):
        """测试获取缓存指标"""
        # 模拟一些操�?        self.service._metrics.total_requests = 10
        self.service._metrics.cache_hits = 7
        self.service._metrics.api_calls = 3

        metrics = self.service.get_cache_metrics()

        # 验证指标
        assert isinstance(metrics, CacheMetrics)
        assert metrics.total_requests == 10
        assert metrics.cache_hits == 7
        assert metrics.api_calls == 3
        assert metrics.cache_hit_rate == 0.7  # 7/10

    def test_validate_data_consistency(self):
        """测试数据一致性验�?""
        # 预设缓存数据
        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now()

        result = self.service.validate_data_consistency()

        # 验证结果
        assert isinstance(result, dict)
        assert "status" in result
        assert "message" in result

    def test_cache_expiry(self):
        """测试缓存过期机制"""
        # 设置过期的缓存数�?        cache_key = "all_stocks__L"
        self.service._memory_cache[cache_key] = self.test_stock_data
        self.service._cache_timestamp[cache_key] = datetime.now() - timedelta(hours=3)  # 3小时�?
        with patch.object(
            self.service, "_get_from_data_source", return_value=self.test_stock_data
        ) as mock_get_data:
            result = self.service.get_all_stocks(use_cache=True)

            # 验证缓存过期，重新获取数�?            assert isinstance(result, pd.DataFrame)
            mock_get_data.assert_called_once()

    def test_cache_key_generation(self):
        """测试缓存键生�?""
        with patch.object(self.service, "_get_from_data_source", return_value=self.test_stock_data):
            # 不同参数应生成不同缓存键
            self.service.get_all_stocks(exchange="SZSE", list_status="L")
            self.service.get_all_stocks(exchange="SSE", list_status="L")
            self.service.get_all_stocks(exchange="", list_status="D")

            # 验证生成了不同的缓存�?            expected_keys = ["all_stocks_SZSE_L", "all_stocks_SSE_L", "all_stocks__D"]
            for key in expected_keys:
                assert key in self.service._memory_cache

    def test_error_handling_in_data_source(self):
        """测试数据源错误处�?""
        with patch.object(
            self.service, "_get_from_data_source", side_effect=Exception("数据源错�?)
        ):
            result = self.service.get_all_stocks(use_cache=False)

            # 验证错误处理
            assert result is None or result.empty

    def test_performance_metrics_update(self):
        """测试性能指标更新"""
        initial_requests = self.service._metrics.total_requests

        with patch.object(self.service, "_get_from_data_source", return_value=self.test_stock_data):
            # 模拟多次请求
            for _ in range(3):
                self.service.get_all_stocks(use_cache=False)

            # 验证指标更新
            assert self.service._metrics.total_requests == initial_requests + 3
            assert self.service._metrics.api_calls == 3
            assert self.service._metrics.avg_response_time > 0

    def test_concurrent_access_safety(self):
        """测试并发访问安全�?""
        import threading

        results = []
        errors = []

        def access_service():
            try:
                with patch.object(
                    self.service, "_get_from_data_source", return_value=self.test_stock_data
                ):
                    result = self.service.get_all_stocks()
                    results.append(result)
            except Exception as e:
                errors.append(e)

        # 创建多个线程并发访问
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=access_service)
            threads.append(thread)
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证并发安全
        assert len(errors) == 0
        assert len(results) == 5
        for result in results:
            assert isinstance(result, pd.DataFrame)

    def test_cache_size_management(self):
        """测试缓存大小管理"""
        # 添加多个缓存条目
        for i in range(10):
            cache_key = f"test_key_{i}"
            self.service._memory_cache[cache_key] = self.test_stock_data
            self.service._cache_timestamp[cache_key] = datetime.now()

        # 验证缓存条目数量
        assert len(self.service._memory_cache) == 10

        # 清理缓存
        self.service.clear_cache()

        # 验证缓存被清�?        assert len(self.service._memory_cache) == 0

    def test_exchange_filtering(self):
        """测试交易所过滤功能"""
        with patch.object(self.service, "_get_from_data_source", return_value=self.test_stock_data):
            # 测试深交所过滤
            szse_result = self.service.get_all_stocks(exchange="SZSE")
            assert isinstance(szse_result, pd.DataFrame)

            # 测试上交所过滤
            sse_result = self.service.get_all_stocks(exchange="SSE")
            assert isinstance(sse_result, pd.DataFrame)

    def test_list_status_filtering(self):
        """测试上市状态过滤功�?""
        with patch.object(self.service, "_get_from_data_source", return_value=self.test_stock_data):
            # 测试上市状态过�?            listed_result = self.service.get_all_stocks(list_status="L")
            assert isinstance(listed_result, pd.DataFrame)

            # 测试退市状态过�?            delisted_result = self.service.get_all_stocks(list_status="D")
            assert isinstance(delisted_result, pd.DataFrame)
