#!/usr/bin/env python3
"""
统一数据管理器资金数据功能测试

测试EnhancedDataManager中资金数据相关的方法：
- load_fund_data
- load_fund_pool_data
- get_fund_data
- get_fund_data_batch
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from config import UnifiedConfigManagerV2
from core.unified_data_manager import EnhancedDataManager


class TestEnhancedDataManagerFund:
    """统一数据管理器资金数据功能测试类"""

    @pytest.fixture
    def mock_config_manager(self):
        """模拟配置管理器"""
        config_manager = Mock(spec=UnifiedConfigManagerV2)
        config_manager.get_config.return_value = {
            "base_data_path": "/tmp/test_data",
            "cache_dir": "/tmp/test_cache",
            "data_sources": {"default": "tushare"},
        }
        return config_manager

    @pytest.fixture
    def data_manager(self):
        """创建数据管理器实例"""
        # 直接创建实例，使用默认配置
        manager = EnhancedDataManager()
        # 模拟logger
        manager.logger = Mock()
        return manager

    @pytest.fixture
    def sample_fund_data(self):
        """示例资金数据"""
        dates = pd.date_range("2023-01-01", periods=10, freq="D")
        return {
            "margin_trading": pd.DataFrame(
                {
                    "trade_date": dates,
                    "rzye": [1000000 + i * 10000 for i in range(10)],  # 融资余额
                    "rqye": [500000 + i * 5000 for i in range(10)],  # 融券余额
                    "rzrq_ye": [1500000 + i * 15000 for i in range(10)],  # 融资融券余额
                }
            ),
            "block_trade": pd.DataFrame(
                {
                    "trade_date": dates,
                    "vol": [100000 + i * 1000 for i in range(10)],  # 成交量
                    "amount": [10000000 + i * 100000 for i in range(10)],  # 成交金额
                }
            ),
            "moneyflow": pd.DataFrame(
                {
                    "trade_date": dates,
                    "net_mf_amount": [5000000 + i * 50000 for i in range(10)],  # 净流入金额
                    "net_mf_vol": [50000 + i * 500 for i in range(10)],  # 净流入量
                }
            ),
        }

    def test_load_fund_data_success(self, data_manager, sample_fund_data):
        """测试成功加载资金数据"""
        # 模拟get_fund_data方法返回数据
        data_manager.get_fund_data = Mock(return_value=sample_fund_data)

        # 调用load_fund_data
        result = data_manager.load_fund_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-10"
        )

        # 验证结果
        assert result is not None
        assert isinstance(result, dict)
        assert "margin_trading" in result
        assert "block_trade" in result
        assert "moneyflow" in result

        # 验证get_fund_data被正确调用
        data_manager.get_fund_data.assert_called_once_with(
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-01-10",
            use_cache=True,
            force_refresh=False,
        )

    def test_load_fund_data_with_data_types_filter(self, data_manager, sample_fund_data):
        """测试按数据类型过滤加载资金数据"""
        # 模拟get_fund_data方法返回数据
        data_manager.get_fund_data = Mock(return_value=sample_fund_data)

        # 调用load_fund_data，只请求特定数据类型
        result = data_manager.load_fund_data(
            symbol="000001.SZ", data_types=["margin_trading", "moneyflow"]
        )

        # 验证结果只包含请求的数据类型
        assert result is not None
        assert len(result) == 2
        assert "margin_trading" in result
        assert "moneyflow" in result
        assert "block_trade" not in result

    def test_load_fund_data_no_data(self, data_manager):
        """测试加载资金数据时无数据返回"""
        # 模拟get_fund_data方法返回None
        data_manager.get_fund_data = Mock(return_value=None)

        # 调用load_fund_data
        result = data_manager.load_fund_data(symbol="000001.SZ")

        # 验证结果
        assert result is None

    def test_load_fund_data_exception(self, data_manager):
        """测试加载资金数据时发生异常"""
        # 模拟get_fund_data方法抛出异常
        data_manager.get_fund_data = Mock(side_effect=Exception("测试异常"))

        # 调用load_fund_data
        result = data_manager.load_fund_data(symbol="000001.SZ")

        # 验证结果
        assert result is None
        # 验证错误日志被记录
        data_manager.logger.error.assert_called_once()

    def test_load_fund_pool_data_success(self, data_manager, sample_fund_data):
        """测试成功批量加载资金池数据"""
        # 模拟load_fund_data方法
        data_manager.load_fund_data = Mock(return_value=sample_fund_data)

        symbols = ["000001.SZ", "000002.SZ", "600000.SH"]

        # 调用load_fund_pool_data
        result = data_manager.load_fund_pool_data(
            symbols=symbols, start_date="2023-01-01", end_date="2023-01-10"
        )

        # 验证结果
        assert result is not None
        assert isinstance(result, dict)
        assert len(result) == 3

        for symbol in symbols:
            assert symbol in result
            assert result[symbol] == sample_fund_data

        # 验证load_fund_data被正确调用
        assert data_manager.load_fund_data.call_count == 3

    def test_load_fund_pool_data_with_exception(self, data_manager, sample_fund_data):
        """测试批量加载资金池数据时部分失败"""

        # 模拟load_fund_data方法，第二个调用抛出异常
        def side_effect(*args, **kwargs):
            symbol = kwargs.get("symbol")
            if symbol == "000002.SZ":
                raise Exception("测试异常")
            return sample_fund_data

        data_manager.load_fund_data = Mock(side_effect=side_effect)

        symbols = ["000001.SZ", "000002.SZ", "600000.SH"]

        # 调用load_fund_pool_data
        result = data_manager.load_fund_pool_data(symbols=symbols)

        # 验证结果
        assert result is not None
        assert len(result) == 3
        assert result["000001.SZ"] == sample_fund_data
        assert result["000002.SZ"] is None  # 异常情况返回None
        assert result["600000.SH"] == sample_fund_data

        # 验证错误日志被记录
        data_manager.logger.error.assert_called_once()

    def test_load_fund_pool_data_with_data_types(self, data_manager, sample_fund_data):
        """测试批量加载资金池数据时指定数据类型"""
        # 模拟load_fund_data方法，返回过滤后的数据
        filtered_data = {"margin_trading": sample_fund_data["margin_trading"]}
        data_manager.load_fund_data = Mock(return_value=filtered_data)

        symbols = ["000001.SZ", "000002.SZ"]

        # 调用load_fund_pool_data
        result = data_manager.load_fund_pool_data(symbols=symbols, data_types=["margin_trading"])

        # 验证结果
        assert result is not None
        for symbol in symbols:
            assert symbol in result
            assert len(result[symbol]) == 1
            assert "margin_trading" in result[symbol]

        # 验证load_fund_data被正确调用，包含data_types参数
        for call in data_manager.load_fund_data.call_args_list:
            assert "data_types" in call.kwargs
            assert call.kwargs["data_types"] == ["margin_trading"]

    @patch("core.unified_data_manager.datetime")
    def test_load_fund_data_default_dates(self, mock_datetime, data_manager, sample_fund_data):
        """测试加载资金数据时使用默认日期"""
        # 模拟当前时间
        mock_now = datetime(2023, 12, 31)
        mock_datetime.now.return_value = mock_now
        mock_datetime.strptime = datetime.strptime

        # 模拟get_fund_data方法
        data_manager.get_fund_data = Mock(return_value=sample_fund_data)

        # 调用load_fund_data，不指定日期
        result = data_manager.load_fund_data(symbol="000001.SZ")

        # 验证get_fund_data被调用时使用了默认日期
        call_args = data_manager.get_fund_data.call_args
        assert call_args.kwargs["symbol"] == "000001.SZ"
        # 由于日期处理在get_fund_data中，这里主要验证方法被正确调用
        assert result == sample_fund_data
