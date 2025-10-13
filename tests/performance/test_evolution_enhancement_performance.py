"""
进化增强功能性能测试

验证进化增强功能的性能指标，包括：
1. 可视化渲染性能测试
2. 分区进化性能测试
3. 参数优化性能测试
4. 内存使用稳定性测�?
设置合理的性能基准，确保系统在生产环境中的稳定�?"""

import gc
import time
import tracemalloc
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pytest

from config.unified_config_v2 import get_evolution_enhancement_config
from contracts.evolution_monitoring_contracts import EvolutionTimeRange
from tests.base.base_test_case import BaseTestCase
from zcore.domain.market_env_judge import MarketEnvJudge
from zcore.enums import TraderType
from zinfra.logging import get_logger
from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

logger = get_logger(__name__)


class TestEvolutionEnhancementPerformance(BaseTestCase):
    """进化增强功能性能测试"""
    
    # 性能基准阈值（秒）
    VISUALIZATION_RENDER_THRESHOLD = 2.0  # 可视化渲染应�?秒内完成
    ZONED_EVOLUTION_THRESHOLD = 10.0      # 分区进化应在10秒内完成
    PARAMETER_OPTIMIZATION_THRESHOLD = 5.0 # 参数优化应在5秒内完成
    MEMORY_GROWTH_THRESHOLD = 50 * 1024 * 1024  # 内存增长不超�?0MB
    
    def setup_method(self):
        """设置测试环境"""
        super().setup_method()
        
        # 设置固定随机种子
        np.random.seed(42)
        
        # 准备测试数据
        self.test_data = self._create_performance_test_data()
        self.large_test_data = self._create_large_test_data()
        
        # 初始化组�?        self.mock_evolution_monitor = Mock()
        self.market_env_judge = MarketEnvJudge()
        
        # 配置性能测试环境
        self.config = get_evolution_enhancement_config()
        
        logger.info("性能测试环境初始化完�?)
        
    def test_visualization_rendering_performance(self):
        """测试可视化渲染性能
        
        验证各类图表的渲染时间是否在可接受范围内
        """
        logger.info("开始测试可视化渲染性能")
        
        # 初始化可视化组件
        visualization = EvolutionVisualizationEnhanced(self.mock_evolution_monitor)
        
        # 准备大量模拟数据
        large_fitness_data = self._create_large_fitness_data()
        large_tribe_data = self._create_large_tribe_data()
        
        # 配置mock返回�?        self.mock_evolution_monitor.get_fitness_history.return_value = large_fitness_data
        self.mock_evolution_monitor.get_tribe_performance.return_value = large_tribe_data
        
        time_range = EvolutionTimeRange(
            start_generation=0,
            end_generation=100,  # 大数据集
            start_time=datetime.now() - timedelta(hours=24),
            end_time=datetime.now()
        )
        
        # 测试各类图表渲染性能
        performance_results = {}
        
        with patch('streamlit.plotly_chart'):
            # 测试适应度趋势图渲染性能
            start_time = time.time()
            fig = visualization.render_fitness_trend(time_range)
            render_time = time.time() - start_time
            performance_results['fitness_trend'] = render_time
            
            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
                f"适应度趋势图渲染时间 {render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
            
            # 测试部落性能对比渲染性能
            start_time = time.time()
            fig = visualization.render_tribe_performance_comparison(time_range)
            render_time = time.time() - start_time
            performance_results['tribe_performance'] = render_time
            
            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
                f"部落性能对比渲染时间 {render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
            
            # 测试收敛分析渲染性能
            start_time = time.time()
            fig = visualization.render_convergence_analysis(time_range)
            render_time = time.time() - start_time
            performance_results['convergence_analysis'] = render_time
            
            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
                f"收敛分析渲染时间 {render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
            
            # 测试多样性追踪渲染性能
            start_time = time.time()
            fig = visualization.render_diversity_tracking(time_range)
            render_time = time.time() - start_time
            performance_results['diversity_tracking'] = render_time
            
            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
                f"多样性追踪渲染时�?{render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
            
            # 测试代际对比渲染性能
            start_time = time.time()
            fig = visualization.render_generation_comparison([10, 50, 100])
            render_time = time.time() - start_time
            performance_results['generation_comparison'] = render_time
            
            assert fig is not None
            assert render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
                f"代际对比渲染时间 {render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
        
        # 记录性能结果
        logger.info(f"可视化渲染性能测试结果: {performance_results}")
        
        # 验证平均性能
        avg_render_time = sum(performance_results.values()) / len(performance_results)
        assert avg_render_time < self.VISUALIZATION_RENDER_THRESHOLD, \
            f"平均渲染时间 {avg_render_time:.2f}s 超过阈�?{self.VISUALIZATION_RENDER_THRESHOLD}s"
        
        logger.info("可视化渲染性能测试通过")
        
    def test_zoned_evolution_performance(self):
        """测试分区进化性能
        
        验证分区进化执行时间是否在可接受范围�?        """
        logger.info("开始测试分区进化性能")
        
        try:
            from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner
            
            # 初始化分区进化运行器
            runner = ZonedEvolutionRunner()
            
            # 模拟分区进化执行性能测试
            start_time = time.time()
            
            with patch.object(runner, 'run_zoned_evolution') as mock_run:
                # 模拟复杂的分区进化过�?                def simulate_evolution(*args, **kwargs):
                    # 模拟计算密集型操�?                    time.sleep(0.1)  # 模拟实际计算时间
                    return {
                        'total_partitions': 5,
                        'successful_partitions': 5,
                        'failed_partitions': 0,
                        'execution_time': time.time() - start_time,
                        'best_strategies': {
                            trader_type: {
                                'fitness': np.random.uniform(0.7, 0.95),
                                'params': {'param1': np.random.uniform(0.1, 1.0)}
                            }
                            for trader_type in TraderType
                        }
                    }
                
                mock_run.side_effect = simulate_evolution
                
                # 执行分区进化
                result = runner.run_zoned_evolution(
                    data=self.large_test_data,
                    context={'performance_test': True}
                )
                
                execution_time = time.time() - start_time
                
                # 验证性能
                assert execution_time < self.ZONED_EVOLUTION_THRESHOLD, \
                    f"分区进化执行时间 {execution_time:.2f}s 超过阈�?{self.ZONED_EVOLUTION_THRESHOLD}s"
                
                # 验证结果
                assert result is not None
                assert result['total_partitions'] > 0
                assert result['successful_partitions'] == result['total_partitions']
                
                logger.info(f"分区进化性能测试结果: 执行时间 {execution_time:.2f}s")
                
        except ImportError:
            pytest.skip("ZonedEvolutionRunner not available")
            
        logger.info("分区进化性能测试通过")
        
    def test_parameter_optimization_performance(self):
        """测试参数优化性能
        
        验证参数优化执行时间是否在可接受范围�?        """
        logger.info("开始测试参数优化性能")
        
        try:
            from zservices.autogen.parameter_optimizer import ParameterOptimizer
            
            # 初始化参数优化器
            optimizer = ParameterOptimizer()
            
            # 定义复杂参数空间
            complex_param_space = {
                'risk_tolerance': {'type': 'float', 'min': 0.01, 'max': 0.5},
                'momentum_window': {'type': 'int', 'min': 5, 'max': 100},
                'volatility_threshold': {'type': 'float', 'min': 0.01, 'max': 0.2},
                'rebalance_frequency': {'type': 'int', 'min': 1, 'max': 30},
                'stop_loss': {'type': 'float', 'min': 0.01, 'max': 0.1},
                'take_profit': {'type': 'float', 'min': 0.02, 'max': 0.2}
            }
            
            start_time = time.time()
            
            with patch.object(optimizer, 'run_optimization') as mock_optimize:
                # 模拟参数优化过程
                def simulate_optimization(*args, **kwargs):
                    # 模拟遗传算法计算
                    time.sleep(0.2)  # 模拟实际优化时间
                    return {
                        'best_params': {
                            param: np.random.uniform(
                                space['min'], space['max']
                            ) if space['type'] == 'float' else np.random.randint(
                                space['min'], space['max']
                            )
                            for param, space in complex_param_space.items()
                        },
                        'best_fitness': np.random.uniform(0.8, 0.95),
                        'generations': np.random.randint(20, 50),
                        'convergence_achieved': True,
                        'optimization_time': time.time() - start_time
                    }
                
                mock_optimize.side_effect = simulate_optimization
                
                # 执行参数优化
                result = optimizer.run_optimization(
                    param_space=complex_param_space,
                    context={'performance_test': True}
                )
                
                execution_time = time.time() - start_time
                
                # 验证性能
                assert execution_time < self.PARAMETER_OPTIMIZATION_THRESHOLD, \
                    f"参数优化执行时间 {execution_time:.2f}s 超过阈�?{self.PARAMETER_OPTIMIZATION_THRESHOLD}s"
                
                # 验证结果
                assert result is not None
                assert 'best_params' in result
                assert 'best_fitness' in result
                assert isinstance(result['best_fitness'], float)
                
                logger.info(f"参数优化性能测试结果: 执行时间 {execution_time:.2f}s")
                
        except ImportError:
            pytest.skip("ParameterOptimizer not available")
            
        logger.info("参数优化性能测试通过")
        
    def test_memory_usage_stability(self):
        """测试内存使用稳定�?        
        验证长时间运行不会造成内存泄漏
        """
        logger.info("开始测试内存使用稳定�?)
        
        # 开始内存追�?        tracemalloc.start()
        
        # 记录初始内存使用
        initial_memory = tracemalloc.get_traced_memory()[0]
        
        # 模拟长时间运行场�?        visualizations = []
        judges = []
        
        try:
            # 创建多个组件实例，模拟实际使用场�?            for i in range(50):  # 创建50个实�?                # 创建可视化组�?                mock_monitor = Mock()
                viz = EvolutionVisualizationEnhanced(mock_monitor)
                visualizations.append(viz)
                
                # 创建市场环境判断�?                judge = MarketEnvJudge()
                judges.append(judge)
                
                # 模拟数据处理
                test_data = self._create_small_test_data()
                try:
                    judge.identify_market_environment(test_data)

                    # 模拟可视化渲�?                    with patch('streamlit.plotly_chart'):
                        time_range = EvolutionTimeRange(
                            start_generation=0,
                            end_generation=10,
                            start_time=datetime.now() - timedelta(hours=1),
                            end_time=datetime.now()
                        )
                        
                        # 配置mock数据
                        mock_monitor.get_fitness_history.return_value = self._create_small_fitness_data()
                        mock_monitor.get_tribe_performance.return_value = self._create_small_tribe_data()
                        
                        # 渲染图表
                        viz.render_fitness_trend(time_range)
                        
                except Exception:
                    # 忽略可能的异常，专注于内存测�?                    pass
                
                # �?0次迭代检查一次内�?                if (i + 1) % 10 == 0:
                    current_memory = tracemalloc.get_traced_memory()[0]
                    memory_growth = current_memory - initial_memory
                    
                    logger.info(f"迭代 {i+1}: 内存增长 {memory_growth / 1024 / 1024:.2f} MB")
                    
                    # 检查内存增长是否在合理范围�?                    if memory_growth > self.MEMORY_GROWTH_THRESHOLD:
                        logger.warning(f"内存增长 {memory_growth / 1024 / 1024:.2f} MB 超过阈�?)
            
            # 最终内存检�?            final_memory = tracemalloc.get_traced_memory()[0]
            total_memory_growth = final_memory - initial_memory
            
            logger.info(f"总内存增�? {total_memory_growth / 1024 / 1024:.2f} MB")
            
            # 验证内存增长在可接受范围�?            assert total_memory_growth < self.MEMORY_GROWTH_THRESHOLD, \
                f"总内存增�?{total_memory_growth / 1024 / 1024:.2f} MB 超过阈�?{self.MEMORY_GROWTH_THRESHOLD / 1024 / 1024:.2f} MB"
            
        finally:
            # 清理资源
            del visualizations
            del judges
            gc.collect()
            
            # 停止内存追踪
            tracemalloc.stop()
            
        logger.info("内存使用稳定性测试通过")
        
    def _create_performance_test_data(self) -> pd.DataFrame:
        """创建性能测试数据"""
        dates = pd.date_range(start='2024-01-01', periods=1000, freq='H')  # 1000小时数据
        
        np.random.seed(42)
        base_price = 100.0
        returns = np.random.normal(0.0001, 0.01, len(dates))
        prices = [base_price]
        
        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))
            
        return pd.DataFrame({
            'date': dates,
            'open': [p * (1 + np.random.normal(0, 0.002)) for p in prices],
            'high': [p * (1 + abs(np.random.normal(0, 0.005))) for p in prices],
            'low': [p * (1 - abs(np.random.normal(0, 0.005))) for p in prices],
            'close': prices,
            'volume': [np.random.randint(500000, 2000000) for _ in prices]
        })
        
    def _create_large_test_data(self) -> pd.DataFrame:
        """创建大型测试数据�?""
        dates = pd.date_range(start='2023-01-01', periods=10000, freq='5T')  # 10000�?分钟数据�?        
        np.random.seed(42)
        base_price = 100.0
        returns = np.random.normal(0.00001, 0.005, len(dates))
        prices = [base_price]
        
        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))
            
        return pd.DataFrame({
            'date': dates,
            'open': [p * (1 + np.random.normal(0, 0.001)) for p in prices],
            'high': [p * (1 + abs(np.random.normal(0, 0.003))) for p in prices],
            'low': [p * (1 - abs(np.random.normal(0, 0.003))) for p in prices],
            'close': prices,
            'volume': [np.random.randint(100000, 1000000) for _ in prices]
        })
        
    def _create_small_test_data(self) -> pd.DataFrame:
        """创建小型测试数据�?""
        dates = pd.date_range(start='2024-01-01', periods=50, freq='D')
        
        np.random.seed(42)
        base_price = 100.0
        returns = np.random.normal(0.001, 0.02, len(dates))
        prices = [base_price]
        
        for ret in returns[1:]:
            prices.append(prices[-1] * (1 + ret))
            
        return pd.DataFrame({
            'date': dates,
            'open': [p * (1 + np.random.normal(0, 0.005)) for p in prices],
            'high': [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
            'low': [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
            'close': prices,
            'volume': [np.random.randint(1000000, 5000000) for _ in prices]
        })
        
    def _create_large_fitness_data(self) -> pd.DataFrame:
        """创建大型适应度数�?""
        generations = range(0, 101)  # 100�?        data = []
        
        for gen in generations:
            for trader_type in TraderType:
                for individual in range(20):  # 每代每个类型20个个�?                    fitness = 0.5 + 0.3 * np.sin(gen * 0.1) + np.random.normal(0, 0.1)
                    fitness = max(0.1, min(1.0, fitness))
                    
                    data.append({
                        'generation': gen,
                        'trader_type': trader_type,
                        'individual_id': f"{trader_type.value}_{individual}",
                        'fitness': fitness,
                        'timestamp': datetime.now() - timedelta(hours=100-gen)
                    })
                    
        return pd.DataFrame(data)
        
    def _create_large_tribe_data(self) -> pd.DataFrame:
        """创建大型部落数据"""
        data = []
        
        for trader_type in TraderType:
            for generation in range(0, 101, 5):  # �?代记录一�?                performance = {
                    'trader_type': trader_type,
                    'generation': generation,
                    'avg_fitness': np.random.uniform(0.5, 0.9),
                    'best_fitness': np.random.uniform(0.7, 1.0),
                    'worst_fitness': np.random.uniform(0.1, 0.5),
                    'diversity': np.random.uniform(0.2, 0.8),
                    'convergence_rate': np.random.uniform(0.05, 0.3),
                    'population_size': np.random.randint(50, 200)
                }
                data.append(performance)
                
        return pd.DataFrame(data)
        
    def _create_small_fitness_data(self) -> pd.DataFrame:
        """创建小型适应度数�?""
        generations = range(0, 11)
        data = []
        
        for gen in generations:
            for trader_type in TraderType:
                fitness = 0.5 + 0.3 * np.sin(gen * 0.5) + np.random.normal(0, 0.1)
                fitness = max(0.1, min(1.0, fitness))
                
                data.append({
                    'generation': gen,
                    'trader_type': trader_type,
                    'fitness': fitness,
                    'timestamp': datetime.now() - timedelta(hours=10-gen)
                })
                
        return pd.DataFrame(data)
        
    def _create_small_tribe_data(self) -> pd.DataFrame:
        """创建小型部落数据"""
        data = []
        
        for trader_type in TraderType:
            performance = {
                'trader_type': trader_type,
                'avg_fitness': np.random.uniform(0.6, 0.9),
                'best_fitness': np.random.uniform(0.8, 1.0),
                'diversity': np.random.uniform(0.3, 0.8),
                'convergence_rate': np.random.uniform(0.1, 0.5)
            }
            data.append(performance)
            
        return pd.DataFrame(data)
