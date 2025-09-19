#!/usr/bin/env python3
"""StockBasicInfoService单元测试"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from core.services.i_stock_basic_info_service import CacheMetrics
from core.services.stock_basic_info_service import StockBasicInfoService


class TestStockBasicInfoService:
    """StockBasicInfoService测试类"""

    @pytest.fixture
    def service(self):
        """创建服务实例"""
        return StockBasicInfoService()

    @pytest.fixture
    def sample_stock_data(self):
        """示例股票数据"""
        return pd.DataFrame(
            {
                "symbol": ["000001", "000002", "000004"],
                "name": ["平安银行", "万科A", "*ST国华"],
                "exchange": ["SZSE", "SZSE", "SZSE"],
                "list_date": ["19910403", "19910129", "19910114"],
                "status": ["L", "L", "L"],
            }
        )

    def test_init(self, service):
        """测试初始化"""
        assert service is not None
        assert service._memory_cache == {}
        assert service._cache_timestamp == {}
        assert isinstance(service._metrics, CacheMetrics)

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader")
    def test_get_all_stocks_success(self, mock_tushare_loader, service, sample_stock_data):
        """测试成功获取股票数据"""
        # Mock TushareLoader
        mock_loader_instance = Mock()
        mock_loader_instance.load_stock_basic.return_value = sample_stock_data
        mock_tushare_loader.return_value = mock_loader_instance

        # 执行测试
        result = service.get_all_stocks()

        # 验证结果
        assert not result.empty
        assert len(result) == 3
        assert list(result.columns) == ["symbol", "name", "exchange", "list_date", "status"]

    def test_get_stocks_by_exchange(self, service):
        """测试按交易所获取股票"""
        with patch.object(service, "get_all_stocks") as mock_get_all:
            mock_get_all.return_value = pd.DataFrame()

            service.get_stocks_by_exchange("SZSE")

            mock_get_all.assert_called_once_with(exchange="SZSE", use_cache=True)

    def test_cache_hit(self, service, sample_stock_data):
        """测试缓存命中"""
        # 设置缓存
        cache_key = "all_stocks__L"
        service._memory_cache[cache_key] = sample_stock_data
        service._cache_timestamp[cache_key] = datetime.now()

        # 获取缓存数据
        cached_data = service._get_from_cache(cache_key)

        # 验证缓存命中
        assert cached_data is not None
        assert len(cached_data) == 3
        assert service._metrics.cache_hits == 1

    def test_cache_expired(self, service, sample_stock_data):
        """测试缓存过期"""
        # 设置过期缓存
        cache_key = "all_stocks__L"
        service._memory_cache[cache_key] = sample_stock_data
        service._cache_timestamp[cache_key] = datetime.now() - timedelta(hours=3)

        # 获取缓存数据
        cached_data = service._get_from_cache(cache_key)

        # 验证缓存过期
        assert cached_data is None
        assert cache_key not in service._memory_cache

    def test_clear_cache(self, service):
        """测试清空缓存"""
        # 设置缓存数据
        service._memory_cache["test_key"] = pd.DataFrame()
        service._cache_timestamp["test_key"] = datetime.now()

        # 清空缓存
        result = service.clear_cache()

        # 验证缓存已清空
        assert result is True
        assert len(service._memory_cache) == 0
        assert len(service._cache_timestamp) == 0

    def test_refresh_cache(self, service):
        """测试刷新缓存"""
        with (
            patch.object(service, "clear_cache") as mock_clear,
            patch.object(service, "get_all_stocks") as mock_get_all,
        ):
            mock_clear.return_value = True
            mock_get_all.return_value = pd.DataFrame()

            result = service.refresh_cache()

            assert result is True
            mock_clear.assert_called_once()
            mock_get_all.assert_called_once_with(use_cache=True, force_refresh=True)

    def test_get_cache_metrics(self, service):
        """测试获取缓存指标"""
        # 设置指标
        service._metrics.total_requests = 10
        service._metrics.cache_hits = 7

        metrics = service.get_cache_metrics()

        assert metrics.total_requests == 10
        assert metrics.cache_hits == 7
        assert metrics.cache_hit_rate == 0.7

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader")
    def test_data_source_error_handling(self, mock_tushare_loader, service):
        """测试数据源错误处理"""
        # Mock TushareLoader抛出异常
        mock_loader_instance = Mock()
        mock_loader_instance.load_stock_basic.side_effect = Exception("API Error")
        mock_tushare_loader.return_value = mock_loader_instance

        # Mock备用数据源也失败
        with patch.object(service, "_try_backup_source") as mock_backup:
            mock_backup.return_value = None

            result = service.get_all_stocks()

            # 验证返回空DataFrame
            assert result.empty

    def test_validate_data_consistency(self, service, sample_stock_data):
        """测试数据一致性验证"""
        with patch.object(service, "get_all_stocks") as mock_get_all:
            mock_get_all.return_value = sample_stock_data

            result = service.validate_data_consistency()

            assert result["status"] == "success"
            assert result["total_stocks"] == 3
