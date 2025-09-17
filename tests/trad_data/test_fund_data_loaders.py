#!/usr/bin/env python3
"""
资金数据加载器测试模块

测试Tushare和Akshare加载器的get_fund_data方法功能
"""

from unittest.mock import MagicMock, Mock, patch

import pandas as pd
import pytest

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.tushare.tushare_loader import TushareLoader


class TestTushareFundData:
    """Tushare资金数据加载器测试类"""

    @pytest.fixture
    def mock_tushare_loader(self):
        """创建模拟的Tushare加载器"""
        with patch("tushare.pro_api") as mock_pro_api:
            mock_pro = Mock()
            mock_pro_api.return_value = mock_pro

            # 创建模拟配置对象
            mock_cfg = MagicMock()
            mock_cfg.token = "test_token"
            # 添加get_config_value方法
            mock_cfg.get_config_value = MagicMock(side_effect=lambda key, default=None: default)

            loader = TushareLoader(mock_cfg)
            loader.pro = mock_pro
            return loader, mock_pro

    def test_get_fund_data_all_types(self, mock_tushare_loader):
        """测试获取所有类型的资金数据"""
        loader, mock_pro = mock_tushare_loader

        # 模拟各类数据返回
        mock_margin_df = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "rzye": [1000000, 2000000],
                "rqye": [500000, 600000],
                "rzmre": [100000, 200000],
                "rqmcl": [50000, 60000],
            }
        )

        mock_block_df = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "price": [10.5, 11.2],
                "vol": [1000000, 2000000],
                "amount": [10500000, 22400000],
            }
        )

        mock_flow_df = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "buy_sm_amount": [1000000, 1200000],
                "sell_sm_amount": [900000, 1100000],
                "buy_md_amount": [2000000, 2200000],
                "sell_md_amount": [1800000, 2100000],
                "buy_lg_amount": [5000000, 5500000],
                "sell_lg_amount": [4800000, 5200000],
                "buy_elg_amount": [10000000, 11000000],
                "sell_elg_amount": [9500000, 10500000],
            }
        )

        mock_hsgt_df = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "buy_amount": [5000000, 6000000],
                "sell_amount": [4500000, 5500000],
                "net_amount": [500000, 500000],
            }
        )

        # 配置mock返回值
        mock_pro.margin.return_value = mock_margin_df
        mock_pro.block_trade.return_value = mock_block_df
        mock_pro.moneyflow.return_value = mock_flow_df
        mock_pro.hsgt_top10.return_value = mock_hsgt_df

        # 执行测试
        result = loader.get_fund_data("20240101", "20240131")

        # 验证结果
        assert isinstance(result, dict)
        assert len(result) == 4
        assert "margin" in result
        assert "block_trade" in result
        assert "moneyflow" in result
        assert "hsgt_flow" in result

        # 验证融资融券数据
        margin_data = result["margin"]
        assert "date" in margin_data.columns
        assert "symbol" in margin_data.columns
        assert "margin_balance" in margin_data.columns
        assert "short_balance" in margin_data.columns

        # 验证大宗交易数据
        block_data = result["block_trade"]
        assert "date" in block_data.columns
        assert "symbol" in block_data.columns
        assert "block_price" in block_data.columns
        assert "block_volume" in block_data.columns

        # 验证资金流向数据
        flow_data = result["moneyflow"]
        assert "date" in flow_data.columns
        assert "symbol" in flow_data.columns
        assert "small_buy" in flow_data.columns
        assert "large_sell" in flow_data.columns

        # 验证沪深港通数据
        hsgt_data = result["hsgt_flow"]
        assert "date" in hsgt_data.columns
        assert "symbol" in hsgt_data.columns
        assert "hsgt_buy" in hsgt_data.columns
        assert "hsgt_net" in hsgt_data.columns

    def test_get_fund_data_specific_types(self, mock_tushare_loader):
        """测试获取特定类型的资金数据"""
        loader, mock_pro = mock_tushare_loader

        mock_margin_df = pd.DataFrame(
            {
                "trade_date": ["20240101"],
                "ts_code": ["000001.SZ"],
                "rzye": [1000000],
                "rqye": [500000],
                "rzmre": [100000],
                "rqmcl": [50000],
            }
        )

        mock_pro.margin.return_value = mock_margin_df

        # 只请求融资融券数据
        result = loader.get_fund_data("20240101", "20240131", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert "block_trade" not in result

        # 验证只调用了margin接口
        mock_pro.margin.assert_called_once()
        mock_pro.block_trade.assert_not_called()

    def test_get_fund_data_empty_response(self, mock_tushare_loader):
        """测试空数据响应处理"""
        loader, mock_pro = mock_tushare_loader

        # 模拟空数据返回
        mock_pro.margin.return_value = pd.DataFrame()

        result = loader.get_fund_data("20240101", "20240131", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert result["margin"].empty

    def test_get_fund_data_api_error(self, mock_tushare_loader):
        """测试API错误处理"""
        loader, mock_pro = mock_tushare_loader

        # 模拟API错误
        mock_pro.margin.side_effect = Exception("API Error")

        result = loader.get_fund_data("20240101", "20240131", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert result["margin"].empty


class TestAkshareFundData:
    """Akshare资金数据加载器测试类"""

    def setup_method(self):
        """设置测试环境"""
        self.loader = AkshareLoader()

    @pytest.fixture
    def mock_akshare_loader(self):
        """创建模拟的Akshare加载器"""
        return AkshareLoader()

    @patch("akshare.stock_margin_sse")
    @patch("akshare.stock_margin_szse")
    @patch("akshare.stock_dzjy_mrmx")
    @patch("akshare.stock_individual_fund_flow")
    @patch("akshare.stock_hsgt_fund_flow_summary_em")
    def test_get_fund_data_all_types(
        self, mock_hsgt, mock_flow, mock_block, mock_margin_szse, mock_margin_sse
    ):
        """测试获取所有类型的资金数据"""
        loader = self.loader

        # 模拟各类数据返回
        mock_margin_sse_df = pd.DataFrame(
            {
                "信息发布日期": ["2024-01-01", "2024-01-02"],
                "标的证券代码": ["000001", "000002"],
                "融资余额": [1000000, 2000000],
                "融券余额": [500000, 600000],
                "融资买入额": [100000, 200000],
                "融券卖出量": [50000, 60000],
            }
        )

        mock_margin_szse_df = pd.DataFrame(
            {
                "信息发布日期": ["2024-01-01", "2024-01-02"],
                "标的证券代码": ["000003", "000004"],
                "融资余额": [1500000, 2500000],
                "融券余额": [750000, 850000],
                "融资买入额": [150000, 250000],
                "融券卖出量": [75000, 85000],
            }
        )

        mock_block_df = pd.DataFrame(
            {
                "交易日期": ["2024-01-01", "2024-01-02"],
                "证券代码": ["000001", "000002"],
                "成交价格": [10.5, 11.2],
                "成交数量": [1000000, 2000000],
                "成交金额": [10500000, 22400000],
            }
        )

        mock_flow_df = pd.DataFrame(
            {
                "日期": ["2024-01-01", "2024-01-02"],
                "代码": ["000001", "000002"],
                "小单净流入": [100000, 120000],
                "中单净流入": [200000, 220000],
                "大单净流入": [500000, 550000],
                "超大单净流入": [1000000, 1100000],
            }
        )

        mock_north_df = pd.DataFrame(
            {
                "日期": ["2024-01-01", "2024-01-02"],
                "沪股通净流入": [5000000, 6000000],
                "深股通净流入": [3000000, 4000000],
                "北向资金净流入": [8000000, 10000000],
            }
        )

        # 配置mock返回值
        mock_margin_sse.return_value = mock_margin_sse_df
        mock_margin_szse.return_value = mock_margin_szse_df
        mock_block.return_value = mock_block_df
        mock_flow.return_value = mock_flow_df
        mock_hsgt.return_value = mock_north_df

        # 执行测试
        result = loader.get_fund_data("2024-01-01", "2024-01-31")

        # 验证结果
        assert isinstance(result, dict)
        assert len(result) == 4
        assert "margin" in result
        assert "block_trade" in result
        assert "moneyflow" in result
        assert "north_flow" in result

        # 验证融资融券数据合并
        margin_data = result["margin"]
        assert len(margin_data) == 4  # 两个交易所的数据合并
        assert "date" in margin_data.columns
        assert "symbol" in margin_data.columns

        # 验证其他数据类型
        assert "date" in result["block_trade"].columns
        assert "date" in result["moneyflow"].columns
        assert "date" in result["north_flow"].columns

    @patch("akshare.stock_margin_sse")
    def test_get_fund_data_specific_types(self, mock_margin_sse):
        """测试获取特定类型的资金数据"""
        loader = self.loader

        mock_margin_df = pd.DataFrame(
            {
                "信息发布日期": ["2024-01-01"],
                "标的证券代码": ["000001"],
                "融资余额": [1000000],
                "融券余额": [500000],
                "融资买入额": [100000],
                "融券卖出量": [50000],
            }
        )

        mock_margin_sse.return_value = mock_margin_df

        # 只请求融资融券数据
        result = loader.get_fund_data("2024-01-01", "2024-01-31", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert "block_trade" not in result

    @patch("akshare.stock_margin_sse")
    @patch("akshare.stock_margin_szse")
    def test_get_fund_data_empty_response(self, mock_margin_szse, mock_margin_sse):
        """测试空数据响应处理"""
        loader = self.loader

        # 模拟空数据返回
        mock_margin_sse.return_value = pd.DataFrame()
        mock_margin_szse.return_value = pd.DataFrame()

        result = loader.get_fund_data("2024-01-01", "2024-01-31", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert result["margin"].empty

    @patch("akshare.stock_margin_sse")
    def test_get_fund_data_api_error(self, mock_margin_sse):
        """测试API错误处理"""
        loader = self.loader

        # 模拟API错误
        mock_margin_sse.side_effect = Exception("API Error")

        result = loader.get_fund_data("2024-01-01", "2024-01-31", data_types=["margin"])

        assert isinstance(result, dict)
        assert len(result) == 1
        assert "margin" in result
        assert result["margin"].empty


class TestFundDataIntegration:
    """资金数据集成测试类"""

    def test_data_format_consistency(self):
        """测试两个数据源返回格式的一致性"""
        # 这里可以添加更多的集成测试
        # 验证Tushare和Akshare返回的数据格式是否一致
        pass

    def test_date_format_handling(self):
        """测试日期格式处理"""
        # 验证不同日期格式的处理
        pass
