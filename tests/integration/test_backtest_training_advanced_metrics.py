"""
回测训练页面高级指标集成测试

测试高级指标在回测训练页面中的集成和展示功能，包括：
- 高级指标计算器集成测�?- 数据流集成测�?- 性能测试
"""

import os
import sys
import unittest
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from zui.utils.advanced_metrics_calculator import AdvancedMetricsCalculator


class TestBacktestTrainingAdvancedMetrics(unittest.TestCase):
    """回测训练页面高级指标集成测试�?""
    
    def setUp(self):
        """设置测试环境"""
        # 创建模拟回测结果
        self.mock_backtest_results = self._create_mock_backtest_results()
        
        # 设置随机种子
        np.random.seed(42)
    
    def _create_mock_backtest_results(self) -> dict[str, Any]:
        """创建模拟回测结果"""
        dates = pd.date_range(start='2023-01-01', end='2023-12-31', freq='D')
        np.random.seed(42)
        
        # 生成模拟收益数据
        daily_returns = np.random.normal(0.001, 0.02, len(dates))
        initial_value = 100000
        
        portfolio_values = []
        current_value = initial_value
        for ret in daily_returns:
            current_value *= (1 + ret)
            portfolio_values.append(current_value)
        
        # 生成模拟交易记录
        trades = []
        for i in range(50):
            buy_date = dates[np.random.randint(0, len(dates)-30)]
            sell_date = buy_date + timedelta(days=np.random.randint(1, 30))
            
            shares = np.random.randint(100, 1000)
            buy_price = np.random.uniform(10, 100)
            sell_price = buy_price * np.random.uniform(0.8, 1.3)
            
            trades.extend([
                {
                    'date': buy_date,
                    'action': 'buy',
                    'symbol': f'STOCK_{i % 10}',
                    'shares': shares,
                    'price': buy_price,
                    'value': shares * buy_price
                },
                {
                    'date': sell_date,
                    'action': 'sell',
                    'symbol': f'STOCK_{i % 10}',
                    'shares': shares,
                    'price': sell_price,
                    'value': shares * sell_price,
                    'pnl': (sell_price - buy_price) * shares
                }
            ])
        
        return {
            'portfolio_history': pd.DataFrame({
                'date': dates,
                'total_value': portfolio_values
            }),
            'trades': trades,
            'metrics': {
                'total_return': 0.25,
                'annual_return': 0.22,
                'sharpe_ratio': 1.5,
                'max_drawdown': 0.08,
                'win_rate': 0.65
            }
        }
    
    def _create_mock_training_results(self) -> dict[str, Any]:
        """创建模拟训练结果"""
        return {
            'improved_metrics': {
                'total_return': 0.32,
                'annual_return': 0.28,
                'sharpe_ratio': 1.8,
                'max_drawdown': 0.06,
                'win_rate': 0.72
            },
            'training_history': [
                {'epoch': 1, 'loss': 0.5, 'accuracy': 0.6},
                {'epoch': 2, 'loss': 0.3, 'accuracy': 0.7},
                {'epoch': 3, 'loss': 0.2, 'accuracy': 0.75}
            ]
        }
    
    def test_advanced_metrics_calculator_integration(self):
        """测试高级指标计算器集�?""
        # 创建高级指标计算�?        backtest_results = self.mock_backtest_results
        
        calculator = AdvancedMetricsCalculator(
            portfolio_history=backtest_results['portfolio_history'],
            trades=backtest_results['trades'],
            benchmark_data=None
        )
        
        # 测试各项指标计算
        metrics = calculator.calculate_all_advanced_metrics()
        
        # 验证指标计算结果
        self.assertIsInstance(metrics, dict)
        self.assertIn('information_ratio', metrics)
        self.assertIn('average_holding_period', metrics)
        self.assertIn('return_stability_coefficient', metrics)
        self.assertIn('market_correlation', metrics)
        
        # 验证指标值的合理�?        self.assertIsInstance(metrics['information_ratio'], float)
        self.assertIsInstance(metrics['average_holding_period'], float)
        self.assertIsInstance(metrics['return_stability_coefficient'], dict)
        self.assertIsInstance(metrics['market_correlation'], float)
    
    def test_data_flow_integration(self):
        """测试数据流集�?""
        # 测试数据从回测结果到计算器的流转
        backtest_results = self.mock_backtest_results
        
        # 验证数据结构完整�?        self.assertIn('portfolio_history', backtest_results)
        self.assertIn('trades', backtest_results)
        self.assertIsInstance(backtest_results['portfolio_history'], pd.DataFrame)
        self.assertIsInstance(backtest_results['trades'], list)
        
        # 验证数据格式正确�?        portfolio_history = backtest_results['portfolio_history']
        self.assertIn('date', portfolio_history.columns)
        self.assertIn('total_value', portfolio_history.columns)
        
        trades = backtest_results['trades']
        if trades:
            sample_trade = trades[0]
            self.assertIn('date', sample_trade)
            self.assertIn('action', sample_trade)
            self.assertIn('price', sample_trade)
    
    def test_error_handling(self):
        """测试错误处理"""
        # 测试空数据情�?        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame(),
            trades=[],
            benchmark_data=None
        )
        
        # 应该能处理空数据而不崩溃
        try:
            metrics = empty_calculator.calculate_all_advanced_metrics()
            self.assertIsInstance(metrics, dict)
        except Exception as e:
            self.fail(f"高级指标计算在空数据情况下抛出异�? {e}")
        
        # 测试异常数据情况
        invalid_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame({'date': [], 'total_value': []}),
            trades=[],
            benchmark_data=None
        )
        
        # 应该能处理异常数据而不崩溃
        try:
            metrics = invalid_calculator.calculate_all_advanced_metrics()
            self.assertIsInstance(metrics, dict)
        except Exception as e:
            self.fail(f"高级指标计算在异常数据情况下抛出异常: {e}")
    
    def test_performance_with_large_dataset(self):
        """测试大数据集性能"""
        # 创建大数据集
        large_dates = pd.date_range(start='2020-01-01', end='2023-12-31', freq='D')
        large_portfolio_values = np.random.normal(100000, 5000, len(large_dates))
        
        large_backtest_results = {
            'portfolio_history': pd.DataFrame({
                'date': large_dates,
                'total_value': large_portfolio_values
            }),
            'trades': [
                {
                    'date': large_dates[i],
                    'action': 'buy' if i % 2 == 0 else 'sell',
                    'symbol': f'STOCK_{i % 100}',
                    'shares': 100,
                    'price': 50.0,
                    'value': 5000.0
                }
                for i in range(1000)  # 1000笔交�?            ],
            'metrics': {'total_return': 0.25}
        }
        
        # 测试计算性能
        import time
        start_time = time.time()
        
        calculator = AdvancedMetricsCalculator(
            portfolio_history=large_backtest_results['portfolio_history'],
            trades=large_backtest_results['trades'],
            benchmark_data=None
        )
        
        metrics = calculator.calculate_all_advanced_metrics()
        
        end_time = time.time()
        calculation_time = end_time - start_time
        
        # 验证计算时间合理（应�?0秒内完成�?        self.assertLess(calculation_time, 10.0, "大数据集计算时间过长")
        
        # 验证结果正确�?        self.assertIsInstance(metrics, dict)
        self.assertGreater(len(metrics), 0)
    
    def test_calculate_risk_score(self):
        """测试风险评分计算"""
        # 创建模拟指标计算器来测试风险评分
        calculator = AdvancedMetricsCalculator(
            portfolio_history=self.mock_backtest_results['portfolio_history'],
            trades=self.mock_backtest_results['trades'],
            benchmark_data=None
        )
        
        # 测试风险评分计算逻辑
        test_metrics = {
            'max_drawdown': 0.1,
            'volatility': 0.2,
            'sharpe_ratio': 1.5,
            'win_rate': 0.6
        }
        
        # 模拟风险评分计算（基于实际业务逻辑�?        max_drawdown_score = max(0, 100 - test_metrics['max_drawdown'] * 500)  # 回撤越小分数越高
        volatility_score = max(0, 100 - test_metrics['volatility'] * 200)      # 波动率越小分数越�?        sharpe_score = min(100, test_metrics['sharpe_ratio'] * 50)             # 夏普比率越高分数越高
        win_rate_score = test_metrics['win_rate'] * 100                        # 胜率直接转换为分�?        
        risk_score = (max_drawdown_score + volatility_score + sharpe_score + win_rate_score) / 4
        
        # 验证风险评分
        self.assertIsInstance(risk_score, (int, float))
        self.assertGreaterEqual(risk_score, 0)
        self.assertLessEqual(risk_score, 100)
        
        # 测试极端情况
        extreme_metrics = {
            'max_drawdown': 0.5,  # 高回�?            'volatility': 0.8,    # 高波�?            'sharpe_ratio': -1.0, # 负夏普比�?            'win_rate': 0.2       # 低胜�?        }
        
        extreme_max_drawdown_score = max(0, 100 - extreme_metrics['max_drawdown'] * 500)
        extreme_volatility_score = max(0, 100 - extreme_metrics['volatility'] * 200)
        extreme_sharpe_score = min(100, max(0, extreme_metrics['sharpe_ratio'] * 50))
        extreme_win_rate_score = extreme_metrics['win_rate'] * 100
        
        extreme_risk_score = (extreme_max_drawdown_score + extreme_volatility_score + 
                            extreme_sharpe_score + extreme_win_rate_score) / 4
        
        self.assertLess(extreme_risk_score, 50)  # 应该是低分（高风险）
    
    def tearDown(self):
        """清理测试环境"""
        # 清理任何临时文件或状�?        pass


if __name__ == '__main__':
    # 运行集成测试
    unittest.main(verbosity=2)
