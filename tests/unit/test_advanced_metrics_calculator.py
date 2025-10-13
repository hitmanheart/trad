"""
高级指标计算器单元测�?
测试各类高级指标的计算逻辑，包括：
- 风险调整收益指标
- 交易质量指标
- 稳定性指�?- 市场适应性指�?"""

import unittest
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from zui.utils.advanced_metrics_calculator import AdvancedMetricsCalculator


class TestAdvancedMetricsCalculator(unittest.TestCase):
    """高级指标计算器测试类"""
    
    def setUp(self):
        """设置测试数据"""
        # 创建模拟投资组合历史数据
        dates = pd.date_range(start='2023-01-01', end='2023-12-31', freq='D')
        np.random.seed(42)  # 固定随机种子
        
        # 生成模拟收益率数�?        daily_returns = np.random.normal(0.001, 0.02, len(dates))  # 年化�?5%收益�?0%波动�?        initial_value = 100000
        
        portfolio_values = []
        current_value = initial_value
        for ret in daily_returns:
            current_value *= (1 + ret)
            portfolio_values.append(current_value)
        
        self.portfolio_history = pd.DataFrame({
            'date': dates,
            'total_value': portfolio_values
        })
        
        # 创建模拟交易记录
        self.trades = self._generate_mock_trades()
        
        # 创建基准数据
        benchmark_returns = np.random.normal(0.0003, 0.012, len(dates))  # 年化�?%�?2%波动�?        self.benchmark_data = pd.DataFrame({
            'date': dates,
            'daily_return': benchmark_returns
        })
        
        # 初始化计算器
        self.calculator = AdvancedMetricsCalculator(
            portfolio_history=self.portfolio_history,
            trades=self.trades,
            benchmark_data=self.benchmark_data
        )
    
    def _generate_mock_trades(self) -> list[dict[str, Any]]:
        """生成模拟交易记录"""
        trades = []
        np.random.seed(42)
        
        # 生成50笔交�?        for i in range(50):
            buy_date = datetime(2023, 1, 1) + timedelta(days=np.random.randint(0, 300))
            sell_date = buy_date + timedelta(days=np.random.randint(1, 30))
            
            shares = np.random.randint(100, 1000)
            buy_price = np.random.uniform(10, 100)
            sell_price = buy_price * np.random.uniform(0.8, 1.3)  # 80%-130%的价格变�?            
            # 买入交易
            trades.append({
                'date': buy_date,
                'action': 'buy',
                'symbol': f'STOCK_{i % 10}',
                'shares': shares,
                'price': buy_price,
                'value': shares * buy_price
            })
            
            # 卖出交易
            trades.append({
                'date': sell_date,
                'action': 'sell',
                'symbol': f'STOCK_{i % 10}',
                'shares': shares,
                'price': sell_price,
                'value': shares * sell_price,
                'pnl': (sell_price - buy_price) * shares
            })
        
        return trades
    
    def test_information_ratio_calculation(self):
        """测试信息比率计算"""
        info_ratio = self.calculator.calculate_information_ratio()
        
        # 验证返回值类型和范围
        self.assertIsInstance(info_ratio, float)
        self.assertGreaterEqual(info_ratio, -5.0)  # 合理的下�?        self.assertLessEqual(info_ratio, 5.0)      # 合理的上�?        
        # 测试空数据情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame(),
            trades=[],
            benchmark_data=None
        )
        self.assertEqual(empty_calculator.calculate_information_ratio(), 0.0)
    
    def test_average_holding_period_calculation(self):
        """测试平均持仓时间计算"""
        avg_holding = self.calculator.calculate_average_holding_period()
        
        # 验证返回值类型和合理�?        self.assertIsInstance(avg_holding, float)
        self.assertGreaterEqual(avg_holding, 0.0)
        self.assertLessEqual(avg_holding, 365.0)  # 不应超过一�?        
        # 测试空交易情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=self.portfolio_history,
            trades=[],
            benchmark_data=self.benchmark_data
        )
        self.assertEqual(empty_calculator.calculate_average_holding_period(), 0.0)
    
    def test_trade_success_rate_by_holding_period(self):
        """测试按持仓时间的交易成功率分�?""
        success_rates = self.calculator.calculate_trade_success_rate_by_holding_period()
        
        # 验证返回值类�?        self.assertIsInstance(success_rates, dict)
        
        # 验证成功率值的合理�?        for period, rate in success_rates.items():
            self.assertIsInstance(period, str)
            self.assertIsInstance(rate, float)
            self.assertGreaterEqual(rate, 0.0)
            self.assertLessEqual(rate, 1.0)
        
        # 测试空交易情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=self.portfolio_history,
            trades=[],
            benchmark_data=self.benchmark_data
        )
        self.assertEqual(empty_calculator.calculate_trade_success_rate_by_holding_period(), {})
    
    def test_return_stability_coefficient(self):
        """测试收益稳定性系数计�?""
        stability_coeff = self.calculator.calculate_return_stability_coefficient()
        
        # 验证返回值结�?        self.assertIsInstance(stability_coeff, dict)
        self.assertIn('monthly', stability_coeff)
        self.assertIn('weekly', stability_coeff)
        
        # 验证系数值的合理�?        monthly_cv = stability_coeff['monthly']
        weekly_cv = stability_coeff['weekly']
        
        self.assertIsInstance(monthly_cv, float)
        self.assertIsInstance(weekly_cv, float)
        self.assertGreaterEqual(monthly_cv, 0.0)
        self.assertGreaterEqual(weekly_cv, 0.0)
        
        # 测试空数据情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame(),
            trades=self.trades,
            benchmark_data=self.benchmark_data
        )
        empty_result = empty_calculator.calculate_return_stability_coefficient()
        self.assertEqual(empty_result, {'monthly': 0.0, 'weekly': 0.0})
    
    def test_drawdown_recovery_time(self):
        """测试回撤恢复时间计算"""
        recovery_time = self.calculator.calculate_drawdown_recovery_time()
        
        # 验证返回值类型和合理�?        self.assertIsInstance(recovery_time, float)
        self.assertGreaterEqual(recovery_time, 0.0)
        self.assertLessEqual(recovery_time, 365.0)  # 不应超过一�?        
        # 测试空数据情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame(),
            trades=self.trades,
            benchmark_data=self.benchmark_data
        )
        self.assertEqual(empty_calculator.calculate_drawdown_recovery_time(), 0.0)
    
    def test_consecutive_loss_analysis(self):
        """测试连续亏损期分�?""
        loss_analysis = self.calculator.calculate_consecutive_loss_analysis()
        
        # 验证返回值结�?        self.assertIsInstance(loss_analysis, dict)
        self.assertIn('max_consecutive_loss_days', loss_analysis)
        self.assertIn('max_consecutive_loss_amount', loss_analysis)
        
        # 验证值的类型和合理�?        max_days = loss_analysis['max_consecutive_loss_days']
        max_amount = loss_analysis['max_consecutive_loss_amount']
        
        self.assertIsInstance(max_days, int)
        self.assertIsInstance(max_amount, float)
        self.assertGreaterEqual(max_days, 0)
        self.assertGreaterEqual(max_amount, 0.0)
    
    def test_return_distribution_stats(self):
        """测试收益分布统计"""
        distribution_stats = self.calculator.calculate_return_distribution_stats()
        
        # 验证返回值结�?        self.assertIsInstance(distribution_stats, dict)
        self.assertIn('skewness', distribution_stats)
        self.assertIn('kurtosis', distribution_stats)
        
        # 验证统计值的合理�?        skewness = distribution_stats['skewness']
        kurtosis = distribution_stats['kurtosis']
        
        self.assertIsInstance(skewness, float)
        self.assertIsInstance(kurtosis, float)
        self.assertGreaterEqual(skewness, -10.0)  # 合理的偏度范�?        self.assertLessEqual(skewness, 10.0)
        self.assertGreaterEqual(kurtosis, -10.0)  # 合理的峰度范�?        self.assertLessEqual(kurtosis, 50.0)
    
    def test_market_correlation(self):
        """测试市场相关性计�?""
        correlation = self.calculator.calculate_market_correlation()
        
        # 验证返回值类型和范围
        self.assertIsInstance(correlation, float)
        self.assertGreaterEqual(correlation, -1.0)
        self.assertLessEqual(correlation, 1.0)
        
        # 测试无基准数据情�?        no_benchmark_calculator = AdvancedMetricsCalculator(
            portfolio_history=self.portfolio_history,
            trades=self.trades,
            benchmark_data=None
        )
        self.assertEqual(no_benchmark_calculator.calculate_market_correlation(), 0.0)
    
    def test_volatility_comparison(self):
        """测试波动率对比计�?""
        volatility_comparison = self.calculator.calculate_volatility_comparison()
        
        # 验证返回值结�?        self.assertIsInstance(volatility_comparison, dict)
        self.assertIn('strategy_volatility', volatility_comparison)
        self.assertIn('market_volatility', volatility_comparison)
        self.assertIn('volatility_ratio', volatility_comparison)
        
        # 验证波动率值的合理�?        strategy_vol = volatility_comparison['strategy_volatility']
        market_vol = volatility_comparison['market_volatility']
        vol_ratio = volatility_comparison['volatility_ratio']
        
        self.assertIsInstance(strategy_vol, float)
        self.assertIsInstance(market_vol, float)
        self.assertIsInstance(vol_ratio, float)
        self.assertGreaterEqual(strategy_vol, 0.0)
        self.assertGreaterEqual(market_vol, 0.0)
        self.assertGreaterEqual(vol_ratio, 0.0)
    
    def test_calculate_all_advanced_metrics(self):
        """测试综合指标计算"""
        all_metrics = self.calculator.calculate_all_advanced_metrics()
        
        # 验证返回值类�?        self.assertIsInstance(all_metrics, dict)
        
        # 验证包含所有预期的指标类别
        expected_keys = [
            'information_ratio',
            'average_holding_period',
            'trade_success_rate_by_holding_period',
            'return_stability_coefficient',
            'drawdown_recovery_time',
            'consecutive_loss_analysis',
            'return_distribution_stats',
            'market_correlation',
            'volatility_comparison'
        ]
        
        for key in expected_keys:
            self.assertIn(key, all_metrics, f"缺少指标: {key}")
    
    def test_edge_cases(self):
        """测试边界情况"""
        # 测试单一数据�?        single_point_portfolio = pd.DataFrame({
            'date': [datetime(2023, 1, 1)],
            'total_value': [100000]
        })
        
        single_calculator = AdvancedMetricsCalculator(
            portfolio_history=single_point_portfolio,
            trades=[],
            benchmark_data=None
        )
        
        # 应该能正常处理而不抛出异常
        metrics = single_calculator.calculate_all_advanced_metrics()
        self.assertIsInstance(metrics, dict)
        
        # 测试异常数据（包含NaN�?        nan_portfolio = self.portfolio_history.copy()
        nan_portfolio.loc[10:20, 'total_value'] = np.nan
        
        nan_calculator = AdvancedMetricsCalculator(
            portfolio_history=nan_portfolio,
            trades=self.trades,
            benchmark_data=self.benchmark_data
        )
        
        # 应该能处理NaN值而不崩溃
        metrics = nan_calculator.calculate_all_advanced_metrics()
        self.assertIsInstance(metrics, dict)
    
    def test_data_preprocessing(self):
        """测试数据预处理功�?""
        # 验证日期转换
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(self.calculator.portfolio_history['date']))
        
        # 验证收益率计�?        if not self.calculator.portfolio_history.empty:
            self.assertIn('daily_return', self.calculator.portfolio_history.columns)
            self.assertIn('cumulative_return', self.calculator.portfolio_history.columns)
        
        # 验证交易数据预处�?        for trade in self.calculator.trades:
            if 'date' in trade:
                self.assertIsInstance(trade['date'], (datetime, pd.Timestamp))


if __name__ == '__main__':
    unittest.main()
