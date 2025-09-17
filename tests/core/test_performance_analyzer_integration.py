#!/usr/bin/env python3
"""
交易策略性能分析器集成测试

测试性能分析系统：
1. 总收益率计算
2. 夏普比率计算
3. 最大回撤计算
4. 胜率计算
5. 卡尔玛比率计算
"""

import tempfile

import numpy as np
import pandas as pd
import pytest

from core.audit import AuditLogger, generate_trace_id
from core.performance_analyzer import PerformanceAnalyzer


class TestPerformanceAnalyzer:
    """交易策略性能分析器测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建测试数据
        self.initial_capital = 100000.0

        # 创建日收益历史数据
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")
        np.random.seed(42)  # 确保测试结果可重复
        daily_returns = np.random.normal(0.001, 0.02, len(dates))  # 日均收益0.1%，波动率2%

        portfolio_values = [self.initial_capital]
        for ret in daily_returns[1:]:
            portfolio_values.append(portfolio_values[-1] * (1 + ret))

        self.daily_history = pd.DataFrame({"timestamp": dates, "total_value": portfolio_values})

        # 创建交易历史数据
        self.trade_history = [
            {
                "symbol": "AAPL",
                "side": "buy",
                "quantity": 100,
                "price": 150.0,
                "timestamp": "2023-01-15",
                "pnl": 500.0,
            },
            {
                "symbol": "AAPL",
                "side": "sell",
                "quantity": 100,
                "price": 155.0,
                "timestamp": "2023-01-20",
                "pnl": 500.0,
            },
            {
                "symbol": "GOOGL",
                "side": "buy",
                "quantity": 50,
                "price": 2800.0,
                "timestamp": "2023-02-01",
                "pnl": -200.0,
            },
            {
                "symbol": "GOOGL",
                "side": "sell",
                "quantity": 50,
                "price": 2796.0,
                "timestamp": "2023-02-05",
                "pnl": -200.0,
            },
            {
                "symbol": "MSFT",
                "side": "buy",
                "quantity": 200,
                "price": 300.0,
                "timestamp": "2023-03-01",
                "pnl": 1000.0,
            },
            {
                "symbol": "MSFT",
                "side": "sell",
                "quantity": 200,
                "price": 305.0,
                "timestamp": "2023-03-10",
                "pnl": 1000.0,
            },
        ]

        self.analyzer = PerformanceAnalyzer(
            daily_history=self.daily_history,
            trade_history=self.trade_history,
            initial_capital=self.initial_capital,
        )

    def teardown_method(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_total_return_calculation(self):
        """测试总收益率计算"""
        total_return = self.analyzer.calculate_total_return()

        # 验证总收益率计算正确
        expected_return = (self.daily_history["total_value"].iloc[-1] / self.initial_capital) - 1
        assert abs(total_return - expected_return) < 1e-6

        # 验证收益率在合理范围内（基于随机种子）
        assert -0.5 < total_return < 0.5  # 年化收益率应在合理范围内

    def test_sharpe_ratio_calculation(self):
        """测试夏普比率计算"""
        # 测试默认无风险利率
        sharpe_ratio = self.analyzer.calculate_sharpe_ratio()
        assert isinstance(sharpe_ratio, float)
        assert not np.isnan(sharpe_ratio)

        # 测试指定风险利率
        sharpe_ratio_with_rf = self.analyzer.calculate_sharpe_ratio(risk_free_rate=0.03)
        assert isinstance(sharpe_ratio_with_rf, float)
        assert not np.isnan(sharpe_ratio_with_rf)

        # 夏普比率应该在合理范围内
        assert -5 < sharpe_ratio < 5
        assert -5 < sharpe_ratio_with_rf < 5

    def test_max_drawdown_calculation(self):
        """测试最大回撤计算"""
        max_drawdown = self.analyzer.calculate_max_drawdown()

        # 最大回撤应该是负数或零
        assert max_drawdown <= 0

        # 最大回撤应该在合理范围内
        assert max_drawdown >= -1.0  # 不应该超过100%回撤

    def test_win_rate_calculation(self):
        """测试胜率计算"""
        win_rate = self.analyzer.calculate_win_rate()

        # 胜率应该在0-1之间
        assert 0 <= win_rate <= 1

        # 基于测试数据，应该有4笔盈利交易，2笔亏损交易
        expected_win_rate = 4 / 6  # 4笔盈利 / 6笔总交易
        assert abs(win_rate - expected_win_rate) < 1e-6

    def test_calmar_ratio_calculation(self):
        """测试卡尔玛比率计算"""
        calmar_ratio = self.analyzer.calculate_calmar_ratio()

        # 卡尔玛比率应该是有限数值
        assert isinstance(calmar_ratio, float)
        assert not np.isnan(calmar_ratio)

        # 如果最大回撤为0，卡尔玛比率应该为0
        if self.analyzer.calculate_max_drawdown() == 0:
            assert calmar_ratio == 0

    def test_run_analysis_comprehensive(self):
        """测试综合分析功能"""
        analysis_result = self.analyzer.run_analysis()

        # 验证返回结果包含所有必要指标
        expected_keys = {
            "total_return",
            "sharpe_ratio",
            "max_drawdown",
            "win_rate",
            "calmar_ratio",
            "trade_count",
        }
        assert set(analysis_result.keys()) == expected_keys

        # 验证所有指标都是数值类型
        for key, value in analysis_result.items():
            assert isinstance(value, (int, float))
            assert not np.isnan(value)

        # 验证指标值在合理范围内
        assert -1 <= analysis_result["total_return"] <= 1
        assert -10 <= analysis_result["sharpe_ratio"] <= 10
        assert -1 <= analysis_result["max_drawdown"] <= 0
        assert 0 <= analysis_result["win_rate"] <= 1
        assert -10 <= analysis_result["calmar_ratio"] <= 10

    def test_empty_data_handling(self):
        """测试空数据处理"""
        # 创建空数据的分析器
        empty_analyzer = PerformanceAnalyzer(
            daily_history=pd.DataFrame(columns=["timestamp", "total_value"]),
            trade_history=[],
            initial_capital=self.initial_capital,
        )

        # 验证空数据时的默认返回值
        assert empty_analyzer.calculate_total_return() == 0.0
        assert empty_analyzer.calculate_sharpe_ratio() == 0.0
        assert empty_analyzer.calculate_max_drawdown() == 0.0
        assert empty_analyzer.calculate_win_rate() == 0.0
        assert empty_analyzer.calculate_calmar_ratio() == 0.0

        # 验证综合分析
        empty_analysis = empty_analyzer.run_analysis()
        for value in empty_analysis.values():
            assert value == 0.0

    def test_single_trade_analysis(self):
        """测试单笔交易分析"""
        # 创建只有一笔交易的数据
        single_trade_history = [self.trade_history[0]]  # 只取第一笔盈利交易

        single_trade_analyzer = PerformanceAnalyzer(
            daily_history=self.daily_history,
            trade_history=single_trade_history,
            initial_capital=self.initial_capital,
        )

        # 验证单笔交易的胜率
        win_rate = single_trade_analyzer.calculate_win_rate()
        assert win_rate == 1.0  # 单笔盈利交易，胜率100%

    def test_performance_with_different_timeframes(self):
        """测试不同时间框架的性能分析"""
        # 创建短期数据（1个月）
        short_dates = pd.date_range(start="2023-01-01", end="2023-01-31", freq="D")
        np.random.seed(42)
        short_returns = np.random.normal(0.001, 0.02, len(short_dates))

        short_values = [self.initial_capital]
        for ret in short_returns[1:]:
            short_values.append(short_values[-1] * (1 + ret))

        short_history = pd.DataFrame({"timestamp": short_dates, "total_value": short_values})

        short_analyzer = PerformanceAnalyzer(
            daily_history=short_history,
            trade_history=self.trade_history[:2],  # 只取前两笔交易
            initial_capital=self.initial_capital,
        )

        # 验证短期分析结果
        short_analysis = short_analyzer.run_analysis()
        assert all(isinstance(v, (int, float)) and not np.isnan(v) for v in short_analysis.values())

    def test_extreme_market_conditions(self):
        """测试极端市场条件"""
        # 创建极端波动的市场数据
        extreme_dates = pd.date_range(start="2023-01-01", end="2023-03-31", freq="D")

        # 模拟市场崩盘后恢复
        extreme_returns = [0.0]  # 第一天无变化
        extreme_returns.extend([-0.1] * 10)  # 连续10天下跌10%
        extreme_returns.extend([0.05] * 20)  # 连续20天上涨5%
        extreme_returns.extend([0.0] * (len(extreme_dates) - 31))  # 其余时间无变化

        extreme_values = [self.initial_capital]
        for ret in extreme_returns[1:]:
            extreme_values.append(extreme_values[-1] * (1 + ret))

        extreme_history = pd.DataFrame({"timestamp": extreme_dates, "total_value": extreme_values})

        extreme_analyzer = PerformanceAnalyzer(
            daily_history=extreme_history,
            trade_history=self.trade_history,
            initial_capital=self.initial_capital,
        )

        # 验证极端条件下的分析结果
        max_drawdown = extreme_analyzer.calculate_max_drawdown()
        assert max_drawdown < -0.5  # 应该有显著回撤

        extreme_analysis = extreme_analyzer.run_analysis()
        assert all(
            isinstance(v, (int, float)) and not np.isnan(v) for v in extreme_analysis.values()
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
