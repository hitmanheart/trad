from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer


class TestFundBehaviorAnalyzer:
    """FundBehaviorAnalyzer测试类"""

    @pytest.fixture
    def analyzer(self):
        """创建测试用的分析器实例"""
        mock_data_manager = Mock()
        return FundBehaviorAnalyzer(data_manager=mock_data_manager)

    @pytest.fixture
    def sample_fund_data(self):
        """创建示例资金数据"""
        return pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "volume": [1000000, 1500000, 800000],
                "amount": [50000000, 75000000, 40000000],
                "net_flow": [1000000, -500000, 2000000],
            }
        )

    def test_get_fund_data_and_analyze_success(self, analyzer, sample_fund_data):
        """测试成功获取资金数据并分析"""
        # 模拟数据管理器返回数据
        analyzer.data_manager.get_fund_data.return_value = sample_fund_data

        # 模拟identify_capital_flow方法
        expected_analysis = {
            "total_flow": {"net_flow": 2500000, "flow_ratio": 0.05},
            "large_order_flow": [],
            "behavior_pattern": "accumulation",
        }
        analyzer.identify_capital_flow = Mock(return_value=expected_analysis)

        # 执行测试
        result = analyzer.get_fund_data_and_analyze("000001", "2024-01-03")

        # 验证结果
        assert result["symbol"] == "000001"
        assert result["data_status"] == "success"
        assert result["analysis_date"] == "2024-01-03"
        assert "data_range" in result
        assert result["data_range"]["start_date"] == "2021-01-03"  # 3年前
        assert result["data_range"]["end_date"] == "2024-01-03"
        assert result["data_range"]["records_count"] == 3

        # 验证数据管理器被正确调用
        analyzer.data_manager.get_fund_data.assert_called_once_with(
            symbol="000001", start_date="2021-01-03", end_date="2024-01-03"
        )

        # 验证分析方法被正确调用
        analyzer.identify_capital_flow.assert_called_once()

    def test_get_fund_data_and_analyze_no_data(self, analyzer):
        """测试无数据情况"""
        # 模拟数据管理器返回空数据
        analyzer.data_manager.get_fund_data.return_value = pd.DataFrame()

        # 执行测试
        result = analyzer.get_fund_data_and_analyze("000001", "2024-01-03")

        # 验证结果
        assert result["symbol"] == "000001"
        assert result["data_status"] == "no_data"
        assert result["analysis_date"] == "2024-01-03"
        assert result["message"] == "未获取到资金数据"

    def test_get_fund_data_and_analyze_default_date(self, analyzer, sample_fund_data):
        """测试使用默认日期"""
        # 模拟数据管理器返回数据
        analyzer.data_manager.get_fund_data.return_value = sample_fund_data
        analyzer.identify_capital_flow = Mock(return_value={"test": "result"})

        # 执行测试（不传入日期）
        with patch("strategies.fund_behavior_analyzer.datetime") as mock_datetime:
            mock_datetime.now.return_value = datetime(2024, 1, 15)
            mock_datetime.strptime.side_effect = datetime.strptime

            result = analyzer.get_fund_data_and_analyze("000001")

        # 验证使用了当前日期
        assert result["analysis_date"] == "2024-01-15"

    def test_get_fund_data_and_analyze_error(self, analyzer):
        """测试异常情况"""
        # 模拟数据管理器抛出异常
        analyzer.data_manager.get_fund_data.side_effect = Exception("数据获取失败")

        # 执行测试
        result = analyzer.get_fund_data_and_analyze("000001", "2024-01-03")

        # 验证结果
        assert result["symbol"] == "000001"
        assert result["data_status"] == "error"
        assert result["analysis_date"] == "2024-01-03"
        assert "数据获取失败" in result["error"]

    def test_get_fund_data_and_analyze_dict_data(self, analyzer):
        """测试字典格式的资金数据"""
        # 创建字典格式的资金数据
        dict_fund_data = {
            "transaction": pd.DataFrame({"volume": [1000], "amount": [50000]}),
            "margin": pd.DataFrame({"margin_balance": [1000000]}),
            "block_trade": pd.DataFrame({"volume": [500], "discount": [0.95]}),
            "hsgt": pd.DataFrame({"net_flow": [2000000]}),
        }

        # 模拟数据管理器返回字典数据
        analyzer.data_manager.get_fund_data.return_value = dict_fund_data
        analyzer.identify_capital_flow = Mock(return_value={"test": "result"})

        # 执行测试
        result = analyzer.get_fund_data_and_analyze("000001", "2024-01-03")

        # 验证identify_capital_flow被正确调用
        analyzer.identify_capital_flow.assert_called_once()
        call_args = analyzer.identify_capital_flow.call_args
        assert call_args is not None
        # 验证调用参数
        args, kwargs = call_args
        assert "transaction_data" in kwargs
        assert "margin_data" in kwargs
        assert "block_trade_data" in kwargs
        assert "hsgt_data" in kwargs

        # 验证结果
        assert result["data_status"] == "success"

    def test_analyze_backward_compatibility(self, analyzer):
        """测试analyze方法的向后兼容性"""
        # 创建测试数据
        transaction_data = pd.DataFrame({"volume": [1000], "amount": [50000]})

        # 模拟identify_capital_flow方法
        expected_result = {"test": "backward_compatibility"}
        analyzer.identify_capital_flow = Mock(return_value=expected_result)

        # 执行测试
        result = analyzer.analyze(transaction_data)

        # 验证结果
        assert result == expected_result
        analyzer.identify_capital_flow.assert_called_once_with(transaction_data, None, None, None)
